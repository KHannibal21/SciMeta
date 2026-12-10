#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Экстрактивті саммари.

ЖАҚСАРТУЛАР:
    ✅ stop_words ТІЗІМІ қолданылады ("russian" жолы sklearn-да жоқ → ValueError)
    ✅ Сөйлем бөлу қысқартуларды қорғайды (text_utils.split_sentences)
    ✅ Позициялық салмақ + қайталануды азайту (MMR-тәрізді)
    ✅ Fallback — алғашқы сөйлемдер (шикі кесінді емес)
"""

from __future__ import annotations

import logging
import re
from typing import List, Optional

import numpy as np

from ..candidates import ExtractionResult
from ..config import settings, stop_words_for
from ..registry import TfidfVectorizer
from ..text_utils import flatten, split_sentences, truncate_at_word

logger = logging.getLogger(__name__)

_MIN_SENTENCE = 35
_MAX_SENTENCE = 450
_MIN_SENTENCES = 3


def _candidate_sentences(text: str) -> List[str]:
    out: List[str] = []
    for sentence in split_sentences(text):
        cleaned = re.sub(r"\s+", " ", sentence).strip()
        if _MIN_SENTENCE <= len(cleaned) <= _MAX_SENTENCE:
            out.append(cleaned)
    return out


def _position_weights(count: int) -> np.ndarray:
    weights = np.ones(count, dtype=np.float64)
    for i in range(count):
        if i < 3:
            weights[i] = 1.5
        elif i >= count - 2:
            weights[i] = 1.2
    return weights


def _diverse_select(
    scores: np.ndarray, matrix, n_select: int, similarity_threshold: float = 0.72
) -> List[int]:
    """Жоғары скорлы, бірақ өзара ұқсамайтын сөйлемдерді таңдау."""
    order = list(np.argsort(scores)[::-1])
    chosen: List[int] = []
    for idx in order:
        if len(chosen) >= n_select:
            break
        redundant = False
        for picked in chosen:
            similarity = float(matrix[idx].multiply(matrix[picked]).sum())
            norm_a = float(np.sqrt(matrix[idx].multiply(matrix[idx]).sum()))
            norm_b = float(np.sqrt(matrix[picked].multiply(matrix[picked]).sum()))
            if norm_a > 0 and norm_b > 0:
                cosine = similarity / (norm_a * norm_b)
                if cosine > similarity_threshold:
                    redundant = True
                    break
        if not redundant:
            chosen.append(int(idx))
    if len(chosen) < n_select:
        for idx in order:
            if len(chosen) >= n_select:
                break
            if idx not in chosen:
                chosen.append(int(idx))
    return sorted(chosen)


def generate_summary(
    text: str,
    n_sentences: int = 3,
    language: Optional[str] = None,
) -> ExtractionResult:
    """
    Экстрактивті саммари: TF-IDF + позиция + әртүрлілік.
    """
    if not text or len(text.strip()) < 120:
        return ExtractionResult(value="", confidence=0.0, method="too_short")

    source = flatten(text, 20000)
    sentences = _candidate_sentences(source)

    if len(sentences) < _MIN_SENTENCES:
        fallback = truncate_at_word(source, settings.MAX_SUMMARY_LENGTH)
        return ExtractionResult(fallback, 0.30, "raw_fallback", warnings=["summary_too_few_sentences"])

    stop_list = stop_words_for(language)

    if TfidfVectorizer is not None:
        try:
            vectorizer = TfidfVectorizer(
                stop_words=stop_list,
                ngram_range=(1, 2),
                min_df=1,
                max_df=0.95,
                token_pattern=r"(?u)\b\w[\w\-]{2,}\b",
            )
            matrix = vectorizer.fit_transform(sentences)
            base_scores = np.asarray(matrix.sum(axis=1)).ravel()

            lengths = np.array([len(s) for s in sentences], dtype=np.float64)
            length_norm = np.clip(lengths / 220.0, 0.6, 1.4)
            scores = base_scores * _position_weights(len(sentences)) * length_norm

            n_select = min(n_sentences, len(sentences))
            indices = _diverse_select(scores, matrix, n_select)
            summary = " ".join(sentences[i] for i in indices)
            summary = truncate_at_word(summary, settings.MAX_SUMMARY_LENGTH)

            logger.info("📝 Саммари: %d сөйлем, %d таңба", len(indices), len(summary))
            return ExtractionResult(summary, 0.74, "tfidf_position_diverse")
        except Exception as exc:  # noqa: BLE001
            logger.warning("⚠️ TF-IDF саммари сәтсіз: %s", exc)

    fallback = truncate_at_word(
        " ".join(sentences[:n_sentences]), settings.MAX_SUMMARY_LENGTH
    )
    return ExtractionResult(fallback, 0.34, "leading_sentences", warnings=["summary_no_tfidf"])


__all__ = ["generate_summary"]