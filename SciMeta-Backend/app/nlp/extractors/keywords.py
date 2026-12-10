#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Кілт сөздерді шығару.

ЖАҚСАРТУЛАР:
    ✅ KeyBERT ОРТАҚ embedder-ді қолданады (екінші трансформер жүктелмейді)
    ✅ Тілге сай stop words ТІЗІМІ (sklearn "russian" жоқ → ValueError болатын)
    ✅ Тілге сай n-gram диапазоны (kk агглютинативті → қысқа)
    ✅ Сандар / stop words / қысқа қиқымдар сүзіледі
    ✅ MMR әртүрлілігі + жақын дубликаттарды біріктіру
"""

from __future__ import annotations

import logging
import re
from typing import List, Optional, Sequence

from ..candidates import ExtractionResult
from ..config import settings, stop_words_for
from ..patterns import KEYWORD_SPLIT_PATTERN, KEYWORDS_PATTERN
from ..registry import TfidfVectorizer, models
from ..text_utils import dedupe_preserve_order, flatten, word_count

logger = logging.getLogger(__name__)

_NUMERIC_ONLY = re.compile(r"^[\d\W_]+$")
_MIN_TOKEN_LEN = 3


def _ngram_range(language: Optional[str]) -> tuple:
    lang = (language or "en").split("-")[0].lower()
    if lang == "kk":
        return (1, 2)
    return (settings.KEYBERT_NGRAM_MIN, settings.KEYBERT_NGRAM_MAX)


def _clean_terms(terms: Sequence[str], stop: set, limit: int) -> List[str]:
    out: List[str] = []
    for term in terms:
        value = re.sub(r"\s+", " ", str(term)).strip(" \t.,;:-–—()[]{}\"'")
        if not value:
            continue
        if len(value) < _MIN_TOKEN_LEN or len(value) > settings.MAX_KEYWORD_LENGTH:
            continue
        if _NUMERIC_ONLY.match(value):
            continue
        lowered = value.lower()
        if lowered in stop:
            continue
        tokens = lowered.split()
        if all(t in stop for t in tokens):
            continue
        if word_count(value) > 4:
            continue
        out.append(lowered)

    deduped = dedupe_preserve_order(out)

    # Жақын дубликаттар: "neural network" ⊂ "deep neural network"
    filtered: List[str] = []
    for term in deduped:
        if any(term != other and term in other for other in deduped):
            continue
        filtered.append(term)
        if len(filtered) >= limit:
            break
    return filtered[:limit]


def _from_document(text: str, stop: set, limit: int) -> List[str]:
    """Құжаттағы дайын 'Keywords:' бөлімі."""
    match = KEYWORDS_PATTERN.search(text[:8000])
    if not match:
        return []
    raw = match.group(1)
    raw = raw.split("\n")[0]
    parts = KEYWORD_SPLIT_PATTERN.split(raw)
    return _clean_terms(parts, stop, limit)


def _from_keybert(
    text: str, language: Optional[str], stop_list: List[str], limit: int
) -> List[str]:
    keybert = models.keybert
    if keybert is None:
        return []
    try:
        extracted = keybert.extract_keywords(
            flatten(text, settings.MAX_CLASSIFICATION_CHARS),
            keyphrase_ngram_range=_ngram_range(language),
            stop_words=stop_list,
            top_n=limit * 2,
            use_mmr=settings.KEYBERT_USE_MMR,
            diversity=settings.KEYBERT_DIVERSITY,
        )
        return [term for term, _score in extracted]
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ KeyBERT сәтсіз: %s", exc)
        return []


def _from_tfidf(text: str, stop_list: List[str], limit: int) -> List[str]:
    if TfidfVectorizer is None:
        return []
    try:
        vectorizer = TfidfVectorizer(
            max_features=400,
            stop_words=stop_list,
            ngram_range=(1, 2),
            min_df=1,
            max_df=0.95,
            token_pattern=r"(?u)\b\w[\w\-]{2,}\b",
        )
        matrix = vectorizer.fit_transform([flatten(text, 12000)])
        scores = matrix.toarray()[0]
        vocabulary = vectorizer.get_feature_names_out()
        order = scores.argsort()[::-1]
        return [vocabulary[i] for i in order if scores[i] > 0][: limit * 2]
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ TF-IDF keywords сәтсіз: %s", exc)
        return []


def _from_frequency(text: str, stop: set, limit: int) -> List[str]:
    tokens = re.findall(r"(?u)\b\w[\w\-]{3,}\b", flatten(text, 12000).lower())
    counts: dict = {}
    for token in tokens:
        if token in stop or token.isdigit():
            continue
        counts[token] = counts.get(token, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [term for term, _ in ranked][: limit * 2]


def extract_keywords(
    text: str,
    language: Optional[str] = None,
    top_k: Optional[int] = None,
    abstract: Optional[str] = None,
) -> ExtractionResult:
    """
    Кілт сөздерді шығару.

    Приоритет: құжат бөлімі → KeyBERT → TF-IDF → жиілік.
    """
    limit = top_k or settings.MAX_KEYWORDS
    stop_list = stop_words_for(language)
    stop = set(stop_list)

    # KeyBERT үшін таза сигнал: тақырып + аңдатпа
    focus = abstract if abstract and len(abstract) > 120 else text

    doc_terms = _from_document(text, stop, limit)
    if doc_terms:
        logger.info("🔑 %d кілт сөз құжаттан", len(doc_terms))
        return ExtractionResult(doc_terms, 0.94, "document_keywords")

    terms = _from_keybert(focus, language, stop_list, limit)
    if terms:
        cleaned = _clean_terms(terms, stop, limit)
        if cleaned:
            logger.info("🔑 %d кілт сөз KeyBERT", len(cleaned))
            return ExtractionResult(cleaned, 0.82, "keybert_mmr")

    terms = _from_tfidf(focus, stop_list, limit)
    if terms:
        cleaned = _clean_terms(terms, stop, limit)
        if cleaned:
            logger.info("🔑 %d кілт сөз TF-IDF", len(cleaned))
            return ExtractionResult(cleaned, 0.55, "tfidf")

    terms = _from_frequency(focus, stop, limit)
    cleaned = _clean_terms(terms, stop, limit)
    if cleaned:
        logger.info("🔑 %d кілт сөз жиілік", len(cleaned))
        return ExtractionResult(cleaned, 0.32, "frequency", warnings=["keywords_weak"])

    logger.warning("⚠️ Кілт сөздер табылмады")
    return ExtractionResult(value=[], confidence=0.0, method="none")


__all__ = ["extract_keywords"]