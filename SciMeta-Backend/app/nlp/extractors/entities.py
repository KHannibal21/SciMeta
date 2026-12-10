#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
NER нысандарын шығару.

ЖАҚСАРТУЛАР:
    ✅ Тілге сай spaCy моделі (RU/KK ағылшын моделімен өңделмейді)
    ✅ Regex нысандар: email, URL, DOI, ORCID
    ✅ Шу сүзіледі (сандар, бір таңба, stop words)
    ✅ Канондық типтерге маппинг
"""

from __future__ import annotations

import logging
import re
from typing import Dict, List, Optional, Sequence, Set, Tuple

from ..candidates import ExtractionResult
from ..config import settings, stop_words_for
from ..patterns import EMAIL_PATTERN, URL_PATTERN
from ..registry import models
from ..text_utils import safe_text

logger = logging.getLogger(__name__)

_ORCID_RE = re.compile(r"\b\d{4}-\d{4}-\d{4}-\d{3}[\dX]\b")
_DOI_INLINE_RE = re.compile(r"\b10\.\d{4,9}/[^\s\"'<>)]+")

_LABEL_MAP: Dict[str, str] = {
    "PERSON": "PERSON", "PER": "PERSON",
    "ORG": "ORG", "ORGANIZATION": "ORG",
    "GPE": "LOC", "LOC": "LOC", "LOCATION": "LOC",
    "DATE": "DATE", "TIME": "TIME",
    "MONEY": "MONEY", "PERCENT": "PERCENT",
    "PRODUCT": "PRODUCT", "EVENT": "EVENT",
    "WORK_OF_ART": "WORK", "NORP": "GROUP",
    "FAC": "FAC", "LAW": "LAW", "LANGUAGE": "LANGUAGE",
    "MISC": "MISC",
}

_NOISE_RE = re.compile(r"^[\d\W_]+$")


def _acceptable_entity(text: str, stop: Set[str]) -> bool:
    if not (2 <= len(text) <= 100):
        return False
    if _NOISE_RE.match(text):
        return False
    if text.lower() in stop:
        return False
    if len(text.split()) > 12:
        return False
    if text.count("\n") > 0:
        return False
    return True


def _from_spacy(
    text: str, language: Optional[str], stop: Set[str], limit: int
) -> List[Dict]:
    nlp = models.get_spacy(language)
    if nlp is None:
        return []
    try:
        doc = nlp(safe_text(text, settings.MAX_NLP_LENGTH, preserve_lines=False))
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ NER сәтсіз: %s", exc)
        return []

    out: List[Dict] = []
    seen: Set[Tuple[str, str]] = set()
    for ent in doc.ents:
        value = re.sub(r"\s+", " ", ent.text).strip()
        if not _acceptable_entity(value, stop):
            continue
        canonical = _LABEL_MAP.get(ent.label_, ent.label_)
        key = (value.lower(), canonical)
        if key in seen:
            continue
        seen.add(key)
        out.append({"text": value, "type": canonical, "score": 0.88})
        if len(out) >= limit:
            break
    return out


def _from_regex(text: str, limit: int) -> List[Dict]:
    head = text[:20000]
    out: List[Dict] = []
    seen: Set[str] = set()

    sources = (
        (EMAIL_PATTERN, "EMAIL", 0.95),
        (_ORCID_RE, "ORCID", 0.93),
        (_DOI_INLINE_RE, "DOI", 0.92),
        (URL_PATTERN, "URL", 0.85),
    )
    for pattern, label, score in sources:
        for match in pattern.finditer(head):
            value = match.group(0).strip().rstrip(".,;)")
            if value.lower() in seen or len(value) > 200:
                continue
            seen.add(value.lower())
            out.append({"text": value, "type": label, "score": score})
            if len(out) >= limit:
                return out
    return out


def extract_entities(
    text: str,
    language: Optional[str] = None,
    authors: Optional[Sequence[str]] = None,
) -> ExtractionResult:
    """
    NER + regex нысандарын шығару.
    """
    limit = settings.MAX_ENTITIES
    stop = set(stop_words_for(language))

    entities = _from_spacy(text, language, stop, limit)
    used_spacy = bool(entities)

    remaining = limit - len(entities)
    if remaining > 0:
        entities.extend(_from_regex(text, remaining))

    # Авторларды PERSON ретінде қосу (NER өткізіп жіберсе)
    if authors:
        known = {e["text"].lower() for e in entities}
        for author in authors:
            if len(entities) >= limit:
                break
            if author and author.lower() not in known:
                entities.append({"text": author, "type": "PERSON", "score": 0.80})
                known.add(author.lower())

    if not entities:
        logger.info("🏷️ NER нысандары табылмады")
        return ExtractionResult(value=[], confidence=0.0, method="none")

    confidence = 0.84 if used_spacy else 0.62
    logger.info("🏷️ %d нысан (spacy=%s)", len(entities), used_spacy)
    result = ExtractionResult(entities, confidence, "spacy_ner" if used_spacy else "regex")
    if not used_spacy:
        result.warn("ner_regex_only")
    return result


__all__ = ["extract_entities"]