#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta NLP — конфигурация
==========================
Барлық тұрақтылар, жолдар, шектеулер және тіл ресурстары бір жерде.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, FrozenSet, List, Optional

# ============================================================================
# ЖОЛДАР
# ============================================================================
BASE_DIR = Path(__file__).resolve().parent.parent.parent   # backend/
MODEL_DIR = BASE_DIR / "models"
MODEL_DIR.mkdir(parents=True, exist_ok=True)

TFIDF_MODEL_FILE = MODEL_DIR / "classifier.joblib"
BERT_MODEL_DIR = MODEL_DIR / "bert_classifier"
LABELS_FILE = BERT_MODEL_DIR / "labels.json"
EMBEDDER_LOCAL_DIR = MODEL_DIR / "embedder"


# ============================================================================
# КӨМЕКШІЛЕР
# ============================================================================
def _env_int(name: str, default: int, minimum: int = 1) -> int:
    try:
        return max(minimum, int(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_str(name: str, default: str) -> str:
    value = os.getenv(name)
    return value.strip() if value and value.strip() else default


# ============================================================================
# БАПТАУЛАР
# ============================================================================
@dataclass(frozen=True)
class NLPSettings:
    # --- Мәтін шектеулері ---
    MAX_TEXT_LENGTH: int = 200_000
    MAX_NLP_LENGTH: int = 50_000
    MAX_CLASSIFICATION_CHARS: int = 3_000
    MAX_EMBEDDING_CHARS: int = 2_000
    MAX_ABSTRACT_LENGTH: int = 2_000
    MAX_SUMMARY_LENGTH: int = 1_000
    MAX_REFERENCE_LENGTH: int = 1_000
    MAX_KEYWORD_LENGTH: int = 60

    # --- Сандық шектеулер ---
    MAX_KEYWORDS: int = 15
    MAX_ENTITIES: int = 100
    MAX_SECTIONS: int = 30
    MAX_REFERENCES: int = 80
    MAX_AUTHORS: int = 12

    # --- Сенімділік шектері ---
    MIN_CLASSIFICATION_TEXT: int = 50
    MIN_CONFIDENCE_THRESHOLD: float = 0.45
    MIN_ABSTRACT_LENGTH: int = 100
    MIN_REFERENCE_LENGTH: int = 15
    MIN_TITLE_LENGTH: int = 15

    # --- Модельдер ---
    # МУЛЬТИЛИНГВАЛ: all-MiniLM-L6-v2 тек ағылшын → RU/KK үшін жарамсыз
    EMBEDDER_MODEL: str = "intfloat/multilingual-e5-small"
    EMBEDDER_QUERY_PREFIX: str = "query: "
    EMBEDDER_PASSAGE_PREFIX: str = "passage: "
    EMBEDDER_NORMALIZE: bool = True

    CLASSIFIER_MAX_TOKENS: int = 384
    CLASSIFIER_BATCH_SIZE: int = 8
    DEVICE: str = "auto"                    # auto | cuda | cpu
    ALLOW_RUNTIME_DOWNLOAD: bool = False    # spaCy жүктеу өндірісте өшірулі

    # --- KeyBERT ---
    KEYBERT_NGRAM_MIN: int = 1
    KEYBERT_NGRAM_MAX: int = 2
    KEYBERT_DIVERSITY: float = 0.55
    KEYBERT_USE_MMR: bool = True

    # --- Кэш ---
    ENABLE_ANALYSIS_CACHE: bool = True
    ANALYSIS_CACHE_SIZE: int = 256

    # --- Тіл ---
    SUPPORTED_LANGUAGES: FrozenSet[str] = frozenset({"en", "ru", "kk"})
    DEFAULT_LANGUAGE: str = "en"

    @classmethod
    def from_env(cls) -> "NLPSettings":
        return cls(
            MAX_TEXT_LENGTH=_env_int("NLP_MAX_TEXT_LENGTH", 200_000, 1_000),
            MAX_NLP_LENGTH=_env_int("NLP_MAX_NLP_LENGTH", 50_000, 1_000),
            MAX_CLASSIFICATION_CHARS=_env_int("NLP_MAX_CLASS_CHARS", 3_000, 200),
            MAX_EMBEDDING_CHARS=_env_int("NLP_MAX_EMBED_CHARS", 2_000, 200),
            MAX_ABSTRACT_LENGTH=_env_int("NLP_MAX_ABSTRACT", 2_000, 200),
            MAX_SUMMARY_LENGTH=_env_int("NLP_MAX_SUMMARY", 1_000, 100),
            MAX_KEYWORDS=_env_int("NLP_MAX_KEYWORDS", 15),
            MAX_ENTITIES=_env_int("NLP_MAX_ENTITIES", 100),
            MAX_SECTIONS=_env_int("NLP_MAX_SECTIONS", 30),
            MAX_REFERENCES=_env_int("NLP_MAX_REFERENCES", 80),
            MAX_AUTHORS=_env_int("NLP_MAX_AUTHORS", 12),
            MIN_CONFIDENCE_THRESHOLD=_env_float("NLP_MIN_CONFIDENCE", 0.45),
            EMBEDDER_MODEL=_env_str("NLP_EMBEDDER_MODEL", "intfloat/multilingual-e5-small"),
            CLASSIFIER_MAX_TOKENS=_env_int("NLP_CLASSIFIER_TOKENS", 384, 64),
            DEVICE=_env_str("NLP_DEVICE", "auto"),
            ALLOW_RUNTIME_DOWNLOAD=_env_bool("NLP_ALLOW_MODEL_DOWNLOAD", False),
            KEYBERT_USE_MMR=_env_bool("NLP_KEYBERT_MMR", True),
            KEYBERT_DIVERSITY=_env_float("NLP_KEYBERT_DIVERSITY", 0.55),
            ENABLE_ANALYSIS_CACHE=_env_bool("NLP_CACHE", True),
            ANALYSIS_CACHE_SIZE=_env_int("NLP_CACHE_SIZE", 256),
        )


settings = NLPSettings.from_env()


# ============================================================================
# ҚҰРЫЛҒЫ ТАҢДАУ
# ============================================================================
def resolve_device(preference: str = "auto") -> str:
    """auto → cuda қолжетімді болса cuda, әйтпесе cpu."""
    pref = (preference or "auto").lower()
    if pref in ("cuda", "cpu"):
        if pref == "cuda":
            try:
                import torch
                if not torch.cuda.is_available():
                    return "cpu"
            except Exception:
                return "cpu"
        return pref
    try:
        import torch
        return "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


def device_index(device: str) -> int:
    """HF pipeline үшін: cuda → 0, cpu → -1."""
    return 0 if device.startswith("cuda") else -1


# ============================================================================
# КАТЕГОРИЯЛАР
# ============================================================================
DEFAULT_LABELS: List[str] = [
    "Computer Science", "Artificial Intelligence", "Machine Learning",
    "Biology", "Medicine", "Physics", "Chemistry", "Engineering",
    "Mathematics", "Social Sciences", "Environmental Science",
    "Economics", "Psychology", "Education",
]

DOMAIN_MAP: Dict[str, List[str]] = {
    "Computer Science": ["NLP", "Computer Vision", "Databases", "Networks", "Security", "HCI"],
    "Artificial Intelligence": ["Expert Systems", "Knowledge Representation", "Planning", "Agents"],
    "Machine Learning": ["Deep Learning", "Reinforcement Learning", "Supervised Learning", "Optimization"],
    "Biology": ["Genetics", "Molecular Biology", "Ecology", "Bioinformatics", "Neuroscience"],
    "Medicine": ["Clinical Research", "Pharmacology", "Epidemiology", "Public Health", "Oncology"],
    "Physics": ["Quantum Physics", "Astrophysics", "Condensed Matter", "Particle Physics"],
    "Chemistry": ["Organic Chemistry", "Inorganic Chemistry", "Physical Chemistry", "Catalysis"],
    "Engineering": ["Mechanical", "Electrical", "Civil", "Chemical Engineering", "Robotics"],
    "Mathematics": ["Algebra", "Analysis", "Topology", "Number Theory", "Probability"],
    "Social Sciences": ["Sociology", "Anthropology", "Political Science", "Communication"],
    "Environmental Science": ["Climate Science", "Ecology", "Sustainability", "Energy"],
    "Economics": ["Microeconomics", "Macroeconomics", "Econometrics", "Finance"],
    "Psychology": ["Cognitive Psychology", "Clinical Psychology", "Social Psychology"],
    "Education": ["Pedagogy", "Educational Technology", "Curriculum Design", "Tutoring"],
}

# spaCy модельдері (kk үшін арнайы модель жоқ → мультилингва + ережелер)
SPACY_MODEL_BY_LANG: Dict[str, str] = {
    "en": "en_core_web_sm",
    "ru": "ru_core_news_sm",
    "kk": "xx_ent_wiki_sm",
}
SPACY_FALLBACK_MODEL = "xx_ent_wiki_sm"
SPACY_DISABLED_PIPES = ("parser", "lemmatizer", "textcat")


# ============================================================================
# STOP WORDS (sklearn-ға жарамды ТІЗІМ, "russian" сияқты жол ЕМЕС)
# ============================================================================
ENGLISH_STOP_WORDS: FrozenSet[str] = frozenset({
    "a", "an", "the", "and", "or", "but", "if", "while", "of", "at", "by",
    "for", "with", "about", "against", "between", "into", "through", "during",
    "before", "after", "above", "below", "to", "from", "up", "down", "in",
    "out", "on", "off", "over", "under", "again", "further", "then", "once",
    "here", "there", "when", "where", "why", "how", "all", "any", "both",
    "each", "few", "more", "most", "other", "some", "such", "no", "nor",
    "not", "only", "own", "same", "so", "than", "too", "very", "can", "will",
    "just", "should", "now", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "having", "do", "does", "did", "doing", "would",
    "could", "may", "might", "must", "shall", "this", "that", "these", "those",
    "i", "you", "he", "she", "it", "we", "they", "them", "their", "our", "your",
    "his", "her", "its", "my", "me", "him", "us", "as", "also", "using",
    "based", "paper", "study", "results", "method", "proposed", "show",
})

RUSSIAN_STOP_WORDS: FrozenSet[str] = frozenset({
    "и", "в", "на", "с", "со", "по", "для", "к", "ко", "от", "из", "у", "о",
    "об", "обо", "за", "до", "после", "перед", "между", "через", "над", "под",
    "при", "не", "ни", "но", "а", "или", "да", "нет", "же", "бы", "ли",
    "это", "то", "тот", "та", "те", "такой", "такая", "такое", "такие",
    "который", "которая", "которое", "которые", "что", "как", "так", "его",
    "ее", "её", "их", "свой", "своя", "свое", "свои", "наш", "наша", "наше",
    "наши", "ваш", "ваша", "ваше", "ваши", "мой", "моя", "мое", "мои",
    "он", "она", "оно", "они", "я", "ты", "мы", "вы", "быть", "был", "была",
    "было", "были", "будет", "будут", "есть", "стать", "стал", "стала",
    "мочь", "может", "могут", "должен", "должна", "должно", "должны",
    "этот", "эта", "эти", "весь", "вся", "все", "всё", "каждый", "другой",
    "другая", "другое", "другие", "сам", "сама", "само", "сами", "также",
    "более", "менее", "очень", "можно", "нужно", "статья", "исследование",
    "результаты", "метод", "предложен", "показывает", "работа", "данные",
})

KAZAKH_STOP_WORDS: FrozenSet[str] = frozenset({
    "және", "мен", "бен", "пен", "үшін", "туралы", "бойынша", "арқылы",
    "кезінде", "дейін", "кейін", "бұрын", "соң", "алдында", "артында",
    "ішінде", "сыртында", "үстінде", "астында", "арасында", "қасында",
    "емес", "жоқ", "бар", "немесе", "я", "яки", "бірақ", "сондықтан",
    "себебі", "өйткені", "егер", "онда", "осы", "сол", "мына", "ана", "бұл",
    "ол", "осылар", "солар", "мыналар", "аналар", "мұндай", "сондай",
    "мынандай", "андай", "қандай", "ешқандай", "ешбір", "барлық", "әрбір",
    "кейбір", "бірнеше", "көптеген", "аз", "көп", "сен", "сіз", "олар",
    "біз", "сіздер", "оның", "бұның", "менің", "сенің", "сіздің", "біздің",
    "олардың", "сіздердің", "өз", "өзі", "өзім", "өзің", "өзіңіз", "деген",
    "болып", "болады", "болды", "туралы", "мақала", "зерттеу", "нәтижелер",
    "әдіс", "ұсынылған", "көрсетеді", "жұмыс", "деректер", "жыл", "жылы",
})

STOP_WORDS_BY_LANG: Dict[str, FrozenSet[str]] = {
    "en": ENGLISH_STOP_WORDS,
    "ru": RUSSIAN_STOP_WORDS,
    "kk": KAZAKH_STOP_WORDS,
}


def stop_words_for(language: Optional[str]) -> List[str]:
    """sklearn TfidfVectorizer(stop_words=...) үшін ТІЗІМ қайтарады."""
    lang = (language or "en").split("-")[0].lower()
    primary = STOP_WORDS_BY_LANG.get(lang, ENGLISH_STOP_WORDS)
    if lang == "en":
        return sorted(primary)
    # Мультилингва мәтінде ағылшын сөздері де кездеседі
    return sorted(primary | ENGLISH_STOP_WORDS)


# ============================================================================
# ҒЫЛЫМИ ЛЕКСИКОН (тақырып скорингі үшін)
# ============================================================================
SCIENCE_TITLE_LEXICON: FrozenSet[str] = frozenset({
    # EN
    "study", "analysis", "approach", "method", "model", "system", "algorithm",
    "framework", "network", "learning", "quantum", "neural", "deep", "machine",
    "research", "experiment", "evaluation", "performance", "novel", "efficient",
    "robust", "adaptive", "towards", "via", "using", "based",
    # RU
    "исследование", "анализ", "метод", "подход", "модель", "система",
    "алгоритм", "сеть", "обучение", "машинное", "глубокое", "нейронная",
    "данные", "информация", "вычисление", "научный", "эксперимент",
    "результат", "вывод", "оценка", "эффективность", "новый", "адаптивный",
    # KK
    "зерттеу", "талдау", "әдіс", "тәсіл", "модель", "жүйе", "алгоритм",
    "бағдарлама", "желі", "оқыту", "машиналық", "терең", "нейрондық",
    "деректер", "мәліметтер", "ақпарат", "есептеу", "ғылыми", "эксперимент",
    "нәтиже", "қорытынды", "бағалау", "тиімділік", "жаңа", "бейімделгіш",
})

AFFILIATION_LEXICON: FrozenSet[str] = frozenset({
    "university", "universität", "institute", "laboratory", "department",
    "faculty", "college", "school", "hospital", "center", "centre", "academy",
    "университет", "институт", "лаборатория", "кафедра", "факультет",
    "академия", "центр", "больница", "научный", "исследовательский",
    "университеті", "институты", "лабораториясы", "кафедрасы", "факультеті",
    "академиясы", "орталығы", "ғылыми", "зерттеу",
})

MONTH_NAMES: FrozenSet[str] = frozenset({
    "january", "february", "march", "april", "may", "june", "july",
    "august", "september", "october", "november", "december",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
})

# Kazakh-specific Cyrillic letters (қазақ тілін анықтау үшін)
KAZAKH_SPECIFIC_CHARS: FrozenSet[str] = frozenset("әіңғүұқөһ")

CYRILLIC_LETTERS = "А-Яа-яЁёІіҢңҮүӘәҒғҚқӨөҰұҺһ"
LATIN_LETTERS = "A-Za-z"
ALL_LETTERS = LATIN_LETTERS + CYRILLIC_LETTERS


__all__ = [
    "BASE_DIR", "MODEL_DIR", "TFIDF_MODEL_FILE", "BERT_MODEL_DIR",
    "LABELS_FILE", "EMBEDDER_LOCAL_DIR",
    "NLPSettings", "settings", "resolve_device", "device_index",
    "DEFAULT_LABELS", "DOMAIN_MAP", "SPACY_MODEL_BY_LANG",
    "SPACY_FALLBACK_MODEL", "SPACY_DISABLED_PIPES",
    "ENGLISH_STOP_WORDS", "RUSSIAN_STOP_WORDS", "KAZAKH_STOP_WORDS",
    "STOP_WORDS_BY_LANG", "stop_words_for",
    "SCIENCE_TITLE_LEXICON", "AFFILIATION_LEXICON", "MONTH_NAMES",
    "KAZAKH_SPECIFIC_CHARS", "CYRILLIC_LETTERS", "LATIN_LETTERS", "ALL_LETTERS",
]