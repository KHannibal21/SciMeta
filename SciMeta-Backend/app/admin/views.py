#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Админ-панель: HTML беттер + форма әрекеттері."""

from __future__ import annotations

import json
import logging
import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Form, Query, Request
from fastapi.responses import RedirectResponse
from sqlmodel import Session, func, or_, select

from ..auth import User, hash_password, validate_email, validate_password
from ..database import (
    AdminAudit, AdminSession, Publication, PublicationNotFoundError,
    UserFeedback, backup_database, count_publications, db_health,
    delete_publication, engine, get_publication, get_session,
    get_statistics, integrity_check, invalidate_embedding_cache,
    list_publications, restore_publication, update_publication,
    vacuum_database,
)
from .security import (
    audit, authenticate, check_csrf, create_session, current_admin,
    destroy_session, init_admin, require_admin, revoke_user_sessions, templates,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin", include_in_schema=False)

PAGE_SIZE = 25


def _page(request: Request, name: str, ctx: Dict[str, Any], admin: Optional[User]):
    ctx.update({
        "admin": admin,
        "csrf": getattr(request.state, "csrf", ""),
        "msg": request.query_params.get("msg", ""),
        "kind": request.query_params.get("kind", "ok"),
        "now": datetime.now(timezone.utc),
    })
    return templates.TemplateResponse(request, name, ctx)


def _redirect(path: str, msg: str = "", kind: str = "ok") -> RedirectResponse:
    from urllib.parse import quote
    url = path
    if msg:
        url += ("&" if "?" in path else "?") + f"msg={quote(msg)}&kind={kind}"
    return RedirectResponse(url, status_code=303)


# ============================================================================
# КІРУ / ШЫҒУ
# ============================================================================
@router.get("")
@router.get("/")
async def index(request: Request):
    return RedirectResponse("/admin/dashboard" if current_admin(request) else "/admin/login")


@router.get("/login")
async def login_page(request: Request):
    if current_admin(request):
        return RedirectResponse("/admin/dashboard")
    return _page(request, "login.html", {}, None)


@router.post("/login")
async def login_submit(request: Request, email: str = Form(...), password: str = Form(...)):
    user = authenticate(email, password)
    if user is None:
        audit(None, "login_failed", "user", email, request=request)
        return _page(request, "login.html",
                     {"error": "Неверный email/пароль или нет прав администратора",
                      "email": email}, None)
    response = RedirectResponse("/admin/dashboard", status_code=303)
    create_session(user, request, response)
    audit(user, "login", "user", user.id, request=request)
    return response


@router.post("/logout")
async def logout(request: Request, csrf: str = Form(...)):
    admin = current_admin(request)
    check_csrf(request, csrf)
    audit(admin, "logout", "user", admin.id if admin else "", request=request)
    response = RedirectResponse("/admin/login", status_code=303)
    destroy_session(request, response)
    return response


# ============================================================================
# DASHBOARD
# ============================================================================
@router.get("/dashboard")
async def dashboard(request: Request):
    admin = require_admin(request)
    with Session(engine) as s:
        users_total = s.exec(select(func.count(User.id))).first() or 0
        users_admin = s.exec(select(func.count(User.id)).where(User.is_admin == True)).first() or 0
        users_blocked = s.exec(select(func.count(User.id)).where(User.is_active == False)).first() or 0
        pubs_total = s.exec(select(func.count(Publication.id)).where(
            Publication.deleted_at.is_(None))).first() or 0
        pubs_private = s.exec(select(func.count(Publication.id)).where(
            Publication.deleted_at.is_(None), Publication.owner_id.is_not(None))).first() or 0
        pubs_deleted = s.exec(select(func.count(Publication.id)).where(
            Publication.deleted_at.is_not(None))).first() or 0
        feedback = s.exec(select(func.count(UserFeedback.id))).first() or 0
        sessions = s.exec(select(func.count(AdminSession.id)).where(
            AdminSession.revoked_at.is_(None))).first() or 0
        recent_users = s.exec(select(User).order_by(User.created_at.desc()).limit(6)).all()
        recent_pubs = s.exec(select(Publication).where(
            Publication.deleted_at.is_(None)
        ).order_by(Publication.created_at.desc()).limit(6)).all()
        recent_audit = s.exec(select(AdminAudit).order_by(
            AdminAudit.created_at.desc()).limit(8)).all()

    return _page(request, "dashboard.html", {
        "stats": {
            "users": users_total, "admins": users_admin, "blocked": users_blocked,
            "pubs": pubs_total, "private": pubs_private, "deleted": pubs_deleted,
            "feedback": feedback, "sessions": sessions,
        },
        "health": db_health(),
        "recent_users": recent_users, "recent_pubs": recent_pubs,
        "recent_audit": recent_audit,
    }, admin)


# ============================================================================
# ПАЙДАЛАНУШЫЛАР
# ============================================================================
@router.get("/users")
async def users_list(request: Request, q: str = "", role: str = "", page: int = Query(1, ge=1)):
    admin = require_admin(request)
    with Session(engine) as s:
        stmt = select(User)
        if q:
            like = f"%{q.strip().lower()}%"
            stmt = stmt.where(or_(User.email.ilike(like), User.display_name.ilike(like)))
        if role == "admin":
            stmt = stmt.where(User.is_admin == True)
        elif role == "blocked":
            stmt = stmt.where(User.is_active == False)
        total = s.exec(select(func.count()).select_from(stmt.subquery())).first() or 0
        rows = s.exec(stmt.order_by(User.created_at.desc())
                      .offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)).all()
        counts: Dict[int, int] = {}
        if rows:
            pub_rows = s.exec(
                select(Publication.owner_id, func.count(Publication.id))
                .where(Publication.owner_id.in_([u.id for u in rows]),
                       Publication.deleted_at.is_(None))
                .group_by(Publication.owner_id)
            ).all()
            counts = {int(o): int(c) for o, c in pub_rows if o is not None}

    return _page(request, "users.html", {
        "rows": rows, "counts": counts, "q": q, "role": role, "page": page,
        "pages": max(1, math.ceil(total / PAGE_SIZE)), "total": total,
    }, admin)


@router.get("/users/{user_id}")
async def user_detail(request: Request, user_id: int):
    admin = require_admin(request)
    with Session(engine) as s:
        user = s.get(User, user_id)
        if user is None:
            return _redirect("/admin/users", "Пользователь не найден", "err")
        pubs = s.exec(select(Publication).where(
            Publication.owner_id == user_id
        ).order_by(Publication.created_at.desc()).limit(50)).all()
        pub_count = s.exec(select(func.count(Publication.id)).where(
            Publication.owner_id == user_id, Publication.deleted_at.is_(None))).first() or 0
        fb_count = s.exec(select(func.count(UserFeedback.id)).where(
            UserFeedback.owner_id == user_id)).first() or 0
        sessions = s.exec(select(AdminSession).where(
            AdminSession.user_id == user_id, AdminSession.revoked_at.is_(None)
        ).order_by(AdminSession.created_at.desc())).all()

    return _page(request, "user.html", {
        "u": user, "pubs": pubs, "pub_count": pub_count,
        "fb_count": fb_count, "sessions": sessions,
    }, admin)


@router.post("/users/{user_id}/update")
async def user_update(
    request: Request, user_id: int, csrf: str = Form(...),
    email: str = Form(...), display_name: str = Form(""),
    is_active: Optional[str] = Form(None), is_admin_flag: Optional[str] = Form(None),
):
    admin = require_admin(request)
    check_csrf(request, csrf)
    try:
        new_email = validate_email(email)
    except Exception as exc:
        return _redirect(f"/admin/users/{user_id}", str(exc), "err")

    want_admin = is_admin_flag == "on"
    want_active = is_active == "on"

    if user_id == admin.id and (not want_admin or not want_active):
        return _redirect(f"/admin/users/{user_id}",
                         "Нельзя снять свои права администратора или деактивировать себя", "err")

    with get_session() as s:
        user = s.get(User, user_id)
        if user is None:
            return _redirect("/admin/users", "Запись не найдена", "err")
        clash = s.exec(select(User).where(
            User.email == new_email, User.id != user_id)).first()
        if clash:
            return _redirect(f"/admin/users/{user_id}", "Этот email уже занят", "err")
        if user.is_admin and not want_admin:
            others = s.exec(select(func.count(User.id)).where(
                User.is_admin == True, User.is_active == True, User.id != user_id)).first() or 0
            if others == 0:
                return _redirect(f"/admin/users/{user_id}", "Нельзя снять права с последнего администратора", "err")

        before = {"email": user.email, "name": user.display_name,
                  "active": user.is_active, "admin": user.is_admin}
        user.email = new_email
        user.display_name = display_name.strip()[:120] or None
        user.is_active = want_active
        user.is_admin = want_admin
        s.add(user)

    audit(admin, "user_update", "user", user_id,
          {"before": before, "after": {"email": new_email, "name": display_name,
                                       "active": want_active, "admin": want_admin}},
          request)
    if not want_active:
        revoke_user_sessions(user_id)
    return _redirect(f"/admin/users/{user_id}", "Пользователь обновлён")


@router.post("/users/{user_id}/password")
async def user_password(
    request: Request, user_id: int, csrf: str = Form(...),
    new_password: str = Form(...),
):
    admin = require_admin(request)
    check_csrf(request, csrf)
    try:
        validate_password(new_password)
    except Exception as exc:
        return _redirect(f"/admin/users/{user_id}", str(exc), "err")

    with get_session() as s:
        user = s.get(User, user_id)
        if user is None:
            return _redirect("/admin/users", "Запись не найдена", "err")
        user.password_hash, user.password_salt = hash_password(new_password)
        s.add(user)

    revoked = revoke_user_sessions(user_id)
    audit(admin, "password_reset", "user", user_id, {"revoked": revoked}, request)
    return _redirect(f"/admin/users/{user_id}",
                     f"Пароль изменён, закрыто сессий: {revoked}")


@router.post("/users/{user_id}/sessions")
async def user_sessions_revoke(request: Request, user_id: int, csrf: str = Form(...)):
    admin = require_admin(request)
    check_csrf(request, csrf)
    revoked = revoke_user_sessions(user_id)
    audit(admin, "sessions_revoke", "user", user_id, {"revoked": revoked}, request)
    return _redirect(f"/admin/users/{user_id}", f"Закрыто сессий: {revoked}")


@router.post("/users/{user_id}/delete")
async def user_delete(
    request: Request, user_id: int, csrf: str = Form(...),
    papers: str = Form("delete"),
):
    admin = require_admin(request)
    check_csrf(request, csrf)
    if user_id == admin.id:
        return _redirect("/admin/users", "Нельзя удалить свой аккаунт", "err")

    with get_session() as s:
        user = s.get(User, user_id)
        if user is None:
            return _redirect("/admin/users", "Запись не найдена", "err")
        if user.is_admin:
            others = s.exec(select(func.count(User.id)).where(
                User.is_admin == True, User.is_active == True, User.id != user_id)).first() or 0
            if others == 0:
                return _redirect("/admin/users", "Нельзя удалить последнего администратора", "err")

        pubs = s.exec(select(Publication).where(Publication.owner_id == user_id)).all()
        moved = removed = 0
        for pub in pubs:
            if papers == "public":
                pub.owner_id = None
                s.add(pub)
                moved += 1
            else:
                s.exec(select(UserFeedback).where(UserFeedback.publication_id == pub.id))
                from sqlalchemy import delete as sa_delete
                s.exec(sa_delete(UserFeedback).where(UserFeedback.publication_id == pub.id))
                s.delete(pub)
                removed += 1

        from sqlalchemy import delete as sa_delete
        s.exec(sa_delete(UserFeedback).where(UserFeedback.owner_id == user_id))
        s.exec(sa_delete(AdminSession).where(AdminSession.user_id == user_id))
        email = user.email
        s.delete(user)

    revoke_user_sessions(user_id)
    invalidate_embedding_cache()
    audit(admin, "user_delete", "user", user_id,
          {"email": email, "papers": papers, "moved": moved, "removed": removed}, request)
    return _redirect("/admin/users", f"Аккаунт {email} удалён")


@router.post("/users/create")
async def user_create(
    request: Request, csrf: str = Form(...), email: str = Form(...),
    password: str = Form(...), display_name: str = Form(""),
    is_admin_flag: Optional[str] = Form(None),
):
    admin = require_admin(request)
    check_csrf(request, csrf)
    try:
        clean_email = validate_email(email)
        validate_password(password)
    except Exception as exc:
        return _redirect("/admin/users", str(exc), "err")

    ph, salt = hash_password(password)
    with get_session() as s:
        if s.exec(select(User).where(User.email == clean_email)).first():
            return _redirect("/admin/users", "Этот email уже занят", "err")
        user = User(email=clean_email, password_hash=ph, password_salt=salt,
                    display_name=display_name.strip()[:120] or None,
                    is_admin=is_admin_flag == "on", is_active=True)
        s.add(user)
        s.flush()
        new_id = user.id

    audit(admin, "user_create", "user", new_id, {"email": clean_email}, request)
    return _redirect(f"/admin/users/{new_id}", "Пользователь создан")


# ============================================================================
# ПУБЛИКАЦИЯЛАР
# ============================================================================
@router.get("/publications")
async def pubs_list(
    request: Request, q: str = "", scope: str = "all",
    owner: Optional[int] = None, page: int = Query(1, ge=1),
):
    admin = require_admin(request)
    with Session(engine) as s:
        stmt = select(Publication)
        if scope == "public":
            stmt = stmt.where(Publication.owner_id.is_(None), Publication.deleted_at.is_(None))
        elif scope == "private":
            stmt = stmt.where(Publication.owner_id.is_not(None), Publication.deleted_at.is_(None))
        elif scope == "deleted":
            stmt = stmt.where(Publication.deleted_at.is_not(None))
        else:
            stmt = stmt.where(Publication.deleted_at.is_(None))
        if owner is not None:
            stmt = stmt.where(Publication.owner_id == owner)
        if q:
            like = f"%{q.strip()}%"
            stmt = stmt.where(or_(Publication.title.ilike(like),
                                  Publication.filename.ilike(like)))
        total = s.exec(select(func.count()).select_from(stmt.subquery())).first() or 0
        rows = s.exec(stmt.order_by(Publication.created_at.desc())
                      .offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)).all()
        owners = s.exec(select(User.id, User.email)).all()
        owner_map = {int(i): e for i, e in owners}

    parsed = []
    for p in rows:
        try:
            md = json.loads(p.metadata_json) if p.metadata_json else {}
        except (json.JSONDecodeError, TypeError):
            md = {}
        parsed.append({"p": p, "md": md})

    return _page(request, "publications.html", {
        "rows": parsed, "owner_map": owner_map, "q": q, "scope": scope,
        "owner": owner, "page": page, "total": total,
        "pages": max(1, math.ceil(total / PAGE_SIZE)),
    }, admin)


@router.get("/publications/{pub_id}")
async def pub_detail(request: Request, pub_id: int):
    admin = require_admin(request)
    pub = get_publication(pub_id, include_deleted=True)
    if pub is None:
        return _redirect("/admin/publications", "Запись не найдена", "err")
    try:
        md = json.loads(pub.metadata_json) if pub.metadata_json else {}
    except (json.JSONDecodeError, TypeError):
        md = {}
    with Session(engine) as s:
        owner = s.get(User, pub.owner_id) if pub.owner_id else None
        users = s.exec(select(User.id, User.email).order_by(User.email)).all()
        fb = s.exec(select(UserFeedback).where(
            UserFeedback.publication_id == pub_id)).all()
    return _page(request, "publication.html", {
        "p": pub, "md": md, "md_pretty": json.dumps(md, ensure_ascii=False, indent=2),
        "owner": owner, "users": users, "fb": fb,
        "text_preview": (pub.original_text or "")[:4000],
    }, admin)


@router.post("/publications/{pub_id}/update")
async def pub_update(
    request: Request, pub_id: int, csrf: str = Form(...),
    title: str = Form(""), category: str = Form(""),
    owner_id: str = Form(""),
):
    admin = require_admin(request)
    check_csrf(request, csrf)
    pub = get_publication(pub_id, include_deleted=True)
    if pub is None:
        return _redirect("/admin/publications", "Запись не найдена", "err")
    try:
        md = json.loads(pub.metadata_json) if pub.metadata_json else {}
    except (json.JSONDecodeError, TypeError):
        md = {}
    if title.strip():
        md["title"] = title.strip()
    if category.strip():
        cls = md.get("classification") or {}
        cls["label"] = category.strip()
        cls["user_corrected"] = True
        cls["model_used"] = "none"
        md["classification"] = cls
    update_publication(pub_id, {"metadata": md})

    new_owner = None
    if owner_id.strip():
        try:
            new_owner = int(owner_id)
        except ValueError:
            new_owner = None
    with get_session() as s:
        row = s.get(Publication, pub_id)
        if row is not None:
            row.owner_id = new_owner
            s.add(row)

    invalidate_embedding_cache()
    audit(admin, "pub_update", "publication", pub_id,
          {"title": title, "category": category, "owner": new_owner}, request)
    return _redirect(f"/admin/publications/{pub_id}", "Статья обновлена")


@router.post("/publications/{pub_id}/delete")
async def pub_delete(request: Request, pub_id: int, csrf: str = Form(...),
                     hard: Optional[str] = Form(None)):
    admin = require_admin(request)
    check_csrf(request, csrf)
    is_hard = hard == "on"
    ok = delete_publication(pub_id, soft=not is_hard)
    audit(admin, "pub_hard_delete" if is_hard else "pub_soft_delete",
          "publication", pub_id, request=request)
    invalidate_embedding_cache()
    if is_hard:
        return _redirect("/admin/publications", f"#{pub_id} удалена безвозвратно")
    return _redirect(f"/admin/publications/{pub_id}",
                     f"#{pub_id} " + ("помечена удалённой" if ok else "не найдена"),
                     "ok" if ok else "err")


@router.post("/publications/{pub_id}/restore")
async def pub_restore(request: Request, pub_id: int, csrf: str = Form(...)):
    admin = require_admin(request)
    check_csrf(request, csrf)
    ok = restore_publication(pub_id)
    audit(admin, "pub_restore", "publication", pub_id, request=request)
    invalidate_embedding_cache()
    return _redirect(f"/admin/publications/{pub_id}",
                     "Статья восстановлена" if ok else "Восстановление невозможно",
                     "ok" if ok else "err")


# ============================================================================
# КЕРІ БАЙЛАНЫС / СЕССИЯЛАР / ЖУРНАЛ
# ============================================================================
@router.get("/feedback")
async def feedback_list(request: Request, page: int = Query(1, ge=1)):
    admin = require_admin(request)
    with Session(engine) as s:
        total = s.exec(select(func.count(UserFeedback.id))).first() or 0
        rows = s.exec(select(UserFeedback).order_by(UserFeedback.created_at.desc())
                      .offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)).all()
    return _page(request, "feedback.html", {
        "rows": rows, "page": page, "total": total,
        "pages": max(1, math.ceil(total / PAGE_SIZE)),
    }, admin)


@router.post("/feedback/{fb_id}/delete")
async def feedback_delete(request: Request, fb_id: int, csrf: str = Form(...)):
    admin = require_admin(request)
    check_csrf(request, csrf)
    with get_session() as s:
        row = s.get(UserFeedback, fb_id)
        if row:
            s.delete(row)
    audit(admin, "feedback_delete", "feedback", fb_id, request=request)
    return _redirect("/admin/feedback", f"Исправление #{fb_id} удалено")


@router.get("/sessions")
async def sessions_list(request: Request):
    admin = require_admin(request)
    with Session(engine) as s:
        rows = s.exec(select(AdminSession).where(
            AdminSession.revoked_at.is_(None)
        ).order_by(AdminSession.created_at.desc()).limit(100)).all()
        users = {u.id: u.email for u in s.exec(select(User)).all()}
    return _page(request, "sessions.html", {"rows": rows, "users": users}, admin)


@router.post("/sessions/{sid}/revoke")
async def session_revoke(request: Request, sid: int, csrf: str = Form(...)):
    admin = require_admin(request)
    check_csrf(request, csrf)
    with get_session() as s:
        row = s.get(AdminSession, sid)
        if row and row.revoked_at is None:
            row.revoked_at = datetime.now(timezone.utc)
            s.add(row)
    audit(admin, "admin_session_revoke", "session", sid, request=request)
    return _redirect("/admin/sessions", "Сессия закрыта")


@router.get("/audit")
async def audit_list(request: Request, page: int = Query(1, ge=1)):
    admin = require_admin(request)
    with Session(engine) as s:
        total = s.exec(select(func.count(AdminAudit.id))).first() or 0
        rows = s.exec(select(AdminAudit).order_by(AdminAudit.created_at.desc())
                      .offset((page - 1) * 50).limit(50)).all()
    return _page(request, "audit.html", {
        "rows": rows, "page": page, "total": total,
        "pages": max(1, math.ceil(total / 50)),
    }, admin)


# ============================================================================
# ЖҮЙЕ
# ============================================================================
@router.get("/system")
async def system_page(request: Request):
    admin = require_admin(request)
    from ..database import SchemaVersion
    with Session(engine) as s:
        versions = s.exec(select(SchemaVersion).order_by(SchemaVersion.version)).all()
    ml = {}
    try:
        from ..nlp import nlp_status
        ml = nlp_status()
    except Exception as exc:
        ml = {"error": str(exc)}
    return _page(request, "system.html", {
        "health": db_health(), "stats": get_statistics(),
        "versions": versions, "ml": ml,
    }, admin)


@router.post("/system/{action}")
async def system_action(request: Request, action: str, csrf: str = Form(...)):
    admin = require_admin(request)
    check_csrf(request, csrf)
    try:
        if action == "backup":
            path = backup_database()
            msg = f"Backup: {path.name}"
        elif action == "vacuum":
            vacuum_database()
            msg = "VACUUM выполнен"
        elif action == "integrity":
            integrity_check()
            msg = "Integrity: OK"
        elif action == "cache":
            from ..nlp import clear_cache
            clear_cache()
            invalidate_embedding_cache()
            msg = "Кэш очищен"
        elif action == "reload":
            from ..nlp import ensure_models, models
            models.reset()
            invalidate_embedding_cache()
            ensure_models()
            msg = "Модели перезагружены"
        elif action == "cleanup_sessions":
            from ..auth import cleanup_expired_sessions
            n = cleanup_expired_sessions()
            msg = f"Удалено истёкших сессий: {n}"
        else:
            return _redirect("/admin/system", "Неизвестное действие", "err")
        audit(admin, f"system_{action}", "system", action, request=request)
        return _redirect("/admin/system", msg)
    except Exception as exc:
        audit(admin, f"system_{action}_failed", "system", action,
              {"error": str(exc)}, request)
        return _redirect("/admin/system", str(exc)[:200], "err")