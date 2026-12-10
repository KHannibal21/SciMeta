#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta NLP Package — v5.0
==========================

Құрылымы:
    config.py      — баптаулар, тіл ресурстары, лексикондар
    text_utils.py  — мәтін нормализациясы (құрылымды сақтайды)
    candidates.py  — ExtractionResult / MetadataCandidate
    patterns.py    — компиляцияланған regex
    registry.py    — thread-safe модель реестрі
    extractors/    — тақырып, авторлар, аңдатпа, кілт сөздер, құрылым, әдебиеттер
    classifier.py  — тілге сай BERT → TF-IDF → лексикон каскады
    embeddings.py  — мультилингва эмбеддингтер
    pipeline.py    — analyze_document оркестрациясы + кэш
    exporters.py   — XML / BibTeX / Dublin Core / RIS / JSON

Кері үйлесімділік:
    Ескі `from app.nlp import analyze_document, models, ensure_models, ...`
    өзгеріссіз жұмыс істейді. Ескі `app/nlp.py` файлын ЖОЮ керек.
"""

from __future__ import annotations

__version__ = "5.0.0"

# ── Типтер ──
from .candidates import (
    ExtractionResult,
    MetadataCandidate,
    calibrate,
    merge_results,
    pick_best,
    result_from_candidates,
)

# ── Конфигурация ──
from .config import (
    DEFAULT_LABELS,
    DOMAIN_MAP,
    NLPSettings,
    settings,
    stop_words_for,
)

# ── Модель реестрі ──
from .registry import ModelRegistry, ensure_models, models

# ── Мәтін утилиталары ──
from .text_utils import (
    clean_latex,
    flatten,
    normalize_unicode,
    normalize_whitespace,
    prepare_text,
    safe_text,
    split_paragraphs,
    split_sentences,
    truncate_at_word,
)

# ── Экстракторлар ──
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
    reference_section_start,
)

# ── ML ядросы ──
from .classifier import available_classifiers, classify_document, detect_domain
from .embeddings import (
    build_embedding_input,
    embedding_info,
    get_embedding,
    get_embeddings_batch,
    get_query_embedding,
)

# ── Конвейер ──
from .pipeline import (
    ML_VERSION,
    analyze_document,
    analyze_document_async,
    cache_stats,
    clear_cache,
)

# ── Экспорт ──
from .exporters import (
    export_as_bibtex,
    export_as_dublin_core,
    export_as_ris,
    export_as_xml,
    export_metadata,
    supported_formats,
)


def nlp_status() -> dict:
    """
    Толық NLP диагностикасы — /health және /ml/status үшін.
    """
    return {
        "version": __version__,
        "ml_version": ML_VERSION,
        "models": models.status(),
        "classifier": available_classifiers(),
        "embedding": embedding_info(),
        "cache": cache_stats(),
        "export_formats": supported_formats(),
        "settings": {
            "device": models.device,
            "max_text_length": settings.MAX_TEXT_LENGTH,
            "classifier_max_tokens": settings.CLASSIFIER_MAX_TOKENS,
            "embedder_model": settings.EMBEDDER_MODEL,
            "supported_languages": sorted(settings.SUPPORTED_LANGUAGES),
        },
    }


__all__ = [
    # Ескі API (өзгеріссіз)
    "ModelRegistry", "models", "ensure_models",
    "ExtractionResult", "MetadataCandidate",
    "analyze_document",
    "extract_title", "extract_authors", "extract_abstract",
    "extract_keywords", "extract_sections", "extract_references",
    "extract_doi", "extract_year", "detect_language",
    "extract_entities", "generate_summary",
    "classify_document", "get_embedding", "detect_domain",
    "export_as_xml", "export_as_bibtex", "export_as_dublin_core",
    # Жаңа қосымшалар
    "analyze_document_async", "clear_cache", "cache_stats",
    "extract_arxiv_id", "reference_section_start",
    "get_query_embedding", "get_embeddings_batch", "build_embedding_input",
    "export_as_ris", "export_metadata", "supported_formats",
    "available_classifiers", "embedding_info", "nlp_status",
    "settings", "NLPSettings", "DEFAULT_LABELS", "DOMAIN_MAP", "stop_words_for",
    "safe_text", "flatten", "prepare_text", "clean_latex",
    "normalize_unicode", "normalize_whitespace", "truncate_at_word",
    "split_sentences", "split_paragraphs",
    "pick_best", "result_from_candidates", "merge_results", "calibrate",
    "ML_VERSION", "__version__",
]