#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import logging
import os
import re
import sys
import time
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

# ============================================================================
# ЖОЛДАР ЖӘНЕ ЛОГТАУ
# ============================================================================
BASE_DIR = Path(__file__).resolve().parent.parent

if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))
from app import env as _env  # noqa: F401

LOGS_DIR = BASE_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
DEFAULT_OUTPUT_DIR = BASE_DIR / "models"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(
            LOGS_DIR / f"train_tfidf_{datetime.now():%Y%m%d_%H%M%S}.log",
            encoding="utf-8",
        ),
    ],
)
logger = logging.getLogger("train_tfidf")

# ============================================================================
# ТӘУЕЛДІЛІКТЕР
# ============================================================================
_MISSING: List[str] = []


def _require(module: str, attr: Optional[str] = None) -> Any:
    try:
        mod = importlib.import_module(module)
        return getattr(mod, attr) if attr else mod
    except Exception as exc:  # noqa: BLE001
        _MISSING.append(f"{module} ({exc.__class__.__name__}: {exc})")
        return None


np = _require("numpy")
pd = _require("pandas")
joblib = _require("joblib")

_sk_fe = _require("sklearn.feature_extraction.text")
_sk_lm = _require("sklearn.linear_model")
_sk_ms = _require("sklearn.model_selection")
_sk_mt = _require("sklearn.metrics")
_sk_pl = _require("sklearn.pipeline")

TfidfVectorizer = getattr(_sk_fe, "TfidfVectorizer", None) if _sk_fe else None
LogisticRegression = getattr(_sk_lm, "LogisticRegression", None) if _sk_lm else None
Pipeline = getattr(_sk_pl, "Pipeline", None) if _sk_pl else None

if _sk_ms is not None:
    train_test_split = _sk_ms.train_test_split
    StratifiedKFold = _sk_ms.StratifiedKFold
    cross_val_score = _sk_ms.cross_val_score
    cross_validate = _sk_ms.cross_validate
    GridSearchCV = _sk_ms.GridSearchCV
else:
    train_test_split = StratifiedKFold = cross_val_score = None
    cross_validate = GridSearchCV = None

if _sk_mt is not None:
    accuracy_score = _sk_mt.accuracy_score
    f1_score = _sk_mt.f1_score
    precision_recall_fscore_support = _sk_mt.precision_recall_fscore_support
    classification_report = _sk_mt.classification_report
else:
    accuracy_score = f1_score = None
    precision_recall_fscore_support = classification_report = None


def _check_dependencies() -> None:
    if not _MISSING:
        return
    logger.error("❌ Жетіспейтін тәуелділіктер:")
    for item in _MISSING:
        logger.error("   • %s", item)
    logger.error("Орнату: pip install numpy pandas scikit-learn joblib")
    raise SystemExit(1)


# ============================================================================
# BACKEND КОНФИГУРАЦИЯСЫН ТІКЕЛЕЙ ЖҮКТЕУ (көшірме емес!)
# ============================================================================
def _load_backend_config() -> Any:
    """
    app/nlp/config.py файлын пакет __init__-ін іске қоспай жүктейді.
    sys.modules-ге тіркеу МІНДЕТТІ: config-те @dataclass + PEP 563 аннотациялар.
    """
    config_path = BASE_DIR / "app" / "nlp" / "config.py"
    if not config_path.exists():
        return None
    try:
        name = "scimeta_nlp_config_standalone"
        spec = importlib.util.spec_from_file_location(name, config_path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ backend config жүктелмеді: %s", exc)
        return None


_BACKEND_CFG = _load_backend_config()

if _BACKEND_CFG is not None and hasattr(_BACKEND_CFG, "DEFAULT_LABELS"):
    ALL_POSSIBLE_LABELS: List[str] = list(_BACKEND_CFG.DEFAULT_LABELS)
    logger.info("✅ Канондық label тәртібі app/nlp/config.py-дан алынды")
else:
    ALL_POSSIBLE_LABELS = [
        "Computer Science", "Artificial Intelligence", "Machine Learning",
        "Biology", "Medicine", "Physics", "Chemistry", "Engineering",
        "Mathematics", "Social Sciences", "Environmental Science",
        "Economics", "Psychology", "Education",
    ]
    logger.warning("⚠️ backend config табылмады — жергілікті тізім қолданылады")

# Fallback стоп-сөздер (backend config жоқ болса)
_FALLBACK_EN = frozenset({
    "a", "an", "the", "and", "or", "but", "if", "while", "of", "at", "by",
    "for", "with", "about", "into", "through", "during", "before", "after",
    "to", "from", "in", "out", "on", "off", "over", "under", "again", "then",
    "here", "there", "when", "where", "why", "how", "all", "any", "both",
    "each", "few", "more", "most", "other", "some", "such", "no", "nor",
    "not", "only", "own", "same", "so", "than", "too", "very", "can", "will",
    "just", "should", "now", "is", "are", "was", "were", "be", "been",
    "have", "has", "had", "do", "does", "did", "would", "could", "may",
    "this", "that", "these", "those", "we", "they", "them", "their", "our",
    "using", "based", "paper", "study", "results", "method", "proposed",
})
_FALLBACK_RU = frozenset({
    "и", "в", "на", "с", "по", "для", "к", "от", "из", "у", "о", "об", "за",
    "до", "после", "через", "над", "под", "при", "не", "ни", "но", "а",
    "или", "да", "же", "бы", "ли", "это", "то", "тот", "та", "те", "что",
    "как", "так", "его", "ее", "её", "их", "свой", "своя", "свое", "свои",
    "он", "она", "оно", "они", "я", "ты", "мы", "вы", "быть", "был", "была",
    "было", "были", "будет", "есть", "может", "могут", "этот", "эта", "эти",
    "весь", "вся", "все", "всё", "каждый", "другой", "также", "более",
    "менее", "очень", "можно", "нужно", "статья", "исследование", "метод",
})
_FALLBACK_KK = frozenset({
    "және", "мен", "бен", "пен", "үшін", "туралы", "бойынша", "арқылы",
    "кезінде", "дейін", "кейін", "бұрын", "соң", "ішінде", "арасында",
    "емес", "жоқ", "бар", "немесе", "я", "яки", "бірақ", "сондықтан",
    "себебі", "өйткені", "егер", "онда", "осы", "сол", "мына", "бұл", "ол",
    "олар", "біз", "сіз", "оның", "біздің", "олардың", "өз", "өзі", "деген",
    "болып", "болады", "болды", "мақала", "зерттеу", "нәтижелер", "әдіс",
})


def stop_words_for(language: Optional[str]) -> List[str]:
    """Backend-тің stop_words_for() функциясымен бірдей."""
    if _BACKEND_CFG is not None and hasattr(_BACKEND_CFG, "stop_words_for"):
        return list(_BACKEND_CFG.stop_words_for(language))
    lang = (language or "en").split("-")[0].lower()
    if lang == "ru":
        return sorted(_FALLBACK_RU | _FALLBACK_EN)
    if lang == "kk":
        return sorted(_FALLBACK_KK | _FALLBACK_EN)
    return sorted(_FALLBACK_EN)


# ============================================================================
# ТІЛ АНЫҚТАУ (identifiers.py логикасымен сәйкес)
# ============================================================================
_KAZAKH_CHARS = re.compile(r"[әіңғүұқөһ]", re.IGNORECASE)
_CYRILLIC = re.compile(r"[а-яё]", re.IGNORECASE)


def detect_language(text: str) -> str:
    sample = str(text)[:3000].lower()
    if len(_KAZAKH_CHARS.findall(sample)) >= 3:
        return "kk"
    if _CYRILLIC.search(sample):
        return "ru"
    return "en"


# ============================================================================
# ПРЕПРОЦЕССИНГ — classifier.py::_preprocess_for_tfidf() КӨШІРМЕСІ
# ============================================================================
# classifier.py: _TOKEN_RE = re.compile(r"(?u)\b\w[\w\-]{2,}\b")
_TOKEN_RE = re.compile(r"(?u)\b\w[\w\-]{2,}\b")
_INVISIBLE_RE = re.compile(r"[\u00ad\u200b\u200c\u200d\u200e\u200f\u2060\ufeff]")
_WS_RE = re.compile(r"\s+")


def flatten(text: str, max_length: Optional[int] = None) -> str:
    """text_utils.flatten() көшірмесі: NFC + бір жолға + сөз шекарасында кесу."""
    if not text:
        return ""
    text = str(text).replace("\r\n", "\n").replace("\r", "\n")
    text = unicodedata.normalize("NFC", text)
    text = _INVISIBLE_RE.sub("", text)
    text = _WS_RE.sub(" ", text).strip()
    if max_length and len(text) > max_length:
        cut = text[:max_length]
        space = cut.rfind(" ")
        if space > max_length * 0.6:
            cut = cut[:space]
        text = cut.rstrip()
    return text


class Preprocessor:
    """
    Backend-пен синхрон препроцессинг.

    mode:
      auto  — en → lemma (spaCy бар болса), ru → lemma (модель бар болса), kk → plain
      lemma — барлығы лемматизация (spaCy қажет)
      plain — тек токенизация + стоп-сөз фильтрі (детерминирленген, ұсынылады)
    """

    def __init__(self, mode: str = "auto", allow_spacy: bool = True) -> None:
        self.mode = mode
        self.allow_spacy = allow_spacy
        self._models: Dict[str, Any] = {}
        self._spacy = _require("spacy") if allow_spacy else None
        self.lemma_languages: List[str] = []
        self.plain_languages: List[str] = []
        self._stop_cache: Dict[str, set] = {}

    def _get_model(self, lang: str) -> Any:
        if self._spacy is None:
            return None
        if lang in self._models:
            return self._models[lang]
        names = {"en": "en_core_web_sm", "ru": "ru_core_news_sm"}
        name = names.get(lang)
        model = None
        if name:
            try:
                model = self._spacy.load(name, exclude=["parser", "ner", "lemmatizer"]
                                         if lang == "ru" else ["parser", "ner"])
            except Exception:  # noqa: BLE001
                model = None
        self._models[lang] = model
        return model

    def _stops(self, lang: str) -> set:
        if lang not in self._stop_cache:
            self._stop_cache[lang] = set(stop_words_for(lang))
        return self._stop_cache[lang]

    def __call__(self, text: str, lang: str) -> str:
        lang = (lang or "en").split("-")[0].lower()
        flat = flatten(text, 100_000).lower()
        if not flat:
            return ""

        use_lemma = False
        if self.mode == "lemma":
            use_lemma = True
        elif self.mode == "auto":
            use_lemma = lang in ("en", "ru")

        if use_lemma:
            model = self._get_model(lang)
            if model is not None:
                try:
                    doc = model(flat[:50_000])
                    tokens = [
                        tok.lemma_.lower()
                        for tok in doc
                        if tok.is_alpha and not tok.is_stop and len(tok.lemma_) > 2
                    ]
                    if tokens:
                        if lang not in self.lemma_languages:
                            self.lemma_languages.append(lang)
                        return " ".join(tokens)
                except Exception as exc:  # noqa: BLE001
                    logger.debug("Lemma preprocess сәтсіз (%s): %s", lang, exc)

        if lang not in self.plain_languages:
            self.plain_languages.append(lang)
        stops = self._stops(lang)
        return " ".join(t for t in _TOKEN_RE.findall(flat) if t not in stops)


# ============================================================================
# КОНФИГУРАЦИЯ
# ============================================================================
@dataclass
class TrainingConfig:
    # Препроцессинг
    preprocess: str = "auto"          # auto | lemma | plain
    allow_spacy: bool = True

    # Векторизатор
    analyzer: str = "word"            # word | char_wb
    max_features: int = 30000
    ngram_range: Tuple[int, int] = (1, 2)
    min_df: int = 2
    max_df: float = 0.9
    sublinear_tf: bool = True

    # Классификатор
    C: float = 4.0
    max_iter: int = 2000
    class_weight: str = "balanced"
    solver: str = "liblinear"
    penalty: str = "l2"

    # Деректер
    text_column: str = "text"
    label_column: str = "label"
    language_column: Optional[str] = None
    test_size: float = 0.15
    min_samples_per_class: int = 8
    max_samples_per_class: Optional[int] = None
    min_text_length: int = 80
    max_text_length: int = 20000

    # Бағалау
    cv_folds: int = 5
    use_cv: bool = False
    tune_hyperparams: bool = False
    n_jobs: int = 1
    top_n_features: int = 40

    # Жүйе
    random_state: int = 42
    output_dir: str = str(DEFAULT_OUTPUT_DIR)
    dry_run: bool = False
    
    solver: str = "lbfgs"
    penalty: str = "l2"


def _resolve_ngrams(config: TrainingConfig) -> Tuple[int, int]:
    """char_wb үшін (1,2) мағынасыз — (3,5) қолданамыз."""
    if config.analyzer == "char_wb":
        if config.ngram_range[1] <= 2:
            logger.warning(
                "⚠️ char_wb + ngram=%s мағынасыз → (3,5) қолданылады",
                config.ngram_range,
            )
            return (3, 5)
    return config.ngram_range


def _resolve_solver(config: Any) -> str:
    """
    liblinear sklearn 1.8+ көп класты (n_classes >= 3) қолдамайды.
    Multiclass үшін lbfgs: multinomial loss, сирек матрицамен жұмыс істейді.
    """
    solver = (getattr(config, "solver", "lbfgs") or "lbfgs").lower()
    if solver == "liblinear":
        logger.warning("⚠️ liblinear көп класты қолдамайды (sklearn 1.8+) → lbfgs")
        return "lbfgs"
    if solver not in {"lbfgs", "saga", "sag", "newton-cg", "newton-cholesky"}:
        logger.warning("⚠️ Белгісіз solver '%s' → lbfgs", solver)
        return "lbfgs"
    return solver


# ============================================================================
# ДЕРЕКТЕР
# ============================================================================
def _text_hash(text: str) -> str:
    normalized = _WS_RE.sub(" ", str(text)).strip().lower()
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()


def load_and_clean_dataset(
    csv_path: str, config: TrainingConfig
) -> Tuple[Any, List[str]]:
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Датасет табылмады: {path}")

    logger.info("📂 Деректер жүктелуде: %s", path)
    df = pd.read_csv(path, encoding="utf-8-sig", on_bad_lines="skip")
    logger.info("   Жолдар: %d, бағандар: %s", len(df), list(df.columns))

    for col in (config.text_column, config.label_column):
        if col not in df.columns:
            raise ValueError(
                f"'{col}' бағаны табылмады. Қолжетімді: {list(df.columns)}"
            )

    # NaN → нақты NaN (astype(str) БҰРЫН емес)
    df = df.dropna(subset=[config.text_column, config.label_column]).copy()
    df[config.text_column] = df[config.text_column].astype(str).str.strip()
    df[config.label_column] = df[config.label_column].astype(str).str.strip()

    lengths = df[config.text_column].str.len()
    df = df[(lengths >= config.min_text_length) & (lengths <= config.max_text_length)]
    logger.info("   Ұзындық фильтрінен кейін: %d", len(df))

    df["_hash"] = df[config.text_column].map(_text_hash)
    before = len(df)
    df = df.drop_duplicates(subset="_hash").drop(columns=["_hash"])
    logger.info("   Дедупликация: -%d → %d", before - len(df), len(df))

    known = df[config.label_column].isin(ALL_POSSIBLE_LABELS)
    unknown = df.loc[~known, config.label_column].value_counts()
    if len(unknown) > 0:
        logger.warning("   Белгісіз label-дер алынып тасталды: %s",
                       dict(list(unknown.items())[:8]))
    df = df[known]
    if df.empty:
        raise ValueError("Датасетте танымал label жоқ")

    counts = df[config.label_column].value_counts()
    rare = counts[counts < config.min_samples_per_class].index.tolist()
    if rare:
        logger.warning("   Сирек кластар (<%d) алынып тасталды: %s",
                       config.min_samples_per_class, rare)
        df = df[~df[config.label_column].isin(rare)]

    # КАНОНДЫҚ тәртіп
    present = set(df[config.label_column].unique())
    labels = [label for label in ALL_POSSIBLE_LABELS if label in present]
    if len(labels) < 2:
        raise ValueError(f"Кем дегенде 2 класс қажет, табылды: {labels}")

    # Тіл бағаны
    if config.language_column and config.language_column in df.columns:
        df["_lang"] = (
            df[config.language_column].astype(str).str.strip().str.lower()
            .str.split("-").str[0]
        )
        df.loc[~df["_lang"].isin(["en", "ru", "kk"]), "_lang"] = df.loc[
            ~df["_lang"].isin(["en", "ru", "kk"]), config.text_column
        ].map(detect_language)
        logger.info("   Тіл бағаны '%s' қолданылды", config.language_column)
    else:
        df["_lang"] = df[config.text_column].map(detect_language)
        logger.info("   Тіл авто-анықталды (скрипт негізінде)")

    # Баланстау
    if config.max_samples_per_class:
        parts = []
        for label in labels:
            subset = df[df[config.label_column] == label]
            n = min(len(subset), config.max_samples_per_class)
            parts.append(subset.sample(n=n, random_state=config.random_state))
        df = pd.concat(parts)
        logger.info("   Балансталған: %d жол (≤%d/класс)",
                    len(df), config.max_samples_per_class)

    df = df.sample(frac=1.0, random_state=config.random_state).reset_index(drop=True)

    logger.info("📊 Класс үлестірімі:")
    for label in labels:
        logger.info("   %-26s %d", label, int((df[config.label_column] == label).sum()))
    logger.info("🌍 Тіл үлестірімі: %s", df["_lang"].value_counts().to_dict())

    return df, labels


# ============================================================================
# ВЕКТОРИЗАТОР
# ============================================================================
def build_vectorizer(config: TrainingConfig) -> Any:
    """
    Мәтін АЛДЫН АЛА тазаланған (lowercase, стоп-сөзсіз, токенизацияланған).
    Сондықтан lowercase=False, stop_words=None.
    """
    ngrams = _resolve_ngrams(config)
    if config.analyzer == "char_wb":
        return TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=ngrams,
            max_features=config.max_features,
            min_df=config.min_df,
            max_df=config.max_df,
            sublinear_tf=config.sublinear_tf,
            lowercase=False,
            strip_accents=None,
            dtype=np.float32,
        )
    return TfidfVectorizer(
        analyzer="word",
        #_PREPROCESS шығаратын токендерді толық сақтайды (дефис қоса)
        token_pattern=r"(?u)[\w\-]+",
        ngram_range=ngrams,
        max_features=config.max_features,
        min_df=config.min_df,
        max_df=config.max_df,
        sublinear_tf=config.sublinear_tf,
        lowercase=False,
        stop_words=None,
        strip_accents=None,
        dtype=np.float32,
    )


def build_pipeline(config: TrainingConfig) -> Any:
    return Pipeline([
        ("vect", build_vectorizer(config)),
        ("clf", _make_logreg(config)),
    ])


# ============================================================================
# МЕТРИКАЛАР
# ============================================================================
def compute_metrics(
    y_true: List[str], y_pred: List[str], langs: List[str], labels: List[str]
) -> Dict[str, Any]:
    metrics: Dict[str, Any] = {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "f1_macro": float(f1_score(y_true, y_pred, average="macro", zero_division=0)),
        "f1_weighted": float(f1_score(y_true, y_pred, average="weighted", zero_division=0)),
    }
    prec, rec, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, zero_division=0
    )
    per_class: Dict[str, Any] = {}
    for idx, label in enumerate(labels):
        safe = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
        metrics[f"f1_{safe}"] = round(float(f1[idx]), 4)
        per_class[label] = {
            "precision": round(float(prec[idx]), 4),
            "recall": round(float(rec[idx]), 4),
            "f1": round(float(f1[idx]), 4),
            "support": int(support[idx]),
        }
    metrics["per_class"] = per_class

    per_language: Dict[str, Any] = {}
    langs_arr = np.array(langs)
    for lang in ("en", "ru", "kk"):
        mask = langs_arr == lang
        n = int(mask.sum())
        if n == 0:
            continue
        yt = [y_true[i] for i in range(len(y_true)) if mask[i]]
        yp = [y_pred[i] for i in range(len(y_pred)) if mask[i]]
        entry = {
            "n": n,
            "accuracy": round(float(accuracy_score(yt, yp)), 4),
            "f1_macro": round(float(f1_score(yt, yp, average="macro", zero_division=0)), 4),
        }
        metrics[f"f1_macro_{lang}"] = entry["f1_macro"]
        metrics[f"acc_{lang}"] = entry["accuracy"]
        metrics[f"n_{lang}"] = n
        per_language[lang] = entry
    metrics["per_language"] = per_language
    return metrics


def extract_top_features(pipeline: Any, top_n: int) -> Dict[str, Dict[str, float]]:
    """
    ТҮЗЕТУ: coef жолдары clf.classes_ тәртібімен сәйкес (алфавиттік),
    labels тізімімен ЕМЕС.
    """
    vect = pipeline.named_steps["vect"]
    clf = pipeline.named_steps["clf"]
    if not hasattr(vect, "get_feature_names_out"):
        return {}
    names = vect.get_feature_names_out()
    coef = clf.coef_
    classes = list(clf.classes_)
    out: Dict[str, Dict[str, float]] = {}
    for row_index, label in enumerate(classes):
        if row_index >= coef.shape[0]:
            break
        row = coef[row_index]
        k = min(top_n, row.shape[0])
        idx = np.argsort(row)[-k:][::-1]
        out[str(label)] = {str(names[j]): float(row[j]) for j in idx if row[j] > 0}
    return out


# ============================================================================
# САҚТАУ (atomic)
# ============================================================================
def _atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".tmp.{os.getpid()}")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, default=str)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def _atomic_joblib(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".tmp.{os.getpid()}")
    joblib.dump(payload, tmp, compress=3)
    os.replace(tmp, path)


def verify_artifact(model_path: Path, samples: List[Tuple[str, str]]) -> Dict[str, Any]:
    """Артефакт қайта жүктеледі mü және registry контрактысына сәйкес пе."""
    report: Dict[str, Any] = {"reload_ok": False, "registry_compatible": False}
    try:
        data = joblib.load(model_path)
        pipeline = data.get("pipeline")
        steps = pipeline.named_steps
        vect = steps.get("vect")
        clf = steps.get("clf")
        report["reload_ok"] = True
        report["registry_compatible"] = vect is not None and clf is not None
        report["n_classes"] = int(len(clf.classes_))
        report["vocab_size"] = int(len(vect.get_feature_names_out()))
        report["classes"] = [str(c) for c in clf.classes_]
        if samples:
            texts = [s[0] for s in samples]
            preds = pipeline.predict(texts)
            proba = pipeline.predict_proba(texts)
            report["smoke"] = [
                {
                    "expected": samples[i][1],
                    "predicted": str(preds[i]),
                    "confidence": round(float(proba[i].max()), 4),
                }
                for i in range(len(texts))
            ]
    except Exception as exc:  # noqa: BLE001
        report["error"] = str(exc)
        logger.error("❌ Артефакт тексеру сәтсіз: %s", exc)
    return report


def _cfg_value(config: Any, names: tuple, default: Any) -> Any:
    """Config өрісін бірнеше ықтимал атпен іздеу."""
    for name in names:
        if hasattr(config, name):
            value = getattr(config, name)
            if value is not None:
                return value
    return default


def _make_logreg(config: Any) -> Any:
    """
    LogisticRegression — sklearn нұсқасына бейімделген.
      • liblinear → lbfgs (multiclass)
      • penalty='l2' deprecated 1.8 → l1_ratio=0.0
      • n_jobs 1.8+ әсер етпейді → берілмейді
    """
    from sklearn import __version__ as sklearn_version
    try:
        major, minor = (int(part) for part in sklearn_version.split(".")[:2])
    except (ValueError, AttributeError):
        major, minor = 1, 5

    solver = _resolve_solver(config)
    kwargs: Dict[str, Any] = {
        "solver": solver,
        "C": float(_cfg_value(config, ("C", "c_value", "c", "reg_c"), 4.0)),
        "max_iter": int(_cfg_value(config, ("max_iter", "max_iterations"), 2000)),
        "tol": 1e-4,
        "class_weight": _cfg_value(config, ("class_weight",), "balanced"),
        "random_state": int(_cfg_value(config, ("seed", "random_state", "random_seed"), 42)),
    }
    if (major, minor) >= (1, 8):
        kwargs["l1_ratio"] = 0.0
    else:
        kwargs["penalty"] = "l2"

    logger.info("🧮 LogisticRegression: solver=%s, C=%s, max_iter=%s (sklearn %s)",
                solver, kwargs["C"], kwargs["max_iter"], sklearn_version)
    return LogisticRegression(**kwargs)


# ============================================================================
# НЕГІЗГІ ФУНКЦИЯ
# ============================================================================
def train_model(
    csv_path: str,
    config: TrainingConfig,
    text_column: Optional[str] = None,
    label_column: Optional[str] = None,
    language_column: Optional[str] = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    """Backend `_invoke_trainer` осы сигнатураны да шақыра алады."""
    _check_dependencies()
    started = time.perf_counter()

    if text_column:
        config.text_column = text_column
    if label_column:
        config.label_column = label_column
    if language_column:
        config.language_column = language_column

    out_dir = Path(config.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    logger.info("📁 Шығыс директориясы: %s", out_dir)

    # ── Деректер ──
    df, labels = load_and_clean_dataset(csv_path, config)

    # ── Препроцессинг (backend-пен синхрон) ──
    logger.info("🧹 Препроцессинг (mode=%s)...", config.preprocess)
    prep = Preprocessor(config.preprocess, allow_spacy=config.allow_spacy)
    texts_raw = df[config.text_column].tolist()
    langs = df["_lang"].tolist()
    y_all = df[config.label_column].tolist()

    X_all: List[str] = []
    empty_count = 0
    for text, lang in zip(texts_raw, langs):
        processed = prep(text, lang)
        if not processed.strip():
            empty_count += 1
        X_all.append(processed)
    if empty_count:
        logger.warning("   %d жол препроцессингтен кейін бос", empty_count)

    keep = [i for i, t in enumerate(X_all) if t.strip()]
    X_all = [X_all[i] for i in keep]
    y_all = [y_all[i] for i in keep]
    langs = [langs[i] for i in keep]
    logger.info("   Жарамды үлгілер: %d", len(X_all))
    logger.info("   Lemma қолданылды: %s", prep.lemma_languages or "—")
    logger.info("   Plain қолданылды: %s", prep.plain_languages or "—")

    if config.dry_run:
        logger.info("🔍 --dry-run: деректер жарамды, оқыту өткізілді")
        return {
            "dry_run": True,
            "samples": len(X_all),
            "labels": labels,
            "languages": {l: langs.count(l) for l in set(langs)},
            "lemma_languages": prep.lemma_languages,
            "plain_languages": prep.plain_languages,
            "sample_processed": X_all[0][:300] if X_all else "",
        }

    # ── Stratified split ──
    class_counts = pd.Series(y_all).value_counts()
    min_count = int(class_counts.min())
    n_test = max(1, int(len(X_all) * config.test_size))
    can_stratify = min_count >= 2 and n_test >= len(labels)
    if can_stratify:
        X_train, X_test, y_train, y_test, lang_train, lang_test = train_test_split(
            X_all, y_all, langs,
            test_size=config.test_size,
            random_state=config.random_state,
            stratify=y_all,
        )
    else:
        logger.warning(
            "⚠️ Стратификация мүмкін емес (min_class=%d, test=%d) — қарапайым бөлу",
            min_count, n_test,
        )
        X_train, X_test, y_train, y_test, lang_train, lang_test = train_test_split(
            X_all, y_all, langs,
            test_size=config.test_size,
            random_state=config.random_state,
        )
    logger.info("🚂 Train: %d | 🧪 Test: %d", len(X_train), len(X_test))

    # min_df адаптациясы
    if config.min_df > 1 and len(X_train) < 500:
        logger.warning("⚠️ Кіші корпус (%d) → min_df=1", len(X_train))
        config.min_df = 1

    pipeline = build_pipeline(config)

    # ── Hyperparameter search ──
    best_params: Optional[Dict[str, Any]] = None
    if config.tune_hyperparams:
        logger.info("🔧 Grid Search (n_jobs=%d)...", config.n_jobs)
        if config.analyzer == "char_wb":
            grid = {
                "vect__ngram_range": [(3, 4), (3, 5), (4, 5)],
                "vect__max_features": [20000, 40000],
                "clf__C": [1.0, 4.0, 10.0],
            }
        else:
            grid = {
                "vect__ngram_range": [(1, 1), (1, 2)],
                "vect__max_features": [15000, 30000, 60000],
                "clf__C": [1.0, 4.0, 10.0],
            }
        search = GridSearchCV(
            pipeline, grid, cv=3, scoring="f1_macro",
            n_jobs=config.n_jobs, verbose=1, refit=True,
        )
        search.fit(X_train, y_train)
        pipeline = search.best_estimator_
        best_params = {k: str(v) for k, v in search.best_params_.items()}
        logger.info("✅ Үздік параметрлер: %s", best_params)
        logger.info("✅ CV f1_macro: %.4f", search.best_score_)

    # ── Cross-validation ──
    cv_results: Dict[str, float] = {}
    if config.use_cv and not config.tune_hyperparams:
        folds = min(config.cv_folds, min_count)
        if folds >= 2 and cross_validate is not None:
            logger.info("🔄 %d-fold кросс-валидация (бір өту, 3 метрика)", folds)
            skf = StratifiedKFold(
                n_splits=folds, shuffle=True, random_state=config.random_state
            )
            scores = cross_validate(
                pipeline, X_train, y_train, cv=skf,
                scoring=("accuracy", "f1_macro", "f1_weighted"),
                n_jobs=config.n_jobs, return_train_score=False,
            )
            for metric in ("accuracy", "f1_macro", "f1_weighted"):
                values = scores[f"test_{metric}"]
                cv_results[f"cv_{metric}_mean"] = round(float(values.mean()), 4)
                cv_results[f"cv_{metric}_std"] = round(float(values.std()), 4)
                logger.info("   %-14s %.4f ± %.4f",
                            metric, values.mean(), values.std())
        else:
            logger.warning("⚠️ CV мүмкін емес (min_class=%d)", min_count)

    # ── Оқыту ──
    logger.info("🚀 Модель үйретілуде...")
    pipeline.fit(X_train, y_train)
    vocab_size = len(pipeline.named_steps["vect"].get_feature_names_out())
    logger.info("   Сөздік көлемі: %d", vocab_size)

    # ── Бағалау ──
    y_pred = pipeline.predict(X_test)
    metrics = compute_metrics(y_test, list(y_pred), lang_test, labels)
    metrics.update(cv_results)

    logger.info("📊 Тест нәтижелері:")
    logger.info("   accuracy    %.4f", metrics["accuracy"])
    logger.info("   f1_macro    %.4f", metrics["f1_macro"])
    logger.info("   f1_weighted %.4f", metrics["f1_weighted"])
    for lang in ("en", "ru", "kk"):
        if f"f1_macro_{lang}" in metrics:
            logger.info("   %s: f1_macro=%.4f (n=%d)",
                        lang, metrics[f"f1_macro_{lang}"], metrics[f"n_{lang}"])
    if classification_report is not None:
        logger.info("\n%s", classification_report(
            y_test, y_pred, labels=labels, zero_division=0
        ))

    # ── Артефакттар ──
    classes = [str(c) for c in pipeline.named_steps["clf"].classes_]
    label2id = {label: idx for idx, label in enumerate(classes)}
    id2label = {idx: label for label, idx in label2id.items()}

    model_path = out_dir / "classifier.joblib"
    payload = {
        # registry._load_tfidf() осы кілттерді іздейді
        "pipeline": pipeline,
        "labels": classes,
        "label2id": label2id,
        "id2label": id2label,
        "config": asdict(config),
        "preprocess_mode": config.preprocess,
        "lemma_languages": prep.lemma_languages,
        "plain_languages": prep.plain_languages,
        "languages": sorted(set(langs)),
        "schema_version": 5,
        "trained_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "sklearn_pipeline_steps": ["vect", "clf"],
    }
    _atomic_joblib(model_path, payload)

    elapsed = round(time.perf_counter() - started, 2)
    metrics_payload = {
        **metrics,
        "model": "tfidf_logreg",
        "num_labels": len(classes),
        "labels": classes,
        "vocab_size": int(vocab_size),
        "train_samples": len(X_train),
        "test_samples": len(X_test),
        "training_seconds": elapsed,
        "best_params": best_params,
        "preprocess_mode": config.preprocess,
        "languages": payload["languages"],
    }

    samples = list(zip(X_test[:3], y_test[:3]))
    verification = verify_artifact(model_path, samples)
    metrics_payload["verification"] = verification

    _atomic_json(out_dir / "metrics.json", metrics_payload)
    _atomic_json(out_dir / "training_config.json", asdict(config))
    _atomic_json(out_dir / "tfidf_labels.json", {
        "labels": classes,
        "label2id": label2id,
        "id2label": {str(k): v for k, v in id2label.items()},
        "num_labels": len(classes),
    })
    _atomic_json(out_dir / "preprocess.json", {
        "mode": config.preprocess,
        "analyzer": config.analyzer,
        "ngram_range": list(_resolve_ngrams(config)),
        "lowercase": False,
        "stop_words": None,
        "token_pattern": r"(?u)[\w\-]+" if config.analyzer == "word" else None,
        "lemma_languages": prep.lemma_languages,
        "plain_languages": prep.plain_languages,
        "backend_env": {
            "NLP_TFIDF_PREPROCESS": config.preprocess,
            "NLP_TFIDF_LANGUAGES": ",".join(payload["languages"]),
        },
        "note": "Backend осы режиммен жұмыс істеуі керек, әйтпесе сөздік сәйкес келмейді",
    })

    top_features = extract_top_features(pipeline, config.top_n_features)
    if top_features:
        _atomic_json(out_dir / "top_features.json", top_features)
        logger.info("📊 Топ-сөздер сақталды (%d класс)", len(top_features))

    logger.info("=" * 72)
    logger.info("✅ Оқыту аяқталды: %.1f сек", elapsed)
    logger.info("   Модель: %s", model_path)
    logger.info("   reload_ok=%s registry_compatible=%s",
                verification.get("reload_ok"), verification.get("registry_compatible"))
    logger.info("")
    logger.info("⚠️  МАҢЫЗДЫ: backend .env файлына қосыңыз:")
    logger.info("   NLP_TFIDF_PREPROCESS=%s", config.preprocess)
    logger.info("   NLP_TFIDF_LANGUAGES=%s", ",".join(payload["languages"]))
    logger.info("=" * 72)

    return metrics_payload


# ============================================================================
# CLI
# ============================================================================
def main() -> int:
    parser = argparse.ArgumentParser(
        description="SciMeta TF-IDF классификаторды оқыту (v5.0)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--data", required=True, help="CSV датасет")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--text-column", default="text")
    parser.add_argument("--label-column", default="label")
    parser.add_argument("--language-column", default=None)

    parser.add_argument("--preprocess", choices=["auto", "lemma", "plain"], default="auto",
                        help="Backend classifier.py-мен синхрон режим")
    parser.add_argument("--no-spacy", action="store_true",
                        help="spaCy қолданбау (plain мәжбүрлі)")
    parser.add_argument("--analyzer", choices=["word", "char_wb"], default="word")
    parser.add_argument("--max-features", type=int, default=30000)
    parser.add_argument("--ngram-range", type=int, nargs=2, default=[1, 2])
    parser.add_argument("--min-df", type=int, default=2)
    parser.add_argument("--max-df", type=float, default=0.9)

    parser.add_argument("--C", type=float, default=4.0)
    parser.add_argument("--max-iter", type=int, default=2000)
    parser.add_argument("--class-weight", default="balanced",
                        choices=["balanced", "none"])

    parser.add_argument("--balance", type=int, default=None, help="Макс. үлгі/класс")
    parser.add_argument("--min-per-class", type=int, default=8)
    parser.add_argument("--test-size", type=float, default=0.15)
    parser.add_argument("--min-length", type=int, default=80)

    parser.add_argument("--cv", action="store_true")
    parser.add_argument("--cv-folds", type=int, default=5)
    parser.add_argument("--tune-params", action="store_true")
    parser.add_argument("--n-jobs", type=int, default=1,
                        help="Windows-та 1 ұсынылады (sparse көшірмелері)")
    parser.add_argument("--top-n-features", type=int, default=40)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--solver", default="lbfgs", choices=["lbfgs", "saga", "sag", "newton-cg", "liblinear"])
    args = parser.parse_args()

    config = TrainingConfig(
        preprocess="plain" if args.no_spacy else args.preprocess,
        allow_spacy=not args.no_spacy,
        analyzer=args.analyzer,
        max_features=args.max_features,
        ngram_range=tuple(args.ngram_range),
        min_df=args.min_df,
        max_df=args.max_df,
        C=args.C,
        solver=args.solver,
        max_iter=args.max_iter,
        class_weight=None if args.class_weight == "none" else "balanced",
        max_samples_per_class=args.balance,
        min_samples_per_class=args.min_per_class,
        test_size=args.test_size,
        min_text_length=args.min_length,
        use_cv=args.cv,
        cv_folds=args.cv_folds,
        tune_hyperparams=args.tune_params,
        n_jobs=args.n_jobs,
        top_n_features=args.top_n_features,
        random_state=args.seed,
        output_dir=args.output_dir,
        dry_run=args.dry_run,
        text_column=args.text_column,
        label_column=args.label_column,
        language_column=args.language_column,
    )

    try:
        _check_dependencies()
        result = train_model(csv_path=args.data, config=config)
        return 0 if result else 1
    except KeyboardInterrupt:
        logger.warning("⚠️ Пайдаланушы үзді")
        return 130
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.error("❌ Қате: %s", exc, exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())