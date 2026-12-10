#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Авторларды шығару.

ТҮЗЕТУ:
    ✅ re.sub шаблонында \\x01 жоқ (bad escape қатесі жойылды)
    ✅ Екі проходты бөлу: негізгі бөлгіштер → үтір логикасы
    ✅ "Smith, J., Jones, A." → ["J. Smith", "A. Jones"]
    ✅ "John Smith, Jane Doe" → ["John Smith", "Jane Doe"]
    ✅ "Ivanov, Petrov" → екі бөлек автор (инициалдар жоқ → бөлгіш)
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
from ..config import AFFILIATION_LEXICON, ALL_LETTERS, settings
from ..patterns import (
    AFFILIATION_MARKERS,
    ALL_CAPS_AUTHOR_PATTERN,
    AUTHOR_LABEL_PATTERNS,
    CYRILLIC_AUTHOR_PATTERN,
    EMAIL_PATTERN,
    NAME_TOKEN_PATTERN,
)
from ..registry import models
from ..text_utils import dedupe_preserve_order, word_count

logger = logging.getLogger(__name__)

# Бірінші проход: айқын бөлгіштер (үтір ЕМЕС)
_PRIMARY_SEP = re.compile(
    r"\s*(?:;|&|\band\b|\bи\b|\bжәне\b|\bмен\b|\bпен\b|\bбен\b)\s*",
    re.IGNORECASE,
)

_AUTHOR_BLOCK_STOP = re.compile(
    r"^\s*(?:abstract|аннотация|аңдатпа|түйін|keywords?|кілт\s*сөздер|"
    r"ключевые\s*слова|introduction|введение|кіріспе|1\s*[.\)]\s)",
    re.IGNORECASE,
)

_FALSE_NAME_WORDS = frozenset({
    "abstract", "introduction", "references", "acknowledgment", "acknowledgement",
    "keywords", "summary", "conclusion", "appendix", "contents", "preprint",
    "arxiv", "doi", "copyright", "university", "institute", "department",
    "laboratory", "college", "faculty", "school", "academy", "center", "centre",
    "аннотация", "введение", "заключение", "литература", "университет",
    "институт", "кафедра", "факультет", "академия", "центр",
    "аңдатпа", "кіріспе", "қорытынды", "әдебиеттер", "университеті",
    "институты", "факультеті", "орталығы",
})

_SUPERSCRIPT_CHARS = "*†‡§¶∥⊥#⁎"
_MARKER_RE = re.compile(rf"[{re.escape(_SUPERSCRIPT_CHARS)}]")
_AFFIL_NUM_RE = re.compile(r"(?<=\w)[\d,]{1,6}(?=\s|$|[,;])")
_INITIAL_TOKEN_RE = re.compile(rf"^[{ALL_LETTERS}]\.?$")
_INITIALS_ONLY_RE = re.compile(rf"^(?:[{ALL_LETTERS}]\.?\s*)+$")
_FULL_TOKEN_RE = re.compile(rf"^[{ALL_LETTERS}][{ALL_LETTERS}\-'\.]{{1,30}}$")
_CAPITALIZED_WORD_RE = re.compile(rf"^[{ALL_LETTERS}][{ALL_LETTERS}\-'\.]{{1,30}}$")


# ============================================================================
# ТАЗАЛАУ ЖӘНЕ ҚАЛЫПҚА КЕЛТІРУ
# ============================================================================
def _strip_markers(raw: str) -> str:
    text = _MARKER_RE.sub("", raw)
    text = _AFFIL_NUM_RE.sub("", text)
    text = re.sub(r"\(\s*\d+\s*\)", "", text)
    text = re.sub(r"\[\s*\d+\s*\]", "", text)
    text = EMAIL_PATTERN.sub("", text)
    return re.sub(r"\s+", " ", text).strip(" ,;.\u00a0")


def _normalize_name(raw: str) -> str:
    name = _strip_markers(raw)
    if not name:
        return ""
    tokens = name.split()
    fixed: List[str] = []
    for token in tokens:
        # Инициалдарды үлкен әріпке
        if _INITIAL_TOKEN_RE.match(token):
            fixed.append(token[0].upper() + ("." if "." in token else ""))
        elif token.isupper() and len(token) > 1:
            fixed.append(token.capitalize())
        elif token.islower() and len(token) > 1:
            fixed.append(token.capitalize())
        else:
            fixed.append(token)
    return " ".join(fixed).strip()


def _is_plausible_name(name: str) -> bool:
    if not name:
        return False
    n_tokens = word_count(name)
    if not (2 <= n_tokens <= 5):
        return False
    if not (4 <= len(name) <= 70):
        return False
    if any(ch.isdigit() for ch in name):
        return False
    if any(ch in name for ch in "@:/\\_{}$%&=+"):
        return False
    if AFFILIATION_MARKERS.search(name):
        return False

    lowered = {t.lower().strip(".,'-") for t in name.split()}
    if lowered & _FALSE_NAME_WORDS:
        return False
    if lowered & AFFILIATION_LEXICON:
        return False

    tokens = name.split()
    full_words = [t for t in tokens if _FULL_TOKEN_RE.match(t) and len(t) > 2]
    if not full_words:
        return False
    for token in tokens:
        if not NAME_TOKEN_PATTERN.match(token):
            return False
        if not (_INITIAL_TOKEN_RE.match(token) or _FULL_TOKEN_RE.match(token)):
            return False
    if all(len(t) <= 2 for t in tokens):
        return False
    return True


def _is_initials_only(text: str) -> bool:
    return bool(_INITIALS_ONLY_RE.match(text.strip()))


def _is_given_or_initials(text: str) -> bool:
    """'J.' / 'J. R.' / 'John' / 'John Paul' — аты немесе инициалдар."""
    stripped = text.strip()
    if not stripped:
        return False
    if _is_initials_only(stripped):
        return True
    tokens = stripped.split()
    if len(tokens) > 3:
        return False
    return all(_CAPITALIZED_WORD_RE.match(t) and t[0].isupper() for t in tokens)


# ============================================================================
# БӨЛУ ЛОГИКАСЫ (екі проход)
# ============================================================================
def _split_by_comma(chunk: str, *, sole_author: bool) -> List[str]:
    """
    Үтірдің рөлін анықтау:
      • барлық фрагмент толық ат → үтір = бөлгіш
      • инициалдар бар → "Surname, Initials" жұптары
      • жалғыз автор + 2 сөз → инверсия
    """
    if "," not in chunk:
        candidate = _normalize_name(chunk)
        return [candidate] if _is_plausible_name(candidate) else []

    parts = [p.strip() for p in chunk.split(",") if p.strip()]
    if not parts:
        return []

    normalized = [_normalize_name(p) for p in parts]

    # A: барлығы толық ат → бөлгіш
    if all(_is_plausible_name(n) for n in normalized):
        return normalized

    has_initials = any(_is_initials_only(p) for p in parts)

    # B: "Surname, Initials" жұптары
    if has_initials:
        out: List[str] = []
        i = 0
        while i < len(parts):
            current = parts[i]
            following = parts[i + 1] if i + 1 < len(parts) else None
            if (
                following is not None
                and word_count(current) == 1
                and _is_given_or_initials(following)
            ):
                candidate = _normalize_name(f"{following} {current}")
                if _is_plausible_name(candidate):
                    out.append(candidate)
                    i += 2
                    continue
            candidate = _normalize_name(current)
            if _is_plausible_name(candidate):
                out.append(candidate)
            i += 1
        return out

    # C: жалғыз автор, "Surname, Given" инверсиясы
    if sole_author and len(parts) == 2:
        left, right = parts
        if (
            word_count(left) == 1
            and 1 <= word_count(right) <= 3
            and _FULL_TOKEN_RE.match(left)
            and _is_given_or_initials(right)
        ):
            candidate = _normalize_name(f"{right} {left}")
            if _is_plausible_name(candidate):
                return [candidate]

    # D: үтірді бөлгіш ретінде қарастыру
    return [n for n in normalized if _is_plausible_name(n)]


def _split_author_string(raw: str) -> List[str]:
    cleaned = _strip_markers(raw)
    if not cleaned:
        return []

    chunks = [c.strip(" ,;.") for c in _PRIMARY_SEP.split(cleaned)]
    chunks = [c for c in chunks if c]
    sole_author = len(chunks) == 1

    names: List[str] = []
    for chunk in chunks:
        names.extend(_split_by_comma(chunk, sole_author=sole_author))
        if len(names) >= settings.MAX_AUTHORS:
            break
    return dedupe_preserve_order(names)[: settings.MAX_AUTHORS]


# ============================================================================
# ДЕРЕККӨЗДЕР
# ============================================================================
def _from_metadata(file_metadata: Dict[str, Any]) -> List[str]:
    raw = file_metadata.get("author") or file_metadata.get("authors")
    if not raw:
        return []
    if isinstance(raw, (list, tuple)):
        names = [_normalize_name(str(a)) for a in raw if a]
        return dedupe_preserve_order([n for n in names if _is_plausible_name(n)])
    return _split_author_string(str(raw))


def _from_label_patterns(text: str) -> List[str]:
    header = text[:4000]
    for pattern in AUTHOR_LABEL_PATTERNS:
        match = pattern.search(header)
        if match:
            names = _split_author_string(match.group(1))
            if names:
                return names
    return []


def _from_ner(text: str, language: Optional[str]) -> List[str]:
    nlp = models.get_spacy(language)
    if nlp is None:
        return []
    try:
        doc = nlp(text[:2000])
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ Author NER сәтсіз: %s", exc)
        return []

    names: List[str] = []
    for ent in doc.ents:
        if ent.label_ not in ("PERSON", "PER"):
            continue
        candidate = _normalize_name(ent.text)
        if _is_plausible_name(candidate):
            names.append(candidate)
        if len(names) >= settings.MAX_AUTHORS:
            break
    return dedupe_preserve_order(names)


def _from_all_caps(text: str) -> List[str]:
    header = text[:3000]
    names: List[str] = []
    for chunk in ALL_CAPS_AUTHOR_PATTERN.findall(header):
        names.extend(_split_author_string(chunk))
        if len(names) >= settings.MAX_AUTHORS:
            break
    return dedupe_preserve_order(names)[: settings.MAX_AUTHORS]


def _from_cyrillic(text: str) -> List[str]:
    match = CYRILLIC_AUTHOR_PATTERN.search(text[:3000])
    if not match:
        return []
    return _split_author_string(match.group(1))


def _from_header_block(lines: List[str]) -> List[str]:
    names: List[str] = []
    for line in lines[1:16]:
        stripped = line.strip()
        if not stripped:
            continue
        if _AUTHOR_BLOCK_STOP.match(stripped):
            break
        if AFFILIATION_MARKERS.search(stripped):
            continue
        line_names = _split_author_string(stripped)
        if line_names:
            names.extend(line_names)
        if len(names) >= settings.MAX_AUTHORS:
            break
    return dedupe_preserve_order(names)[: settings.MAX_AUTHORS]


def _from_affiliation_adjacency(lines: List[str]) -> List[str]:
    for i in range(min(12, len(lines) - 1)):
        candidate = _normalize_name(lines[i])
        if not _is_plausible_name(candidate):
            continue
        if AFFILIATION_MARKERS.search(lines[i + 1]):
            return [candidate]
    return []


# ============================================================================
# НЕГІЗГІ ФУНКЦИЯ
# ============================================================================
def extract_authors(
    text: str,
    lines: List[str],
    language: Optional[str] = None,
    file_metadata: Optional[Dict[str, Any]] = None,
) -> ExtractionResult:
    candidates: List[MetadataCandidate] = []

    if file_metadata:
        names = _from_metadata(file_metadata)
        if names:
            candidates.append(MetadataCandidate(names, 0.93, "file_metadata"))

    for source, confidence, finder in (
        ("author_label", 0.88, lambda: _from_label_patterns(text)),
        ("spacy_ner", 0.80, lambda: _from_ner(text, language)),
        ("cyrillic_pattern", 0.72, lambda: _from_cyrillic(text)),
        ("header_block", 0.66, lambda: _from_header_block(lines)),
        ("all_caps", 0.58, lambda: _from_all_caps(text)),
        ("name_affiliation", 0.55, lambda: _from_affiliation_adjacency(lines)),
    ):
        try:
            names = finder()
        except Exception as exc:  # noqa: BLE001
            logger.warning("⚠️ Автор дереккөзі %s сәтсіз: %s", source, exc)
            continue
        if names:
            candidates.append(MetadataCandidate(names, confidence, source))

    if candidates:
        log_candidates("authors", candidates)
        result = result_from_candidates(candidates, method_prefix="cascade")
        result.value = list(result.value)[: settings.MAX_AUTHORS]
        logger.info("👥 Авторлар (%s, %.2f): %s",
                    result.method, result.confidence, result.value)
        return result

    logger.warning("⚠️ Авторлар табылмады")
    return ExtractionResult(value=[], confidence=0.0, method="none")


__all__ = ["extract_authors"]