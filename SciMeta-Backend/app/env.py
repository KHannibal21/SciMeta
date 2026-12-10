#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
.env файлын жүктеу (стандартты кітапханамен, python-dotenv ҚАЖЕТ ЕМЕС).

Қолдану:
    app/main.py басында:      from app import env  # noqa
    скрипттерде:              from app import env  # noqa

Ережелер:
    • Процесс ортасында бар айнымалы ҚАЙТА ЖАЗЫЛМАЙДЫ (export басым)
    • `#` түсініктеме, `KEY=VALUE`, тырнақшалар алынады
    • `export KEY=VALUE` қолдауы бар
    • backend/.env және backend/.env.local (екіншісі басым)
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Dict, List

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
_LINE_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")

_LOADED = False
_LOADED_FILES: List[str] = []
_APPLIED: Dict[str, str] = {}


def _parse(path: Path) -> Dict[str, str]:
    values: Dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        logger.debug(".env оқылмады (%s): %s", path, exc)
        return values

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = _LINE_RE.match(line)
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip()

        # Түсініктемелерді кесу (тырнақша ішінде емес)
        if value and value[0] not in ("'", '"'):
            hash_pos = value.find(" #")
            if hash_pos >= 0:
                value = value[:hash_pos].strip()

        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]

        values[key] = value
    return values


def load(force: bool = False) -> Dict[str, str]:
    """backend/.env және .env.local файлдарын процесс ортасына жүктеу."""
    global _LOADED
    if _LOADED and not force:
        return dict(_APPLIED)

    for name in (".env", ".env.local"):
        path = BASE_DIR / name
        if not path.exists():
            continue
        parsed = _parse(path)
        applied = 0
        for key, value in parsed.items():
            if key in os.environ:
                continue          # export басым
            os.environ[key] = value
            _APPLIED[key] = value
            applied += 1
        _LOADED_FILES.append(str(path))
        logger.info("🔧 %s жүктелді: %d айнымалы (%d бар болғандықтан өткізілді)",
                    name, applied, len(parsed) - applied)

    _LOADED = True
    return dict(_APPLIED)


def loaded_files() -> List[str]:
    return list(_LOADED_FILES)


def status() -> Dict[str, object]:
    """Диагностика (/health/detailed)."""
    return {
        "loaded": _LOADED,
        "files": _LOADED_FILES,
        "applied_keys": sorted(_APPLIED.keys()),
    }


# Импорт кезінде автоматты жүктеу
load()

__all__ = ["load", "loaded_files", "status", "BASE_DIR"]