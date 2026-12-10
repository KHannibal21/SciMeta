#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Тақырыпты шығару.

ЖАҚСАРТУЛАР:
    ✅ Көп жолды тақырып (PDF-те тақырып 2-3 жолға созылады)
    ✅ Metadata тақырыбы валидацияланады ("Microsoft Word - ..." қабылданбайды)
    ✅ Автор/аффилиация жолдары скорингтен шығарылады
    ✅ Бірнеше кандидат + alternatives (pipeline таңдай алады)
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

from ..candidates import (
    ExtractionResult,
    MetadataCandidate,
    log_candidates,
    result_from_candidates,
)
from ..config import AFFILIATION_LEXICON, MONTH_NAMES, SCIENCE_TITLE_LEXICON, settings
from ..patterns import EMAIL_PATTERN, TITLE_SKIP_PATTERNS, URL_PATTERN
from ..text_utils import (
    clean_latex,
    collapse_spaced_lines,
    digit_ratio,
    title_case_ratio,
    truncate_at_word,
    uppercase_ratio,
    word_count,
)

logger = logging.getLogger(__name__)

# Metadata-да жиі кездесетін қоқыс тақырыптар
_JUNK_TITLE_RE = re.compile(
    r"(microsoft\s+word|untitled|document\d*|print\s+version|template|"
    r"manuscript|no\s+title|new\s+document|\.docx?|\.pdf|\.tex|"
    r"^\d+$|^page\s+\d+)",
    re.IGNORECASE,
)

_AUTHORISH_RE = re.compile(
    r"^\s*(?:by|authors?|авторы?|авторлар)\b|"
    r"\b(?:university|institute|department|laboratory|college|"
    r"университет|институт|кафедра|университеті|институты)\b",
    re.IGNORECASE,
)

_SUPERSCRIPT_RE = re.compile(r"[\*\u2020\u2021\u00a7\u00b6\d]{1,3}\s*$")
_TRAILING_JUNK_RE = re.compile(r"[\s\.,;:!\-–—]+$")


def _is_skip_line(line: str) -> bool:
    if not line or not line.strip():
        return True
    return any(pattern.search(line) for pattern in TITLE_SKIP_PATTERNS)


def _looks_like_author_line(line: str) -> bool:
    if _AUTHORISH_RE.search(line):
        return True
    if EMAIL_PATTERN.search(line):
        return True
    # "John Smith, Jane Doe" — 2+ үтірмен бөлінген қысқа фрагменттер
    parts = [p.strip() for p in line.split(",") if p.strip()]
    if len(parts) >= 2 and all(1 <= word_count(p) <= 4 for p in parts):
        capitalized = sum(1 for p in parts if p[:1].isupper())
        if capitalized >= len(parts) * 0.8:
            return True
    return False


def _valid_metadata_title(raw: Any) -> Optional[str]:
    """PDF/DOCX metadata тақырыбын тексеру."""
    if not isinstance(raw, str):
        return None
    title = clean_latex(raw, preserve_lines=False).strip()
    title = _TRAILING_JUNK_RE.sub("", title)
    if len(title) < settings.MIN_TITLE_LENGTH:
        return None
    if _JUNK_TITLE_RE.search(title):
        return None
    if word_count(title) < 3:
        return None
    if digit_ratio(title) > 0.35:
        return None
    if URL_PATTERN.search(title):
        return None
    return title


def _score_title(line: str, position: int, scan_window: int) -> float:
    """Тақырып кандидатының скоры (0..1)."""
    words = line.split()
    n_words = len(words)
    score = 0.0

    # Ұзындық
    if 5 <= n_words <= 18:
        score += 0.30
    elif 3 <= n_words < 5 or 18 < n_words <= 26:
        score += 0.14
    else:
        score -= 0.30

    # Позиция (басында болуы ықтимал)
    score += 0.24 * max(0.0, 1.0 - position / max(scan_window, 1))

    # Регистр
    tc_ratio = title_case_ratio(line)
    if tc_ratio >= 0.5:
        score += 0.18
    elif uppercase_ratio(line) > 0.85 and n_words >= 3:
        score += 0.10

    # Таза көрініс
    if not re.search(r"[\\{}\[\]#@\$]", line):
        score += 0.08
    if not re.match(r"^\s*\d+[.)]\s", line):
        score += 0.05
    if not line.rstrip().endswith((".", ";", ",")):
        score += 0.06

    # Ғылыми лексикон
    lowered = {w.lower().strip(".,;:()") for w in words}
    if lowered & SCIENCE_TITLE_LEXICON:
        score += 0.14

    # Ай бар атаулар — конференция датасы болуы мүмкін
    if lowered & MONTH_NAMES:
        score -= 0.12

    # Айналаның аффилиация сөздері
    if lowered & AFFILIATION_LEXICON:
        score -= 0.25

    # Сандар / URL / email
    if digit_ratio(line) > 0.20:
        score -= 0.20
    if URL_PATTERN.search(line) or EMAIL_PATTERN.search(line):
        score -= 0.40
    if line.count("%") >= 1:
        score -= 0.25

    return max(0.0, min(1.0, score))


def _clean_candidate(text: str) -> str:
    cleaned = clean_latex(text, preserve_lines=False)
    cleaned = collapse_spaced_lines(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = _SUPERSCRIPT_RE.sub("", cleaned)
    cleaned = _TRAILING_JUNK_RE.sub("", cleaned)
    return cleaned.strip()


def _multiline_candidates(
    lines: List[str], start: int, window: int
) -> List[str]:
    """
    Тақырып бірнеше жолға созылуы мүмкін.
    2-3 жолды біріктіру — тек келесі жол автор/аффилиация болмаса.
    """
    out: List[str] = []
    base = lines[start].strip()
    if not base or base.rstrip().endswith((".", "!", "?", ";", ":")):
        return out

    joined = base
    for offset in (1, 2):
        idx = start + offset
        if idx >= window or idx >= len(lines):
            break
        nxt = lines[idx].strip()
        if not nxt or _is_skip_line(nxt) or _looks_like_author_line(nxt):
            break
        if word_count(nxt) > 20:
            break
        joined = f"{joined} {nxt}"
        if 4 <= word_count(joined) <= 26:
            out.append(joined)
        if nxt.rstrip().endswith((".", "!", "?")):
            break
    return out


def extract_title(
    lines: List[str],
    filename: Optional[str] = None,
    file_metadata: Optional[Dict[str, Any]] = None,
) -> ExtractionResult:
    """
    Тақырыпты шығару.

    Приоритет:
        1. Валидацияланған file metadata
        2. Жол скорингі (бір және көп жолды кандидаттар)
        3. Файл аты
    """
    # 1. Metadata
    if file_metadata:
        for key in ("title", "Title", "dc:title"):
            valid = _valid_metadata_title(file_metadata.get(key))
            if valid:
                logger.info("📌 Тақырып metadata-дан (%.2f)", 0.94)
                return ExtractionResult(
                    value=truncate_at_word(valid, 500),
                    confidence=0.94,
                    method="file_metadata",
                )

    # 2. Скоринг
    window = min(35, len(lines))
    candidates: List[MetadataCandidate] = []

    for i in range(window):
        raw = lines[i]
        if _is_skip_line(raw):
            continue

        single = _clean_candidate(raw)
        if len(single) >= settings.MIN_TITLE_LENGTH and not _looks_like_author_line(single):
            score = _score_title(single, i, window)
            if score >= 0.34:
                candidates.append(
                    MetadataCandidate(single, score, f"line_{i}")
                )

        for joined_raw in _multiline_candidates(lines, i, window):
            joined = _clean_candidate(joined_raw)
            if len(joined) < settings.MIN_TITLE_LENGTH:
                continue
            if _looks_like_author_line(joined):
                continue
            score = _score_title(joined, i, window) + 0.05
            if score >= 0.38:
                candidates.append(
                    MetadataCandidate(
                        truncate_at_word(joined, 500),
                        min(score, 0.96),
                        f"line_{i}_joined",
                    )
                )

    if candidates:
        log_candidates("title", candidates)
        result = result_from_candidates(candidates, method_prefix="scoring")
        result.value = truncate_at_word(str(result.value), 500)
        logger.info("📌 Тақырып: %s (%.2f)", result.value[:70], result.confidence)
        return result

    # 3. Filename fallback
    if filename:
        stem = re.sub(r"\.[^/.]+$", "", filename)
        stem = re.sub(r"[_\-]+", " ", stem)
        stem = re.sub(r"\s+", " ", stem).strip()
        if len(stem) > 5 and word_count(stem) >= 2:
            logger.info("📌 Тақырып файл атынан (%.2f)", 0.28)
            return ExtractionResult(
                value=truncate_at_word(stem, 300),
                confidence=0.28,
                method="filename_fallback",
                warnings=["title_from_filename"],
            )

    logger.warning("⚠️ Тақырып табылмады")
    return ExtractionResult(value="Untitled", confidence=0.0, method="none")


__all__ = ["extract_title"]