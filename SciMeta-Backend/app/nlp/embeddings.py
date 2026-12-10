#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta NLP — семантикалық эмбеддингтер
=======================================

ЖАҚСАРТУЛАР:
    ✅ Өлшем модельден оқылады (384 hardcoded емес → LaBSE 768 де жұмыс істейді)
    ✅ e5 префикстері: "query: " / "passage: " (кросс-лингва іздеу сапасы)
    ✅ Нормализация (cosine-ready) — БД іздеуімен үйлесімді
    ✅ Batch encoding
    ✅ NaN/Inf тексеруі
    ✅ Модель жоқ болса — None (жалған вектор қайтарылмайды)
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from .candidates import ExtractionResult
from .config import settings
from .registry import models
from .text_utils import flatten
import json

logger = logging.getLogger(__name__)

_PASSAGE = "passage"
_QUERY = "query"


def _needs_prefix() -> bool:
    """e5 / bge / gte / instructor — instruction префиксін талап етеді."""
    name = (settings.EMBEDDER_MODEL or "").lower()
    if re.search(r"(e5|bge|gte|instructor)", name):
        return True
    # Жергілікті дообученная модель: база атауын метрикадан оқимыз
    try:
        from .config import EMBEDDER_LOCAL_DIR
        marker = EMBEDDER_LOCAL_DIR / "embedder_metrics.json"
        if marker.exists():
            base = json.loads(marker.read_text(encoding="utf-8")).get("base_model", "")
            if re.search(r"(e5|bge|gte|instructor)", str(base).lower()):
                return True
    except Exception:  # noqa: BLE001
        pass
    return False


def _apply_prefix(text: str, mode: str) -> str:
    if not _needs_prefix():
        return text
    if mode == _QUERY:
        return settings.EMBEDDER_QUERY_PREFIX + text
    return settings.EMBEDDER_PASSAGE_PREFIX + text


def _validate(vector: np.ndarray) -> Optional[List[float]]:
    if vector is None or vector.size == 0:
        return None
    if not np.all(np.isfinite(vector)):
        logger.warning("⚠️ Эмбеддингте NaN/Inf — қабылданбады")
        return None
    if settings.EMBEDDER_NORMALIZE:
        norm = float(np.linalg.norm(vector))
        if norm == 0.0:
            return None
        vector = vector / norm
    return [round(float(x), 6) for x in vector]


def _encode(text: str, mode: str) -> Optional[List[float]]:
    embedder = models.embedder
    if embedder is None:
        return None

    payload = _apply_prefix(flatten(text, settings.MAX_EMBEDDING_CHARS), mode)
    if not payload.strip():
        return None

    try:
        vector = embedder.encode(
            payload,
            convert_to_numpy=True,
            normalize_embeddings=False,
            show_progress_bar=False,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ Эмбеддинг генерациясы сәтсіз: %s", exc)
        return None

    return _validate(np.asarray(vector, dtype=np.float32).ravel())


def get_embedding(text: str) -> ExtractionResult:
    """
    Құжат эмбеддингі (passage режимі).
    БД-ге сақталатын вектор — осы функция арқылы.
    """
    vector = _encode(text, _PASSAGE)
    if vector is None:
        result = ExtractionResult(value=None, confidence=0.0, method="no_embedder")
        if models.embedder is None:
            result.warn("embedder_unavailable")
        return result

    expected = models.embedding_dim
    if expected is not None and len(vector) != expected:
        logger.warning(
            "⚠️ Өлшем сәйкес емес: %d, модель %d күтеді", len(vector), expected
        )
        return ExtractionResult(value=None, confidence=0.0, method="dim_mismatch")

    return ExtractionResult(
        value=vector,
        confidence=0.95,
        method=f"sentence_transformer:{settings.EMBEDDER_MODEL}",
    )


def get_query_embedding(text: str) -> ExtractionResult:
    """
    Іздеу сұранысының эмбеддингі (query режимі).
    Семантикалық іздеу үшін — passage векторларымен салыстырылады.
    """
    vector = _encode(text, _QUERY)
    if vector is None:
        return ExtractionResult(value=None, confidence=0.0, method="no_embedder")
    return ExtractionResult(
        value=vector,
        confidence=0.95,
        method=f"sentence_transformer_query:{settings.EMBEDDER_MODEL}",
    )


def get_embeddings_batch(
    texts: Sequence[str],
    mode: str = _PASSAGE,
    batch_size: Optional[int] = None,
) -> List[Optional[List[float]]]:
    """Бірнеше мәтінді бір өтуде кодтау (индекстеу үшін)."""
    embedder = models.embedder
    if embedder is None or not texts:
        return [None] * len(texts)

    payloads = [
        _apply_prefix(flatten(t, settings.MAX_EMBEDDING_CHARS), mode) for t in texts
    ]
    size = batch_size or settings.CLASSIFIER_BATCH_SIZE

    try:
        matrix = embedder.encode(
            payloads,
            convert_to_numpy=True,
            normalize_embeddings=False,
            batch_size=size,
            show_progress_bar=False,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ Batch эмбеддинг сәтсіз: %s", exc)
        return [None] * len(texts)

    return [_validate(np.asarray(row, dtype=np.float32)) for row in matrix]


def build_embedding_input(
    title: Optional[str],
    abstract: Optional[str],
    keywords: Optional[Sequence[str]],
    fallback_text: str = "",
) -> str:
    """Эмбеддинг үшін ең сигналды мәтінді құрастыру."""
    parts = [
        flatten(title or "", 400),
        flatten(abstract or "", 1200),
        " ".join(str(k) for k in (keywords or []))[:300],
    ]
    composed = " ".join(p for p in parts if p).strip()
    if len(composed) >= 80:
        return composed
    return flatten(fallback_text, settings.MAX_EMBEDDING_CHARS)


def embedding_info() -> Dict[str, Any]:
    """Диагностика (/health)."""
    return {
        "loaded": models.embedder is not None,
        "model": settings.EMBEDDER_MODEL,
        "dim": models.embedding_dim,
        "normalized": settings.EMBEDDER_NORMALIZE,
        "prefix_required": _needs_prefix(),
        "device": models.device,
    }


__all__ = [
    "get_embedding",
    "get_query_embedding",
    "get_embeddings_batch",
    "build_embedding_input",
    "embedding_info",
]