from __future__ import annotations

import json
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np

try:
    import spacy

    SPACY_AVAILABLE = True
except ImportError:
    spacy = None
    SPACY_AVAILABLE = False

try:
    from sentence_transformers import SentenceTransformer

    SENTENCE_TRANSFORMERS_AVAILABLE = True
except ImportError:
    SentenceTransformer = None
    SENTENCE_TRANSFORMERS_AVAILABLE = False

try:
    from transformers import (
        AutoModelForSequenceClassification,
        AutoTokenizer,
        pipeline as hf_pipeline,
    )

    TRANSFORMERS_AVAILABLE = True
except ImportError:
    hf_pipeline = None
    AutoTokenizer = None
    AutoModelForSequenceClassification = None
    TRANSFORMERS_AVAILABLE = False

try:
    from keybert import KeyBERT

    KEYBERT_AVAILABLE = True
except ImportError:
    KeyBERT = None
    KEYBERT_AVAILABLE = False

try:
    from langdetect import DetectorFactory, detect

    LANGDETECT_AVAILABLE = True
    DetectorFactory.seed = 0
except ImportError:
    detect = None
    LANGDETECT_AVAILABLE = False

try:
    import joblib
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression

    SKLEARN_AVAILABLE = True
except ImportError:
    TfidfVectorizer = None
    LogisticRegression = None
    joblib = None
    SKLEARN_AVAILABLE = False

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
MODEL_DIR = BASE_DIR / "models"
MODEL_DIR.mkdir(parents=True, exist_ok=True)

TFIDF_MODEL_FILE = MODEL_DIR / "classifier.joblib"
BERT_MODEL_DIR = MODEL_DIR / "bert_classifier"
LABELS_FILE = BERT_MODEL_DIR / "labels.json"

EMBEDDER_MODEL_NAME = "all-MiniLM-L6-v2"
EMBEDDING_DIM = 384

MAX_TEXT_LENGTH = 200_000
MAX_NLP_LENGTH = 50_000
MAX_CLASSIFICATION_LENGTH = 3_000
MAX_EMBEDDING_LENGTH = 2_000
MAX_KEYWORDS = 15
MAX_ENTITIES = 100
MAX_SECTIONS = 20
MAX_REFERENCES = 50
MAX_SUMMARY_LENGTH = 1000
MAX_AUTHORS = 10
MAX_REFERENCE_LENGTH = 1000   # после очистки

MIN_CONFIDENCE_THRESHOLD = 0.5
MIN_CLASSIFICATION_TEXT_LENGTH = 50

DEFAULT_LABELS = [
    "Computer Science", "Artificial Intelligence", "Machine Learning",
    "Biology", "Medicine", "Physics", "Chemistry", "Engineering",
    "Mathematics", "Social Sciences", "Environmental Science",
    "Economics", "Psychology", "Education",
]

DOMAIN_MAP = {
    "Computer Science": ["NLP", "Computer Vision", "Databases", "Networks", "Security", "HCI"],
    "Artificial Intelligence": ["Expert Systems", "Knowledge Representation", "Planning"],
    "Machine Learning": ["Deep Learning", "Reinforcement Learning", "Supervised Learning"],
    "Biology": ["Genetics", "Molecular Biology", "Ecology", "Bioinformatics", "Neuroscience"],
    "Medicine": ["Clinical Research", "Pharmacology", "Epidemiology", "Public Health"],
    "Physics": ["Quantum Physics", "Astrophysics", "Condensed Matter", "Particle Physics"],
    "Chemistry": ["Organic Chemistry", "Inorganic Chemistry", "Physical Chemistry"],
    "Engineering": ["Mechanical", "Electrical", "Civil", "Chemical Engineering"],
    "Mathematics": ["Algebra", "Analysis", "Topology", "Number Theory"],
    "Social Sciences": ["Sociology", "Anthropology", "Political Science"],
    "Environmental Science": ["Climate Science", "Ecology", "Sustainability"],
    "Economics": ["Microeconomics", "Macroeconomics", "Econometrics"],
    "Psychology": ["Cognitive Psychology", "Clinical Psychology", "Social Psychology"],
    "Education": ["Pedagogy", "Educational Technology", "Curriculum Design"],
}

RUSSIAN_STOP_WORDS = {
    "и", "в", "на", "с", "по", "для", "к", "от", "из", "у", "о", "об", "за",
    "до", "после", "перед", "между", "через", "над", "под", "при", "не", "ни",
    "но", "а", "или", "да", "нет", "же", "бы", "ли", "это", "то", "тот", "та",
    "те", "такой", "такая", "такое", "такие", "который", "которая", "которое",
    "которые", "что", "как", "так", "его", "ее", "их", "свой", "своя", "свое",
    "свои", "наш", "наша", "наше", "наши", "ваш", "ваша", "ваше", "ваши",
    "мой", "моя", "мое", "мои", "твой", "твоя", "твое", "твои", "он", "она",
    "оно", "они", "я", "ты", "мы", "вы", "быть", "был", "была", "было", "были",
    "будет", "будут", "есть", "стать", "стал", "стала", "стало", "стали",
    "мочь", "может", "могут", "должен", "должна", "должно", "должны",
    "этот", "эта", "это", "эти", "весь", "вся", "все", "всё", "каждый",
    "другой", "другая", "другое", "другие", "сам", "сама", "само", "сами",
}

KAZAKH_STOP_WORDS = {
    "және", "мен", "бен", "пен", "үшін", "туралы", "бойынша", "арқылы",
    "кезінде", "дейін", "кейін", "бұрын", "соң", "алдында", "артында",
    "ішінде", "сыртында", "үстінде", "астында", "арасында", "қасында",
    "емес", "жоқ", "бар", "немесе", "я", "яки", "бірақ", "сондықтан",
    "себебі", "өйткені", "егер", "онда", "осы", "сол", "мына", "ана", "бұл",
    "ол", "осылар", "солар", "мыналар", "аналар", "мұндай", "сондай",
    "мынандай", "андай", "қандай", "ешқандай", "ешбір", "барлық", "әрбір",
    "кейбір", "бірнеше", "көптеген", "аз", "көп", "мен", "сен", "сіз",
    "олар", "біз", "сіздер", "оның", "бұның", "менің", "сенің", "сіздің",
    "оның", "біздің", "олардың", "сіздердің", "өз", "өзі", "өзім", "өзің",
    "өзіңіз",
}


@dataclass
class MetadataCandidate:
    value: Any
    confidence: float
    source: str

    def __post_init__(self):
        self.confidence = max(0.0, min(1.0, float(self.confidence)))


@dataclass
class ExtractionResult:
    value: Any
    confidence: float
    method: str


# ---- Шаблоны пропуска строк для заголовка ----
TITLE_SKIP_PATTERNS = [
    re.compile(r"^\s*(draft|preprint|submitted|accepted|published|typeset|prepared|compiled)", re.I),
    re.compile(r"^\s*(arxiv|biorxiv|medrxiv|ssrn|repec)", re.I),
    re.compile(r"draft\s+version\s+\w+\s+\d{1,2},?\s+\d{4}", re.I),
    re.compile(r"prepared\s+using\s+\w+\s+style", re.I),
    re.compile(r"typeset\s+using", re.I),
    re.compile(r"©\s*\d{4}", re.I),
    re.compile(r"copyright\s+\d{4}", re.I),
    re.compile(r"january|february|march|april|may|june|july|august|september|october|november|december", re.I),
    re.compile(r"^\s*(abstract|аннотация|аңдатпа|introduction|введение|кіріспе)", re.I),
    re.compile(r"^\s*(keywords|кілт|ключевые|key\swords)", re.I),
    re.compile(r"^\s*(summary|резюме|түйіндеме)", re.I),
    re.compile(r"^\s*(references|библиография|список\s+литературы|литература|әдебиеттер)", re.I),
    re.compile(r"^\s*(conclusion|заключение|қорытынды)", re.I),
    re.compile(r"^\s*(acknowledgment|acknowledgement)", re.I),
    re.compile(r"^\s*\d+\s*(january|february|march|april|may|june|july|august|september|october|november|december)", re.I),
    re.compile(r"^\s*(available\s+online|journal\s+of|ieee\s+transactions|proceedings\s+of|elsevier|springer|mdpi|nature|science\s+direct)", re.I),
    re.compile(r"^\s*(volume|vol\.|issue|pp\.|pages|doi|http|www\.|received|accepted|published\s+online)", re.I),
    re.compile(r"^\s*(ieee|acm|springer|elsevier|wiley|nature|science)", re.I),
    re.compile(r"^\s*(journal|proceedings|conference|transactions|letters)", re.I),
    re.compile(r"^\s*\\(?:title|author|date|maketitle|begin|end|documentclass|usepackage)\b", re.I),
    re.compile(r"^\s*%", re.I),
    re.compile(r"^\s*\$\s*\d+", re.I),
    re.compile(r"^\s*\d+\s*%", re.I),
    re.compile(r"^\s*$", re.I),
    re.compile(r"^\s*-\s*$", re.I),
]

ABSTRACT_PATTERNS = [
    re.compile(
        r"(?:^|\n)\s*(?:ABSTRACT|Abstract|АННОТАЦИЯ|Аннотация|АҢДАТПА|Аңдатпа|SUMMARY|Summary)\s*[:\-\.]?\s*\n?([\s\S]{100,4000}?)(?=\n\s*(?:KEYWORDS?|Keywords|КЛЮЧЕВЫЕ|Ключевые|КІЛТ|Кілт|INTRODUCTION|Introduction|ВВЕДЕНИЕ|Введение|КІРІСПЕ|Кіріспе|1[.\)]\s|\n\n\s*\n))",
        re.I | re.S,
    ),
    re.compile(
        r"(?:^|\n)\s*(?:ABSTRACT|Abstract|АННОТАЦИЯ|Аннотация|АҢДАТПА|Аңдатпа)\s*([\s\S]{100,4000}?)(?=\n\s*\n\s*\n|\n\s*(?:Keywords?|KEYWORDS?|1\.|Introduction|Введение|Кіріспе))",
        re.I | re.S,
    ),
]

AUTHOR_LABEL_PATTERNS = [
    re.compile(r"(?:^|\n)\s*(?:authors?|by|авторы?|автор|written\s+by|авторлары?)\s*[:\-]\s*([^\n]{5,300})", re.I | re.M),
    re.compile(r"(?:^|\n)\s*(?:author\s*\(s\)\s*)[:\-]\s*([^\n]{5,300})", re.I | re.M),
]

ALL_CAPS_PATTERN = re.compile(
    r"\b([A-Z][A-Z]+(?:\s+[A-Z]\.?)?\s+[A-Z][A-Z]+(?:\s*,\s*[A-Z][A-Z]+(?:\s+[A-Z]\.?)?\s+[A-Z][A-Z]+)*)\b"
)

CYRILLIC_AUTHOR_PATTERN = re.compile(
    r"\n\s*([А-ЯЁІҢҮӘҒҚӨҰҺ][а-яёіңүәғқөұһ]+(?:\s+[А-ЯЁІҢҮӘҒҚӨҰҺ]\.?)?\s+"
    r"[А-ЯЁІҢҮӘҒҚӨҰҺ][а-яёіңүәғқөұһ]+"
    r"(?:\s*,\s*[А-ЯЁІҢҮӘҒҚӨҰҺ][а-яёіңүәғқөұһ]+(?:\s+[А-ЯЁІҢҮӘҒҚӨҰҺ]\.?)?\s+"
    r"[А-ЯЁІҢҮӘҒҚӨҰҺ][а-яёіңүәғқөұһ]+)*)\s*\n"
)

AFFILIATION_MARKERS = re.compile(
    r"(email|@|институт|лаборатория|университ|faculty|department|laboratory|institute|college|алматы|казахстан|kz|university|г\.|город|астана|шымкент|қарағанды|назарбаев|научный|исследовательский|кафедра|факультет)", re.I
)

DOI_PATTERNS = [
    re.compile(r"(?:doi|DOI)[:\s]+(10\.\d{4,9}/[^\s)\"']+)", re.I),
    re.compile(r"(10\.\d{4,9}/[^\s)\"']+)"),
    re.compile(r"doi\.org/(10\.\d{4,9}/[^\s)\"']+)", re.I),
    re.compile(r"\\url\s*\{https?://doi\.org/(10\.\d{4,9}/[^\s\}\"']+)\}", re.I),
]

YEAR_PATTERN = re.compile(r"\b(19[5-9]\d|20[0-2]\d)\b")

NUMBERED_SECTION_PATTERN = re.compile(r"(?:^|\n)\s*(\d+(?:\.\d+)*)[.)]\s+([A-ZА-ЯӘІҢҒҮҚӨҺ][^\n]{3,100})")
ROMAN_SECTION_PATTERN = re.compile(r"(?:^|\n)\s*([IVX]+)[.)]\s+([A-Z][^\n]{3,100})")

KEYWORDS_PATTERN = re.compile(
    r"(?:keywords|key\s*words|кілт(?:тік)?\s*сөздер?|ключевые\s*слова?)\s*[:\-\.]?\s*([^\n]{5,500})", re.I
)

# ---- Новые шаблоны для улучшенного извлечения литературы ----
REF_HEADER_PATTERNS = [
    re.compile(r"\b(?:references|bibliography|works\s+cited)\b", re.I),
    re.compile(r"\b(?:список\s+литературы|литература|библиография)\b", re.I),
    re.compile(r"\b(?:пайдаланылған\s+әдебиеттер|әдебиеттер|әдебиеттер\s+тізімі)\b", re.I),
]

# Проверка, похожа ли строка на библиографическую ссылку
REFERENCE_LIKELIHOOD_REGEX = re.compile(
    r"(?:(?:19[5-9]\d|20[0-2]\d)|(?:doi|ISBN|ISSN|arXiv|[Pp]p?\.\s*\d+|[Vv]ol\.?\s*\d+|et\s+al\.?|\(eds?\.?\)|\(\d{4}\))|"
    r"(?:[A-Z][a-z]+,\s+[A-Z]\.)|(?:[А-ЯЁ][а-яё]+,\s+[А-ЯЁ]\.))"
)


def _looks_like_reference(text: str) -> float:
    """Возвращает оценку от 0 до 1, насколько текст похож на библиографическую ссылку."""
    if not text or len(text) < 10:
        return 0.0
    score = 0.0
    if REFERENCE_LIKELIHOOD_REGEX.search(text):
        score += 0.4
    # наличие года
    if YEAR_PATTERN.search(text):
        score += 0.3
    # наличие DOI или URL
    if re.search(r"\b10\.\d{4,9}/", text) or re.search(r"https?://", text):
        score += 0.2
    # структура с инициалами
    if re.search(r"[A-ZА-ЯЁ]\.\s*[A-ZА-ЯЁ]\.", text):
        score += 0.1
    return min(score, 1.0)


class ModelRegistry:
    def __init__(self):
        self._nlp = None
        self._nlp_by_lang: Dict[str, Any] = {}
        self._embedder = None
        self._bert_classifier = None
        self._keybert = None
        self._tfidf_vec = None
        self._tfidf_clf = None
        self._labels = DEFAULT_LABELS.copy()
        self._label2id = {lbl: i for i, lbl in enumerate(self._labels)}
        self._id2label = {i: lbl for i, lbl in enumerate(self._labels)}

    @property
    def nlp(self):
        if self._nlp is None and SPACY_AVAILABLE:
            try:
                self._nlp = spacy.load("en_core_web_sm")
                for pipe in ["parser", "lemmatizer"]:
                    if pipe in self._nlp.pipe_names:
                        self._nlp.disable_pipe(pipe)
                logger.info("✅ spaCy жүктелді (en_core_web_sm)")
            except Exception:
                try:
                    spacy.cli.download("en_core_web_sm")
                    self._nlp = spacy.load("en_core_web_sm")
                    for pipe in ["parser", "lemmatizer"]:
                        if pipe in self._nlp.pipe_names:
                            self._nlp.disable_pipe(pipe)
                    logger.info("✅ spaCy жүктелді және орнатылды")
                except Exception as e:
                    logger.warning(f"⚠️ spaCy қолжетімсіз: {e}")
                    self._nlp = False
        return self._nlp if self._nlp is not False else None

    def get_spacy_model(self, lang: Optional[str] = None):
        if not SPACY_AVAILABLE:
            return None
        key = (lang or "en").split("-")[0].lower()
        if key in ("", "en"):
            return self.nlp
        if key in self._nlp_by_lang:
            return self._nlp_by_lang[key] if self._nlp_by_lang[key] is not False else None
        mapping = {"ru": "ru_core_news_sm", "kk": "xx_ent_wiki_sm"}
        model_name = mapping.get(key, "xx_ent_wiki_sm")
        try:
            m = spacy.load(model_name)
            for pipe in ["parser", "lemmatizer"]:
                if pipe in m.pipe_names:
                    m.disable_pipe(pipe)
            self._nlp_by_lang[key] = m
            logger.info(f"✅ spaCy жүктелді (lang={key}: {model_name})")
            return m
        except Exception:
            try:
                spacy.cli.download(model_name)
                m = spacy.load(model_name)
                for pipe in ["parser", "lemmatizer"]:
                    if pipe in m.pipe_names:
                        m.disable_pipe(pipe)
                self._nlp_by_lang[key] = m
                logger.info(f"✅ spaCy моделі орнатылды және жүктелді: {model_name}")
                return m
            except Exception as e:
                logger.warning(f"⚠️ spaCy моделі қолжетімсіз (lang={key}): {e}")
                self._nlp_by_lang[key] = False
                return None

    @property
    def embedder(self):
        if self._embedder is None and SENTENCE_TRANSFORMERS_AVAILABLE:
            try:
                self._embedder = SentenceTransformer(EMBEDDER_MODEL_NAME)
                logger.info(f"✅ Sentence Transformer жүктелді: {EMBEDDER_MODEL_NAME}")
            except Exception as e:
                logger.warning(f"⚠️ Sentence Transformer қолжетімсіз: {e}")
                self._embedder = False
        return self._embedder if self._embedder is not False else None

    @property
    def bert_classifier(self):
        if self._bert_classifier is None and TRANSFORMERS_AVAILABLE:
            if BERT_MODEL_DIR.exists() and (BERT_MODEL_DIR / "config.json").exists():
                try:
                    tokenizer = AutoTokenizer.from_pretrained(str(BERT_MODEL_DIR))
                    model = AutoModelForSequenceClassification.from_pretrained(str(BERT_MODEL_DIR))
                    self._bert_classifier = hf_pipeline(
                        "text-classification", model=model, tokenizer=tokenizer,
                        truncation=True, max_length=512, top_k=None, device="cpu",
                    )
                    logger.info(f"🔥 BERT классификаторы жүктелді: {BERT_MODEL_DIR}")
                    self._load_labels()
                except Exception as e:
                    logger.warning(f"⚠️ BERT жүктеу сәтсіз: {e}")
                    self._bert_classifier = False
            else:
                logger.info("ℹ️ BERT моделі табылмады")
                self._bert_classifier = False
        return self._bert_classifier if self._bert_classifier is not False else None

    @property
    def keybert(self):
        if self._keybert is None and KEYBERT_AVAILABLE:
            try:
                self._keybert = KeyBERT(model="paraphrase-multilingual-MiniLM-L12-v2")
                logger.info("✅ KeyBERT жүктелді")
            except Exception as e:
                logger.warning(f"⚠️ KeyBERT қолжетімсіз: {e}")
                self._keybert = False
        return self._keybert if self._keybert is not False else None

    @property
    def tfidf_classifier(self) -> Tuple[Any, Any]:
        if self._tfidf_vec is not None and self._tfidf_clf is not None:
            return self._tfidf_vec, self._tfidf_clf
        if TFIDF_MODEL_FILE.exists() and SKLEARN_AVAILABLE:
            try:
                data = joblib.load(TFIDF_MODEL_FILE)
                pipeline = data.get("pipeline")
                if pipeline is not None:
                    self._tfidf_vec = pipeline.named_steps.get("vect")
                    self._tfidf_clf = pipeline.named_steps.get("clf")
                else:
                    self._tfidf_vec = data.get("vectorizer")
                    self._tfidf_clf = data.get("model")
                logger.info("✅ TF-IDF классификаторы жүктелді")
            except Exception as e:
                logger.warning(f"⚠️ TF-IDF жүктеу сәтсіз: {e}")
        return self._tfidf_vec, self._tfidf_clf

    def _load_labels(self):
        if LABELS_FILE.exists():
            try:
                with LABELS_FILE.open("r", encoding="utf-8") as f:
                    data = json.load(f)
                self._labels = data.get("labels", DEFAULT_LABELS)
                self._label2id = data.get("label2id", {lbl: i for i, lbl in enumerate(self._labels)})
                self._id2label = {int(k): v for k, v in data.get("id2label", {}).items()}
                logger.info(f"📋 {LABELS_FILE.name} файлынан {len(self._labels)} label жүктелді")
            except Exception as e:
                logger.warning(f"⚠️ labels.json жүктеу сәтсіз: {e}")

    @property
    def labels(self) -> List[str]:
        return self._labels

    @property
    def label2id(self) -> Dict[str, int]:
        return self._label2id

    @property
    def id2label(self) -> Dict[int, str]:
        return self._id2label


models = ModelRegistry()


def safe_text(text: str, max_length: int = MAX_TEXT_LENGTH) -> str:
    if not text:
        return ""
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_length] if len(text) > max_length else text


def clean_latex_artifacts(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"(?<!\\)%.?(\n|$)", "\n", text)
    text = re.sub(r"(?<!\$)\$(?!\$)(?:[^\$\\]|\\.)*\$(?!\$)", "", text)
    for _ in range(3):
        text = re.sub(r"\\[a-zA-Z]+\{([^{}]*)\}", r"\1", text)
        text = re.sub(r"\\[a-zA-Z]+\{\}", "", text)
    text = text.replace("\\%", "%").replace("\\$", "$").replace("\\&", "&").replace("\\#", "#").replace("\\_", "_").replace("\\{", "{").replace("\\}", "}")
    text = re.sub(r"\\(?:textbf|textit|emph|underline|hline|vspace|hspace|newpage|noindent)\b", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def fix_spaced_letters(text: str) -> str:
    """
    Исправляет разорванные пробелами буквы (характерно для OCR),
    а также удаляет запятые между буквами одного слова.
    """
    if not text:
        return text
    letters = "A-Za-zА-Яа-яЁёІіҢңҮүӘәҒғҚқӨөҰұҺһ"
    # удаление запятых между буквами
    text = re.sub(rf"(?<=[{letters}]),(?=[{letters}])", "", text)
    # склеивание букв, разделённых пробелами (три и более подряд)
    text = re.sub(rf"(?:[{letters}]\s+){{2,}}[{letters}]", lambda m: m.group(0).replace(" ", ""), text)
    # дефисы, разделённые пробелами: "a - b" -> "a-b"
    text = re.sub(r"(\w)\s*-\s*(\w)", r"\1-\2", text)
    return text


def is_valid_doi(doi: str) -> bool:
    return bool(doi) and bool(re.match(r"^10\.\d{4,9}/[^\s]+$", doi))


def format_author_name(name: str) -> str:
    if not name:
        return ""
    name = name.strip()
    if not name:
        return ""
    if name.isupper():
        return " ".join(word.capitalize() for word in name.split())
    if name.islower():
        return name.title()
    return name


def _merge_author_parts(parts: List[str]) -> List[str]:
    if not parts:
        return []
    merged = []
    buffer = ""
    for part in parts:
        part = part.strip().rstrip(",.")
        if re.match(r"^[A-Za-zА-Яа-яЁёІіҢңҮүӘәҒғҚқӨөҰұҺһ]{1,3}$", part):
            buffer += part
        else:
            if buffer:
                merged.append((buffer + " " + part).strip())
                buffer = ""
            else:
                merged.append(part)
    if buffer:
        if merged:
            merged[-1] = merged[-1] + " " + buffer
        else:
            merged.append(buffer)
    return [format_author_name(name) for name in merged if name]


def compute_confidence_score(candidates: List[MetadataCandidate]) -> Tuple[Any, float, str]:
    if not candidates:
        return None, 0.0, "none"
    best = max(candidates, key=lambda c: c.confidence)
    return best.value, best.confidence, best.source


def _log_candidates(name: str, candidates: List[MetadataCandidate]) -> None:
    if not candidates:
        logger.debug(f"No candidates for {name}")
        return
    logger.info(f"🔎 {len(candidates)} candidates for {name}:")
    for c in sorted(candidates, key=lambda x: x.confidence, reverse=True)[:10]:
        try:
            summary = str(c.value)
            if len(summary) > 160:
                summary = summary[:160] + "..."
        except Exception:
            summary = "<unserializable>"
        logger.info(f"   - src={c.source} conf={c.confidence:.2f} val={summary}")


def _is_skip_line(line: str) -> bool:
    if re.search(r"^\s*%", line):
        return True
    if "%" in line and not re.search(r"\d+\s*%\s*$", line) and re.search(r"(?<!\\)%", line):
        return True
    return any(p.search(line) for p in TITLE_SKIP_PATTERNS)


def _score_title_candidate(line: str, position: int, total_lines: int) -> float:
    score = 0.0
    words = line.split()
    n_words = len(words)
    if 5 <= n_words <= 15:
        score += 0.3
    elif 3 <= n_words < 5 or 15 < n_words <= 25:
        score += 0.15
    elif n_words < 3 or n_words > 30:
        score -= 0.3
    position_score = 1.0 - (position / max(total_lines, 1))
    score += 0.25 * position_score
    title_case_words = sum(1 for w in words if w and w[0:1].isupper() and (not w[1:] or w[1:].islower()))
    if n_words > 0 and title_case_words / n_words > 0.5:
        score += 0.2
    elif line.isupper() and n_words >= 3:
        score += 0.08
    if not re.search(r"[\\[\](){}#@]", line):
        score += 0.1
    if not re.search(r"^\s*\d+[.)]\s", line):
        score += 0.05
    if "%" not in line:
        score += 0.1
    else:
        score -= 0.3
    science_words = {
        "study", "analysis", "approach", "method", "model", "system",
        "algorithm", "framework", "network", "learning", "quantum",
        "neural", "deep", "machine", "research", "experiment", "result",
        "evaluation", "performance", "зерттеу", "талдау", "әдіс", "тәсіл",
        "модель", "жүйе", "алгоритм", "бағдарлама", "желі", "оқыту",
        "машиналық", "терең", "нейрондық", "деректер", "мәліметтер",
        "ақпарат", "есептеу", "ғылыми", "эксперимент", "нәтиже",
        "қорытынды", "исследование", "анализ", "метод", "подход",
        "модель", "система", "алгоритм", "программа", "сеть", "обучение",
        "машинное", "глубокое", "нейронная", "данные", "информация",
        "вычисление", "научный", "эксперимент", "результат", "вывод",
    }
    if any(w.lower() in science_words for w in words):
        score += 0.15
    if len(re.findall(r"\b\d+\b", line)) > 2:
        score -= 0.2
    if any(re.search(r"[әіңғүұқөһ]", w) for w in words):
        score += 0.05
    if any(re.search(r"[а-яё]", w) and not re.search(r"[a-z]", w) for w in words):
        score += 0.03
    return max(0.0, min(1.0, score))


def extract_title(lines: List[str], filename: Optional[str] = None, pdf_metadata: Optional[Dict[str, Any]] = None) -> ExtractionResult:
    if pdf_metadata and pdf_metadata.get("title"):
        meta_title = pdf_metadata["title"].strip()
        if len(meta_title) > 10:
            logger.info(f"📌 Тақырып PDF/DOCX метадеректерінен: '{meta_title[:60]}...'")
            return ExtractionResult(value=meta_title, confidence=0.95, method="pdf_metadata")
    candidates = []
    scan_end = min(30, len(lines))
    for i in range(scan_end):
        raw_line = lines[i]
        line = clean_latex_artifacts(raw_line).strip()
        line = fix_spaced_letters(line).strip()
        if not line or len(line) < 15:
            continue
        if _is_skip_line(line) or _is_skip_line(raw_line):
            continue
        if line.count("%") > 1:
            continue
        score = _score_title_candidate(line, i, scan_end)
        if score >= 0.35:
            candidates.append(MetadataCandidate(value=line, confidence=score, source=f"line_{i}_score_{score:.2f}"))
    if candidates:
        _log_candidates("title", candidates)
        value, confidence, source = compute_confidence_score(candidates)
        logger.info(f"📌 Тақырып табылды: '{value[:60]}...' (сенімділік: {confidence:.2f})")
        return ExtractionResult(value=value, confidence=confidence, method=f"scoring:{source}")
    if filename:
        clean_name = re.sub(r"\.[^/.]+$", "", filename)
        clean_name = re.sub(r"[_-]", " ", clean_name).strip()
        if clean_name and len(clean_name) > 5:
            logger.info(f"📌 Тақырып файл атынан: '{clean_name}'")
            return ExtractionResult(value=clean_name, confidence=0.3, method="filename_fallback")
    logger.warning("⚠️ Тақырып табылмады")
    return ExtractionResult(value="Untitled", confidence=0.0, method="default")


def _extract_authors_from_pattern(text: str) -> Optional[List[str]]:
    candidates: List[MetadataCandidate] = []
    text_fixed = fix_spaced_letters(text[:3000])
    for pattern in AUTHOR_LABEL_PATTERNS:
        m = pattern.search(text_fixed)
        if m:
            author_str = m.group(1).strip()
            parts = re.split(r",|\s+and\s+|\s+и\s+|\s+және\s+|;|&", author_str, flags=re.I)
            names = []
            for p in parts:
                s = p.strip()
                if not (3 < len(s) < 60):
                    continue
                if AFFILIATION_MARKERS.search(s):
                    continue
                tokens = s.split()
                if any(re.search(r"\d|[@:/\\]", t) for t in tokens):
                    continue
                if not all(re.match(r"^[A-Za-zА-Яа-яЁёІіҢңҮүӘәҒғҚқӨөҰұҺһ\-\.\s]+$", t) for t in tokens):
                    continue
                names.append(format_author_name(s))
            names = _merge_author_parts(names)
            if names and 1 <= len(names) <= MAX_AUTHORS:
                candidates.append(MetadataCandidate(value=names, confidence=0.9, source="author_label"))
    for match in ALL_CAPS_PATTERN.findall(text_fixed):
        parts = [p.strip() for p in match.split(",")]
        skip_words = {"abstract", "introduction", "references", "acknowledgment", "keywords", "summary", "conclusion"}
        names = []
        for p in parts:
            if not (3 < len(p) < 60):
                continue
            tokens = p.split()
            if any(t.lower() in skip_words for t in tokens):
                continue
            names.append(format_author_name(p))
        names = _merge_author_parts(names)
        if names and 1 <= len(names) <= MAX_AUTHORS:
            candidates.append(MetadataCandidate(value=names, confidence=0.6, source="all_caps"))
    m = CYRILLIC_AUTHOR_PATTERN.search(text_fixed)
    if m:
        parts = re.split(r",|\s+and\s+|\s+и\s+|\s+және\s+|;|&", m.group(1), flags=re.I)
        names = [format_author_name(p.strip()) for p in parts if 3 < len(p.strip()) < 60]
        names = _merge_author_parts(names)
        if names and 1 <= len(names) <= MAX_AUTHORS:
            candidates.append(MetadataCandidate(value=names, confidence=0.75, source="cyrillic_pattern"))
    if candidates:
        _log_candidates("authors", candidates)
        value, confidence, source = compute_confidence_score(candidates)
        return value
    return None


def extract_authors_ner(text: str, language: Optional[str] = None) -> Optional[List[str]]:
    nlp = models.get_spacy_model(language)
    if nlp is None:
        return None
    try:
        snippet = text[:1500]
        doc = nlp(snippet)
        persons = []
        seen = set()
        for ent in doc.ents:
            if ent.label_ in ("PERSON", "PER"):
                name = ent.text.strip()
                if not name or len(name) < 3 or len(name) > 60:
                    continue
                if len(name.split()) < 2:
                    continue
                if re.search(r"\d", name):
                    continue
                normalized = name.lower()
                if normalized in seen:
                    continue
                seen.add(normalized)
                persons.append(format_author_name(name))
                if len(persons) >= MAX_AUTHORS:
                    break
        if persons:
            return _merge_author_parts(persons)
    except Exception as e:
        logger.warning(f"⚠️ NER авторларды шығару сәтсіз: {e}")
    return None


def extract_authors(text: str, lines: List[str], language: Optional[str] = None, pdf_metadata: Optional[Dict[str, Any]] = None) -> ExtractionResult:
    if pdf_metadata and pdf_metadata.get("author"):
        authors_str = pdf_metadata["author"]
        if isinstance(authors_str, list):
            authors = [format_author_name(a) for a in authors_str if a]
        else:
            parts = re.split(r",|;|\band\b|&|и|және", str(authors_str))
            authors = [format_author_name(p.strip()) for p in parts if p.strip()]
        authors = _merge_author_parts(authors)
        if authors and len(authors) <= MAX_AUTHORS:
            logger.info(f"👥 Авторлар PDF/DOCX метадеректерінен: {authors}")
            return ExtractionResult(value=authors, confidence=0.95, method="pdf_metadata")
    ner_result = extract_authors_ner(text, language)
    if ner_result:
        logger.info(f"👥 Авторлар NER арқылы табылды: {ner_result}")
        return ExtractionResult(value=ner_result, confidence=0.85, method="spacy_ner")
    pattern_result = _extract_authors_from_pattern(text)
    if pattern_result:
        logger.info(f"👥 Авторлар паттерн арқылы табылды: {pattern_result}")
        return ExtractionResult(value=pattern_result, confidence=0.75, method="pattern_matching")
    for i, line in enumerate(lines[:10]):
        line = line.strip()
        if not line or len(line) < 5:
            continue
        if _is_skip_line(line):
            continue
        if "," in line or " and " in line.lower() or " и " in line.lower() or " және " in line.lower():
            parts = re.split(r",|\s+and\s+|\s+и\s+|\s+және\s+|;|&", line, flags=re.I)
            names = []
            for p in parts:
                s = p.strip()
                if not (3 < len(s) < 60):
                    continue
                if AFFILIATION_MARKERS.search(s):
                    continue
                tokens = s.split()
                if any(re.search(r"\d|[@:/\\]", t) for t in tokens):
                    continue
                if not all(re.match(r"^[A-Za-zА-Яа-яЁёІіҢңҮүӘәҒғҚқӨөҰұҺһ\-\.\s]+$", t) for t in tokens):
                    continue
                names.append(format_author_name(s))
            names = _merge_author_parts(names)
            if names and 1 <= len(names) <= MAX_AUTHORS:
                logger.info(f"👥 Авторлар эвристика арқылы табылды (жол {i}): {names}")
                return ExtractionResult(value=names, confidence=0.5, method=f"heuristic_line_{i}")
    for i in range(min(8, len(lines))):
        line = lines[i].strip()
        if not line:
            continue
        tokens = line.split()
        if 1 < len(tokens) <= 4:
            if all(re.match(r"^[A-Za-zА-Яа-яЁёІіҢңҮүӘәҒғҚқӨөҰұҺһ]+[-]?[A-Za-zА-Яа-яЁёІіҢңҮүӘәҒғҚқӨөҰұҺһ]*$", t) for t in tokens):
                next_line = lines[i+1] if i+1 < len(lines) else ""
                if re.search(r"(laborator|лаборатори|лаборатория|институт|университ|department|laboratory|institute|faculty|email|@|алматы|казахстан|kz|university|college|научный|исследовательский|кафедра)", next_line, re.I):
                    name = format_author_name(line)
                    logger.info(f"👥 Автор табылды (эвристика: name+affiliation, жол {i}): {name}")
                    return ExtractionResult(value=[name], confidence=0.85, method=f"heuristic_name_affiliation_line_{i}")
    logger.warning("⚠️ Авторлар табылмады")
    return ExtractionResult(value=["Автор не указан"], confidence=0.0, method="default")


def extract_abstract(text: str, title: Optional[str] = None) -> ExtractionResult:
    clean_text = fix_spaced_letters(clean_latex_artifacts(text))
    for pattern in ABSTRACT_PATTERNS:
        m = pattern.search(clean_text)
        if m:
            abstract = m.group(1).strip()
            abstract = re.sub(r"\s+", " ", abstract)
            if len(abstract) > 100:
                if len(abstract) > 2000:
                    abstract = abstract[:2000].rsplit(" ", 1)[0]
                logger.info(f"📝 Аннотация табылды ({len(abstract)} таңба)")
                return ExtractionResult(value=abstract, confidence=0.9, method="regex_pattern")
    latex_abstract = re.search(r"\\abstract\s*\{([\s\S]{100,3000}?)\}", text, re.I)
    if latex_abstract:
        abstract = clean_latex_artifacts(latex_abstract.group(1)).strip()
        if len(abstract) > 100:
            logger.info("📝 Аннотация LaTeX \\abstract командасынан табылды")
            return ExtractionResult(value=abstract[:2000], confidence=0.85, method="latex_abstract_command")
    m = re.search(r"\b(?:ABSTRACT|Abstract|АННОТАЦИЯ|Аннотация|АҢДАТПА|Аңдатпа)\s*:?\s*\n(.*?)(?=\n\s*(?:\d+[.)]\s|INTRODUCTION|Introduction|KEYWORDS|Keywords|ВВЕДЕНИЕ|Введение|КІРІСПЕ|Кіріспе)\b|\Z)", clean_text, re.I | re.S)
    if m:
        abstract = m.group(1).strip()
        abstract = re.sub(r"\s+", " ", abstract)
        if len(abstract) > 100:
            if len(abstract) > 2000:
                abstract = abstract[:2000].rsplit(" ", 1)[0]
            logger.info("📝 Аннотация ABSTRACT сөзі бойынша табылды")
            return ExtractionResult(value=abstract, confidence=0.85, method="abstract_word")
    if title:
        idx = clean_text.find(title)
        if idx != -1:
            after_title = clean_text[idx+len(title):]
            lines = after_title.splitlines()
            start_idx = 0
            for i, line in enumerate(lines):
                if re.search(r"(university|institute|department|email|@|лаборатория|институт|университет|кафедра|факультет)", line, re.I):
                    continue
                if line.strip():
                    start_idx = i
                    break
            after_clean = "\n".join(lines[start_idx:]).strip()
            intro_match = re.search(r"(?:(?:^|\n)\s*(?:1[.)]\s*)?(?:INTRODUCTION|Introduction|ВВЕДЕНИЕ|Введение|КІРІСПЕ|Кіріспе)\b)", after_clean, re.I | re.M)
            if intro_match:
                block = after_clean[:intro_match.start()].strip()
            else:
                block = after_clean[:2000].strip()
            block = re.sub(r"\b(?:ABSTRACT|Abstract|АННОТАЦИЯ|Аннотация|АҢДАТПА|Аңдатпа)\s*:?\s*", "", block, flags=re.I)
            block = re.sub(r"\s+", " ", block).strip()
            if 150 <= len(block) <= 4000:
                logger.info("📝 Аннотация тақырып пен Introduction арасындағы блоктан")
                return ExtractionResult(value=block[:2000], confidence=0.5, method="title_to_intro_block")
            paragraphs = [p.strip() for p in after_title.split("\n\n") if p.strip()]
            for p in paragraphs[:10]:
                if re.match(r"^\s*(abstract|introduction|keywords|введение|аннотация)", p, re.I):
                    continue
                if 200 <= len(p) <= 3000:
                    logger.info("📝 Аннотация тақырыптан кейінгі алғашқы абзацтан")
                    return ExtractionResult(value=p[:2000], confidence=0.4, method="first_paragraph_after_title")
    paragraphs = [p.strip() for p in clean_text.split("\n\n") if p.strip()]
    if paragraphs:
        first_paragraphs = paragraphs[:15]
        if first_paragraphs:
            best = max(first_paragraphs, key=len)
            if 150 <= len(best) <= 3000:
                logger.info("📝 Аннотация мәтін басындағы ең ұзын абзац ретінде")
                return ExtractionResult(value=best[:2000], confidence=0.35, method="longest_early_paragraph")
    logger.warning("⚠️ Аннотация табылмады")
    return ExtractionResult(value="", confidence=0.0, method="none")


def extract_keywords(text: str, language: Optional[str] = None, top_k: int = MAX_KEYWORDS) -> ExtractionResult:
    lang = (language or "en").lower()
    if lang == "ru":
        stop_words = list(RUSSIAN_STOP_WORDS) + ["english"]
    elif lang == "kk":
        stop_words = list(KAZAKH_STOP_WORDS) + ["english", "russian"]
    else:
        stop_words = "english"
    clean_text_header = fix_spaced_letters(text[:5000])
    m = KEYWORDS_PATTERN.search(clean_text_header)
    if m:
        kw_str = m.group(1).strip()
        parts = re.split(r"[,;•·]|\band\b|и|және", kw_str, flags=re.I)
        keywords = [p.strip() for p in parts if 2 < len(p.strip()) < 50 and not p.strip().isdigit()]
        merged = []
        i = 0
        while i < len(keywords):
            kw = keywords[i].strip()
            if len(kw) <= 3 and not kw.isdigit():
                if merged:
                    merged[-1] = merged[-1] + " " + kw
                elif i+1 < len(keywords):
                    keywords[i+1] = kw + " " + keywords[i+1]
            else:
                merged.append(kw)
            i += 1
        keywords = merged
        if keywords:
            logger.info(f"🔑 {len(keywords)} кілт сөз құжаттан табылды")
            return ExtractionResult(value=keywords[:top_k], confidence=0.95, method="document_keywords")
    keybert = models.keybert
    if keybert is not None:
        try:
            input_text = safe_text(text, 3000)
            extracted = keybert.extract_keywords(input_text, keyphrase_ngram_range=(1,2), stop_words=stop_words, top_n=top_k, use_mmr=True, diversity=0.5)
            if extracted:
                keywords = [kw[0] for kw in extracted]
                logger.info(f"🔑 {len(keywords)} кілт сөз KeyBERT арқылы шығарылды")
                return ExtractionResult(value=keywords, confidence=0.85, method="keybert_mmr")
        except Exception as e:
            logger.warning(f"⚠️ KeyBERT шығару сәтсіз: {e}")
    if TfidfVectorizer is not None:
        try:
            vec = TfidfVectorizer(max_features=200, stop_words=stop_words, ngram_range=(1,2), min_df=1, max_df=0.9)
            X = vec.fit_transform([safe_text(text, 5000)])
            words = vec.get_feature_names_out()
            scores = X.toarray()[0]
            top_indices = scores.argsort()[-top_k:][::-1]
            keywords = [words[i] for i in top_indices if scores[i] > 0]
            if keywords:
                logger.info(f"🔑 {len(keywords)} кілт сөз TF-IDF арқылы шығарылды")
                return ExtractionResult(value=keywords, confidence=0.5, method="tfidf")
        except Exception as e:
            logger.warning(f"⚠️ TF-IDF кілт сөздерді шығару сәтсіз: {e}")
    logger.warning("⚠️ Кілт сөздер табылмады")
    return ExtractionResult(value=[], confidence=0.0, method="none")


def extract_sections(text: str) -> ExtractionResult:
    sections = []
    seen_titles = set()
    clean_text = fix_spaced_letters(text)
    for m in NUMBERED_SECTION_PATTERN.finditer(clean_text):
        number = m.group(1)
        title = m.group(2).strip()
        if title.lower() in seen_titles:
            continue
        seen_titles.add(title.lower())
        sections.append({"number": number, "title": title, "level": number.count(".")+1})
        if len(sections) >= MAX_SECTIONS:
            break
    if len(sections) < 3:
        for m in ROMAN_SECTION_PATTERN.finditer(clean_text):
            number = m.group(1)
            title = m.group(2).strip()
            if title.lower() in seen_titles:
                continue
            seen_titles.add(title.lower())
            sections.append({"number": number, "title": title, "level": 1})
            if len(sections) >= MAX_SECTIONS:
                break
    if len(sections) < 3:
        for line in clean_text.splitlines():
            line = line.strip()
            if line and 5 < len(line) < 80 and line.isupper() and not line.isdigit() and line.lower() not in seen_titles and not _is_skip_line(line):
                seen_titles.add(line.lower())
                sections.append({"number": None, "title": line.title(), "level": 1})
                if len(sections) >= MAX_SECTIONS:
                    break
    if sections:
        logger.info(f"📑 {len(sections)} бөлім табылды")
        return ExtractionResult(value=sections, confidence=0.8 if any(s.get("number") for s in sections) else 0.5, method="pattern_matching")
    return ExtractionResult(value=[], confidence=0.0, method="none")


def extract_references(text: str) -> ExtractionResult:
    """
    Извлекает список литературы, устойчивый к отсутствию явного заголовка.
    Сначала ищет заголовок (предпочитает последнее вхождение),
    затем применяет нумерованный парсинг, а при неудаче – запасные методы,
    включая поиск в последней части документа даже без заголовка.
    """
    clean_text = fix_spaced_letters(text)

    # 1. Поиск заголовка раздела литературы
    # Ищем все вхождения любого из вариантов, выбираем самое последнее (ближе к концу документа)
    header_matches = []
    for pattern in REF_HEADER_PATTERNS:
        for m in pattern.finditer(clean_text):
            header_matches.append((m.start(), m.end(), m.group()))
    if header_matches:
        # предпочитаем последнее вхождение, если документ достаточно длинный
        header_matches.sort(key=lambda x: x[0])
        best = header_matches[-1] if len(clean_text) > 2000 else header_matches[0]
        start_pos = best[1]
        logger.info(f"🔎 Найден заголовок '{best[2]}' на позиции {best[0]}")
    else:
        start_pos = -1

    # 2. Если заголовок найден, берём тело после него, иначе берём последние 30% документа
    if start_pos != -1:
        # берем от заголовка до конца (или 50000 символов)
        body = clean_text[start_pos:start_pos + 50000]
        # удаляем первую строку (сам заголовок) – уже отрезан по индексу
        # но если заголовок занимал несколько строк? В простом случае ок.
        # добавим обрезку пустых строк в начале
        body = body.strip()
    else:
        # fallback: последние 30000 символов
        fallback_len = min(30000, len(clean_text))
        body = clean_text[-fallback_len:] if fallback_len > 0 else ""
        logger.info("🔎 Заголовок не найден, анализ последних 30000 символов документа")

    if not body:
        return ExtractionResult(value=[], confidence=0.0, method="none")

    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]

    # 3. Нумерованный парсинг
    refs = _extract_numbered_refs(lines)

    if refs:
        cleaned = _clean_refs(refs)
        if cleaned:
            logger.info(f"📚 {len(cleaned)} әдебиет табылды (нумерованный)")
            return ExtractionResult(value=cleaned[:MAX_REFERENCES], confidence=0.9, method="numbered")

    # 4. Простая обработка: каждая строка как ссылка, если она похожа
    simple_refs = _extract_simple_lines(lines)
    if simple_refs:
        cleaned = _clean_refs(simple_refs)
        if cleaned:
            logger.info(f"📚 {len(cleaned)} әдебиет табылды (строки-кандидаты)")
            return ExtractionResult(value=cleaned[:MAX_REFERENCES], confidence=0.7, method="simple_lines")

    # 5. Разбивка по точке + заглавная буква (с улучшенной защитой от сокращений)
    split_refs = _extract_by_period_split(lines)
    if split_refs:
        cleaned = _clean_refs(split_refs)
        if cleaned:
            logger.info(f"📚 {len(cleaned)} әдебиет табылды (разбиение по точке+заглавная)")
            return ExtractionResult(value=cleaned[:MAX_REFERENCES], confidence=0.65, method="split_by_period")

    # 6. Поиск паттерна [1] ... в последней части исходного текста (работает и без заголовка)
    bracket_refs = _extract_bracket_pattern(clean_text)
    if bracket_refs:
        cleaned = _clean_refs(bracket_refs)
        if cleaned:
            logger.info(f"📚 {len(cleaned)} әдебиет жақша паттерні арқылы табылды")
            return ExtractionResult(value=cleaned[:MAX_REFERENCES], confidence=0.6, method="bracket_pattern")

    logger.warning("⚠️ Әдебиеттер тізімі табылмады")
    return ExtractionResult(value=[], confidence=0.0, method="none")


def _extract_numbered_refs(lines: List[str]) -> List[str]:
    """Извлекает нумерованные ссылки (включая \bibitem), объединяя многострочные."""
    refs = []
    current = []
    for line in lines:
        # Начало новой ссылки
        if re.match(r"^[\[\(]?\d{1,3}[\]\)\.]\s", line) or \
           re.match(r"^\d{1,3}[a-z]?\.\s", line) or \
           line.startswith("\\bibitem"):
            if current:
                ref = " ".join(current).strip()
                if 10 < len(ref) < MAX_REFERENCE_LENGTH:
                    refs.append(ref)
            if line.startswith("\\bibitem"):
                line = re.sub(r"\\bibitem(\{[^}]*\})?", "", line).strip()
            current = [line]
        else:
            current.append(line)
        # Прерываем на явных признаках конца секции
        if re.match(r"^(appendix|приложение|қосымша|acknowledgment|acknowledgement)", line, re.I):
            break
    if current:
        ref = " ".join(current).strip()
        if 10 < len(ref) < MAX_REFERENCE_LENGTH:
            refs.append(ref)
    return refs


def _extract_simple_lines(lines: List[str]) -> List[str]:
    """Строки длиной от 20 до MAX_REFERENCE_LENGTH, с минимальной проверкой на релевантность."""
    candidates = []
    for ln in lines:
        ln_clean = re.sub(r"\s+", " ", ln).strip()
        if 20 < len(ln_clean) < MAX_REFERENCE_LENGTH and _looks_like_reference(ln_clean) > 0.1:
            candidates.append(ln_clean)
    return candidates


def _extract_by_period_split(lines: List[str]) -> List[str]:
    """
    Разбивает склеенный текст по точке, за которой следует заглавная буква/цифра,
    избегая распространённых сокращений (et al., vol., pp., etc.).
    """
    combined = " ".join(lines)
    # Защита от разрыва на "et al." и подобных
    protected = re.sub(r'(?<=\bet\s)al\.', 'al<PROTECT>', combined, flags=re.I)
    protected = re.sub(r'(?<=\bvol)\.', 'vol<PROTECT>', protected, flags=re.I)
    protected = re.sub(r'(?<=\bpp)\.', 'pp<PROTECT>', protected, flags=re.I)
    protected = re.sub(r'(?<=\beds?)\.', 'eds<PROTECT>', protected, flags=re.I)
    protected = re.sub(r'(?<=\bibid)\.', 'ibid<PROTECT>', protected, flags=re.I)
    # Разделение по точке + пробел + заглавная буква/цифра
    parts = re.split(r'\.\s+(?=[A-ZА-ЯЁІҢҮӘҒҚӨҰҺ\d])', protected)
    # Восстановление защищённых точек
    parts = [p.replace('<PROTECT>', '.') for p in parts]
    # Склеиваем обратно точку для всех частей, кроме первой
    fixed = []
    for i, part in enumerate(parts):
        if i > 0 and not re.match(r'^\s*[A-ZА-ЯЁІҢҮӘҒҚӨҰҺ\d]', part):
            # если по какой-то причине заглавной нет, точку не добавляем отдельно
            fixed.append(part)
        else:
            fixed.append((". " + part.strip()) if i > 0 else part.strip())
    candidates = []
    for chunk in fixed:
        chunk = re.sub(r"\s+", " ", chunk).strip()
        if 25 < len(chunk) < MAX_REFERENCE_LENGTH and _looks_like_reference(chunk) > 0.2:
            candidates.append(chunk)
    return candidates


def _extract_bracket_pattern(text: str) -> List[str]:
    """
    Ищет конструкции вида [1] Текст ссылки в последних 20000 символах.
    Работает как для латиницы, так и для кириллицы.
    """
    last_part = text[-20000:] if len(text) > 20000 else text
    # Поддержка [1], (1) и последующего текста с заглавной буквы (латиница или кириллица)
    pattern = r'[\[\(](\d{1,3})[\]\)]\s*([A-ZА-ЯЁІҢҮӘҒҚӨҰҺ][^\n]{25,500})'
    matches = re.findall(pattern, last_part)
    refs = []
    for m in matches:
        candidate = m[1].strip()
        if 25 < len(candidate) < MAX_REFERENCE_LENGTH:
            refs.append(candidate)
    # Убираем дубликаты
    seen = set()
    uniq = []
    for r in refs:
        if r not in seen:
            seen.add(r)
            uniq.append(r)
    return uniq if len(uniq) >= 2 else []  # минимум 2 ссылки, чтобы избежать случайностей


def _clean_refs(refs: List[str]) -> List[str]:
    """Очистка, обрезка и фильтрация финального списка ссылок."""
    cleaned = []
    for r in refs:
        r = re.sub(r"\s+", " ", r)
        r = clean_latex_artifacts(r)
        if len(r) > MAX_REFERENCE_LENGTH:
            r = r[:MAX_REFERENCE_LENGTH].rsplit(" ", 1)[0]  # обрезаем по последнему пробелу
        # минимальная длина после очистки
        if len(r) < 15:
            continue
        # оценка похожести на ссылку
        if _looks_like_reference(r) < 0.1:
            continue
        cleaned.append(r)
    # Удаляем повторы
    unique = list(dict.fromkeys(cleaned))
    return unique


def extract_doi(text: str) -> ExtractionResult:
    for pattern in DOI_PATTERNS:
        m = pattern.search(text[:5000])
        if m:
            doi = m.group(1).strip().rstrip(").,;:")
            if is_valid_doi(doi):
                logger.info(f"🔗 DOI табылды: {doi}")
                return ExtractionResult(value=doi, confidence=0.95, method="regex")
    return ExtractionResult(value=None, confidence=0.0, method="none")


def extract_year(text: str) -> ExtractionResult:
    search_text = text[:5000]
    years = YEAR_PATTERN.findall(search_text)
    if years:
        year_counts = Counter(years)
        most_common_year = year_counts.most_common(1)[0][0]
        logger.info(f"📅 Жыл табылды: {most_common_year}")
        return ExtractionResult(value=int(most_common_year), confidence=0.85, method="frequency")
    return ExtractionResult(value=datetime.now().year, confidence=0.1, method="current_year_fallback")


def detect_language(text: str) -> ExtractionResult:
    if LANGDETECT_AVAILABLE:
        try:
            sample = safe_text(text, 1000)
            lang = detect(sample)
            lang_map = {"en":"en","ru":"ru","kk":"kk","de":"de","fr":"fr","es":"es","it":"it","pt":"pt","zh-cn":"zh","zh-tw":"zh","ja":"ja","ko":"ko","ar":"ar","tr":"tr"}
            normalized = lang_map.get(lang.lower(), lang)
            logger.info(f"🌍 Тіл анықталды: {normalized}")
            return ExtractionResult(value=normalized, confidence=0.9, method="langdetect")
        except Exception:
            pass
    sample = text[:2000].lower()
    if re.search(r"[әіңғүұқөһ]", sample):
        return ExtractionResult(value="kk", confidence=0.8, method="char_heuristic")
    if re.search(r"[а-яё]", sample):
        return ExtractionResult(value="ru", confidence=0.7, method="char_heuristic")
    return ExtractionResult(value="en", confidence=0.3, method="default")


def extract_entities(text: str) -> ExtractionResult:
    nlp = models.nlp
    if nlp is None:
        return ExtractionResult(value=[], confidence=0.0, method="no_spacy")
    try:
        sample = safe_text(text, MAX_NLP_LENGTH)
        doc = nlp(sample)
        entities = []
        seen = set()
        for ent in doc.ents:
            ent_text = ent.text.strip()
            if len(ent_text) < 2 or len(ent_text) > 100:
                continue
            key = (ent_text.lower(), ent.label_)
            if key in seen:
                continue
            seen.add(key)
            entities.append({"text": ent_text, "type": ent.label_, "score": 0.9})
            if len(entities) >= MAX_ENTITIES:
                break
        if entities:
            logger.info(f"🏷️ {len(entities)} NER нысаны табылды")
            return ExtractionResult(value=entities, confidence=0.85, method="spacy_ner")
    except Exception as e:
        logger.warning(f"⚠️ NER нысандарды шығару сәтсіз: {e}")
    return ExtractionResult(value=[], confidence=0.0, method="none")


def generate_summary(text: str, n_sentences: int = 3, language: Optional[str] = None) -> ExtractionResult:
    if not text or len(text) < 100:
        return ExtractionResult(value="", confidence=0.0, method="too_short")
    if TfidfVectorizer is None:
        return ExtractionResult(value=safe_text(text, MAX_SUMMARY_LENGTH), confidence=0.2, method="fallback_raw")
    try:
        sentences = re.split(r"(?<=[.!?])\s+", text)
        sentences = [s.strip() for s in sentences if 30 < len(s.strip()) < 500]
        if len(sentences) < 3:
            return ExtractionResult(value=safe_text(text, MAX_SUMMARY_LENGTH), confidence=0.3, method="raw_text")
        lang = (language or "en").lower()
        if lang == "ru":
            stop_words = "russian"
        elif lang == "kk":
            stop_words = list(KAZAKH_STOP_WORDS) + ["russian", "english"]
        else:
            stop_words = "english"
        vec = TfidfVectorizer(stop_words=stop_words)
        X = vec.fit_transform(sentences)
        tfidf_scores = X.sum(axis=1).A1
        n = len(sentences)
        position_weights = np.array([1.5 if i < 3 else (1.2 if i >= n-2 else 1.0) for i in range(n)])
        combined_scores = tfidf_scores * position_weights
        top_indices = combined_scores.argsort()[-n_sentences:][::-1]
        top_indices = sorted(top_indices)
        summary = " ".join(sentences[i] for i in top_indices)[:MAX_SUMMARY_LENGTH]
        logger.info(f"📝 Саммари генерацияланды ({len(summary)} таңба)")
        return ExtractionResult(value=summary, confidence=0.7, method="position_weighted_tfidf")
    except Exception as e:
        logger.warning(f"⚠️ Саммари генерациясы сәтсіз: {e}")
        return ExtractionResult(value=safe_text(text, MAX_SUMMARY_LENGTH), confidence=0.2, method="fallback_raw")


def classify_document(text: str, title: str = "", abstract: str = "", keywords: Optional[List[str]] = None, full_text: str = "", language: Optional[str] = None) -> ExtractionResult:
    parts = []
    if title:
        parts.append(title)
    if abstract:
        parts.append(abstract[:500])
    if keywords:
        parts.append(" ".join(keywords)[:300])
    if full_text:
        parts.append(safe_text(full_text, 1500))
    classification_input = " ".join(parts)[:2000]
    if len(classification_input.strip()) < MIN_CLASSIFICATION_TEXT_LENGTH:
        return ExtractionResult(value={"label":"unknown","confidence":0.0,"scores":{},"model_used":"none"}, confidence=0.0, method="too_short")
    bert_classifier = models.bert_classifier
    if bert_classifier is not None:
        try:
            results = bert_classifier(classification_input)
            if isinstance(results, list) and results:
                if isinstance(results[0], list):
                    results = results[0]
                if isinstance(results[0], dict) and "label" in results[0] and "score" in results[0]:
                    top = results[0]
                    top_label = top["label"]
                    top_score = float(top["score"])
                    scores = {r["label"]: round(float(r["score"]), 4) for r in results}
                    if top_label in models.labels and top_score >= MIN_CONFIDENCE_THRESHOLD:
                        logger.info(f"🎯 Классификация (BERT): {top_label} (сенімділік: {top_score:.2f})")
                        return ExtractionResult(value={"label":top_label,"confidence":round(top_score,4),"scores":scores,"model_used":"bert"}, confidence=top_score, method="scibert_finetuned")
        except Exception as e:
            logger.warning(f"⚠️ BERT классификациясы сәтсіз: {e}")
    vec, clf = models.tfidf_classifier
    if vec is not None and clf is not None:
        try:
            lang = (language or "en").lower()
            nlp = models.nlp
            if nlp is not None:
                doc = nlp(safe_text(classification_input, 100000))
                tokens = [t.lemma_.lower() for t in doc if t.is_alpha and not t.is_stop and len(t.lemma_) > 2]
                processed = " ".join(tokens)
            else:
                processed = re.sub(r"\s+", " ", classification_input.lower())
                processed = re.sub(r"[^\w\s]", " ", processed)
            X = vec.transform([processed])
            label = clf.predict(X)[0]
            confidence = 0.5
            if hasattr(clf, "predict_proba"):
                proba = clf.predict_proba(X)[0]
                confidence = round(float(max(proba)), 4)
            logger.info(f"🎯 Классификация (TF-IDF): {label} (сенімділік: {confidence:.2f})")
            return ExtractionResult(value={"label":label,"confidence":confidence,"scores":{},"model_used":"tfidf"}, confidence=confidence, method="tfidf_fallback")
        except Exception as e:
            logger.warning(f"⚠️ TF-IDF классификациясы сәтсіз: {e}")
    return ExtractionResult(value={"label":"unknown","confidence":0.0,"scores":{},"model_used":"none"}, confidence=0.0, method="no_model")


def get_embedding(text: str) -> ExtractionResult:
    embedder = models.embedder
    if embedder is None:
        return ExtractionResult(value=None, confidence=0.0, method="no_embedder")
    try:
        sample = safe_text(text, MAX_EMBEDDING_LENGTH)
        emb = embedder.encode(sample, convert_to_numpy=True)
        if emb is not None and len(emb) == EMBEDDING_DIM:
            logger.info(f"🔢 Эмбеддинг генерацияланды ({EMBEDDING_DIM}D)")
            return ExtractionResult(value=emb.tolist(), confidence=0.95, method="sentence_bert")
    except Exception as e:
        logger.warning(f"⚠️ Эмбеддинг генерациясы сәтсіз: {e}")
    return ExtractionResult(value=None, confidence=0.0, method="error")


def detect_domain(text: str, category: str) -> Optional[str]:
    if not category or category == "unknown":
        return None
    domains = DOMAIN_MAP.get(category, [])
    if not domains:
        return category
    text_lower = text.lower()
    scores = {d: text_lower.count(d.lower()) for d in domains}
    best_domain = max(scores, key=scores.get)
    return best_domain if scores[best_domain] > 0 else domains[0]


def analyze_document(text: str, filename: Optional[str] = None, file_metadata: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    logger.info("=" * 60)
    logger.info("🔬 NLP талдау басталды")
    if not text or len(text.strip()) < 50:
        logger.warning("⚠️ Талдау үшін мәтін тым қысқа")
        return _empty_metadata(filename)
    lines = text.splitlines()
    safe_full_text = safe_text(text)
    language_result = detect_language(safe_full_text)
    detected_lang = language_result.value
    title_result = extract_title(lines, filename, pdf_metadata=file_metadata)
    authors_result = extract_authors(safe_full_text, lines, language=detected_lang, pdf_metadata=file_metadata)
    if isinstance(file_metadata, dict):
        if not title_result.value or title_result.confidence < 0.5:
            fm_title = file_metadata.get("title") or file_metadata.get("Title")
            if fm_title:
                title_result = ExtractionResult(value=str(fm_title), confidence=0.9, method="file_metadata")
        if not authors_result.value or authors_result.confidence < 0.6:
            fm_auth = file_metadata.get("author") or file_metadata.get("authors")
            if fm_auth:
                if isinstance(fm_auth, list):
                    authors_result = ExtractionResult(value=[format_author_name(a) for a in fm_auth], confidence=0.85, method="file_metadata")
                else:
                    parts = re.split(r",|;|\band\b|&|и|және", str(fm_auth))
                    authors_result = ExtractionResult(value=[format_author_name(p.strip()) for p in parts if p.strip()], confidence=0.85, method="file_metadata")
    abstract_result = extract_abstract(safe_full_text, title=title_result.value)
    keywords_result = extract_keywords(safe_full_text, language=detected_lang)
    sections_result = extract_sections(safe_full_text)
    references_result = extract_references(safe_full_text)
    doi_result = extract_doi(safe_full_text)
    year_result = extract_year(safe_full_text)
    entities_result = extract_entities(safe_full_text)
    summary_result = generate_summary(abstract_result.value or safe_full_text, language=detected_lang)
    classification_result = classify_document(
        text=text, title=title_result.value or "", abstract=abstract_result.value or "",
        keywords=keywords_result.value or [], full_text=safe_full_text, language=detected_lang,
    )
    embedding_input = " ".join(filter(None, [
        str(title_result.value) if title_result.value else "",
        str(abstract_result.value) if abstract_result.value else "",
        " ".join(keywords_result.value) if keywords_result.value else "",
    ])) or safe_full_text[:2000]
    embedding_result = get_embedding(embedding_input)
    classification = classification_result.value or {}
    category = classification.get("label", "unknown")
    domain = detect_domain(safe_full_text, category)
    logger.info("=" * 60)
    return {
        "filename": filename,
        "title": title_result.value,
        "authors": authors_result.value or [],
        "abstract": abstract_result.value or "",
        "keywords": keywords_result.value or [],
        "sections": sections_result.value or [],
        "references": references_result.value or [],
        "num_references": len(references_result.value or []),
        "doi": doi_result.value,
        "language": language_result.value,
        "year": year_result.value,
        "classification": classification,
        "embedding": embedding_result.value,
        "entities": entities_result.value or [],
        "summary": summary_result.value or "",
        "domain": domain,
        "status": "published",
        "ml_version": "server-4.0-senior",
        "_confidence": {
            "title": title_result.confidence,
            "authors": authors_result.confidence,
            "abstract": abstract_result.confidence,
            "keywords": keywords_result.confidence,
            "sections": sections_result.confidence,
            "references": references_result.confidence,
            "doi": doi_result.confidence,
            "year": year_result.confidence,
            "language": language_result.confidence,
            "classification": classification_result.confidence,
            "embedding": embedding_result.confidence,
        },
        "_methods": {
            "title": title_result.method,
            "authors": authors_result.method,
            "abstract": abstract_result.method,
            "keywords": keywords_result.method,
            "sections": sections_result.method,
            "references": references_result.method,
        },
    }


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
        "classification": {"label": "unknown", "confidence": 0.0, "scores": {}, "model_used": "none"},
        "embedding": None,
        "entities": [],
        "summary": "",
        "domain": None,
        "status": "unknown",
        "ml_version": "server-4.0-senior",
        "_confidence": {},
        "_methods": {},
    }


def export_as_xml(metadata: Dict[str, Any]) -> str:
    import xml.etree.ElementTree as ET
    root = ET.Element("publication")
    for key in ("title", "doi", "language", "year"):
        v = metadata.get(key)
        if v:
            el = ET.SubElement(root, key)
            el.text = str(v)
    authors = metadata.get("authors", [])
    if authors:
        authors_el = ET.SubElement(root, "authors")
        for author in authors:
            ael = ET.SubElement(authors_el, "author")
            ael.text = author
    abstract = metadata.get("abstract")
    if abstract:
        ab = ET.SubElement(root, "abstract")
        ab.text = abstract
    keywords = metadata.get("keywords", [])
    if keywords:
        kwel = ET.SubElement(root, "keywords")
        for k in keywords:
            kel = ET.SubElement(kwel, "keyword")
            kel.text = k
    refs = metadata.get("references", [])
    if refs:
        rel = ET.SubElement(root, "references")
        for r in refs:
            ref_el = ET.SubElement(rel, "ref")
            ref_el.text = r
    cls = metadata.get("classification", {})
    if cls and cls.get("label"):
        cel = ET.SubElement(root, "classification")
        ET.SubElement(cel, "label").text = cls.get("label", "")
        if cls.get("confidence") is not None:
            ET.SubElement(cel, "confidence").text = str(cls["confidence"])
        if cls.get("model_used"):
            ET.SubElement(cel, "model").text = cls["model_used"]
    return ET.tostring(root, encoding="utf-8").decode("utf-8")


def export_as_bibtex(metadata: Dict[str, Any]) -> str:
    title = metadata.get("title", "")
    authors = " and ".join(metadata.get("authors", []))
    year = metadata.get("year") or ""
    doi = metadata.get("doi") or ""
    keywords = metadata.get("keywords", [])
    abstract = metadata.get("abstract", "")
    first_author = (metadata.get("authors") or ["anon"])[0].split()[-1]
    key = re.sub(r"[^a-zA-Z0-9]", "", first_author) + str(year or "")
    bib = f"@article{{{key},\n"
    bib += f"  title = {{{title}}},\n"
    if authors:
        bib += f"  author = {{{authors}}},\n"
    if year:
        bib += f"  year = {{{year}}},\n"
    if doi:
        bib += f"  doi = {{{doi}}},\n"
    if keywords:
        bib += f"  keywords = {{{', '.join(keywords)}}},\n"
    if abstract:
        bib += f"  abstract = {{{abstract[:500]}}},\n"
    bib += "}\n"
    return bib


def export_as_dublin_core(metadata: Dict[str, Any]) -> str:
    parts = ['<?xml version="1.0" encoding="UTF-8"?>', '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">']
    if metadata.get("title"):
        parts.append(f"  <dc:title>{metadata['title']}</dc:title>")
    for author in metadata.get("authors", []):
        parts.append(f"  <dc:creator>{author}</dc:creator>")
    if metadata.get("abstract"):
        parts.append(f"  <dc:description>{metadata['abstract']}</dc:description>")
    for kw in metadata.get("keywords", []):
        parts.append(f"  <dc:subject>{kw}</dc:subject>")
    if metadata.get("year"):
        parts.append(f"  <dc:date>{metadata['year']}</dc:date>")
    if metadata.get("doi"):
        parts.append(f"  <dc:identifier>doi:{metadata['doi']}</dc:identifier>")
    if metadata.get("language"):
        parts.append(f"  <dc:language>{metadata['language']}</dc:language>")
    parts.append("</metadata>")
    return "\n".join(parts)


def ensure_models():
    logger.info("🔄 ML модельдері инициализациялануда...")
    _ = models.nlp
    _ = models.embedder
    _ = models.bert_classifier
    _ = models.keybert
    _ = models.tfidf_classifier
    logger.info(f"📋 Қолжетімді label'дер: {models.labels}")
    logger.info("✅ Барлық модельдер инициализацияланды")


__all__ = [
    "ModelRegistry", "models", "ExtractionResult", "MetadataCandidate",
    "analyze_document", "extract_title", "extract_authors", "extract_abstract",
    "extract_keywords", "extract_sections", "extract_references", "extract_doi",
    "extract_year", "detect_language", "extract_entities", "generate_summary",
    "classify_document", "get_embedding", "detect_domain",
    "export_as_xml", "export_as_bibtex", "export_as_dublin_core", "ensure_models",
]