#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta — аутентификация (v1.0)
===============================
Opaque-токендер (JWT емес): қайтарып алу оңай, PyJWT тәуелділігі жоқ.
Құпиясөз: PBKDF2-HMAC-SHA256, 240k итерация, тұз әр пайдаланушыға.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

from sqlmodel import Field, Session, SQLModel, select

from .database import engine, get_session

logger = logging.getLogger(__name__)

PBKDF2_ITERATIONS = 240_000
TOKEN_TTL_DAYS = 30
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")

_LOGIN_ATTEMPTS: Dict[str, Tuple[int, float]] = {}
_ATTEMPT_LOCK = threading.Lock()
_MAX_ATTEMPTS = 8
_BLOCK_SECONDS = 300.0


class AuthError(Exception):
    """Базалық auth қатесі."""


class EmailTakenError(AuthError):
    """409"""


class InvalidCredentialsError(AuthError):
    """401"""


class TokenInvalidError(AuthError):
    """401"""


class RateLimitedError(AuthError):
    """429"""


class AuthValidationError(AuthError):
    """422"""


class User(SQLModel, table=True):
    __tablename__ = "users"

    id: Optional[int] = Field(default=None, primary_key=True)
    email: str = Field(index=True, unique=True, max_length=254)
    password_hash: str = Field(max_length=128)
    password_salt: str = Field(max_length=64)
    display_name: Optional[str] = Field(default=None, max_length=120)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_login_at: Optional[datetime] = Field(default=None)
    is_active: bool = Field(default=True)
    is_admin: bool = Field(default=False)


class AuthSession(SQLModel, table=True):
    __tablename__ = "auth_sessions"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    token_hash: str = Field(index=True, unique=True, max_length=64)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: datetime = Field(index=True)
    revoked_at: Optional[datetime] = Field(default=None)
    user_agent: Optional[str] = Field(default=None, max_length=200)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def validate_email(email: str) -> str:
    normalized = normalize_email(email)
    if not normalized or len(normalized) > 254 or not _EMAIL_RE.match(normalized):
        raise AuthValidationError("Жарамды email енгізіңіз")
    return normalized


def validate_password(password: str) -> str:
    if not isinstance(password, str):
        raise AuthValidationError("Құпиясөз жол болуы керек")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise AuthValidationError(f"Құпиясөз кемінде {MIN_PASSWORD_LENGTH} таңба")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise AuthValidationError("Құпиясөз тым ұзын")
    return password


def hash_password(password: str, salt_hex: Optional[str] = None) -> Tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return digest.hex(), salt.hex()


def verify_password(password: str, expected_hash: str, salt_hex: str) -> bool:
    try:
        actual, _ = hash_password(password, salt_hex)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected_hash)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _check_rate(email: str) -> None:
    with _ATTEMPT_LOCK:
        record = _LOGIN_ATTEMPTS.get(email)
        if record and record[0] >= _MAX_ATTEMPTS:
            if time.monotonic() - record[1] < _BLOCK_SECONDS:
                raise RateLimitedError("Тым көп әрекет. 5 минуттан кейін қайталаңыз")
            _LOGIN_ATTEMPTS.pop(email, None)


def _record_failure(email: str) -> None:
    with _ATTEMPT_LOCK:
        count, _ = _LOGIN_ATTEMPTS.get(email, (0, 0.0))
        _LOGIN_ATTEMPTS[email] = (count + 1, time.monotonic())


def _clear_failures(email: str) -> None:
    with _ATTEMPT_LOCK:
        _LOGIN_ATTEMPTS.pop(email, None)


def init_auth() -> None:
    SQLModel.metadata.create_all(engine)
    logger.info("✅ Auth кестелері дайын")


def register_user(email: str, password: str, display_name: Optional[str] = None) -> User:
    email = validate_email(email)
    password = validate_password(password)
    name = (display_name or "").strip()[:120] or None
    password_hash, salt = hash_password(password)

    with get_session() as session:
        if session.exec(select(User).where(User.email == email)).first():
            raise EmailTakenError("Бұл email бұрыннан тіркелген")
        user = User(email=email, password_hash=password_hash,
                    password_salt=salt, display_name=name)
        session.add(user)
        session.flush()
        session.refresh(user)
        session.expunge(user)
    logger.info("👤 Жаңа пайдаланушы: %s (id=%s)", email, user.id)
    return user


def _issue(session: Session, user: User, user_agent: Optional[str]) -> Tuple[str, datetime]:
    token = secrets.token_urlsafe(32)
    expires = _utcnow() + timedelta(days=TOKEN_TTL_DAYS)
    session.add(AuthSession(
        user_id=user.id, token_hash=_token_hash(token), expires_at=expires,
        user_agent=(user_agent or "")[:200] or None,
    ))
    return token, expires


def login(email: str, password: str, user_agent: Optional[str] = None
          ) -> Tuple[User, str, datetime]:
    email = normalize_email(email)
    _check_rate(email)
    if not email or not password:
        raise InvalidCredentialsError("Email немесе құпиясөз қате")

    with get_session() as session:
        user = session.exec(select(User).where(User.email == email)).first()
        if user is None or not user.is_active:
            _record_failure(email)
            raise InvalidCredentialsError("Email немесе құпиясөз қате")
        if not verify_password(password, user.password_hash, user.password_salt):
            _record_failure(email)
            raise InvalidCredentialsError("Email немесе құпиясөз қате")

        _clear_failures(email)
        user.last_login_at = _utcnow()
        session.add(user)
        token, expires = _issue(session, user, user_agent)
        session.flush()
        session.refresh(user)
        session.expunge(user)

    logger.info("🔑 Кіру: %s", email)
    return user, token, expires


def user_from_token(token: str) -> User:
    if not token or not token.strip():
        raise TokenInvalidError("Токен жоқ")
    digest = _token_hash(token.strip())
    with Session(engine) as session:
        record = session.exec(
            select(AuthSession).where(AuthSession.token_hash == digest)
        ).first()
        if record is None or record.revoked_at is not None:
            raise TokenInvalidError("Токен жарамсыз")
        if _aware(record.expires_at) <= _utcnow():
            raise TokenInvalidError("Токен мерзімі өткен")
        user = session.get(User, record.user_id)
        if user is None or not user.is_active:
            raise TokenInvalidError("Пайдаланушы белсенді емес")
        session.expunge(user)
        return user


def logout(token: str) -> bool:
    if not token:
        return False
    digest = _token_hash(token.strip())
    with get_session() as session:
        record = session.exec(
            select(AuthSession).where(AuthSession.token_hash == digest)
        ).first()
        if record is None or record.revoked_at is not None:
            return False
        record.revoked_at = _utcnow()
        session.add(record)
    return True


def logout_all(user_id: int) -> int:
    with get_session() as session:
        rows = session.exec(
            select(AuthSession).where(
                AuthSession.user_id == user_id,
                AuthSession.revoked_at.is_(None),
            )
        ).all()
        now = _utcnow()
        for row in rows:
            row.revoked_at = now
            session.add(row)
        return len(rows)


def change_password(user_id: int, old_password: str, new_password: str) -> int:
    new_password = validate_password(new_password)
    with get_session() as session:
        user = session.get(User, user_id)
        if user is None:
            raise TokenInvalidError("Пайдаланушы табылмады")
        if not verify_password(old_password, user.password_hash, user.password_salt):
            raise InvalidCredentialsError("Ағымдағы құпиясөз қате")
        user.password_hash, user.password_salt = hash_password(new_password)
        session.add(user)
    return logout_all(user_id)


def cleanup_expired_sessions(days: int = 7) -> int:
    cutoff = _utcnow() - timedelta(days=max(1, days))
    with get_session() as session:
        rows = session.exec(select(AuthSession).where(AuthSession.expires_at < cutoff)).all()
        count = len(rows)
        for row in rows:
            session.delete(row)
    if count:
        logger.info("🧹 %d ескі сессия жойылды", count)
    return count


def user_public_dict(user: User) -> Dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "is_admin": bool(user.is_admin),
        "is_active": bool(user.is_active),
        "created_at": _aware(user.created_at).replace(microsecond=0).isoformat(),
    }



__all__ = [
    "User", "AuthSession", "AuthError", "EmailTakenError", "InvalidCredentialsError",
    "TokenInvalidError", "RateLimitedError", "AuthValidationError",
    "init_auth", "register_user", "login", "user_from_token", "logout",
    "logout_all", "change_password", "cleanup_expired_sessions", "user_public_dict",
]