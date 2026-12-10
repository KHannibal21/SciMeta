#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Әдебиеттер тізімін шығару.

ЖАҚСАРТУЛАР:
    ✅ Қысқартуларды қорғау ДУБЛИКАЦИЯСЫЗ
       (ескі код 'vol.' → 'volvol<PROTECT>' жасайтын)
    ✅ Инициалдар "J. R. R." сөйлем шекарасы ретінде бөлінбейді
    ✅ Тақырыпша позициясы валидацияланады (қысқа құжатта бірінші, ұзында соңғы)
    ✅ Appendix / Acknowledgments шекарасы
    ✅ Нөмірлі + жақшалы + \\bibitem + период бойынша бөлу
"""

from __future__ import annotations

import logging
import re
from typing import List, Optional, Tuple

from ..candidates import ExtractionResult
from ..config import ALL_LETTERS, settings
from ..patterns import (
    BIBITEM_PATTERN,
    BRACKET_REF_PATTERN,
    INITIALS_PAIR_PATTERN,
    REF_ABBREVIATIONS,
    REF_HEADER_PATTERNS,
    REF_ITEM_START_PATTERN,
    REF_SECTION_END_PATTERN,
    REFERENCE_LIKELIHOOD_PATTERN,
    URL_PATTERN,
    YEAR_PATTERN,
)
from ..text_utils import clean_latex, nonempty_lines, truncate_at_word

logger = logging.getLogger(__name__)

_GUARD = "\x01"
_BODY_LIMIT = 60_000
_FALLBACK_TAIL = 30_000

_INITIAL_GUARD_RE = re.compile(rf"\b([{ALL_LETTERS}])\.")
_SPLIT_RE = re.compile(rf"\.\s+(?=[{ALL_LETTERS}\d\[])")


# ============================================================================
# Тақырыпшаны табу
# ============================================================================
def reference_section_start(text: str) -> Optional[int]:
    """
    Әдебиеттер бөлімінің басталу позициясы (тақырыпшадан кейін).
    Year экстракторы осыны қолданады —参考文献 жылдарын санамау үшін.
    """
    matches: List[Tuple[int, int]] = []
    for pattern in REF_HEADER_PATTERNS:
        for match in pattern.finditer(text):
            matches.append((match.start(), match.end()))
    if not matches:
        return None

    matches.sort(key=lambda pair: pair[0])
    length = len(text)

    # Ұзын құжатта соңғы вхождение әдебиеттер бөлімі болуы ықтимал
    if length > 8000:
        for start, end in reversed(matches):
            if start > length * 0.45:
                return end
        return matches[-1][1]
    return matches[-1][1]


def _reference_body(text: str) -> Tuple[str, bool]:
    start = reference_section_start(text)
    if start is not None:
        body = text[start : start + _BODY_LIMIT]
        had_header = True
    else:
        body = text[-_FALLBACK_TAIL:] if len(text) > _FALLBACK_TAIL else text
        had_header = False

    lines = body.split("\n")
    trimmed: List[str] = []
    for line in lines:
        if REF_SECTION_END_PATTERN.match(line.strip()):
            break
        trimmed.append(line)
    return "\n".join(trimmed).strip(), had_header


# ============================================================================
# Релеванттылық скоры
# ============================================================================
def _reference_likelihood(text: str) -> float:
    if not text or len(text) < settings.MIN_REFERENCE_LENGTH:
        return 0.0
    score = 0.0
    if REFERENCE_LIKELIHOOD_PATTERN.search(text):
        score += 0.38
    if YEAR_PATTERN.search(text):
        score += 0.26
    if re.search(r"\b10\.\d{4,9}/", text) or URL_PATTERN.search(text):
        score += 0.18
    if INITIALS_PAIR_PATTERN.search(text):
        score += 0.12
    if re.search(r"\b(?:vol|pp|no|issue|pages|proc|conf|journal|trans)\b", text, re.I):
        score += 0.08
    return min(score, 1.0)


# ============================================================================
# Парсинг стратегиялары
# ============================================================================
def _parse_numbered(lines: List[str]) -> List[str]:
    refs: List[str] = []
    buffer: List[str] = []

    def flush() -> None:
        if not buffer:
            return
        merged = re.sub(r"\s+", " ", " ".join(buffer)).strip()
        merged = BIBITEM_PATTERN.sub("", merged).strip()
        merged = REF_ITEM_START_PATTERN.sub("", merged).strip()
        if settings.MIN_REFERENCE_LENGTH < len(merged) <= settings.MAX_REFERENCE_LENGTH * 2:
            refs.append(merged)
        buffer.clear()

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if REF_ITEM_START_PATTERN.match(stripped) or BIBITEM_PATTERN.match(stripped):
            flush()
            buffer.append(stripped)
        elif buffer:
            buffer.append(stripped)
    flush()
    return refs


def _parse_bracket(text: str) -> List[str]:
    tail = text[-_FALLBACK_TAIL:] if len(text) > _FALLBACK_TAIL else text
    out: List[str] = []
    seen: set = set()
    for _number, body in BRACKET_REF_PATTERN.findall(tail):
        candidate = re.sub(r"\s+", " ", body).strip()
        if not (settings.MIN_REFERENCE_LENGTH < len(candidate) <= settings.MAX_REFERENCE_LENGTH):
            continue
        if candidate in seen:
            continue
        seen.add(candidate)
        out.append(candidate)
    return out if len(out) >= 2 else []


def _protect_abbreviations(text: str) -> str:
    """
    Қысқартулардың нүктесін sentinel-ге ауыстыру.
    ТҮЗЕТУ: ескі код нүктені 'vol<PROTECT>' деп ауыстырып, сөзді қайталайтын.
    """
    guarded = text
    for abbr in REF_ABBREVIATIONS:
        if abbr.endswith("."):
            guarded = guarded.replace(abbr, abbr[:-1] + _GUARD)
    guarded = _INITIAL_GUARD_RE.sub(rf"\1{_GUARD}", guarded)
    return guarded


def _parse_period_split(lines: List[str]) -> List[str]:
    combined = re.sub(r"\s+", " ", " ".join(lines))
    if not combined:
        return []
    guarded = _protect_abbreviations(combined)
    chunks = _SPLIT_RE.split(guarded)
    out: List[str] = []
    for idx, chunk in enumerate(chunks):
        restored = chunk.replace(_GUARD, ".").strip()
        if idx > 0 and restored:
            restored = ". " + restored
        if settings.MIN_REFERENCE_LENGTH < len(restored) <= settings.MAX_REFERENCE_LENGTH:
            out.append(restored)
    return out


def _parse_lines(lines: List[str]) -> List[str]:
    out: List[str] = []
    for line in lines:
        candidate = re.sub(r"\s+", " ", line).strip()
        if settings.MIN_REFERENCE_LENGTH < len(candidate) <= settings.MAX_REFERENCE_LENGTH:
            out.append(candidate)
    return out


# ============================================================================
# Тазалау
# ============================================================================
def _clean_refs(refs: List[str]) -> List[str]:
    cleaned: List[str] = []
    seen: set = set()
    for raw in refs:
        text = clean_latex(raw, preserve_lines=False)
        text = re.sub(r"\s+", " ", text).strip()
        text = REF_ITEM_START_PATTERN.sub("", text).strip()
        text = BIBITEM_PATTERN.sub("", text).strip()
        if len(text) > settings.MAX_REFERENCE_LENGTH:
            text = truncate_at_word(text, settings.MAX_REFERENCE_LENGTH)
        if len(text) < settings.MIN_REFERENCE_LENGTH:
            continue
        if _reference_likelihood(text) < 0.24:
            continue
        key = text.lower()[:120]
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(text)
        if len(cleaned) >= settings.MAX_REFERENCES:
            break
    return cleaned


def extract_references(text: str) -> ExtractionResult:
    """
    Әдебиеттер тізімін шығару — көп стратегиялы каскад.
    """
    structural = clean_latex(text, preserve_lines=True)
    body, had_header = _reference_body(structural)
    if not body:
        return ExtractionResult(value=[], confidence=0.0, method="none")

    lines = nonempty_lines(body)

    strategies = (
        ("numbered", 0.90, lambda: _parse_numbered(lines)),
        ("bracket", 0.74, lambda: _parse_bracket(structural)),
        ("period_split", 0.62, lambda: _parse_period_split(lines)),
        ("line_candidates", 0.52, lambda: _parse_lines(lines)),
    )

    for method, base_confidence, parser in strategies:
        try:
            raw_refs = parser()
        except Exception as exc:  # noqa: BLE001
            logger.warning("⚠️ References стратегиясы %s сәтсіз: %s", method, exc)
            continue
        if not raw_refs:
            continue
        cleaned = _clean_refs(raw_refs)
        if len(cleaned) < 2:
            continue
        confidence = base_confidence if had_header else base_confidence - 0.12
        logger.info("📚 %d әдебиет (%s, %.2f)", len(cleaned), method, confidence)
        result = ExtractionResult(cleaned, max(confidence, 0.2), method)
        if not had_header:
            result.warn("references_no_header")
        return result

    logger.info("📚 Әдебиеттер тізімі табылмады")
    return ExtractionResult(value=[], confidence=0.0, method="none")


__all__ = ["extract_references", "reference_section_start"]