#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Аңдатпаны шығару.

ЖАҚСАРТУЛАР:
    ✅ Жол үзілістері САҚТАЛАДЫ (ескі safe_text оларды жойып, паттерндер істен шығатын)
    ✅ LaTeX \\begin{abstract} / \\abstract{} қолдауы
    ✅ IEEE "Abstract—" inline стилі
    ✅ EN / RU / KK тақырыпшалары
    ✅ Keywords / References ағып кетуі кесіледі
"""

from __future__ import annotations

import logging
import re
from typing import List, Optional

from ..candidates import ExtractionResult, MetadataCandidate, result_from_candidates
from ..config import settings
from ..patterns import (
    ABSTRACT_PATTERNS,
    INTRODUCTION_PATTERN,
    KEYWORDS_PATTERN,
    LATEX_ABSTRACT_CMD_PATTERN,
    LATEX_ABSTRACT_PATTERN,
    REF_HEADER_PATTERNS,
)
from ..text_utils import (
    clean_latex,
    flatten,
    split_paragraphs,
    truncate_at_word,
    word_count,
)

logger = logging.getLogger(__name__)

_STOP_AFTER = re.compile(
    r"\n\s*(?:keywords?|key\s*words|index\s+terms|кілт\s*сөздер|"
    r"ключевые\s*слова|1\s*[.\)]\s|introduction|введение|кіріспе|"
    r"acknowledg|references|әдебиеттер|литература)\b",
    re.IGNORECASE,
)

_AFFIL_LINE = re.compile(
    r"(university|institute|department|laboratory|college|faculty|"
    r"университет|институт|кафедра|факультет|университеті|институты|"
    r"email|@|corresponding)",
    re.IGNORECASE,
)

_TOC_LINE = re.compile(r"\.{4,}\s*\d+\s*$")


def _finalize(raw: str) -> str:
    """Аңдатпа мәтінін тазалау және шектеу."""
    text = clean_latex(raw, preserve_lines=True)

    stop = _STOP_AFTER.search(text)
    if stop:
        text = text[: stop.start()]

    for pattern in REF_HEADER_PATTERNS:
        match = pattern.search(text)
        if match and match.start() > 200:
            text = text[: match.start()]
            break

    text = flatten(text)
    text = re.sub(
        r"^(?:abstract|аннотация|аңдатпа|түйін|summary)\s*[:\-—.]?\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    return truncate_at_word(text.strip(), settings.MAX_ABSTRACT_LENGTH)


def _acceptable(text: str) -> bool:
    if len(text) < settings.MIN_ABSTRACT_LENGTH:
        return False
    if word_count(text) < 20:
        return False
    if _TOC_LINE.search(text):
        return False
    # Аффилиация тізімі емес
    affil_hits = len(_AFFIL_LINE.findall(text))
    if affil_hits >= 3 and word_count(text) < 60:
        return False
    return True


def _from_latex(text: str) -> Optional[str]:
    for pattern, group in ((LATEX_ABSTRACT_PATTERN, 1), (LATEX_ABSTRACT_CMD_PATTERN, 1)):
        match = pattern.search(text)
        if match:
            candidate = _finalize(match.group(group))
            if _acceptable(candidate):
                return candidate
    return None


def _from_headings(text: str) -> List[MetadataCandidate]:
    out: List[MetadataCandidate] = []
    for idx, pattern in enumerate(ABSTRACT_PATTERNS):
        match = pattern.search(text)
        if not match:
            continue
        candidate = _finalize(match.group(1))
        if _acceptable(candidate):
            out.append(MetadataCandidate(candidate, 0.90 - idx * 0.04, f"heading_{idx}"))
    return out


def _from_title_gap(text: str, title: Optional[str]) -> Optional[str]:
    """Тақырып пен Introduction арасындағы блок."""
    if not title:
        return None
    anchor = text.find(title[:60])
    if anchor < 0:
        return None
    tail = text[anchor + len(title[:60]):]

    intro = INTRODUCTION_PATTERN.search(tail)
    block = tail[: intro.start()] if intro else tail[:4000]

    lines = [ln for ln in block.split("\n") if ln.strip()]
    # Автор/аффилиация жолдарын алып тастау
    cleaned_lines: List[str] = []
    for line in lines:
        if _AFFIL_LINE.search(line):
            continue
        if word_count(line) <= 4 and line.strip()[:1].isupper():
            continue
        cleaned_lines.append(line)

    candidate = _finalize("\n".join(cleaned_lines))
    if _acceptable(candidate) and len(candidate) <= settings.MAX_ABSTRACT_LENGTH:
        return candidate
    return None


def _from_paragraphs(text: str) -> Optional[str]:
    """Алғашқы мағыналы абзацтардың ішінен ең ұзыны."""
    paragraphs = split_paragraphs(text[:12000])
    best: Optional[str] = None
    best_len = 0
    for para in paragraphs[:12]:
        if _AFFIL_LINE.search(para) and word_count(para) < 40:
            continue
        if KEYWORDS_PATTERN.match(para):
            continue
        candidate = _finalize(para)
        if not _acceptable(candidate):
            continue
        if 200 <= len(candidate) <= settings.MAX_ABSTRACT_LENGTH and len(candidate) > best_len:
            best, best_len = candidate, len(candidate)
    return best


def extract_abstract(
    text: str,
    title: Optional[str] = None,
    language: Optional[str] = None,
) -> ExtractionResult:
    """
    Аңдатпаны шығару.

    Приоритет: LaTeX → heading → title-gap → абзац эвристикасы.
    """
    structural = clean_latex(text, preserve_lines=True)
    candidates: List[MetadataCandidate] = []

    latex = _from_latex(text)
    if latex:
        candidates.append(MetadataCandidate(latex, 0.92, "latex_abstract"))

    candidates.extend(_from_headings(structural))

    gap = _from_title_gap(structural, title)
    if gap:
        candidates.append(MetadataCandidate(gap, 0.52, "title_to_intro"))

    para = _from_paragraphs(structural)
    if para:
        candidates.append(MetadataCandidate(para, 0.36, "early_paragraph"))

    if candidates:
        result = result_from_candidates(candidates, method_prefix="cascade")
        logger.info("📝 Аңдатпа (%s, %.2f): %d таңба",
                    result.method, result.confidence, len(result.value))
        return result

    logger.warning("⚠️ Аңдатпа табылмады")
    return ExtractionResult(value="", confidence=0.0, method="none")


__all__ = ["extract_abstract"]