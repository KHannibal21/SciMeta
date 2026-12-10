#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta NLP — талдау конвейері
==============================

ЖАҚСАРТУЛАР:
    ✅ Құрылым САҚТАЛАДЫ (safe_text preserve_lines=True) — негізгі түзету
    ✅ Әр өріс оқшауланған try/except — біреуі құласа, қалғаны жұмыс істейді
    ✅ LRU кэш (қайталама талдау жоқ)
    ✅ Әр кезеңнің уақыты өлшенеді
    ✅ Шығыс кілттері ескі nlp.py-мен 100% үйлесімді
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import threading
import time
from collections import OrderedDict
from typing import Any, Callable, Dict, List, Optional, Tuple
from .llm_extractor import extract_with_llm, needs_llm
from .candidates import ExtractionResult
from .classifier import classify_document, detect_domain
from .config import settings
from .embeddings import build_embedding_input, get_embedding
from .extractors import (
    detect_language,
    extract_abstract,
    extract_arxiv_id,
    extract_authors,
    extract_doi,
    extract_entities,
    extract_keywords,
    extract_references,
    extract_sections,
    extract_title,
    extract_year,
    generate_summary,
)
from .text_utils import flatten, nonempty_lines, safe_text

logger = logging.getLogger(__name__)

ML_VERSION = "server-5.0-nlp-package"

# ============================================================================
# LRU КЭШ
# ============================================================================
_cache: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
_cache_lock = threading.RLock()
_cache_hits = 0
_cache_misses = 0


def _cache_key(text: str, filename: Optional[str]) -> str:
    digest = hashlib.sha256()
    digest.update(ML_VERSION.encode("utf-8"))
    digest.update(b"\x00")
    digest.update((filename or "").encode("utf-8"))
    digest.update(b"\x00")
    digest.update(text.encode("utf-8", errors="replace"))
    return digest.hexdigest()


def _cache_get(key: str) -> Optional[Dict[str, Any]]:
    global _cache_hits, _cache_misses
    if not settings.ENABLE_ANALYSIS_CACHE:
        return None
    with _cache_lock:
        payload = _cache.get(key)
        if payload is None:
            _cache_misses += 1
            return None
        _cache.move_to_end(key)
        _cache_hits += 1
        return _clone(payload)


def _cache_put(key: str, payload: Dict[str, Any]) -> None:
    if not settings.ENABLE_ANALYSIS_CACHE:
        return
    with _cache_lock:
        _cache[key] = _clone(payload)
        _cache.move_to_end(key)
        while len(_cache) > settings.ANALYSIS_CACHE_SIZE:
            _cache.popitem(last=False)


def _clone(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Терең көшірме — кэш мутациядан қорғалған."""
    out: Dict[str, Any] = {}
    for key, value in payload.items():
        if isinstance(value, list):
            out[key] = [
                dict(item) if isinstance(item, dict) else item for item in value
            ]
        elif isinstance(value, dict):
            out[key] = dict(value)
        else:
            out[key] = value
    return out


def clear_cache() -> None:
    global _cache_hits, _cache_misses
    with _cache_lock:
        _cache.clear()
        _cache_hits = 0
        _cache_misses = 0


def cache_stats() -> Dict[str, Any]:
    with _cache_lock:
        total = _cache_hits + _cache_misses
        return {
            "enabled": settings.ENABLE_ANALYSIS_CACHE,
            "size": len(_cache),
            "capacity": settings.ANALYSIS_CACHE_SIZE,
            "hits": _cache_hits,
            "misses": _cache_misses,
            "hit_rate": round(_cache_hits / total, 3) if total else 0.0,
        }


# ============================================================================
# ОҚШАУЛАНҒАН ШАҚЫРУ
# ============================================================================
def _safe_call(
    name: str,
    fn: Callable[[], ExtractionResult],
    fallback: Any,
    timings: Dict[str, float],
    warnings: List[str],
) -> ExtractionResult:
    """
    Бір экстрактордың қатесі бүкіл талдауды құлатпайды.
    """
    started = time.perf_counter()
    try:
        result = fn()
        if not isinstance(result, ExtractionResult):
            raise TypeError(f"{name} ExtractionResult қайтармады")
        timings[name] = round((time.perf_counter() - started) * 1000, 2)
        for code in result.warnings:
            warnings.append(f"{name}:{code}")
        return result
    except Exception as exc:  # noqa: BLE001
        timings[name] = round((time.perf_counter() - started) * 1000, 2)
        warnings.append(f"{name}:failed")
        logger.error("❌ %s сәтсіз: %s", name, exc, exc_info=True)
        return ExtractionResult(value=fallback, confidence=0.0, method="error")


# ============================================================================
# БОС НӘТИЖЕ
# ============================================================================
def _empty_metadata(filename: Optional[str] = None) -> Dict[str, Any]:
    return {
        "filename": filename,
        "title": filename or "Unknown",
        "authors": [],
        "abstract": "",
        "keywords": [],
        "sections": [],
        "references": [],
        "num_references": 0,
        "doi": None,
        "language": "unknown",
        "year": None,
        "classification": {
            "label": "unknown",
            "confidence": 0.0,
            "scores": {},
            "model_used": "none",
        },
        "embedding": None,
        "entities": [],
        "summary": "",
        "domain": None,
        "status": "unknown",
        "ml_version": ML_VERSION,
        "_confidence": {},
        "_methods": {},
    }


# ============================================================================
# НЕГІЗГІ КОНВЕЙЕР
# ============================================================================
def analyze_document(
    text: str,
    filename: Optional[str] = None,
    file_metadata: Optional[Dict[str, Any]] = None,
    *,
    use_cache: bool = True,
    include_diagnostics: bool = False,
) -> Dict[str, Any]:
    """
    Құжаттың толық метадеректерін шығару.

    Args:
        text: құжат мәтіні
        filename: файл аты (тақырып fallback үшін)
        file_metadata: PDF/DOCX metadata (title, author, page_count)
        use_cache: кэшті қолдану
        include_diagnostics: True → қосымша өрістер (_warnings, _timings, arxiv_id)
                             Әдепкі False — ескі API-мен толық үйлесімді.
    """
    total_started = time.perf_counter()

    if not text or len(text.strip()) < settings.MIN_CLASSIFICATION_TEXT:
        logger.warning("⚠️ Талдау үшін мәтін тым қысқа (%s)", filename)
        return _empty_metadata(filename)

    key = _cache_key(text, filename)
    if use_cache:
        cached = _cache_get(key)
        if cached is not None:
            logger.debug("⚡ Кэштен қайтарылды: %s", filename)
            if not include_diagnostics:
                for extra in ("_warnings", "_timings", "arxiv_id", "processing_ms"):
                    cached.pop(extra, None)
            return cached

    logger.info("🔬 NLP талдау басталды: %s", filename or "<text>")

    timings: Dict[str, float] = {}
    warnings: List[str] = []

    # ── Құрылымды сақтайтын мәтін (НЕГІЗГІ ТҮЗЕТУ) ──
    structural = safe_text(text, settings.MAX_TEXT_LENGTH, preserve_lines=True)
    lines = structural.split("\n")
    flat = flatten(structural, settings.MAX_TEXT_LENGTH)

    if len(nonempty_lines(structural)) < 2:
        warnings.append("single_line_document")

    # ── 1. Тіл ──
    language_r = _safe_call(
        "language", lambda: detect_language(structural),
        settings.DEFAULT_LANGUAGE, timings, warnings,
    )
    language = str(language_r.value or settings.DEFAULT_LANGUAGE)

    # ── 2. Тақырып ──
    title_r = _safe_call(
        "title", lambda: extract_title(lines, filename, file_metadata),
        filename or "Untitled", timings, warnings,
    )
    title = str(title_r.value or filename or "Untitled")

    # ── 3. Авторлар ──
    authors_r = _safe_call(
        "authors",
        lambda: extract_authors(structural, lines, language, file_metadata),
        [], timings, warnings,
    )
    authors: List[str] = list(authors_r.value or [])

    # ── 4. Аңдатпа ──
    abstract_r = _safe_call(
        "abstract", lambda: extract_abstract(structural, title, language),
        "", timings, warnings,
    )
    abstract = str(abstract_r.value or "")

    # ── 3b. LLM толықтыруы (әлсіз өрістер болса ғана) ──
    if needs_llm(title_r.confidence, authors, abstract):
        llm_started = time.perf_counter()
        try:
            llm = extract_with_llm(structural)
            if llm.ok:
                if llm.title and title_r.confidence < 0.75:
                    title_r = ExtractionResult(llm.title, 0.86, "llm_grounded")
                    title = llm.title
                if llm.authors and not authors:
                    authors_r = ExtractionResult(llm.authors, 0.84, "llm_grounded")
                    authors = list(llm.authors)
                if llm.abstract and len(abstract) < 150:
                    abstract_r = ExtractionResult(llm.abstract, 0.85, "llm_grounded")
                    abstract = llm.abstract
                for field_name in llm.rejected_fields:
                    warnings.append(f"llm_rejected:{field_name}")
            elif llm.error not in ("disabled", "unavailable"):
                warnings.append(f"llm:{llm.error}")
        except Exception as exc:  # noqa: BLE001
            logger.warning("⚠️ LLM толықтыру сәтсіз: %s", exc)
            warnings.append("llm:failed")
        timings["llm"] = round((time.perf_counter() - llm_started) * 1000, 2)

    # ── 5. Кілт сөздер ──
    keywords_r = _safe_call(
        "keywords",
        lambda: extract_keywords(structural, language, abstract=abstract),
        [], timings, warnings,
    )
    keywords: List[str] = list(keywords_r.value or [])

    # ── 6. Құрылым ──
    sections_r = _safe_call(
        "sections", lambda: extract_sections(structural), [], timings, warnings
    )
    references_r = _safe_call(
        "references", lambda: extract_references(structural), [], timings, warnings
    )
    sections: List[Dict[str, Any]] = list(sections_r.value or [])
    references: List[str] = list(references_r.value or [])

    # ── 7. Идентификаторлар ──
    doi_r = _safe_call(
        "doi", lambda: extract_doi(structural), None, timings, warnings
    )
    arxiv_r = _safe_call(
        "arxiv", lambda: extract_arxiv_id(structural), None, timings, warnings
    )
    year_r = _safe_call(
        "year", lambda: extract_year(structural, arxiv_r.value),
        None, timings, warnings,
    )

    # ── 8. Нысандар ──
    entities_r = _safe_call(
        "entities", lambda: extract_entities(structural, language, authors),
        [], timings, warnings,
    )
    entities: List[Dict[str, Any]] = list(entities_r.value or [])

    # ── 9. Саммари ──
    summary_source = abstract if len(abstract) >= 200 else structural
    summary_r = _safe_call(
        "summary", lambda: generate_summary(summary_source, 3, language),
        "", timings, warnings,
    )
    summary = str(summary_r.value or "")

    # ── 10. Классификация ──
    classification_r = _safe_call(
        "classification",
        lambda: classify_document(
            title=title,
            abstract=abstract,
            keywords=keywords,
            full_text=flat,
            language=language,
        ),
        {"label": "unknown", "confidence": 0.0, "scores": {}, "model_used": "none"},
        timings, warnings,
    )
    classification: Dict[str, Any] = dict(classification_r.value or {})
    category = str(classification.get("label") or "unknown")

    # ── 11. Эмбеддинг ──
    embedding_input = build_embedding_input(title, abstract, keywords, structural)
    embedding_r = _safe_call(
        "embedding", lambda: get_embedding(embedding_input),
        None, timings, warnings,
    )

    # ── 12. Бағыт ──
    domain_started = time.perf_counter()
    try:
        domain = detect_domain(flat, category)
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ detect_domain сәтсіз: %s", exc)
        domain = None
        warnings.append("domain:failed")
    timings["domain"] = round((time.perf_counter() - domain_started) * 1000, 2)

    confidence_map = {
        "title": title_r.confidence,
        "authors": authors_r.confidence,
        "abstract": abstract_r.confidence,
        "keywords": keywords_r.confidence,
        "sections": sections_r.confidence,
        "references": references_r.confidence,
        "doi": doi_r.confidence,
        "year": year_r.confidence,
        "language": language_r.confidence,
        "entities": entities_r.confidence,
        "summary": summary_r.confidence,
        "classification": classification_r.confidence,
        "embedding": embedding_r.confidence,
    }
    methods_map = {
        "title": title_r.method,
        "authors": authors_r.method,
        "abstract": abstract_r.method,
        "keywords": keywords_r.method,
        "sections": sections_r.method,
        "references": references_r.method,
        "doi": doi_r.method,
        "year": year_r.method,
        "language": language_r.method,
        "entities": entities_r.method,
        "summary": summary_r.method,
        "classification": classification_r.method,
        "embedding": embedding_r.method,
    }

    metadata: Dict[str, Any] = {
        "filename": filename,
        "title": title,
        "authors": authors,
        "abstract": abstract,
        "keywords": keywords,
        "sections": sections,
        "references": references,
        "num_references": len(references),
        "doi": doi_r.value,
        "language": language,
        "year": year_r.value,
        "classification": classification,
        "embedding": embedding_r.value,
        "entities": entities,
        "summary": summary,
        "domain": domain,
        "status": "published",
        "ml_version": ML_VERSION,
        "_confidence": confidence_map,
        "_methods": methods_map,
    }

    elapsed_ms = round((time.perf_counter() - total_started) * 1000, 2)

    # Диагностика — тек сұралғанда (schema үйлесімділігі үшін)
    diagnostic_payload = {
        "arxiv_id": arxiv_r.value,
        "processing_ms": elapsed_ms,
        "_timings": dict(timings),
        "_warnings": sorted(set(warnings)),
    }
    cache_payload = dict(metadata)
    cache_payload.update(diagnostic_payload)
    if use_cache:
        _cache_put(key, cache_payload)

    if include_diagnostics:
        metadata.update(diagnostic_payload)

    logger.info(
        "✅ Талдау аяқталды (%.1f мс): %s | %s | %d refs | %d kw | lang=%s",
        elapsed_ms, title[:50], category, len(references), len(keywords), language,
    )
    if warnings:
        logger.info("⚠️ Ескертулер: %s", ", ".join(sorted(set(warnings))[:8]))

    return metadata


async def analyze_document_async(
    text: str,
    filename: Optional[str] = None,
    file_metadata: Optional[Dict[str, Any]] = None,
    *,
    use_cache: bool = True,
    include_diagnostics: bool = False,
) -> Dict[str, Any]:
    """Async обёртка — FastAPI event loop-ты бұғаттамайды."""
    return await asyncio.to_thread(
        analyze_document,
        text,
        filename,
        file_metadata,
        use_cache=use_cache,
        include_diagnostics=include_diagnostics,
    )


__all__ = [
    "analyze_document",
    "analyze_document_async",
    "clear_cache",
    "cache_stats",
    "ML_VERSION",
]