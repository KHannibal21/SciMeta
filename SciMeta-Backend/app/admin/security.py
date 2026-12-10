#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Админ-сессия, CSRF, аудит."""

from __future__ import annotations

import hashlib
import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import HTTPException, Request, Response
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select

from ..auth import User, verify_password
from ..database import AdminAudit, AdminSession, engine, get_session

logger = logging.getLogger(__name__)

COOKIE = "scimeta_admin"
TTL_HOURS = 8
BASE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE / "templates"))


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(v: datetime) -> datetime:
    return v if v.tzinfo else v.replace(tzinfo=timezone.utc)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def init_admin() -> None:
    from sqlmodel import SQLModel
    SQLModel.metadata.create_all(engine)
    logger.info("✅ Admin кестелері дайын")


def create_session(user: User, request: Request, response: Response) -> str:
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    with get_session() as s:
        s.add(AdminSession(
            user_id=user.id, token_hash=_hash(token), csrf=csrf,
            expires_at=_now() + timedelta(hours=TTL_HOURS),
            ip=request.client.host if request.client else None,
            user_agent=(request.headers.get("user-agent") or "")[:200],
        ))
    response.set_cookie(
        COOKIE, token, max_age=TTL_HOURS * 3600,
        httponly=True, samesite="lax", secure=False, path="/admin",
    )
    return csrf


def destroy_session(request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE)
    if token:
        with get_session() as s:
            row = s.exec(select(AdminSession).where(
                AdminSession.token_hash == _hash(token)
            )).first()
            if row and row.revoked_at is None:
                row.revoked_at = _now()
                s.add(row)
    response.delete_cookie(COOKIE, path="/admin")


def current_admin(request: Request) -> Optional[User]:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    with Session(engine) as s:
        row = s.exec(select(AdminSession).where(
            AdminSession.token_hash == _hash(token)
        )).first()
        if row is None or row.revoked_at is not None:
            return None
        if _aware(row.expires_at) <= _now():
            return None
        user = s.get(User, row.user_id)
        if user is None or not user.is_active or not user.is_admin:
            return None
        request.state.csrf = row.csrf
        request.state.admin_session_id = row.id
        s.expunge(user)
        return user


def require_admin(request: Request) -> User:
    user = current_admin(request)
    if user is None:
        raise HTTPException(status_code=307, headers={"Location": "/admin/login"})
    return user


def check_csrf(request: Request, token: Optional[str]) -> None:
    expected = getattr(request.state, "csrf", None)
    if not expected or not token or not secrets.compare_digest(expected, token):
        raise HTTPException(status_code=403, detail="CSRF токені жарамсыз")


def audit(actor: Optional[User], action: str, target_type: str = "",
          target_id: Any = "", details: Optional[dict] = None,
          request: Optional[Request] = None) -> None:
    with get_session() as s:
        s.add(AdminAudit(
            actor_id=actor.id if actor else None,
            actor_email=actor.email if actor else None,
            action=action, target_type=target_type or None,
            target_id=str(target_id) if target_id != "" else None,
            details=json.dumps(details, ensure_ascii=False) if details else None,
            ip=(request.client.host if request and request.client else None),
        ))
    logger.info("🛡️ ADMIN %s %s %s by %s", action, target_type, target_id,
                actor.email if actor else "anon")


def authenticate(email: str, password: str) -> Optional[User]:
    with Session(engine) as s:
        user = s.exec(select(User).where(User.email == email.strip().lower())).first()
        if user is None or not user.is_active or not user.is_admin:
            return None
        if not verify_password(password, user.password_hash, user.password_salt):
            return None
        s.expunge(user)
        return user


def revoke_user_sessions(user_id: int) -> int:
    """Android + admin сессияларын жабу."""
    from ..auth import AuthSession
    count = 0
    now = _now()
    with get_session() as s:
        for row in s.exec(select(AuthSession).where(
            AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)
        )).all():
            row.revoked_at = now
            s.add(row)
            count += 1
        for row in s.exec(select(AdminSession).where(
            AdminSession.user_id == user_id, AdminSession.revoked_at.is_(None)
        )).all():
            row.revoked_at = now
            s.add(row)
            count += 1
    return count