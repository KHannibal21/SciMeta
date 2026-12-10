#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta NLP — LLM арқылы метадеректерді шығару
==============================================

Жергілікті Ollama моделі (Qwen2.5-3B / Qwen3-4B) арқылы тақырып,
авторлар және аңдатпаны шығару.

МАҢЫЗДЫ ҚАУІПСІЗДІК:
    LLM нәтижесі МІНДЕТТІ түрде бастапқы мәтінмен тексеріледі
    (grounding verification). Мәтінде жоқ автор/тақырып қабылданбайды.
    DOI және жыл LLM-нен ЕШҚАШАН алынбайды — олар галлюцинацияға бейім.

Орнату:
    winget install Ollama.Ollama
    ollama pull qwen2.5:3b-instruct
    set SCIMETA_LLM_ENABLED=1
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


# ============================================================================
# КОНФИГУРАЦИЯ (env арқылы, config.py өзгертуді қажет етпейді)
# ============================================================================
def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


LLM_ENABLED = _env_bool("SCIMETA_LLM_ENABLED", False)
LLM_BASE_URL = os.getenv("SCIMETA_LLM_URL", "http://127.0.0.1:11434").rstrip("/")
LLM_MODEL = os.getenv("SCIMETA_LLM_MODEL", "qwen2.5:3b-instruct")
LLM_TIMEOUT = _env_float("SCIMETA_LLM_TIMEOUT", 90.0)
LLM_NUM_CTX = _env_int("SCIMETA_LLM_NUM_CTX", 4096)
LLM_TEMPERATURE = _env_float("SCIMETA_LLM_TEMPERATURE", 0.0)
LLM_MAX_INPUT_CHARS = _env_int("SCIMETA_LLM_INPUT_CHARS", 6000)

# Grounding шектері
GROUND_TITLE_MIN_COVERAGE = 0.88
GROUND_ABSTRACT_MIN_COVERAGE = 0.90
GROUND_AUTHOR_MIN_RATIO = 0.82

# Триггерлер: қашан LLM шақырамыз
TITLE_CONFIDENCE_TRIGGER = 0.75
ABSTRACT_MIN_LENGTH_TRIGGER = 150


# ============================================================================
# НӘТИЖЕ
# ============================================================================
@dataclass
class LLMExtraction:
    title: Optional[str] = None
    authors: List[str] = None
    abstract: Optional[str] = None
    language: Optional[str] = None
    grounded_fields: List[str] = None
    rejected_fields: List[str] = None
    model: str = ""
    duration_ms: float = 0.0
    error: Optional[str] = None

    def __post_init__(self) -> None:
        if self.authors is None:
            self.authors = []
        if self.grounded_fields is None:
            self.grounded_fields = []
        if self.rejected_fields is None:
            self.rejected_fields = []

    @property
    def ok(self) -> bool:
        return self.error is None and bool(self.grounded_fields)


# ============================================================================
# ҚОЛЖЕТІМДІЛІК (lazy probe, кэштелген)
# ============================================================================
_available: Optional[bool] = None
_probe_lock = threading.Lock()
_last_probe_at: float = 0.0
_PROBE_TTL = 60.0


def is_available(force: bool = False) -> bool:
    global _available, _last_probe_at
    if not LLM_ENABLED:
        return False
    now = time.monotonic()
    with _probe_lock:
        if not force and _available is not None and now - _last_probe_at < _PROBE_TTL:
            return _available
        _last_probe_at = now
        try:
            request = urllib.request.Request(f"{LLM_BASE_URL}/api/tags", method="GET")
            with urllib.request.urlopen(request, timeout=5.0) as response:
                payload = json.loads(response.read().decode("utf-8"))
            names = {m.get("name", "") for m in payload.get("models", [])}
            _available = any(
                n == LLM_MODEL or n.split(":")[0] == LLM_MODEL.split(":")[0]
                for n in names
            )
            if not _available:
                logger.warning(
                    "⚠️ Ollama қосулы, бірақ '%s' моделі жоқ. "
                    "Орнату: ollama pull %s", LLM_MODEL, LLM_MODEL
                )
        except Exception as exc:  # noqa: BLE001
            logger.info("ℹ️ Ollama қолжетімсіз (%s) — LLM өткізіледі", exc)
            _available = False
        return _available


# ============================================================================
# GROUNDING — галлюцинацияға қарсы негізгі қорғаныс
# ============================================================================
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").casefold()
    text = text.replace("\u00ad", "")
    return " ".join(_WORD_RE.findall(text))


def _tokens(text: str) -> List[str]:
    return _WORD_RE.findall(_norm(text))


def _coverage(candidate: str, source_norm: str, source_tokens: set) -> float:
    """Кандидат сөздерінің қаншасы дереккөзде бар."""
    tokens = _tokens(candidate)
    if not tokens:
        return 0.0
    if _norm(candidate) in source_norm:
        return 1.0
    present = sum(1 for t in tokens if t in source_tokens)
    return present / len(tokens)


def _ground_title(candidate: str, source_norm: str, source_tokens: set) -> bool:
    if not candidate or len(candidate) < 10:
        return False
    return _coverage(candidate, source_norm, source_tokens) >= GROUND_TITLE_MIN_COVERAGE


def _ground_abstract(candidate: str, source_norm: str, source_tokens: set) -> bool:
    if not candidate or len(candidate) < 100:
        return False
    return _coverage(candidate, source_norm, source_tokens) >= GROUND_ABSTRACT_MIN_COVERAGE


def _ground_author(candidate: str, source_norm: str, source_tokens: set) -> bool:
    """
    Автор мәтінде болуы керек. Толық сәйкестік немесе
    фамилия + инициал/аты комбинациясы.
    """
    if not candidate:
        return False
    tokens = _tokens(candidate)
    if len(tokens) < 2:
        return False

    if _norm(candidate) in source_norm:
        return True

    # Фамилия міндетті түрде мәтінде болуы керек
    surname_candidates = [t for t in tokens if len(t) > 2]
    if not surname_candidates:
        return False
    if not any(s in source_tokens for s in surname_candidates):
        return False

    # Толық сөздердің кемінде біреуі + инициалдар сәйкес болуы
    full_words = [t for t in tokens if len(t) > 2]
    initials = [t for t in tokens if len(t) == 1]
    full_present = sum(1 for w in full_words if w in source_tokens)
    if full_present == len(full_words):
        return True

    # Fuzzy: ең жақын тереземен салыстыру
    normalized = _norm(candidate)
    window = len(normalized)
    best = 0.0
    step = max(1, window // 2)
    for start in range(0, max(1, len(source_norm) - window + 1), step):
        chunk = source_norm[start : start + window + 4]
        ratio = SequenceMatcher(None, normalized, chunk).ratio()
        if ratio > best:
            best = ratio
        if best >= GROUND_AUTHOR_MIN_RATIO:
            return True
    return best >= GROUND_AUTHOR_MIN_RATIO and bool(initials)


# ============================================================================
# ПРОМПТ
# ============================================================================
_SYSTEM_PROMPT = """You extract bibliographic metadata from scientific papers.

RULES — follow strictly:
1. Copy text VERBATIM from the document. Never invent, translate, or paraphrase.
2. If a field is not present in the document, use null (or [] for authors).
3. authors: only real people. NOT institutions, NOT affiliations, NOT emails.
   Format each as "Given Family" (e.g. "John Smith", "A. Ivanov").
4. title: the paper title only. Not journal name, not "Abstract", not a heading.
5. abstract: the abstract paragraph verbatim. If absent, use null.
6. language: ISO code of the document text — "en", "ru", or "kk".

Output ONLY this JSON object, no prose, no markdown fences:
{"title": string|null, "authors": string[], "abstract": string|null, "language": string|null}
"""


def _build_payload(text: str) -> Dict[str, Any]:
    snippet = text[:LLM_MAX_INPUT_CHARS]
    return {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": f"DOCUMENT:\n{snippet}\n\nJSON:"},
        ],
        "format": "json",
        "stream": False,
        "options": {
            "temperature": LLM_TEMPERATURE,
            "num_ctx": LLM_NUM_CTX,
            "num_predict": 700,
            "top_p": 0.9,
        },
    }


def _parse_json(raw: str) -> Optional[Dict[str, Any]]:
    """Модель кейде markdown fence қосады — тазалаймыз."""
    cleaned = (raw or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        try:
            parsed = json.loads(cleaned[start : end + 1])
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
    return None


# ============================================================================
# НЕГІЗГІ ШАҚЫРУ
# ============================================================================
def extract_with_llm(text: str) -> LLMExtraction:
    """
    LLM арқылы метадеректерді шығару + grounding тексеруі.
    LLM өшірулі/қолжетімсіз болса — error қайтарады (pipeline елемейді).
    """
    result = LLMExtraction(model=LLM_MODEL)

    if not LLM_ENABLED:
        result.error = "disabled"
        return result
    if not is_available():
        result.error = "unavailable"
        return result
    if not text or len(text.strip()) < 100:
        result.error = "text_too_short"
        return result

    started = time.perf_counter()
    payload = _build_payload(text)
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        f"{LLM_BASE_URL}/api/chat",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=LLM_TIMEOUT) as response:
            envelope = json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        result.error = f"connection: {exc}"
        result.duration_ms = round((time.perf_counter() - started) * 1000, 1)
        return result
    except (TimeoutError, json.JSONDecodeError, OSError) as exc:
        result.error = f"request: {exc}"
        result.duration_ms = round((time.perf_counter() - started) * 1000, 1)
        return result

    content = (envelope.get("message") or {}).get("content", "")
    parsed = _parse_json(content)
    if parsed is None:
        result.error = "invalid_json"
        result.duration_ms = round((time.perf_counter() - started) * 1000, 1)
        logger.warning("⚠️ LLM JSON қайтармады: %.120s", content)
        return result

    # ── GROUNDING ──
    source_norm = _norm(text)
    source_tokens = set(_tokens(text))

    raw_title = parsed.get("title")
    if isinstance(raw_title, str) and raw_title.strip():
        candidate = " ".join(raw_title.split())[:500]
        if _ground_title(candidate, source_norm, source_tokens):
            result.title = candidate
            result.grounded_fields.append("title")
        else:
            result.rejected_fields.append("title")

    raw_authors = parsed.get("authors")
    if isinstance(raw_authors, list):
        accepted: List[str] = []
        for item in raw_authors[:20]:
            if not isinstance(item, str):
                continue
            candidate = " ".join(item.split())[:80]
            if _ground_author(candidate, source_norm, source_tokens):
                accepted.append(candidate)
            else:
                result.rejected_fields.append(f"author:{candidate[:30]}")
        if accepted:
            result.authors = accepted
            result.grounded_fields.append("authors")

    raw_abstract = parsed.get("abstract")
    if isinstance(raw_abstract, str) and raw_abstract.strip():
        candidate = " ".join(raw_abstract.split())[:4000]
        if _ground_abstract(candidate, source_norm, source_tokens):
            result.abstract = candidate
            result.grounded_fields.append("abstract")
        else:
            result.rejected_fields.append("abstract")

    raw_language = parsed.get("language")
    if isinstance(raw_language, str):
        code = raw_language.strip().lower()[:2]
        if code in ("en", "ru", "kk"):
            result.language = code
            result.grounded_fields.append("language")

    result.duration_ms = round((time.perf_counter() - started) * 1000, 1)
    logger.info(
        "🤖 LLM (%s): қабылданды=%s, қабылданбады=%s, %.0f мс",
        LLM_MODEL, result.grounded_fields, result.rejected_fields, result.duration_ms,
    )
    return result


def needs_llm(
    title_confidence: float,
    authors: List[str],
    abstract: str,
) -> bool:
    """LLM шақыру қажет пе — әлсіз өрістер бар ма."""
    if not LLM_ENABLED:
        return False
    if title_confidence < TITLE_CONFIDENCE_TRIGGER:
        return True
    if not authors:
        return True
    if len(abstract or "") < ABSTRACT_MIN_LENGTH_TRIGGER:
        return True
    return False


def llm_status() -> Dict[str, Any]:
    """Диагностика (/ml/status)."""
    return {
        "enabled": LLM_ENABLED,
        "available": is_available() if LLM_ENABLED else False,
        "model": LLM_MODEL,
        "endpoint": LLM_BASE_URL,
        "timeout_s": LLM_TIMEOUT,
        "grounding": {
            "title_min_coverage": GROUND_TITLE_MIN_COVERAGE,
            "abstract_min_coverage": GROUND_ABSTRACT_MIN_COVERAGE,
            "author_min_ratio": GROUND_AUTHOR_MIN_RATIO,
        },
        "triggers": {
            "title_confidence_below": TITLE_CONFIDENCE_TRIGGER,
            "authors_empty": True,
            "abstract_shorter_than": ABSTRACT_MIN_LENGTH_TRIGGER,
        },
    }


__all__ = [
    "LLMExtraction",
    "extract_with_llm",
    "needs_llm",
    "is_available",
    "llm_status",
    "LLM_ENABLED",
    "LLM_MODEL",
]