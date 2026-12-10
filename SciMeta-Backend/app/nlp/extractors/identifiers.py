#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Идентификаторлар: DOI, arXiv, жыл, тіл.

ЖАҚСАРТУЛАР:
    ✅ Қазақ тілі СКРИПТ бойынша анықталады (langdetect kk-ны ru/ky деп шатастырады)
    ✅ Жыл контекстен (copyright/received/accepted) алынады, жиіліктен емес
    ✅ Әдебиеттер бөліміндегі жылдар ЕСКЕРІЛМЕЙДІ
    ✅ Жыл табылмаса — None (жалған 'ағымдағы жыл' қайтарылмайды)
    ✅ DOI/arXiv валидациясы + тазалау
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from typing import List, Optional

from ..candidates import ExtractionResult
from ..config import KAZAKH_SPECIFIC_CHARS, settings
from ..patterns import (
    ARABIC_PATTERN,
    ARXIV_ID_PATTERN,
    CJK_PATTERN,
    CYRILLIC_PATTERN,
    DOI_PATTERNS,
    DOI_VALID_PATTERN,
    KAZAKH_CHARS_PATTERN,
    KAZAKH_MARKER_WORDS,
    LATIN_PATTERN,
    RUSSIAN_MARKER_WORDS,
    YEAR_CONTEXT_PATTERN,
    YEAR_PATTERN,
)
from ..registry import LANGDETECT_AVAILABLE, detect
from ..text_utils import flatten
from .references import reference_section_start

logger = logging.getLogger(__name__)

_DOI_TRAILING = ").,;:]>\"'"
_LANG_MAP = {
    "en": "en", "ru": "ru", "kk": "kk",
    "ky": "kk", "kz": "kk", "kaz": "kk",
    "uk": "ru", "bg": "ru", "mk": "ru", "sr": "ru",
    "de": "de", "fr": "fr", "es": "es", "it": "it", "pt": "pt",
    "zh-cn": "zh", "zh-tw": "zh", "zh": "zh",
    "ja": "ja", "ko": "ko", "ar": "ar", "tr": "tr",
}


# ============================================================================
# DOI
# ============================================================================
def _clean_doi(raw: str) -> str:
    doi = raw.strip().rstrip(_DOI_TRAILING)
    doi = re.sub(r"^(?:https?://)?(?:dx\.)?doi\.org/", "", doi, flags=re.IGNORECASE)
    doi = doi.replace("\\", "")
    return doi.strip()


def extract_doi(text: str) -> ExtractionResult:
    head = text[:8000]
    for idx, pattern in enumerate(DOI_PATTERNS):
        match = pattern.search(head)
        if not match:
            continue
        doi = _clean_doi(match.group(1))
        if DOI_VALID_PATTERN.match(doi):
            confidence = 0.95 if idx < 3 else 0.82
            logger.info("🔗 DOI: %s", doi)
            return ExtractionResult(doi, confidence, "regex")
    return ExtractionResult(value=None, confidence=0.0, method="none")


def extract_arxiv_id(text: str) -> ExtractionResult:
    match = ARXIV_ID_PATTERN.search(text[:8000])
    if not match:
        return ExtractionResult(value=None, confidence=0.0, method="none")
    arxiv_id = match.group(1).strip().rstrip(_DOI_TRAILING)
    logger.info("🔗 arXiv: %s", arxiv_id)
    return ExtractionResult(arxiv_id, 0.92, "regex")


# ============================================================================
# Жыл
# ============================================================================
def _year_from_arxiv(arxiv_id: Optional[str]) -> Optional[int]:
    if not arxiv_id:
        return None
    match = re.match(r"^(\d{2})(\d{2})\.", arxiv_id)
    if not match:
        return None
    yy = int(match.group(1))
    year = 2000 + yy if yy < 90 else 1900 + yy
    return year if 1991 <= year <= 2099 else None


def extract_year(text: str, arxiv_id: Optional[str] = None) -> ExtractionResult:
    """
    Жылды анықтау.

    Приоритет: контекст (copyright/received) → arXiv ID → header жиілігі.
    Әдебиеттер бөлімі алынып тасталады.
    """
    ref_start = reference_section_start(text)
    body = text[:ref_start] if ref_start and ref_start > 500 else text
    head = body[:6000]

    # 1. Контекст
    context_match = YEAR_CONTEXT_PATTERN.search(head)
    if context_match:
        year = int(context_match.group(1))
        logger.info("📅 Жыл контекстен: %d", year)
        return ExtractionResult(year, 0.88, "context")

    # 2. arXiv
    arxiv_year = _year_from_arxiv(arxiv_id)
    if arxiv_year:
        logger.info("📅 Жыл arXiv ID-дан: %d", arxiv_year)
        return ExtractionResult(arxiv_year, 0.84, "arxiv_id")

    # 3. Header жиілігі (әдебиеттерсіз)
    years = YEAR_PATTERN.findall(head)
    if years:
        counts = Counter(years)
        best, frequency = counts.most_common(1)[0]
        confidence = 0.66 if frequency >= 2 else 0.48
        logger.info("📅 Жыл header жиілігінен: %s", best)
        return ExtractionResult(int(best), confidence, "header_frequency")

    logger.info("📅 Жыл табылмады")
    return ExtractionResult(value=None, confidence=0.0, method="none")


# ============================================================================
# Тіл
# ============================================================================
def _script_ratios(sample: str) -> dict:
    total = max(len(sample), 1)
    cyrillic = len(CYRILLIC_PATTERN.findall(sample))
    latin = len(LATIN_PATTERN.findall(sample))
    kazakh = len(KAZAKH_CHARS_PATTERN.findall(sample))
    return {
        "cyrillic": cyrillic / total,
        "latin": latin / total,
        "kazakh_chars": kazakh,
        "cjk": len(CJK_PATTERN.findall(sample)) / total,
        "arabic": len(ARABIC_PATTERN.findall(sample)) / total,
    }


def detect_language(text: str) -> ExtractionResult:
    """
    Тілді анықтау.

    ТҮЗЕТУ: қазақша скрипт тексеруі langdetect-тен БҰРЫН орындалады.
    langdetect kk-ны жиі ru/ky деп қате танитын.
    """
    sample = flatten(text, 3000)
    if len(sample) < 40:
        return ExtractionResult(settings.DEFAULT_LANGUAGE, 0.20, "too_short")

    ratios = _script_ratios(sample.lower())

    # CJK / Arabic — бірден
    if ratios["cjk"] > 0.20:
        return ExtractionResult("zh", 0.86, "script_cjk")
    if ratios["arabic"] > 0.25:
        return ExtractionResult("ar", 0.86, "script_arabic")

    # Кириллица → kk vs ru
    if ratios["cyrillic"] > 0.25:
        kk_chars = ratios["kazakh_chars"]
        kk_words = len(KAZAKH_MARKER_WORDS.findall(sample))
        ru_words = len(RUSSIAN_MARKER_WORDS.findall(sample))

        if kk_chars >= 3 or kk_words >= 2:
            confidence = 0.92 if kk_chars >= 6 else 0.84
            logger.info("🌍 Тіл: kk (әріп=%d, сөз=%d)", kk_chars, kk_words)
            return ExtractionResult("kk", confidence, "script_kazakh")

        if ru_words >= 2 or ratios["cyrillic"] > 0.45:
            return ExtractionResult("ru", 0.85, "script_cyrillic")

        # Айқын емес — langdetect көмектеседі
        if LANGDETECT_AVAILABLE:
            try:
                detected = detect(sample)
                mapped = _LANG_MAP.get(str(detected).lower())
                if mapped in ("kk", "ru"):
                    return ExtractionResult(mapped, 0.72, "langdetect_cyrillic")
            except Exception:  # noqa: BLE001
                pass
        return ExtractionResult("ru", 0.55, "cyrillic_fallback")

    # Латын → langdetect
    if LANGDETECT_AVAILABLE:
        try:
            detected = str(detect(sample)).lower()
            mapped = _LANG_MAP.get(detected, detected)
            if mapped in settings.SUPPORTED_LANGUAGES:
                return ExtractionResult(mapped, 0.88, "langdetect")
            return ExtractionResult(mapped, 0.62, "langdetect_other")
        except Exception as exc:  # noqa: BLE001
            logger.debug("langdetect сәтсіз: %s", exc)

    return ExtractionResult("en", 0.45, "latin_fallback")


__all__ = ["extract_doi", "extract_arxiv_id", "extract_year", "detect_language"]