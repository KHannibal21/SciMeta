#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta NLP — модель реестрі
============================

ТҮЗЕТІЛГЕН МӘСЕЛЕЛЕР:
    ✅ Thread-safe lazy loading (double-checked locking)
    ✅ Авто device таңдау (RTX 3050 → CUDA)
    ✅ KeyBERT ЖАҢА модель жүктемейді — ортақ embedder қолданады
    ✅ Embedding өлшемі модельден оқылады (384 hardcoded емес)
    ✅ labels.json ↔ model.config.id2label үйлесімділігі
    ✅ Runtime download әдепкі ӨШІРУЛІ (өндірісте болжаулы жүктеу)
    ✅ status() → /ml/status endpoint үшін
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .config import (
    BERT_MODEL_DIR,
    DEFAULT_LABELS,
    EMBEDDER_LOCAL_DIR,
    LABELS_FILE,
    SPACY_DISABLED_PIPES,
    SPACY_FALLBACK_MODEL,
    SPACY_MODEL_BY_LANG,
    TFIDF_MODEL_FILE,
    device_index,
    resolve_device,
    settings,
)

logger = logging.getLogger(__name__)

# ============================================================================
# ОПЦИОНАЛДЫ ТӘУЕЛДІЛІКТЕР
# ============================================================================
def _try_import(name: str) -> Any:
    try:
        module = __import__(name)
        for part in name.split(".")[1:]:
            module = getattr(module, part)
        return module
    except Exception as exc:
        logger.debug("Қолжетімсіз: %s (%s)", name, exc)
        return None


spacy = _try_import("spacy")
SPACY_AVAILABLE = spacy is not None

_sentence_transformers = _try_import("sentence_transformers")
SentenceTransformer = getattr(_sentence_transformers, "SentenceTransformer", None)
SENTENCE_TRANSFORMERS_AVAILABLE = SentenceTransformer is not None

_transformers = _try_import("transformers")
if _transformers is not None:
    AutoTokenizer = getattr(_transformers, "AutoTokenizer", None)
    AutoModelForSequenceClassification = getattr(_transformers, "AutoModelForSequenceClassification", None)
    hf_pipeline = getattr(_transformers, "pipeline", None)
    TRANSFORMERS_AVAILABLE = all([AutoTokenizer, AutoModelForSequenceClassification, hf_pipeline])
else:
    AutoTokenizer = AutoModelForSequenceClassification = hf_pipeline = None
    TRANSFORMERS_AVAILABLE = False

_keybert = _try_import("keybert")
KeyBERT = getattr(_keybert, "KeyBERT", None)
KEYBERT_AVAILABLE = KeyBERT is not None

joblib = _try_import("joblib")
_sklearn_text = _try_import("sklearn.feature_extraction.text")
TfidfVectorizer = getattr(_sklearn_text, "TfidfVectorizer", None)
SKLEARN_AVAILABLE = joblib is not None and TfidfVectorizer is not None

_langdetect = _try_import("langdetect")
if _langdetect is not None:
    detect = getattr(_langdetect, "detect", None)
    DetectorFactory = getattr(_langdetect, "DetectorFactory", None)
    if DetectorFactory is not None:
        DetectorFactory.seed = 0
    LANGDETECT_AVAILABLE = detect is not None
else:
    detect = None
    LANGDETECT_AVAILABLE = False


# ============================================================================
# РЕЕСТР
# ============================================================================
_MISSING = object()


class ModelRegistry:
    """
    Барлық ML модельдерінің жалғыз нүктесі.
    Lazy + thread-safe: бірінші сұраныста жүктеледі, қайта жүктелмейді.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._slots: Dict[str, Any] = {}

        self._spacy_cache: Dict[str, Any] = {}
        self._spacy_lock = threading.RLock()

        self._labels: List[str] = list(DEFAULT_LABELS)
        self._label2id: Dict[str, int] = {l: i for i, l in enumerate(self._labels)}
        self._id2label: Dict[int, str] = {i: l for i, l in enumerate(self._labels)}
        self._labels_loaded = False

        self._device = resolve_device(settings.DEVICE)
        self._embedding_dim: Optional[int] = None

    # ------------------------------------------------------------------
    # Ішкі көмекші
    # ------------------------------------------------------------------
    def _lazy(self, key: str, loader) -> Any:
        """Double-checked locking. loader қате лақтырса → None кэштеледі."""
        cached = self._slots.get(key, _MISSING)
        if cached is not _MISSING:
            return cached
        with self._lock:
            cached = self._slots.get(key, _MISSING)
            if cached is not _MISSING:
                return cached
            try:
                value = loader()
            except Exception as exc:
                logger.warning("⚠️ %s жүктеу сәтсіз: %s", key, exc)
                value = None
            self._slots[key] = value
            return value

    @property
    def device(self) -> str:
        return self._device

    # ------------------------------------------------------------------
    # spaCy
    # ------------------------------------------------------------------
    def _load_spacy(self, model_name: str) -> Any:
        if not SPACY_AVAILABLE:
            return None
        try:
            nlp = spacy.load(model_name, exclude=list(SPACY_DISABLED_PIPES))
        except OSError:
            if not settings.ALLOW_RUNTIME_DOWNLOAD:
                logger.warning(
                    "⚠️ spaCy '%s' табылмады. Орнату: python -m spacy download %s",
                    model_name, model_name,
                )
                return None
            try:
                from spacy.cli import download
                download(model_name)
                nlp = spacy.load(model_name, exclude=list(SPACY_DISABLED_PIPES))
            except Exception as exc:
                logger.warning("⚠️ spaCy '%s' орнату сәтсіз: %s", model_name, exc)
                return None
        logger.info("✅ spaCy жүктелді: %s (device=%s)", model_name, self._device)
        return nlp

    def get_spacy(self, language: Optional[str] = None) -> Any:
        if not SPACY_AVAILABLE:
            return None
        lang = (language or "en").split("-")[0].lower()
        with self._spacy_lock:
            if lang in self._spacy_cache:
                return self._spacy_cache[lang]
            model_name = SPACY_MODEL_BY_LANG.get(lang, SPACY_FALLBACK_MODEL)
            nlp = self._load_spacy(model_name)
            if nlp is None and model_name != SPACY_FALLBACK_MODEL:
                nlp = self._load_spacy(SPACY_FALLBACK_MODEL)
            self._spacy_cache[lang] = nlp
            return nlp

    @property
    def nlp(self) -> Any:
        return self.get_spacy("en")

    # ------------------------------------------------------------------
    # Embedder (KeyBERT те осыны қолданады)
    # ------------------------------------------------------------------
    def _load_embedder(self) -> Any:
        if not SENTENCE_TRANSFORMERS_AVAILABLE:
            return None
        local = EMBEDDER_LOCAL_DIR
        source = str(local) if (local / "config.json").exists() else settings.EMBEDDER_MODEL
        try:
            model = SentenceTransformer(source, device=self._device)
        except Exception as exc:
            logger.warning("⚠️ Embedder '%s' жүктелмеді: %s", source, exc)
            return None
        try:
            dim = model.get_sentence_embedding_dimension()
            self._embedding_dim = int(dim) if dim else None
        except Exception:
            self._embedding_dim = None
        logger.info(
            "✅ Embedder жүктелді: %s (dim=%s, device=%s)",
            source, self._embedding_dim, self._device,
        )
        return model

    @property
    def embedder(self) -> Any:
        return self._lazy("embedder", self._load_embedder)

    @property
    def embedding_dim(self) -> Optional[int]:
        if self._embedding_dim is None:
            _ = self.embedder
        return self._embedding_dim

    # ------------------------------------------------------------------
    # KeyBERT — ЖАҢА модель жүктемейді
    # ------------------------------------------------------------------
    def _load_keybert(self) -> Any:
        if not KEYBERT_AVAILABLE:
            return None
        embedder = self.embedder
        if embedder is None:
            logger.info("ℹ️ KeyBERT: embedder жоқ, өткізілді")
            return None
        try:
            kb = KeyBERT(model=embedder)
            logger.info("✅ KeyBERT жүктелді (ортақ embedder)")
            return kb
        except Exception as exc:
            logger.warning("⚠️ KeyBERT инициализациясы сәтсіз: %s", exc)
            return None

    @property
    def keybert(self) -> Any:
        return self._lazy("keybert", self._load_keybert)

    # ------------------------------------------------------------------
    # BERT классификатор
    # ------------------------------------------------------------------
    def _load_labels(self) -> None:
        if self._labels_loaded:
            return
        self._labels_loaded = True
        if not LABELS_FILE.exists():
            return
        try:
            with LABELS_FILE.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
            labels = data.get("labels")
            if isinstance(labels, list) and labels:
                self._labels = [str(l) for l in labels]
            l2i = data.get("label2id")
            self._label2id = (
                {str(k): int(v) for k, v in l2i.items()}
                if isinstance(l2i, dict) and l2i
                else {l: i for i, l in enumerate(self._labels)}
            )
            i2l = data.get("id2label")
            self._id2label = (
                {int(k): str(v) for k, v in i2l.items()}
                if isinstance(i2l, dict) and i2l
                else {i: l for i, l in enumerate(self._labels)}
            )
            logger.info("📋 labels.json: %d категория", len(self._labels))
        except Exception as exc:
            logger.warning("⚠️ labels.json оқу сәтсіз: %s", exc)

    def _load_classifier(self) -> Any:
        if not TRANSFORMERS_AVAILABLE:
            return None
        if not (BERT_MODEL_DIR / "config.json").exists():
            logger.info("ℹ️ BERT классификатор табылмады: %s", BERT_MODEL_DIR)
            return None
        self._load_labels()
        try:
            tokenizer = AutoTokenizer.from_pretrained(str(BERT_MODEL_DIR))
            model = AutoModelForSequenceClassification.from_pretrained(str(BERT_MODEL_DIR))

            # config.id2label "LABEL_0" болса — labels.json-мен ауыстыру
            cfg_map = getattr(model.config, "id2label", {}) or {}
            generic = all(str(v).startswith("LABEL_") for v in cfg_map.values()) if cfg_map else True
            if generic and self._id2label:
                model.config.id2label = {i: l for i, l in self._id2label.items()}
                model.config.label2id = {l: i for i, l in model.config.id2label.items()}
                logger.info("🔧 id2label labels.json-мен қалпына келтірілді")

            pipe = hf_pipeline(
                "text-classification",
                model=model,
                tokenizer=tokenizer,
                truncation=True,
                max_length=settings.CLASSIFIER_MAX_TOKENS,
                top_k=None,
                device=device_index(self._device),
            )
            logger.info(
                "🔥 BERT классификатор жүктелді (device=%s, max_len=%d)",
                self._device, settings.CLASSIFIER_MAX_TOKENS,
            )
            return pipe
        except Exception as exc:
            logger.warning("⚠️ BERT жүктеу сәтсіз: %s", exc)
            return None

    @property
    def bert_classifier(self) -> Any:
        return self._lazy("bert", self._load_classifier)

    # ------------------------------------------------------------------
    # TF-IDF fallback
    # ------------------------------------------------------------------
    def _load_tfidf(self) -> Tuple[Any, Any]:
        if not SKLEARN_AVAILABLE or not TFIDF_MODEL_FILE.exists():
            return None, None
        try:
            data = joblib.load(TFIDF_MODEL_FILE)
        except Exception as exc:
            logger.warning("⚠️ TF-IDF жүктеу сәтсіз: %s", exc)
            return None, None

        vec = clf = None
        pipeline = data.get("pipeline") if isinstance(data, dict) else None
        if pipeline is not None and hasattr(pipeline, "named_steps"):
            steps = pipeline.named_steps
            vec = steps.get("vect") or steps.get("vectorizer") or steps.get("tfidf")
            clf = steps.get("clf") or steps.get("model") or steps.get("classifier")
        elif isinstance(data, dict):
            vec = data.get("vectorizer")
            clf = data.get("model")

        if vec is not None and clf is not None:
            classes = getattr(clf, "classes_", None)
            if classes is not None:
                self._load_labels()
                self._labels = [str(c) for c in classes]
                self._label2id = {l: i for i, l in enumerate(self._labels)}
                self._id2label = {i: l for i, l in enumerate(self._labels)}
            logger.info("✅ TF-IDF классификатор жүктелді (%d класс)", len(self._labels))
        return vec, clf

    @property
    def tfidf_classifier(self) -> Tuple[Any, Any]:
        return self._lazy("tfidf", self._load_tfidf)

    # ------------------------------------------------------------------
    # Метадеректер
    # ------------------------------------------------------------------
    @property
    def labels(self) -> List[str]:
        self._load_labels()
        return list(self._labels)

    @property
    def label2id(self) -> Dict[str, int]:
        self._load_labels()
        return dict(self._label2id)

    @property
    def id2label(self) -> Dict[int, str]:
        self._load_labels()
        return dict(self._id2label)

    def normalize_label(self, raw: str) -> Optional[str]:
        """LABEL_7 / индексті / атауды канондық категорияға айналдыру."""
        if not raw:
            return None
        self._load_labels()
        text = str(raw).strip()
        if text in self._label2id:
            return text
        if text.startswith("LABEL_"):
            try:
                idx = int(text.split("_", 1)[1])
                return self._id2label.get(idx)
            except (ValueError, IndexError):
                return None
        if text.isdigit():
            return self._id2label.get(int(text))
        lowered = {l.lower(): l for l in self._labels}
        return lowered.get(text.lower())

    # ------------------------------------------------------------------
    # Статус / warmup
    # ------------------------------------------------------------------
    def status(self) -> Dict[str, Any]:
        """`/ml/status` endpoint үшін."""
        embedder = self.embedder
        bert = self.bert_classifier
        keybert = self.keybert
        vec, clf = self.tfidf_classifier
        spacy_loaded = {lang: self.get_spacy(lang) is not None
                        for lang in ("en", "ru", "kk")}
        return {
            "device": self._device,
            "bert_classifier": {
                "loaded": bert is not None,
                "model_path": str(BERT_MODEL_DIR),
                "exists": (BERT_MODEL_DIR / "config.json").exists(),
                "max_tokens": settings.CLASSIFIER_MAX_TOKENS,
                "labels": self.labels,
            },
            "keybert": {"loaded": keybert is not None, "shared_embedder": True},
            "spacy": {"loaded": any(spacy_loaded.values()), "by_language": spacy_loaded},
            "embedder": {
                "loaded": embedder is not None,
                "model": settings.EMBEDDER_MODEL,
                "dim": self.embedding_dim,
            },
            "fallback_tfidf": {
                "loaded": vec is not None and clf is not None,
                "available": TFIDF_MODEL_FILE.exists(),
            },
        }

    def warmup(self, *, load_keybert: bool = True) -> None:
        """Іске қосуда модельдерді алдын ала жүктеу."""
        logger.info("🔄 ML модельдері инициализациялануда (device=%s)...", self._device)
        for lang in ("en", "ru", "kk"):
            self.get_spacy(lang)
        _ = self.embedder
        _ = self.bert_classifier
        _ = self.tfidf_classifier
        if load_keybert:
            _ = self.keybert
        logger.info("📋 Қолжетімді label'дер: %s", self.labels)
        logger.info("✅ Модельдер инициализацияланды")

    def reset(self) -> None:
        """Тесттер үшін: кэшті тазалау."""
        with self._lock:
            self._slots.clear()
        with self._spacy_lock:
            self._spacy_cache.clear()
        self._labels_loaded = False
        self._embedding_dim = None


models = ModelRegistry()


def ensure_models() -> None:
    """Кері үйлесімділік: main.py осы функцияны шақырады."""
    models.warmup()


__all__ = [
    "ModelRegistry", "models", "ensure_models",
    "SPACY_AVAILABLE", "SENTENCE_TRANSFORMERS_AVAILABLE",
    "TRANSFORMERS_AVAILABLE", "KEYBERT_AVAILABLE",
    "SKLEARN_AVAILABLE", "LANGDETECT_AVAILABLE",
    "TfidfVectorizer", "detect",
]