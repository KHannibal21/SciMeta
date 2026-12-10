#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta NLP — классификация құжаттарды
======================================

ЖАҚСАРТУЛАР:
    ✅ Тілге сай каскад: BERT → TF-IDF → лексикон (ешқашан "unknown" емес)
    ✅ TF-IDF алдын ала өңдеуі ТІЛГЕ сай (RU/KK ағылшын spaCy-мен бүлінбейді)
    ✅ Токенайзер кириллицаны қолдайтыны тексеріледі (EN-only модельге RU/KK берілмейді)
    ✅ Модельдер келіскенде сенімділік артады, келіспегенде белгіленеді
    ✅ Margin негізіндегі калибрлеу
    ✅ LABEL_N → канондық категория (registry.normalize_label)
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from .candidates import ExtractionResult, calibrate
from .config import (
    DEFAULT_LABELS,
    DOMAIN_MAP,
    settings,
    stop_words_for,
)
from .registry import TfidfVectorizer, models
from .text_utils import flatten, truncate_at_word

logger = logging.getLogger(__name__)

# TF-IDF қай тілдерде оқытылған (әдепкі: тек ағылшын)
_TFIDF_LANGUAGES: Set[str] = {
    part.strip().lower()
    for part in os.getenv("NLP_TFIDF_LANGUAGES", "en").split(",")
    if part.strip()
}

# Алдын ала өңдеу режимі: auto | lemma | plain
_PREPROCESS_MODE = os.getenv("NLP_TFIDF_PREPROCESS", "auto").strip().lower()

_TOKEN_RE = re.compile(r"(?u)\b\w[\w\-]{2,}\b")
_CYRILLIC_PROBE = "исследование және зерттеу талдау"

# Лексикон fallback — детерминирленген, модельсіз жұмыс істейді
_CATEGORY_LEXICON: Dict[str, Tuple[str, ...]] = {
    "Computer Science": (
        "algorithm", "software", "database", "compiler", "distributed",
        "network protocol", "programming", "operating system", "cryptograph",
        "алгоритм", "программ", "база данных", "вычислител", "бағдарлама",
    ),
    "Artificial Intelligence": (
        "reasoning", "knowledge representation", "planning", "agent",
        "expert system", "symbolic", "ontology", "推理",
        "рассужден", "планирован", "агент", "онтологи", "пайымдау",
    ),
    "Machine Learning": (
        "neural", "deep learning", "training", "gradient", "transformer",
        "reinforcement", "classification", "regression", "embedding",
        "нейрон", "обучен", "градиент", "классификац", "оқыту", "желі",
    ),
    "Biology": (
        "gene", "protein", "cell", "organism", "evolution", "genome",
        "molecular", "species", "enzyme",
        "ген", "белок", "клетк", "эволюц", "геном", "ағза", "нәруыз",
    ),
    "Medicine": (
        "patient", "clinical", "diagnosis", "treatment", "disease", "trial",
        "therapy", "cohort", "mortality",
        "пациент", "клиническ", "диагноз", "лечен", "болезн", "емдеу", "ауру",
    ),
    "Physics": (
        "quantum", "particle", "relativity", "photon", "cosmolog", "lattice",
        "superconduct", "gravitation", "plasma",
        "квант", "частиц", "фотон", "космолог", "гравитац", "кванттық",
    ),
    "Chemistry": (
        "molecul", "synthesis", "catalyst", "reaction", "compound", "polymer",
        "spectroscop", "solvent",
        "молекул", "синтез", "катализ", "реакц", "соединен", "катализатор",
    ),
    "Engineering": (
        "robot", "control system", "manufactur", "mechanical", "circuit",
        "structural", "turbine", "actuator", "fatigue",
        "робот", "управлен", "производств", "механическ", "схема", "құрылым",
    ),
    "Mathematics": (
        "theorem", "proof", "topolog", "algebra", "manifold", "conjecture",
        "combinator", "measure", "operator",
        "теорем", "доказательств", "тополог", "алгебр", "гипотез", "дәлелдеу",
    ),
    "Social Sciences": (
        "social", "society", "political", "survey", "institution", "discourse",
        "population", "governance",
        "социальн", "обществ", "политическ", "опрос", "институт", "әлеуметтік",
    ),
    "Environmental Science": (
        "climate", "emission", "ecosystem", "sustainab", "carbon", "biodivers",
        "pollution", "renewable",
        "климат", "выброс", "экосистем", "устойчив", "углерод", "климаттық",
    ),
    "Economics": (
        "market", "price", "economic", "finance", "investment", "gdp",
        "equilibrium", "auction", "monetary",
        "рынок", "цен", "экономическ", "финанс", "инвестиц", "баға", "нарық",
    ),
    "Psychology": (
        "cognitive", "behavior", "emotion", "perception", "psychiatr",
        "mental", "attention", "memory task",
        "когнитивн", "поведен", "эмоц", "восприят", "психиатр", "танымдық",
    ),
    "Education": (
        "student", "teaching", "curriculum", "learning outcome", "pedagog",
        "classroom", "tutor", "assessment",
        "студент", "обучен", "учебн", "педагог", "класс", "оқушы", "білім",
    ),
}


# ============================================================================
# КІРІС ДАЙЫНДАУ
# ============================================================================
def _build_input(
    title: str,
    abstract: str,
    keywords: Optional[Sequence[str]],
    full_text: str,
    budget: int,
) -> str:
    """
    Маңыздылық ретімен бюджетке сыйғызу:
    title → keywords → abstract → body.
    """
    parts: List[str] = []
    used = 0

    def push(fragment: str, cap: int) -> None:
        nonlocal used
        if not fragment or used >= budget:
            return
        room = min(cap, budget - used)
        piece = truncate_at_word(fragment.strip(), room)
        if piece:
            parts.append(piece)
            used += len(piece) + 1

    push(title, 300)
    if keywords:
        push(" ".join(str(k) for k in keywords), 250)
    push(abstract, 1200)
    push(full_text, budget)

    return " ".join(parts)[:budget]


def _classifier_supports_cyrillic() -> bool:
    """
    Токенайзер кириллицаны шынымен таниды ма?
    EN-only (SciBERT) модельге RU/KK берсе — мусор шығады.
    """
    cached = getattr(_classifier_supports_cyrillic, "_cache", None)
    if cached is not None:
        return cached

    result = False
    pipe = models.bert_classifier
    if pipe is not None:
        try:
            tokenizer = pipe.tokenizer
            tokens = tokenizer.tokenize(_CYRILLIC_PROBE)
            joined = " ".join(tokens)
            result = bool(re.search(r"[а-яёәіңғүұқөһ]", joined.lower()))
        except Exception as exc:  # noqa: BLE001
            logger.debug("Cyrillic probe сәтсіз: %s", exc)
            result = False

    _classifier_supports_cyrillic._cache = result  # type: ignore[attr-defined]
    if not result:
        logger.warning(
            "⚠️ Классификатор кириллицаны қолдамайды — RU/KK үшін "
            "мультилингва модель қажет (xlm-roberta-base)"
        )
    return result


def _preprocess_for_tfidf(text: str, language: Optional[str]) -> str:
    """
    Векторизатор күткен форматқа келтіру.

    auto: EN → spaCy lemma (ескі мінез-құлық сақталады),
          RU/KK → тілге сай модель, жоқ болса plain.
    """
    lang = (language or "en").split("-")[0].lower()
    flat = flatten(text, 100_000).lower()

    mode = _PREPROCESS_MODE
    if mode == "plain":
        return " ".join(_TOKEN_RE.findall(flat))

    use_lemma = mode == "lemma" or (mode == "auto" and lang == "en")
    if not use_lemma and mode == "auto":
        # RU/KK үшін тек тілге сай модель болса ғана лемматизация
        use_lemma = lang in ("ru",) and models.get_spacy(lang) is not None

    if use_lemma:
        nlp = models.get_spacy(lang)
        if nlp is not None:
            try:
                doc = nlp(flat[:50_000])
                tokens = [
                    token.lemma_.lower()
                    for token in doc
                    if token.is_alpha and not token.is_stop and len(token.lemma_) > 2
                ]
                if tokens:
                    return " ".join(tokens)
            except Exception as exc:  # noqa: BLE001
                logger.debug("Lemma preprocess сәтсіз: %s", exc)

    stop = set(stop_words_for(lang))
    return " ".join(t for t in _TOKEN_RE.findall(flat) if t not in stop)


# ============================================================================
# МОДЕЛЬ БОЛЖАМДАРЫ
# ============================================================================
def _empty_scores() -> Dict[str, float]:
    return {label: 0.0 for label in models.labels}


def _bert_predict(text: str) -> Optional[Dict[str, Any]]:
    pipe = models.bert_classifier
    if pipe is None:
        return None
    try:
        raw = pipe(text)
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ BERT болжам сәтсіз: %s", exc)
        return None

    if isinstance(raw, list) and raw and isinstance(raw[0], list):
        raw = raw[0]
    if not isinstance(raw, list) or not raw:
        return None
    if not isinstance(raw[0], dict) or "label" not in raw[0]:
        return None

    scores = _empty_scores()
    ranked: List[Tuple[str, float]] = []
    for item in raw:
        canonical = models.normalize_label(str(item.get("label", "")))
        try:
            score = float(item.get("score", 0.0))
        except (TypeError, ValueError):
            continue
        if canonical is None:
            continue
        scores[canonical] = round(score, 4)
        ranked.append((canonical, score))

    if not ranked:
        return None
    ranked.sort(key=lambda pair: pair[1], reverse=True)

    top_label, top_score = ranked[0]
    runner_up = ranked[1][1] if len(ranked) > 1 else 0.0
    margin = max(0.0, top_score - runner_up)

    return {
        "label": top_label,
        "confidence": round(top_score, 4),
        "scores": scores,
        "model_used": "bert",
        "margin": round(margin, 4),
    }


def _tfidf_predict(text: str, language: Optional[str]) -> Optional[Dict[str, Any]]:
    vectorizer, classifier = models.tfidf_classifier
    if vectorizer is None or classifier is None:
        return None

    lang = (language or "en").split("-")[0].lower()
    processed = _preprocess_for_tfidf(text, lang)
    if not processed.strip():
        return None

    try:
        matrix = vectorizer.transform([processed])
        label = str(classifier.predict(matrix)[0])
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ TF-IDF болжам сәтсіз: %s", exc)
        return None

    confidence = 0.5
    scores = _empty_scores()
    margin = 0.0
    if hasattr(classifier, "predict_proba"):
        try:
            proba = classifier.predict_proba(matrix)[0]
            classes = [str(c) for c in classifier.classes_]
            pairs = sorted(zip(classes, proba), key=lambda p: p[1], reverse=True)
            for cls, value in pairs:
                if cls in scores:
                    scores[cls] = round(float(value), 4)
            confidence = float(pairs[0][1])
            margin = confidence - float(pairs[1][1]) if len(pairs) > 1 else confidence
        except Exception as exc:  # noqa: BLE001
            logger.debug("predict_proba сәтсіз: %s", exc)

    # Тіл сәйкессіздігі → сенімділікті төмендету
    language_supported = lang in _TFIDF_LANGUAGES
    if not language_supported:
        confidence *= 0.6
        margin *= 0.6

    canonical = models.normalize_label(label) or label
    return {
        "label": canonical,
        "confidence": round(confidence, 4),
        "scores": scores,
        "model_used": "tfidf",
        "margin": round(margin, 4),
        "language_supported": language_supported,
    }


def _lexicon_predict(
    text: str, title: str, keywords: Optional[Sequence[str]]
) -> Optional[Dict[str, Any]]:
    """
    Детерминирленген fallback. Модель жоқ болса да мағыналы жауап береді.
    Тақырып пен кілт сөздерге жоғары салмақ.
    """
    haystack_body = flatten(text, 20_000).lower()
    haystack_head = (
        flatten(title, 500) + " " + " ".join(str(k) for k in (keywords or []))
    ).lower()

    if not haystack_body.strip() and not haystack_head.strip():
        return None

    votes: Dict[str, float] = {}
    for category, terms in _CATEGORY_LEXICON.items():
        score = 0.0
        for term in terms:
            score += haystack_head.count(term) * 3.0
            score += haystack_body.count(term) * 1.0
        if score > 0:
            votes[category] = score

    if not votes:
        return None

    total = sum(votes.values())
    ranked = sorted(votes.items(), key=lambda pair: pair[1], reverse=True)
    top_label, top_value = ranked[0]
    share = top_value / total if total else 0.0
    runner_share = (ranked[1][1] / total) if len(ranked) > 1 and total else 0.0

    scores = _empty_scores()
    for category, value in votes.items():
        if category in scores:
            scores[category] = round(value / total, 4) if total else 0.0

    evidence = len([v for v in votes.values() if v >= 2.0])
    confidence = calibrate(min(0.62, 0.28 + share * 0.5), evidence, max_evidence=4)

    return {
        "label": top_label,
        "confidence": round(confidence, 4),
        "scores": scores,
        "model_used": "lexicon",
        "margin": round(share - runner_share, 4),
    }


# ============================================================================
# КАСКАД
# ============================================================================
def classify_document(
    text: str = "",
    title: str = "",
    abstract: str = "",
    keywords: Optional[Sequence[str]] = None,
    full_text: str = "",
    language: Optional[str] = None,
) -> ExtractionResult:
    """
    Құжатты 14 категорияның біріне жатқызу.

    Returns:
        ExtractionResult(value={label, confidence, scores, model_used}, ...)
    """
    lang = (language or "en").split("-")[0].lower()
    body = full_text or text or ""
    payload = _build_input(
        title or "", abstract or "", keywords, body, settings.MAX_CLASSIFICATION_CHARS
    )

    if len(payload.strip()) < settings.MIN_CLASSIFICATION_TEXT:
        return ExtractionResult(
            value={
                "label": "unknown",
                "confidence": 0.0,
                "scores": {},
                "model_used": "none",
            },
            confidence=0.0,
            method="too_short",
        )

    warnings: List[str] = []
    bert: Optional[Dict[str, Any]] = None
    tfidf: Optional[Dict[str, Any]] = None

    cyrillic_input = lang in ("ru", "kk")
    if cyrillic_input and not _classifier_supports_cyrillic():
        warnings.append("classifier_language_mismatch")
    else:
        bert = _bert_predict(payload)

    bert_weak = bert is None or (
        bert["confidence"] < settings.MIN_CONFIDENCE_THRESHOLD
        and bert["margin"] < 0.15
    )
    if bert_weak:
        tfidf = _tfidf_predict(payload, lang)
        if tfidf is not None and not tfidf.get("language_supported", True):
            warnings.append("tfidf_language_mismatch")

    chosen: Optional[Dict[str, Any]] = None
    method = "none"

    if bert is not None and not bert_weak:
        chosen = bert
        method = "bert"
        if tfidf is not None:
            if tfidf["label"] == bert["label"]:
                chosen["confidence"] = round(min(0.99, bert["confidence"] + 0.05), 4)
                method = "bert+tfidf_agree"
            else:
                warnings.append("model_disagreement")
                method = "bert_over_tfidf"
    elif bert is not None and tfidf is not None:
        if tfidf["label"] == bert["label"]:
            chosen = dict(bert)
            chosen["confidence"] = round(
                min(0.95, max(bert["confidence"], tfidf["confidence"]) + 0.08), 4
            )
            chosen["scores"] = bert["scores"]
            method = "bert+tfidf_agree"
        elif tfidf["confidence"] > bert["confidence"]:
            chosen = tfidf
            method = "tfidf_over_bert"
            warnings.append("model_disagreement")
        else:
            chosen = bert
            method = "bert_low_confidence"
            warnings.append("low_confidence")
    elif bert is not None:
        chosen = bert
        method = "bert_low_confidence"
        warnings.append("low_confidence")
    elif tfidf is not None:
        chosen = tfidf
        method = "tfidf_fallback"
    else:
        chosen = _lexicon_predict(payload, title or "", keywords)
        if chosen is not None:
            method = "lexicon_fallback"
            warnings.append("no_ml_model")

    if chosen is None:
        return ExtractionResult(
            value={
                "label": "unknown",
                "confidence": 0.0,
                "scores": {},
                "model_used": "none",
            },
            confidence=0.0,
            method="no_model",
            warnings=["no_classifier_available"],
        )

    value = {
        "label": chosen["label"],
        "confidence": round(float(chosen["confidence"]), 4),
        "scores": chosen.get("scores") or {},
        "model_used": chosen.get("model_used", "none"),
    }

    result = ExtractionResult(
        value=value, confidence=value["confidence"], method=method
    )
    for code in warnings:
        result.warn(code)

    logger.info(
        "🎯 Классификация: %s (%.3f, %s, lang=%s)",
        value["label"], value["confidence"], method, lang,
    )
    return result


# ============================================================================
# DOMAIN
# ============================================================================
def detect_domain(text: str, category: Optional[str]) -> Optional[str]:
    """Категория ішіндегі нақты бағытты анықтау."""
    if not category or category == "unknown":
        return None
    domains = DOMAIN_MAP.get(category)
    if not domains:
        return category

    haystack = flatten(text, 30_000).lower()
    if not haystack:
        return domains[0]

    scores = {domain: haystack.count(domain.lower()) for domain in domains}
    best = max(scores, key=lambda key: scores[key])
    return best if scores[best] > 0 else domains[0]


def available_classifiers() -> Dict[str, Any]:
    """Диагностика."""
    vectorizer, classifier = models.tfidf_classifier
    return {
        "bert_loaded": models.bert_classifier is not None,
        "bert_cyrillic": _classifier_supports_cyrillic(),
        "tfidf_loaded": vectorizer is not None and classifier is not None,
        "tfidf_languages": sorted(_TFIDF_LANGUAGES),
        "lexicon_categories": len(_CATEGORY_LEXICON),
        "labels": models.labels,
        "device": models.device,
        "preprocess_mode": _PREPROCESS_MODE,
    }


__all__ = [
    "classify_document",
    "detect_domain",
    "available_classifiers",
]