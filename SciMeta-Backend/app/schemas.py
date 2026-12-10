#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import logging
import math
import re
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Tuple

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

logger = logging.getLogger(__name__)

# ============================================================================
# ТҰРАҚТЫЛАР (басқа модульдермен үйлесімді)
# ============================================================================
MAX_EMBEDDING_DIM = 4096        # database.py MAX_EMBEDDING_DIM
MAX_AUTHORS = 50
MAX_KEYWORDS = 40
MAX_REFERENCES = 1000
MAX_SECTIONS = 100
MAX_ENTITIES = 200

MAX_AUTHOR_LEN = 200
MAX_KEYWORD_LEN = 80
MAX_REFERENCE_LEN = 2000
MAX_SECTION_TITLE_LEN = 200
MAX_SECTION_CONTENT_LEN = 5000
MAX_ENTITY_TEXT_LEN = 100

ML_VERSION = "server-5.0-nlp-package"

# classifier.py қайтаратын модель көздері
MODEL_SOURCES = frozenset({"bert", "tfidf", "lexicon", "none"})
_MODEL_ALIASES = {
    "scibert": "bert",
    "xlm-roberta": "bert",
    "xlmr": "bert",
    "transformer": "bert",
    "tf-idf": "tfidf",
    "tfidf_fallback": "tfidf",
    "logistic": "tfidf",
    "lexicon_fallback": "lexicon",
    "heuristic": "lexicon",
    "rules": "lexicon",
    "": "none",
}

DOI_RE = re.compile(r"(10\.\d{4,9}/[^\s\"'<>)\]}]+)")
DOI_TRAILING = ").,;:]>\"'"

_NUMERIC_ONLY_RE = re.compile(r"^[\d\W_]+$", re.UNICODE)
_SPLIT_RE = re.compile(r"[,;\n]+")

_LANG_ALIASES = {
    "eng": "en", "en-us": "en", "en-gb": "en",
    "rus": "ru", "ru-ru": "ru",
    "kaz": "kk", "kz": "kk", "kk-kz": "kk", "ky": "kk",
    "uk": "ru", "be": "ru",
}

_YEAR_MIN, _YEAR_MAX = 1900, 2100


# ============================================================================
# БАЗАЛЫҚ КОНФИГУРАЦИЯ
# ============================================================================
class _Base(BaseModel):
    """Ортақ конфигурация: бос орындар қырқылады, белгісіз өрістер еленбейді."""

    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="ignore",
        populate_by_name=True,
        validate_assignment=False,
    )


# ============================================================================
# КӨМЕКШІ ФУНКЦИЯЛАР
# ============================================================================
def _safe_float(value: Any) -> Optional[float]:
    """NaN/Inf/Overflow қауіпсіз түрлендіру."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if math.isnan(result) or math.isinf(result):
        return None
    return result


def _clamp01(value: Any) -> Optional[float]:
    result = _safe_float(value)
    if result is None:
        return None
    return max(0.0, min(1.0, result))


def _as_sequence(value: Any) -> Optional[Sequence[Any]]:
    """list / tuple / set / numpy array → sequence."""
    if value is None:
        return None
    if isinstance(value, (list, tuple, set, frozenset)):
        return list(value)
    if hasattr(value, "tolist"):
        try:
            converted = value.tolist()
            return converted if isinstance(converted, (list, tuple)) else None
        except Exception:  # noqa: BLE001
            return None
    return None


def _clean_str_list(
    value: Any,
    *,
    max_items: int,
    max_len: int,
    reject_numeric: bool = False,
    split_strings: bool = True,
) -> List[str]:
    """
    Жолдар тізімін тазалау: strip, дедупликация, шектеу.
    Вход мутацияланбайды.
    """
    if value is None:
        return []

    raw: List[Any]
    if isinstance(value, str):
        raw = _SPLIT_RE.split(value) if split_strings else [value]
    else:
        seq = _as_sequence(value)
        if seq is None:
            return []
        raw = list(seq)

    out: List[str] = []
    seen: set[str] = set()
    for item in raw:
        if item is None or isinstance(item, (dict, list, tuple, set, bool)):
            continue
        if not isinstance(item, (str, int, float)):
            continue
        text = str(item).strip()
        if not text:
            continue
        if reject_numeric and _NUMERIC_ONLY_RE.match(text):
            continue
        if len(text) > max_len:
            text = text[:max_len].rstrip()
        key = text.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) >= max_items:
            break
    return out


def _normalize_model_source(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in MODEL_SOURCES:
        return text
    if text in _MODEL_ALIASES:
        return _MODEL_ALIASES[text]
    # Белгісіз көз — "none" емес, мәтінді сақтаймыз (болашақ модельдер үшін)
    return text[:40] if text else "none"


# ============================================================================
# БАЗАЛЫҚ СХЕМАЛАР
# ============================================================================
class ExtractedEntity(_Base):
    text: str = Field(..., min_length=1, max_length=MAX_ENTITY_TEXT_LEN)
    type: str = Field(..., min_length=1, max_length=40)
    score: Optional[float] = Field(None, ge=0.0, le=1.0)

    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="ignore",
        json_schema_extra={
            "example": {"text": "Stanford University", "type": "ORG", "score": 0.95}
        },
    )


class Section(_Base):
    number: Optional[str] = Field(None, max_length=20)
    title: str = Field(..., min_length=1, max_length=MAX_SECTION_TITLE_LEN)
    content: Optional[str] = Field(None, max_length=MAX_SECTION_CONTENT_LEN)
    level: Optional[int] = Field(None, ge=1, le=10)

    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="ignore",
        json_schema_extra={
            "example": {"number": "1.1", "title": "Кіріспе", "content": "...", "level": 2}
        },
    )


class Classification(_Base):
    label: str = Field(..., min_length=1, max_length=120)
    confidence: Optional[float] = Field(None, ge=0.0, le=1.0)
    scores: Optional[Dict[str, float]] = None
    model_used: Optional[str] = Field(
        None,
        max_length=40,
        description="Модель көзі: bert | tfidf | lexicon | none",
    )
    user_corrected: Optional[bool] = None

    @field_validator("confidence", mode="before")
    @classmethod
    def _v_confidence(cls, v: Any) -> Optional[float]:
        return _clamp01(v)

    @field_validator("scores", mode="before")
    @classmethod
    def _v_scores(cls, v: Any) -> Optional[Dict[str, float]]:
        if not isinstance(v, dict):
            return None
        out: Dict[str, float] = {}
        for key, value in v.items():
            clamped = _clamp01(value)
            if clamped is not None:
                out[str(key)[:120]] = round(clamped, 4)
        return out or None

    @field_validator("model_used", mode="before")
    @classmethod
    def _v_model(cls, v: Any) -> Optional[str]:
        return _normalize_model_source(v)

    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="ignore",
        json_schema_extra={
            "example": {
                "label": "Physics",
                "confidence": 0.92,
                "scores": {"Physics": 0.92, "Computer Science": 0.05},
                "model_used": "bert",
                "user_corrected": False,
            }
        },
    )


class FieldConfidence(_Base):
    """Pipeline-дің 13 өрісі — толық сәйкестік."""

    title: Optional[float] = Field(None, ge=0.0, le=1.0)
    authors: Optional[float] = Field(None, ge=0.0, le=1.0)
    abstract: Optional[float] = Field(None, ge=0.0, le=1.0)
    keywords: Optional[float] = Field(None, ge=0.0, le=1.0)
    sections: Optional[float] = Field(None, ge=0.0, le=1.0)
    references: Optional[float] = Field(None, ge=0.0, le=1.0)
    doi: Optional[float] = Field(None, ge=0.0, le=1.0)
    year: Optional[float] = Field(None, ge=0.0, le=1.0)
    language: Optional[float] = Field(None, ge=0.0, le=1.0)
    entities: Optional[float] = Field(None, ge=0.0, le=1.0)
    summary: Optional[float] = Field(None, ge=0.0, le=1.0)
    classification: Optional[float] = Field(None, ge=0.0, le=1.0)
    embedding: Optional[float] = Field(None, ge=0.0, le=1.0)

    @field_validator("*", mode="before")
    @classmethod
    def _v_all(cls, v: Any) -> Optional[float]:
        return _clamp01(v)


class FieldMethods(_Base):
    """Pipeline-дің 13 әдісі — толық сәйкестік."""

    title: Optional[str] = Field(None, max_length=120)
    authors: Optional[str] = Field(None, max_length=120)
    abstract: Optional[str] = Field(None, max_length=120)
    keywords: Optional[str] = Field(None, max_length=120)
    sections: Optional[str] = Field(None, max_length=120)
    references: Optional[str] = Field(None, max_length=120)
    doi: Optional[str] = Field(None, max_length=120)
    year: Optional[str] = Field(None, max_length=120)
    language: Optional[str] = Field(None, max_length=120)
    entities: Optional[str] = Field(None, max_length=120)
    summary: Optional[str] = Field(None, max_length=120)
    classification: Optional[str] = Field(None, max_length=120)
    embedding: Optional[str] = Field(None, max_length=120)


# ============================================================================
# AUTH
# ============================================================================
class RegisterRequest(_Base):
    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=8, max_length=128)
    display_name: Optional[str] = Field(None, max_length=120)


class LoginRequest(_Base):
    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)


class ChangePasswordRequest(_Base):
    old_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class UserOut(_Base):
    id: int
    email: str
    display_name: Optional[str] = None
    created_at: str = ""


class AuthResponse(_Base):
    token: str
    expires_at: str
    user: UserOut


class LogoutResponse(_Base):
    success: bool
    message: str = ""

# ============================================================================
# НЕГІЗГІ СХЕМА
# ============================================================================
class PublicationMetadata(_Base):
    filename: Optional[str] = Field(None, max_length=500)
    title: Optional[str] = Field(None, max_length=1000)
    authors: List[str] = Field(default_factory=list)
    abstract: Optional[str] = Field(None, max_length=5000)
    keywords: List[str] = Field(default_factory=list)
    sections: List[Section] = Field(default_factory=list)
    references: List[str] = Field(default_factory=list)
    num_references: int = Field(0, ge=0, le=MAX_REFERENCES)
    doi: Optional[str] = Field(None, max_length=200)
    language: Optional[str] = Field("en", max_length=10)
    year: Optional[int] = Field(None, ge=_YEAR_MIN, le=_YEAR_MAX)
    classification: Optional[Classification] = None
    embedding: Optional[List[float]] = None
    entities: List[ExtractedEntity] = Field(default_factory=list)
    summary: Optional[str] = Field(None, max_length=2000)
    domain: Optional[str] = Field(None, max_length=200)
    status: Optional[str] = Field("unknown", max_length=20)
    journal: Optional[str] = Field(None, max_length=500)
    ml_version: str = Field(ML_VERSION, max_length=60)

    # Қосымша (pipeline include_diagnostics=True болса)
    arxiv_id: Optional[str] = Field(None, max_length=40)

    confidence_scores: Optional[FieldConfidence] = Field(None, alias="_confidence")
    extraction_methods: Optional[FieldMethods] = Field(None, alias="_methods")

    # ------------------------------------------------------------------
    # ВАЛИДАТОРЛАР (вход мутацияланбайды)
    # ------------------------------------------------------------------
    @field_validator("authors", mode="before")
    @classmethod
    def validate_authors(cls, v: Any) -> List[str]:
        return _clean_str_list(
            v, max_items=MAX_AUTHORS, max_len=MAX_AUTHOR_LEN, reject_numeric=True
        )

    @field_validator("keywords", mode="before")
    @classmethod
    def validate_keywords(cls, v: Any) -> List[str]:
        return _clean_str_list(
            v, max_items=MAX_KEYWORDS, max_len=MAX_KEYWORD_LEN, reject_numeric=True
        )

    @field_validator("references", mode="before")
    @classmethod
    def validate_references(cls, v: Any) -> List[str]:
        return _clean_str_list(
            v,
            max_items=MAX_REFERENCES,
            max_len=MAX_REFERENCE_LEN,
            split_strings=False,
        )

    @field_validator("sections", mode="before")
    @classmethod
    def validate_sections(cls, v: Any) -> List[Dict[str, Any]]:
        seq = _as_sequence(v)
        if seq is None:
            return []
        out: List[Dict[str, Any]] = []
        for item in seq:
            if isinstance(item, Section):
                out.append(item.model_dump())
                continue
            if not isinstance(item, dict):
                continue
            title = item.get("title")
            if not title or not str(title).strip():
                continue
            # КӨШІРМЕ — түпнұсқа dict өзгермейді
            cleaned: Dict[str, Any] = {
                "title": str(title).strip()[:MAX_SECTION_TITLE_LEN],
            }
            number = item.get("number")
            if number is not None and str(number).strip():
                cleaned["number"] = str(number).strip()[:20]
            content = item.get("content")
            if content is not None:
                cleaned["content"] = str(content)[:MAX_SECTION_CONTENT_LEN]
            level = item.get("level")
            try:
                level_int = int(level) if level is not None else None
            except (TypeError, ValueError):
                level_int = None
            if level_int is not None:
                cleaned["level"] = max(1, min(10, level_int))
            out.append(cleaned)
            if len(out) >= MAX_SECTIONS:
                break
        return out

    @field_validator("entities", mode="before")
    @classmethod
    def validate_entities(cls, v: Any) -> List[Dict[str, Any]]:
        seq = _as_sequence(v)
        if seq is None:
            return []
        out: List[Dict[str, Any]] = []
        seen: set[Tuple[str, str]] = set()
        for item in seq:
            if isinstance(item, ExtractedEntity):
                item = item.model_dump()
            if not isinstance(item, dict):
                continue
            text = item.get("text")
            etype = item.get("type")
            if not text or not etype:
                continue
            text_str = str(text).strip()[:MAX_ENTITY_TEXT_LEN]
            type_str = str(etype).strip()[:40]
            if not text_str or not type_str:
                continue
            key = (text_str.casefold(), type_str.casefold())
            if key in seen:
                continue
            seen.add(key)
            # КӨШІРМЕ + score clamp (бір бүлінген score бүкіл схеманы құлатпайды)
            out.append({
                "text": text_str,
                "type": type_str,
                "score": _clamp01(item.get("score")),
            })
            if len(out) >= MAX_ENTITIES:
                break
        return out

    @field_validator("embedding", mode="before")
    @classmethod
    def validate_embedding(cls, v: Any) -> Optional[List[float]]:
        seq = _as_sequence(v)
        if not seq:
            return None
        if len(seq) > MAX_EMBEDDING_DIM:
            # КЕСУГЕ БОЛМАЙДЫ — семантика бұзылады. database.py да қабылдамайды.
            logger.warning(
                "⚠️ Эмбеддинг өлшемі %d > %d — қабылданбады (кесілмейді)",
                len(seq), MAX_EMBEDDING_DIM,
            )
            return None
        cleaned: List[float] = []
        for item in seq:
            number = _safe_float(item)
            if number is None:
                continue
            cleaned.append(number)
        if not cleaned:
            return None
        if len(cleaned) != len(seq):
            logger.warning(
                "⚠️ Эмбеддингте %d жарамсыз мән алынып тасталды",
                len(seq) - len(cleaned),
            )
            return None  # Өлшем өзгерсе — вектор жарамсыз
        return cleaned

    @field_validator("doi", mode="before")
    @classmethod
    def validate_doi(cls, v: Any) -> Optional[str]:
        if not v:
            return None
        text = str(v).strip()
        if not text:
            return None
        match = DOI_RE.search(text)
        if not match:
            return None
        doi = match.group(1).rstrip(DOI_TRAILING)
        return doi[:200] if doi else None

    @field_validator("arxiv_id", mode="before")
    @classmethod
    def validate_arxiv(cls, v: Any) -> Optional[str]:
        if not v:
            return None
        text = str(v).strip().rstrip(DOI_TRAILING)
        if not text:
            return None
        if re.fullmatch(r"\d{4}\.\d{4,5}(v\d+)?", text):
            return text
        if re.fullmatch(r"[a-z-]+(\.[A-Z]{2})?/\d{7}(v\d+)?", text):
            return text
        return None

    @field_validator("classification", mode="before")
    @classmethod
    def validate_classification(cls, v: Any) -> Optional[Any]:
        if v is None:
            return None
        if isinstance(v, Classification):
            return v
        if isinstance(v, str):
            label = v.strip()
            return {"label": label, "model_used": "none"} if label else None
        if isinstance(v, dict):
            label = v.get("label")
            if label and str(label).strip():
                return v
            return None
        return None

    @field_validator("year", mode="before")
    @classmethod
    def validate_year(cls, v: Any) -> Optional[int]:
        if v is None or isinstance(v, bool):
            return None
        number = _safe_float(v)   # NaN / Inf / str / overflow — бәрі қауіпсіз
        if number is None:
            return None
        year = int(number)
        return year if _YEAR_MIN <= year <= _YEAR_MAX else None

    @field_validator("num_references", mode="before")
    @classmethod
    def validate_num_references(cls, v: Any) -> int:
        number = _safe_float(v)
        if number is None:
            return 0
        return max(0, min(int(number), MAX_REFERENCES))

    @field_validator("language", mode="before")
    @classmethod
    def validate_language(cls, v: Any) -> Optional[str]:
        if not v:
            return "en"
        text = str(v).strip().lower()
        if not text:
            return "en"
        text = _LANG_ALIASES.get(text, text)
        return text[:10]

    @field_validator("status", mode="before")
    @classmethod
    def validate_status(cls, v: Any) -> str:
        allowed = {"published", "preprint", "draft", "unknown", "retracted"}
        if not v:
            return "unknown"
        text = str(v).strip().lower()
        return text if text in allowed else "unknown"

    @field_validator("confidence_scores", mode="before")
    @classmethod
    def validate_confidence_scores(cls, v: Any) -> Optional[Any]:
        return v if isinstance(v, (dict, FieldConfidence)) else None

    @field_validator("extraction_methods", mode="before")
    @classmethod
    def validate_extraction_methods(cls, v: Any) -> Optional[Any]:
        return v if isinstance(v, (dict, FieldMethods)) else None

    # ------------------------------------------------------------------
    # МОДЕЛЬ ДЕҢГЕЙІНДЕГІ ТЕКСЕРУ
    # ------------------------------------------------------------------
    @model_validator(mode="after")
    def _sync_counters(self) -> "PublicationMetadata":
        # references бар, бірақ санауыш 0 болса — толтыру
        if self.num_references == 0 and self.references:
            self.num_references = min(len(self.references), MAX_REFERENCES)
        # classification жоқ болса — бейтарап толтыру (клиент null күтпейді)
        if self.classification is None:
            self.classification = Classification(
                label="unknown", confidence=0.0, scores={}, model_used="none"
            )
        return self

    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="ignore",
        populate_by_name=True,
        json_schema_extra={
            "example": {
                "filename": "paper.pdf",
                "title": "Quantum Entanglement in Many-Body Systems",
                "authors": ["Yujin Kim", "John Smith"],
                "abstract": "This paper presents a comprehensive study...",
                "keywords": ["quantum physics", "entanglement", "many-body"],
                "year": 2024,
                "language": "en",
                "classification": {
                    "label": "Physics", "confidence": 0.92, "model_used": "bert"
                },
                "_confidence": {"title": 0.87, "authors": 0.90, "entities": 0.84},
                "_methods": {"title": "scoring:line_4", "classification": "bert"},
            }
        },
    )


# ============================================================================
# API RESPONSE СХЕМАЛАРЫ
# ============================================================================
class PublicationOut(_Base):
    """GET /metadata/{id} — толық жазба."""

    id: int = Field(..., gt=0)
    filename: str = Field(..., max_length=500)
    metadata: PublicationMetadata

    model_config = ConfigDict(from_attributes=True, extra="ignore")


class PublicationListItemOut(_Base):
    """
    GET /publications тізімінің элементі.
    database.list_publications() контрактісімен ДӘЛМЕ-ДӘЛ сәйкес.
    Android PublicationListItemDto осыны күтеді.
    """

    id: int = Field(..., gt=0)
    serverId: int = Field(..., gt=0)
    filename: str = Field(..., max_length=500)
    title: Optional[str] = Field(None, max_length=1000)
    metadata: PublicationMetadata
    createdAt: str = ""
    updatedAt: str = ""
    deleted: bool = False

    model_config = ConfigDict(from_attributes=True, extra="ignore")


class UploadResponse(_Base):
    id: int = Field(..., gt=0)
    filename: str = Field(..., max_length=500)
    metadata: PublicationMetadata

    model_config = ConfigDict(
        extra="ignore",
        json_schema_extra={
            "example": {
                "id": 1,
                "filename": "abc123_paper.pdf",
                "metadata": {
                    "title": "Deep Learning for NLP",
                    "authors": ["John Smith"],
                    "classification": {
                        "label": "Computer Science",
                        "confidence": 0.87,
                        "model_used": "bert",
                    },
                },
            }
        },
    )


class DeleteResponse(_Base):
    success: bool
    deleted: Optional[int] = None
    hard: bool = False
    message: str = ""


class BackupResponse(_Base):
    success: bool
    backup_path: Optional[str] = None
    message: str = ""


class ErrorResponse(_Base):
    detail: str
    code: Optional[str] = None


# ============================================================================
# ІЗДЕУ
# ============================================================================
class SearchRequest(_Base):
    query: str = Field(..., min_length=2, max_length=500)
    limit: int = Field(15, ge=1, le=100)
    threshold: float = Field(0.0, ge=-1.0, le=1.0)


class SearchResult(_Base):
    serverId: int = Field(..., gt=0)
    id: Optional[int] = Field(None, gt=0)
    # Косинус ұқсастығы ТЕРІС болуы мүмкін
    similarity: float = Field(..., ge=-1.0, le=1.0)
    title: Optional[str] = Field(None, max_length=1000)
    metadata: Optional[PublicationMetadata] = None


class SearchResponse(_Base):
    results: List[SearchResult] = Field(default_factory=list)


# ============================================================================
# КЕРІ БАЙЛАНЫС / ОҚЫТУ
# ============================================================================
class FeedbackRequest(_Base):
    publication_id: int = Field(..., gt=0)
    corrected_label: str = Field(..., min_length=1, max_length=100)

    @field_validator("corrected_label")
    @classmethod
    def _v_label(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("corrected_label бос болмауы керек")
        return cleaned


class FeedbackResponse(_Base):
    success: bool
    feedback_id: int = Field(..., ge=0)
    message: str = ""


class FeedbackItemOut(_Base):
    id: int
    publication_id: int
    original_label: Optional[str] = None
    corrected_label: str
    text_snippet: Optional[str] = None
    created_at: str = ""


class TrainRequest(_Base):
    use_feedback: bool = True
    epochs: int = Field(2, ge=1, le=10)
    additional_csv: Optional[str] = Field(None, max_length=500)

    @field_validator("additional_csv")
    @classmethod
    def _v_csv(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return None
        text = v.strip()
        if not text:
            return None
        # Path traversal / абсолютті жол қаупі
        if ".." in text or text.startswith(("/", "\\")) or ":" in text:
            raise ValueError("additional_csv: тек салыстырмалы, қауіпсіз жол рұқсат")
        if not text.lower().endswith(".csv"):
            raise ValueError("additional_csv: .csv файлы болуы керек")
        return text


class TrainResponse(_Base):
    success: bool
    samples: int = Field(0, ge=0)
    metrics: Optional[Dict[str, Any]] = None
    message: str = ""


# ============================================================================
# МОДЕЛЬ КҮЙІ / ДЕНСАУЛЫҚ / СТАТИСТИКА
# ============================================================================
class ModelStatus(_Base):
    loaded: bool
    model_path: Optional[str] = None
    exists: Optional[bool] = None
    available: Optional[bool] = None
    model: Optional[str] = None
    # registry.status() қосымша өрістері
    dim: Optional[int] = None
    max_tokens: Optional[int] = None
    labels: Optional[List[str]] = None
    shared_embedder: Optional[bool] = None
    by_language: Optional[Dict[str, bool]] = None


class MLStatusResponse(_Base):
    device: Optional[str] = None
    bert_classifier: ModelStatus
    keybert: ModelStatus
    spacy: ModelStatus
    embedder: ModelStatus
    fallback_tfidf: ModelStatus


class HealthResponse(_Base):
    status: str = Field(..., pattern="^(ok|error|degraded)$")
    version: str
    models: Dict[str, bool] = Field(default_factory=dict)


class StatisticsResponse(_Base):
    total_publications: int = Field(0, ge=0)
    with_embeddings: int = Field(0, ge=0)
    feedback_count: int = Field(0, ge=0)
    recent_30d: int = Field(0, ge=0)
    avg_per_day: float = Field(0.0, ge=0.0)


# ============================================================================
# ЭКСПОРТ ФОРМАТТАРЫ
# ============================================================================
class ExportFormat(str, Enum):
    """exporters.py қабылдайтын форматтармен үйлесімді."""

    JSON = "json"
    XML = "xml"
    BIBTEX = "bibtex"
    DUBLIN = "dublin_core"
    DC = "dc"
    RIS = "ris"

    def __str__(self) -> str:
        return self.value


# Кері үйлесімділік: ескі код "dublin" жолын қолдануы мүмкін
_EXPORT_ALIASES = {
    "dublin": "dublin_core",
    "dublin-core": "dublin_core",
    "bib": "bibtex",
    "tex": "bibtex",
}


def normalize_export_format(fmt: Optional[str]) -> str:
    """Формат атауын exporters.py кілтіне келтіру."""
    text = (fmt or "json").strip().lower()
    return _EXPORT_ALIASES.get(text, text)


# ============================================================================
# КӨМЕКШІ ФУНКЦИЯЛАР
# ============================================================================
def create_empty_metadata(filename: Optional[str] = None) -> PublicationMetadata:
    """Бос, бірақ ВАЛИДТЫ метадеректер (клиент null күтпейді)."""
    return PublicationMetadata(
        filename=filename,
        title=filename or "Unknown",
        authors=[],
        abstract=None,
        keywords=[],
        sections=[],
        references=[],
        num_references=0,
        doi=None,
        language="unknown",
        year=None,
        classification=Classification(
            label="unknown", confidence=0.0, scores={}, model_used="none"
        ),
        embedding=None,
        entities=[],
        summary=None,
        domain=None,
        status="unknown",
        ml_version=ML_VERSION,
    )


def _recover_metadata(
    data: Dict[str, Any], error: ValidationError
) -> Optional[PublicationMetadata]:
    """
    Ішінара қалпына келтіру: бүлінген өрістерді алып тастап, қайта тексеру.
    Бір бүлінген entity бүкіл мақаланы жоймауы керек.
    """
    broken: set[str] = set()
    for err in error.errors():
        loc = err.get("loc") or ()
        if loc:
            broken.add(str(loc[0]))
    if not broken:
        return None

    salvaged = {k: v for k, v in data.items() if k not in broken}
    try:
        recovered = PublicationMetadata.model_validate(salvaged)
        logger.warning(
            "⚠️ Метадеректер ішінара қалпына келтірілді. Алынып тасталды: %s",
            ", ".join(sorted(broken)),
        )
        return recovered
    except ValidationError as second:
        logger.error("❌ Қалпына келтіру сәтсіз: %s", second)
        return None


def validate_metadata_dict(
    data: Dict[str, Any], *, strict: bool = False
) -> PublicationMetadata:
    """
    Dict → PublicationMetadata.

    strict=True  → ValidationError көтереді
    strict=False → ішінара қалпына келтіру, содан кейін бос метадеректер
    """
    if not isinstance(data, dict):
        logger.warning("⚠️ Метадеректер dict емес: %s", type(data).__name__)
        if strict:
            raise TypeError("Метадеректер dict болуы керек")
        return create_empty_metadata()

    try:
        return PublicationMetadata.model_validate(data)
    except ValidationError as exc:
        if strict:
            raise
        logger.warning("⚠️ Метадеректер валидациясы сәтсіз (%d қате)", len(exc.errors()))
        recovered = _recover_metadata(data, exc)
        if recovered is not None:
            return recovered
        return create_empty_metadata(data.get("filename"))


def metadata_to_dict(
    metadata: PublicationMetadata,
    by_alias: bool = True,
    *,
    exclude_none: bool = False,
) -> Dict[str, Any]:
    """
    PublicationMetadata → dict.
    by_alias=True → `_confidence` / `_methods` кілттері (Android күтеді).
    """
    return metadata.model_dump(by_alias=by_alias, exclude_none=exclude_none)


__all__ = [
    # Базалық
    "ExtractedEntity", "Section", "Classification",
    "FieldConfidence", "FieldMethods", "PublicationMetadata",
    # API
    "PublicationOut", "PublicationListItemOut", "UploadResponse",
    "DeleteResponse", "BackupResponse", "ErrorResponse",
    "SearchRequest", "SearchResult", "SearchResponse",
    "FeedbackRequest", "FeedbackResponse", "FeedbackItemOut",
    "TrainRequest", "TrainResponse",
    "ModelStatus", "MLStatusResponse", "HealthResponse", "StatisticsResponse",
    "ExportFormat", "normalize_export_format",
    # Көмекші
    "create_empty_metadata", "validate_metadata_dict", "metadata_to_dict",
    # Тұрақтылар
    "MAX_EMBEDDING_DIM", "ML_VERSION", "MODEL_SOURCES",
    # Auth
    "RegisterRequest", "LoginRequest", "ChangePasswordRequest",
    "UserOut", "AuthResponse", "LogoutResponse",
]