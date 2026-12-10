#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta — құжат файлын беру.

main.py-ға қосу:
    from .documents import router as documents_router
    app.include_router(documents_router)

Дискідегі ат БД-дегі filename-нен өзгеше болуы мүмкін:
    БД:   "физика статья.pdf"
    диск: "e42c43e8cebc2e00_физика_статья.pdf"
Сондықтан салыстыру НОРМАЛИЗАЦИЯМЕН және префиксті алып тастап жасалады.
"""

from __future__ import annotations

import logging
import mimetypes
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List, Optional, Tuple

from fastapi import APIRouter, Header
from fastapi.responses import FileResponse, JSONResponse

from .auth import TokenInvalidError, user_from_token
from .database import Publication, get_session

logger = logging.getLogger(__name__)
router = APIRouter(tags=["documents"])

BASE_DIR = Path(__file__).resolve().parent.parent

_HEX_PREFIX = re.compile(r"^[0-9a-fA-F]{8,40}_")
_ANY_PREFIX = re.compile(r"^[^_]{8,40}_")
_NON_WORD = re.compile(r"[^\w]+", re.UNICODE)


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status,
                        content={"error_code": code, "detail": message, "message": message})


def _bearer(header: Optional[str]) -> str:
    if not header:
        return ""
    parts = header.split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return header.strip()


def _norm(value: str) -> str:
    """Пробел/тырнақ/дефис → '_', кириллица сақталады, регистр төмен."""
    return _NON_WORD.sub("_", (value or "").strip().lower()).strip("_")


def _strip_prefix(name: str) -> List[str]:
    """Толық ат + префикссіз нұсқалары (hex және жалпы)."""
    out = [name]
    stripped = _HEX_PREFIX.sub("", name, count=1)
    if stripped != name:
        out.append(stripped)
    stripped2 = _ANY_PREFIX.sub("", name, count=1)
    if stripped2 != name and stripped2 not in out:
        out.append(stripped2)
    return out


def _candidate_dirs() -> List[Path]:
    dirs: List[Path] = []

    for env_key in ("UPLOAD_DIR", "UPLOADS_DIR", "DOCUMENT_DIR", "FILES_DIR"):
        value = os.environ.get(env_key)
        if value:
            dirs.append(Path(value))

    try:
        from .nlp.config import settings as nlp_settings
        for attr in ("UPLOAD_DIR", "UPLOADS_DIR", "DOCUMENT_DIR", "DOCUMENTS_DIR",
                     "FILES_DIR", "DATA_DIR"):
            value = getattr(nlp_settings, attr, None)
            if value:
                base = Path(value)
                dirs.extend([base, base / "uploads", base / "documents"])
    except Exception:  # noqa: BLE001
        pass

    for name in ("uploads", "documents", "files"):
        dirs.append(BASE_DIR / name)
        dirs.append(BASE_DIR / "data" / name)

    unique: List[Path] = []
    seen = set()
    for d in dirs:
        try:
            resolved = d.resolve()
        except OSError:
            continue
        if resolved not in seen:
            seen.add(resolved)
            unique.append(resolved)
    return unique


def _created_ts(pub: Publication) -> Optional[float]:
    value = getattr(pub, "created_at", None)
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.timestamp()


def _score(name: str, target_norm: str, target_ext: str, pub_id: int) -> int:
    name_norm = _norm(name)
    ext = Path(name).suffix.lower().lstrip(".")
    same_ext = bool(target_ext) and ext == target_ext

    for variant in _strip_prefix(name):
        if _norm(variant) == target_norm:
            return 100 if same_ext else 92

    stem = target_norm.rsplit("_", 1)[0] if "_" in target_norm else target_norm
    for variant in _strip_prefix(name):
        vnorm = _norm(variant)
        if stem and vnorm.startswith(stem):
            return 74 if same_ext else 60

    if name.startswith(f"{pub_id}_") or name.startswith(f"{pub_id}."):
        return 55
    return 0


def _resolve_file(pub: Publication) -> Optional[Path]:
    # 1. Модельде нақты жол
    for attr in ("file_path", "stored_path", "filepath", "path", "upload_path"):
        value = getattr(pub, attr, None)
        if not value:
            continue
        candidate = Path(str(value))
        if not candidate.is_absolute():
            candidate = BASE_DIR / candidate
        if candidate.is_file():
            return candidate

    filename = (getattr(pub, "filename", None) or "").strip()

    # 2. Модельде дискідегі АТ сақталған болса
    for attr in ("stored_filename", "stored_name", "disk_filename", "file_name"):
        value = getattr(pub, attr, None)
        if not value:
            continue
        for directory in _candidate_dirs():
            candidate = directory / str(value)
            if candidate.is_file():
                return candidate

    target_norm = _norm(filename)
    target_ext = Path(filename).suffix.lower().lstrip(".")
    created = _created_ts(pub)

    best: Optional[Tuple[int, float, Path]] = None
    for directory in _candidate_dirs():
        if not directory.is_dir():
            continue
        try:
            entries = list(directory.iterdir())
        except OSError:
            continue
        for entry in entries:
            if not entry.is_file():
                continue
            score = _score(entry.name, target_norm, target_ext, pub.id)
            if score <= 0:
                continue
            try:
                mtime = entry.stat().st_mtime
            except OSError:
                continue
            # Бірдей ұпайда — created_at-қа ең жақын файл
            proximity = -abs(mtime - created) if created else mtime
            key = (score, proximity)
            if best is None or key > (best[0], best[1]):
                best = (score, proximity, entry)

    if best is not None:
        logger.info("📄 Сәйкестендірілді: id=%s '%s' → %s (ұпай %d)",
                    pub.id, filename, best[2].name, best[0])
        return best[2]

    # 3. Рекурсивті іздеу (соңғы шара)
    if target_norm:
        for root in (BASE_DIR / "data", BASE_DIR / "uploads"):
            if not root.is_dir():
                continue
            for entry in root.rglob("*"):
                if not entry.is_file():
                    continue
                if _score(entry.name, target_norm, target_ext, pub.id) >= 74:
                    return entry
    return None


@router.get("/documents/{pub_id}/file")
def download_document(pub_id: int,
                      authorization: Optional[str] = Header(default=None)) -> Any:
    try:
        user_from_token(_bearer(authorization))
    except TokenInvalidError as exc:
        return _error(401, "TOKEN_INVALID", str(exc))

    with get_session() as session:
        pub = session.get(Publication, pub_id)
        if pub is None or getattr(pub, "deleted_at", None) is not None:
            return _error(404, "NOT_FOUND", "Құжат табылмады")
        session.expunge(pub)

    path = _resolve_file(pub)
    if path is None:
        logger.warning("⚠️ Файл табылмады: id=%s filename=%s; ізделген: %s",
                       pub_id, getattr(pub, "filename", None),
                       [str(d) for d in _candidate_dirs()])
        return _error(404, "FILE_MISSING", "Файл дискіде табылмады")

    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    download_name = (getattr(pub, "filename", None) or path.name)
    logger.info("📤 Файл берілді: id=%s (%s, %d B)",
                pub_id, path.name, path.stat().st_size)
    return FileResponse(path=str(path), media_type=media_type, filename=download_name)


__all__ = ["router"]