#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta NLP — кандидаттар мен нәтиже типтері
===========================================
Барлық экстракторлар бірыңғай ExtractionResult қайтарады,
сондықтан pipeline әр өрістің сенімділігі мен әдісін бақылай алады.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)


@dataclass
class MetadataCandidate:
    """Бір өрістің бір нұсқасы (мысалы, тақырыптың бір жолы)."""
    value: Any
    confidence: float
    source: str
    weight: float = 1.0

    def __post_init__(self) -> None:
        try:
            self.confidence = max(0.0, min(1.0, float(self.confidence)))
        except (TypeError, ValueError):
            self.confidence = 0.0
        try:
            self.weight = max(0.0, float(self.weight))
        except (TypeError, ValueError):
            self.weight = 1.0

    @property
    def score(self) -> float:
        return self.confidence * self.weight

    def summary(self, limit: int = 160) -> str:
        try:
            text = str(self.value)
        except Exception:
            return "<unserializable>"
        return text if len(text) <= limit else text[:limit] + "…"


@dataclass
class ExtractionResult:
    """Экстрактор нәтижесі — барлық модульдер үшін ортақ контракт."""
    value: Any
    confidence: float
    method: str
    alternatives: List[MetadataCandidate] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        try:
            self.confidence = max(0.0, min(1.0, float(self.confidence)))
        except (TypeError, ValueError):
            self.confidence = 0.0

    @property
    def found(self) -> bool:
        """Мән бар ма (бос тізім/жол/None емес)."""
        if self.value is None:
            return False
        if isinstance(self.value, (str, list, tuple, dict, set)):
            return len(self.value) > 0
        return True

    @property
    def reliable(self) -> bool:
        return self.found and self.confidence >= 0.6

    def warn(self, code: str) -> None:
        if code not in self.warnings:
            self.warnings.append(code)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "value": self.value,
            "confidence": round(self.confidence, 4),
            "method": self.method,
            "warnings": list(self.warnings),
        }

    @classmethod
    def empty(cls, method: str = "none") -> "ExtractionResult":
        return cls(value=None, confidence=0.0, method=method)


# ============================================================================
# ТАҢДАУ ЛОГИКАСЫ
# ============================================================================
def pick_best(candidates: Sequence[MetadataCandidate]) -> Tuple[Any, float, str]:
    """Ең жоғары score-ы бар кандидатты қайтару."""
    if not candidates:
        return None, 0.0, "none"
    best = max(candidates, key=lambda c: c.score)
    return best.value, best.confidence, best.source


def best_candidate(candidates: Sequence[MetadataCandidate]) -> Optional[MetadataCandidate]:
    if not candidates:
        return None
    return max(candidates, key=lambda c: c.score)


def result_from_candidates(
    candidates: Sequence[MetadataCandidate],
    method_prefix: str = "scoring",
    fallback: Any = None,
    fallback_method: str = "none",
    keep_alternatives: int = 5,
) -> ExtractionResult:
    """Кандидаттардан ExtractionResult құрастыру."""
    if not candidates:
        return ExtractionResult(value=fallback, confidence=0.0, method=fallback_method)
    ranked = sorted(candidates, key=lambda c: c.score, reverse=True)
    best = ranked[0]
    return ExtractionResult(
        value=best.value,
        confidence=best.confidence,
        method=f"{method_prefix}:{best.source}",
        alternatives=ranked[1 : keep_alternatives + 1],
    )


def log_candidates(name: str, candidates: Sequence[MetadataCandidate], limit: int = 8) -> None:
    """Кандидаттарды DEBUG деңгейінде логтау (өндірісте INFO спам жоқ)."""
    if not candidates:
        logger.debug("🔎 %s: кандидаттар жоқ", name)
        return
    if not logger.isEnabledFor(logging.DEBUG):
        return
    logger.debug("🔎 %s: %d кандидат", name, len(candidates))
    for cand in sorted(candidates, key=lambda c: c.score, reverse=True)[:limit]:
        logger.debug(
            "   • src=%s conf=%.2f w=%.2f val=%s",
            cand.source, cand.confidence, cand.weight, cand.summary(),
        )


def merge_results(
    primary: ExtractionResult,
    secondary: ExtractionResult,
    min_confidence: float = 0.5,
) -> ExtractionResult:
    """
    Бірінші нәтиже нашар болса — екіншісін қолдану.
    Metadata fallback логикасы үшін.
    """
    if primary.reliable or primary.confidence >= min_confidence:
        return primary
    if secondary.found and secondary.confidence > primary.confidence:
        return secondary
    return primary


def calibrate(confidence: float, evidence: int, max_evidence: int = 3) -> float:
    """
    Дәлелдер санына қарай сенімділікті калибрлеу.
    Бір ғана әлсіз дәлел → төмен сенімділік.
    """
    if evidence <= 0:
        return 0.0
    factor = min(1.0, evidence / max(1, max_evidence))
    return round(max(0.0, min(1.0, confidence * (0.6 + 0.4 * factor))), 4)


__all__ = [
    "MetadataCandidate", "ExtractionResult",
    "pick_best", "best_candidate", "result_from_candidates",
    "log_candidates", "merge_results", "calibrate",
]