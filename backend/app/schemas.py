from __future__ import annotations

import logging
import math
import re
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

logger = logging.getLogger(__name__)

# ============================================================================
# БАЗАЛЫҚ СХЕМАЛАР
# ============================================================================
class ExtractedEntity(BaseModel):
    text: str = Field(..., min_length=1, max_length=100)
    type: str = Field(..., min_length=1)
    score: Optional[float] = Field(None, ge=0.0, le=1.0)

    model_config = ConfigDict(
        json_schema_extra={"example": {"text": "Stanford University", "type": "ORG", "score": 0.95}}
    )

class Section(BaseModel):
    number: Optional[str] = None
    title: str = Field(..., min_length=1, max_length=200)
    content: Optional[str] = Field(None, max_length=5000)
    level: Optional[int] = Field(None, ge=1, le=10)

    model_config = ConfigDict(
        json_schema_extra={"example": {"number": "1.1", "title": "Кіріспе", "content": "...", "level": 2}}
    )

class Classification(BaseModel):
    label: str = Field(..., min_length=1)
    confidence: Optional[float] = Field(None, ge=0.0, le=1.0)
    scores: Optional[Dict[str, float]] = None
    model_used: Optional[Literal["bert", "tfidf", "none"]] = None
    user_corrected: Optional[bool] = None

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "label": "Physics",
                "confidence": 0.92,
                "scores": {"Physics": 0.92, "Computer Science": 0.05},
                "model_used": "bert",
            }
        }
    )

class FieldConfidence(BaseModel):
    title: Optional[float] = Field(None, ge=0.0, le=1.0)
    authors: Optional[float] = Field(None, ge=0.0, le=1.0)
    abstract: Optional[float] = Field(None, ge=0.0, le=1.0)
    keywords: Optional[float] = Field(None, ge=0.0, le=1.0)
    sections: Optional[float] = Field(None, ge=0.0, le=1.0)
    references: Optional[float] = Field(None, ge=0.0, le=1.0)
    doi: Optional[float] = Field(None, ge=0.0, le=1.0)
    year: Optional[float] = Field(None, ge=0.0, le=1.0)
    language: Optional[float] = Field(None, ge=0.0, le=1.0)
    classification: Optional[float] = Field(None, ge=0.0, le=1.0)
    embedding: Optional[float] = Field(None, ge=0.0, le=1.0)

class FieldMethods(BaseModel):
    title: Optional[str] = None
    authors: Optional[str] = None
    abstract: Optional[str] = None
    keywords: Optional[str] = None
    sections: Optional[str] = None
    references: Optional[str] = None

# ============================================================================
# НЕГІЗГІ СХЕМА
# ============================================================================
class PublicationMetadata(BaseModel):
    filename: Optional[str] = Field(None, max_length=500)
    title: Optional[str] = Field(None, max_length=1000)
    authors: List[str] = Field(default_factory=list)
    abstract: Optional[str] = Field(None, max_length=5000)
    keywords: List[str] = Field(default_factory=list)
    sections: List[Section] = Field(default_factory=list)
    references: List[str] = Field(default_factory=list)
    num_references: int = Field(0, ge=0, le=1000)
    doi: Optional[str] = Field(None, max_length=200)
    language: Optional[str] = Field("en", max_length=10)
    year: Optional[int] = Field(None, ge=1900, le=2100)
    classification: Optional[Classification] = None
    embedding: Optional[List[float]] = None
    entities: List[ExtractedEntity] = Field(default_factory=list)
    summary: Optional[str] = Field(None, max_length=2000)
    domain: Optional[str] = Field(None, max_length=200)
    status: Optional[Literal["published", "preprint", "draft", "unknown", "retracted"]] = "unknown"
    journal: Optional[str] = Field(None, max_length=500)
    ml_version: str = Field("server-4.0-senior")

    confidence_scores: Optional[FieldConfidence] = Field(None, alias="_confidence")
    extraction_methods: Optional[FieldMethods] = Field(None, alias="_methods")

    # ------------------------------------------------------------------------
    # ВАЛИДАТОРЛАР
    # ------------------------------------------------------------------------
    @field_validator("authors", mode="before")
    @classmethod
    def validate_authors(cls, v: Any) -> List[str]:
        if v is None:
            return []
        if isinstance(v, str):
            if any(sep in v for sep in (",", ";")):
                return [a.strip() for a in re.split(r"[,;]+", v) if a.strip()]
            return [v.strip()] if v.strip() else []
        if isinstance(v, list):
            return [str(a).strip() for a in v if isinstance(a, (str, int, float)) and str(a).strip()]
        return []

    @field_validator("keywords", mode="before")
    @classmethod
    def validate_keywords(cls, v: Any) -> List[str]:
        if v is None:
            return []
        if isinstance(v, str):
            return [k.strip() for k in re.split(r"[,;]+", v) if k.strip()]
        if isinstance(v, list):
            return [str(k).strip() for k in v if isinstance(k, (str, int, float)) and str(k).strip()]
        return []

    @field_validator("references", mode="before")
    @classmethod
    def validate_references(cls, v: Any) -> List[str]:
        if v is None:
            return []
        if isinstance(v, list):
            return [str(r).strip() for r in v if isinstance(r, (str, int, float)) and str(r).strip()]
        return []

    @field_validator("sections", mode="before")
    @classmethod
    def validate_sections(cls, v: Any) -> List[Any]:
        if v is None:
            return []
        if isinstance(v, list):
            result = []
            for s in v:
                if isinstance(s, dict) and s.get("title"):
                    if s.get("content") is not None:
                        s["content"] = str(s["content"])[:5000]
                    result.append(s)
            return result
        return []

    @field_validator("entities", mode="before")
    @classmethod
    def validate_entities(cls, v: Any) -> List[Any]:
        if v is None:
            return []
        if isinstance(v, list):
            result = []
            for e in v:
                if isinstance(e, dict) and e.get("text") and e.get("type"):
                    e["text"] = str(e["text"])[:100]
                    result.append(e)
            return result
        return []

    @field_validator("embedding", mode="before")
    @classmethod
    def validate_embedding(cls, v: Any) -> Optional[List[float]]:
        if v is None:
            return None
        if not isinstance(v, list):
            return None
        if len(v) == 0:
            return None
        if len(v) > 2000:
            logger.warning(f"Эмбеддинг үлкен ({len(v)} өлшем), кесіледі")
            v = v[:2000]
        cleaned = []
        for x in v:
            if not isinstance(x, (int, float)):
                continue
            try:
                if math.isnan(x) or math.isinf(x):
                    continue
            except (TypeError, ValueError):
                continue
            cleaned.append(float(x))
        return cleaned if cleaned else None

    @field_validator("doi", mode="before")
    @classmethod
    def validate_doi(cls, v: Any) -> Optional[str]:
        if not v:
            return None
        v_str = str(v).strip()
        if not v_str:
            return None
        idx = v_str.find("10.")
        return v_str[idx:] if idx != -1 else None

    @field_validator("classification", mode="before")
    @classmethod
    def validate_classification(cls, v: Any) -> Optional[Any]:
        if v is None:
            return None
        if isinstance(v, dict) and v.get("label"):
            return v
        return None

    @field_validator("year", mode="before")
    @classmethod
    def validate_year(cls, v: Any) -> Optional[int]:
        if v is None:
            return None
        if isinstance(v, bool):
            return None
        if isinstance(v, int):
            return v if 1900 <= v <= 2100 else None
        if isinstance(v, str):
            try:
                year_int = int(float(v.strip()))
                return year_int if 1900 <= year_int <= 2100 else None
            except (ValueError, AttributeError):
                return None
        if isinstance(v, float):
            year_int = int(v)
            return year_int if 1900 <= year_int <= 2100 else None
        return None

    @field_validator("num_references", mode="before")
    @classmethod
    def validate_num_references(cls, v: Any) -> int:
        if v is None:
            return 0
        try:
            n = int(v)
            return max(0, min(n, 1000))   # безопасно обрезаем до 0..1000
        except (TypeError, ValueError):
            return 0

    model_config = ConfigDict(
        populate_by_name=True,
        extra="ignore",
        json_schema_extra={
            "example": {
                "filename": "paper.pdf",
                "title": "Quantum Entanglement in Many-Body Systems",
                "authors": ["Yujin Kim", "John Smith"],
                "abstract": "This paper presents a comprehensive study...",
                "keywords": ["quantum physics", "entanglement", "many-body"],
                "year": 2024,
                "language": "en",
                "classification": {"label": "Physics", "confidence": 0.92, "model_used": "bert"},
                "_confidence": {"title": 0.87, "authors": 0.90, "abstract": 0.95},
                "_methods": {"title": "scoring:line_4_score_0.87", "authors": "pattern_matching:all_caps"},
            }
        },
    )

# ============================================================================
# API RESPONSE СХЕМАЛАРЫ
# ============================================================================
class PublicationOut(BaseModel):
    id: int = Field(...)
    filename: str = Field(...)
    metadata: PublicationMetadata = Field(...)

    model_config = ConfigDict(from_attributes=True)

class UploadResponse(BaseModel):
    id: int = Field(...)
    filename: str = Field(...)
    metadata: PublicationMetadata = Field(...)

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "id": 1,
                "filename": "abc123_paper.pdf",
                "metadata": {
                    "title": "Deep Learning for NLP",
                    "authors": ["John Smith"],
                    "classification": {"label": "Computer Science", "confidence": 0.87},
                },
            }
        }
    )

class SearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=500)
    limit: int = Field(15, ge=1, le=100)

class SearchResult(BaseModel):
    serverId: int = Field(...)
    similarity: float = Field(..., ge=0.0, le=1.0)
    title: Optional[str] = None

class SearchResponse(BaseModel):
    results: List[SearchResult] = Field(default_factory=list)

class FeedbackRequest(BaseModel):
    publication_id: int = Field(..., gt=0)
    corrected_label: str = Field(..., min_length=1, max_length=100)

class FeedbackResponse(BaseModel):
    success: bool = Field(...)
    feedback_id: int = Field(...)
    message: str = Field(...)

class TrainRequest(BaseModel):
    use_feedback: bool = Field(True)
    epochs: int = Field(2, ge=1, le=10)
    additional_csv: Optional[str] = None

class TrainResponse(BaseModel):
    success: bool = Field(...)
    samples: int = Field(0, ge=0)
    metrics: Optional[Dict[str, Any]] = None
    message: str = Field(...)

class ModelStatus(BaseModel):
    loaded: bool = Field(...)
    model_path: Optional[str] = None
    exists: Optional[bool] = None
    available: Optional[bool] = None
    model: Optional[str] = None

class MLStatusResponse(BaseModel):
    bert_classifier: ModelStatus = Field(...)
    keybert: ModelStatus = Field(...)
    spacy: ModelStatus = Field(...)
    embedder: ModelStatus = Field(...)
    fallback_tfidf: ModelStatus = Field(...)

class HealthResponse(BaseModel):
    status: Literal["ok", "error"] = Field(...)
    version: str = Field(...)
    models: Dict[str, bool] = Field(default_factory=dict)

class StatisticsResponse(BaseModel):
    total_publications: int = Field(0, ge=0)
    with_embeddings: int = Field(0, ge=0)
    feedback_count: int = Field(0, ge=0)
    recent_30d: int = Field(0, ge=0)
    avg_per_day: float = Field(0.0, ge=0.0)

class ExportFormat:
    JSON: str = "json"
    XML: str = "xml"
    BIBTEX: str = "bibtex"
    DUBLIN: str = "dublin"

# ============================================================================
# КӨМЕКШІ ФУНКЦИЯЛАР
# ============================================================================
def create_empty_metadata(filename: Optional[str] = None) -> PublicationMetadata:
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
            label="unknown",
            confidence=0.0,
            scores={},
            model_used="none",
        ),
        embedding=None,
        entities=[],
        summary=None,
        domain=None,
        status="unknown",
        ml_version="server-4.0-senior",
    )

def validate_metadata_dict(data: Dict[str, Any]) -> PublicationMetadata:
    if not isinstance(data, dict):
        logger.warning("Метадеректер валидациясы сәтсіз: dict емес")
        return create_empty_metadata()
    try:
        return PublicationMetadata.model_validate(data)
    except Exception as e:
        logger.warning(f"Метадеректер валидациясы сәтсіз: {e}")
        return create_empty_metadata(data.get("filename"))

def metadata_to_dict(metadata: PublicationMetadata, by_alias: bool = True) -> Dict[str, Any]:
    return metadata.model_dump(by_alias=by_alias, exclude_none=False)

__all__ = [
    "ExtractedEntity", "Section", "Classification",
    "FieldConfidence", "FieldMethods", "PublicationMetadata",
    "PublicationOut", "UploadResponse",
    "SearchRequest", "SearchResult", "SearchResponse",
    "FeedbackRequest", "FeedbackResponse", "TrainRequest", "TrainResponse",
    "ModelStatus", "MLStatusResponse", "HealthResponse", "StatisticsResponse",
    "ExportFormat",
    "create_empty_metadata", "validate_metadata_dict", "metadata_to_dict",
]