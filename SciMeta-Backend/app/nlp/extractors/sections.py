#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Құрылымдық бөлімдерді шығару.

ЖАҚСАРТУЛАР:
    ✅ Жол үзілістері сақталады → (?:^|\\n) паттерндері жұмыс істейді
    ✅ Әдебиеттер тізімі бөлім ретінде қабылданбайды
    ✅ Біріңғай нөмірлеу + деңгей анықтау
    ✅ Біріңғай тақырыпшалар (EN/RU/KK) танылады
"""

from __future__ import annotations

import logging
import re
from typing import Dict, List, Optional, Set

from ..candidates import ExtractionResult
from ..config import settings
from ..patterns import (
    NUMBERED_SECTION_PATTERN,
    REF_ITEM_START_PATTERN,
    ROMAN_SECTION_PATTERN,
    UNNUMBERED_SECTION_PATTERN,
)
from ..text_utils import clean_latex, nonempty_lines, truncate_at_word, word_count

logger = logging.getLogger(__name__)

_MAX_TITLE_WORDS = 14
_MIN_TITLE_WORDS = 1


def _plausible_section_title(title: str) -> bool:
    cleaned = title.strip(" .:;,\u00a0")
    if not (3 <= len(cleaned) <= 110):
        return False
    n_words = word_count(cleaned)
    if not (_MIN_TITLE_WORDS <= n_words <= _MAX_TITLE_WORDS):
        return False
    if REF_ITEM_START_PATTERN.match(cleaned):
        return False
    if cleaned.count(",") >= 3:
        return False
    if re.search(r"\bet\s+al\.?", cleaned, re.IGNORECASE):
        return False
    if re.search(r"\b(19|20)\d{2}\b", cleaned) and n_words > 8:
        return False
    if cleaned[:1].isdigit() and n_words > 10:
        return False
    return True


def _collect_numbered(text: str) -> List[Dict]:
    out: List[Dict] = []
    seen: Set[str] = set()
    for match in NUMBERED_SECTION_PATTERN.finditer(text):
        number = match.group(1)
        title = match.group(2).strip(" .:;")
        if not _plausible_section_title(title):
            continue
        key = title.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "number": number,
            "title": truncate_at_word(title, 110),
            "level": min(number.count(".") + 1, 4),
        })
        if len(out) >= settings.MAX_SECTIONS:
            break
    return out


def _collect_roman(text: str, seen: Set[str]) -> List[Dict]:
    out: List[Dict] = []
    for match in ROMAN_SECTION_PATTERN.finditer(text):
        title = match.group(2).strip(" .:;")
        if not _plausible_section_title(title):
            continue
        key = title.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append({"number": match.group(1), "title": truncate_at_word(title, 110), "level": 1})
        if len(out) >= settings.MAX_SECTIONS:
            break
    return out


def _collect_named(text: str, seen: Set[str]) -> List[Dict]:
    out: List[Dict] = []
    for match in UNNUMBERED_SECTION_PATTERN.finditer(text):
        title = match.group(1).strip()
        key = title.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append({"number": None, "title": title.title(), "level": 1})
        if len(out) >= settings.MAX_SECTIONS:
            break
    return out


def _collect_uppercase(lines: List[str], seen: Set[str]) -> List[Dict]:
    out: List[Dict] = []
    for line in lines:
        stripped = line.strip()
        if not (5 <= len(stripped) <= 80):
            continue
        letters = [c for c in stripped if c.isalpha()]
        if len(letters) < 4:
            continue
        if not all(c.isupper() for c in letters):
            continue
        if not _plausible_section_title(stripped):
            continue
        key = stripped.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append({"number": None, "title": stripped.title(), "level": 1})
        if len(out) >= settings.MAX_SECTIONS:
            break
    return out


def extract_sections(text: str) -> ExtractionResult:
    """
    Бөлімдерді шығару: нөмірлі → рим → атаулы → бас әріп.
    """
    structural = clean_latex(text, preserve_lines=True)
    lines = nonempty_lines(structural)

    sections = _collect_numbered(structural)
    seen = {s["title"].lower() for s in sections}

    if len(sections) < 3:
        for extra in _collect_roman(structural, seen):
            sections.append(extra)
    if len(sections) < 3:
        for extra in _collect_named(structural, seen):
            sections.append(extra)
    if len(sections) < 3:
        for extra in _collect_uppercase(lines, seen):
            sections.append(extra)

    sections = sections[: settings.MAX_SECTIONS]

    if not sections:
        logger.info("📑 Бөлімдер табылмады")
        return ExtractionResult(value=[], confidence=0.0, method="none")

    numbered = sum(1 for s in sections if s.get("number"))
    confidence = 0.84 if numbered >= 3 else (0.66 if numbered else 0.48)
    logger.info("📑 %d бөлім (%d нөмірлі)", len(sections), numbered)
    return ExtractionResult(
        value=sections,
        confidence=confidence,
        method="numbered" if numbered else "headings",
    )


__all__ = ["extract_sections"]