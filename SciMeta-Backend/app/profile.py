#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta — профильді өзгерту (display_name / email).

main.py-ға қосу:
    from .profile import router as profile_router
    app.include_router(profile_router)
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlmodel import select

from .auth import (
    AuthSession, TokenInvalidError, User, normalize_email, user_from_token,
    user_public_dict, validate_email, verify_password,
)
from .database import get_session

logger = logging.getLogger(__name__)
router = APIRouter(tags=["auth"])

MAX_NAME = 120


class ProfilePatchRequest(BaseModel):
    display_name: Optional[str] = None
    email: Optional[str] = None
    current_password: Optional[str] = None


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error_code": code, "detail": message, "message": message},
    )


def _bearer(header: Optional[str]) -> str:
    if not header:
        return ""
    parts = header.split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return header.strip()


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _provided(payload: BaseModel) -> set:
    return set(getattr(payload, "model_fields_set", None)
               or getattr(payload, "__fields_set__", set()) or set())


@router.patch("/auth/profile")
def patch_profile(
    payload: ProfilePatchRequest,
    authorization: Optional[str] = Header(default=None),
) -> Any:
    token = _bearer(authorization)
    try:
        user = user_from_token(token)
    except TokenInvalidError as exc:
        return _error(401, "TOKEN_INVALID", str(exc))

    fields = _provided(payload)
    wants_name = "display_name" in fields
    raw_email = (payload.email or "").strip()
    wants_email = "email" in fields and bool(raw_email)

    if not wants_name and not wants_email:
        return _error(422, "VALIDATION", "Өзгеретін өріс жоқ")

    new_name = (payload.display_name or "").strip()[:MAX_NAME] or None if wants_name else None

    new_email = None
    if wants_email:
        try:
            candidate = validate_email(raw_email)
        except Exception as exc:  # noqa: BLE001
            return _error(422, "VALIDATION", str(exc))
        if candidate != normalize_email(user.email):
            if not (payload.current_password or ""):
                return _error(422, "PASSWORD_REQUIRED",
                              "Email өзгерту үшін ағымдағы құпиясөз қажет")
            new_email = candidate

    if not wants_name and new_email is None:
        return _error(422, "NO_CHANGE", "Ештеңе өзгермеді")

    with get_session() as session:
        row = session.get(User, user.id)
        if row is None:
            return _error(401, "TOKEN_INVALID", "Пайдаланушы табылмады")

        if new_email is not None:
            if not verify_password(payload.current_password or "",
                                   row.password_hash, row.password_salt):
                return _error(401, "INVALID_CREDENTIALS", "Ағымдағы құпиясөз қате")
            clash = session.exec(select(User).where(User.email == new_email)).first()
            if clash is not None and clash.id != row.id:
                return _error(409, "EMAIL_TAKEN", "Бұл email бұрыннан тіркелген")
            row.email = new_email

        if wants_name:
            row.display_name = new_name

        session.add(row)
        session.flush()

        if new_email is not None:
            current_digest = _digest(token)
            now = datetime.now(timezone.utc)
            others = session.exec(
                select(AuthSession).where(
                    AuthSession.user_id == row.id,
                    AuthSession.revoked_at.is_(None),
                )
            ).all()
            for record in others:
                if record.token_hash != current_digest:
                    record.revoked_at = now
                    session.add(record)

        session.flush()
        session.refresh(row)
        session.expunge(row)

    logger.info("👤 Профиль жаңартылды: id=%s (email=%s)", row.id, row.email)
    return user_public_dict(row)


__all__ = ["router"]