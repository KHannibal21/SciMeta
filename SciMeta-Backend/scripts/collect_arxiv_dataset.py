#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta — ArXiv датасетін жинау (Production v5.0)
=================================================

ТҮЗЕТІЛГЕН МӘСЕЛЕЛЕР:
    ✅ Дедупликация бір проходта (index() жоқ, O(n))
    ✅ CSV append-режимі: жадты тазалау ДЕРЕКТЕРДІ ЖОЙМАЙДЫ
    ✅ FileLock контентияда exception көтереді (параллель жазу болмайды)
    ✅ Тұрақты шығыс文件名 → --resume жұмыс істейді
    ✅ _load_existing бір рет (тек индекс құру үшін)
    ✅ Oversample бір рет қолданылады
    ✅ Метка лимитіне жеткенде категориялар ШЫНМЕН өткізіледі
    ✅ Тіл сүзгісі тек сенімді анықтауда; unknown → сақталады
    ✅ min/max-length параметрлері шынымен қолданылады
    ✅ primary_category сақталады → квоталар дұрыс есептеледі
    ✅ random.Random(seed) — глобаль RNG бүлінбейді
    ✅ Streaming arxiv results + shutdown тексеруі
    ✅ Манифест + метка бойынша жетіспеушілік есебі

Қолдану:
    python scripts/collect_arxiv_dataset.py --all-categories --total-max 15000 --balance-by label
    python scripts/collect_arxiv_dataset.py --categories cs.AI cs.LG --max 500
    python scripts/collect_arxiv_dataset.py --label "Machine Learning" --label-count 1000
    python scripts/collect_arxiv_dataset.py --all-categories --total-max 15000 --dry-run
    python scripts/collect_arxiv_dataset.py --resume

Автор: SciMeta Team
Нұсқа: 5.0.0
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import logging
import math
import os
import random
import re
import signal
import sys
import threading
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

try:
    from app import env as _env  # noqa: F401
except Exception:
    pass

# ============================================================================
# КІТАПХАНАЛАР
# ============================================================================
_MISSING: List[str] = []


def _try_import(name: str) -> Any:
    try:
        return __import__(name, fromlist=["*"])
    except Exception as exc:  # noqa: BLE001
        _MISSING.append(f"{name} ({exc.__class__.__name__})")
        return None


arxiv = _try_import("arxiv")
ARXIV_AVAILABLE = arxiv is not None

_langdetect = _try_import("langdetect")
if _langdetect is not None:
    detect = _langdetect.detect
    _langdetect.DetectorFactory.seed = 0
    LANGDETECT_AVAILABLE = True
else:
    detect = None
    LANGDETECT_AVAILABLE = False

_tqdm_mod = _try_import("tqdm")
tqdm = getattr(_tqdm_mod, "tqdm", None) if _tqdm_mod else None
TQDM_AVAILABLE = tqdm is not None

fcntl = _try_import("fcntl")
FCNTL_AVAILABLE = fcntl is not None
msvcrt = _try_import("msvcrt")
MSVCRT_AVAILABLE = msvcrt is not None

# ============================================================================
# ЛОГТАУ
# ============================================================================
LOGS_DIR = BASE_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(
            LOGS_DIR / f"collect_{datetime.now():%Y%m%d_%H%M%S}.log", encoding="utf-8"
        ),
    ],
)
logger = logging.getLogger("collect_arxiv")


# ============================================================================
# КАНОНДЫҚ БЕЛГІЛЕР (app/nlp/config.py-дан)
# ============================================================================
def _load_backend_labels() -> Optional[List[str]]:
    path = BASE_DIR / "app" / "nlp" / "config.py"
    if not path.exists():
        return None
    try:
        name = "scimeta_cfg_collect"
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return list(getattr(module, "DEFAULT_LABELS", [])) or None
    except Exception as exc:  # noqa: BLE001
        logger.warning("backend config жүктелмеді: %s", exc)
        return None


# ============================================================================
# ARXIV → ІШКІ БЕЛГІ
# ============================================================================
ARXIV_CATEGORY_MAPPING: Dict[str, str] = {
    # Computer Science
    "cs": "Computer Science",
    "cs.AI": "Artificial Intelligence",
    "cs.AR": "Computer Science", "cs.CC": "Computer Science",
    "cs.CE": "Computer Science", "cs.CG": "Computer Science",
    "cs.CL": "Computer Science", "cs.CR": "Computer Science",
    "cs.CV": "Computer Science", "cs.CY": "Computer Science",
    "cs.DB": "Computer Science", "cs.DC": "Computer Science",
    "cs.DL": "Computer Science", "cs.DM": "Computer Science",
    "cs.DS": "Computer Science", "cs.ET": "Computer Science",
    "cs.FL": "Computer Science", "cs.GL": "Computer Science",
    "cs.GR": "Computer Science", "cs.GT": "Computer Science",
    "cs.HC": "Computer Science", "cs.IR": "Computer Science",
    "cs.IT": "Computer Science", "cs.LG": "Machine Learning",
    "cs.LO": "Computer Science", "cs.MA": "Computer Science",
    "cs.MM": "Computer Science", "cs.MS": "Computer Science",
    "cs.NA": "Computer Science", "cs.NE": "Computer Science",
    "cs.NI": "Computer Science", "cs.OH": "Computer Science",
    "cs.OS": "Computer Science", "cs.PF": "Computer Science",
    "cs.PL": "Computer Science", "cs.RO": "Engineering",
    "cs.SC": "Computer Science", "cs.SD": "Computer Science",
    "cs.SE": "Computer Science", "cs.SI": "Computer Science",
    "cs.SY": "Engineering",
    # Physics
    "physics": "Physics",
    "astro-ph": "Physics", "astro-ph.CO": "Physics", "astro-ph.EP": "Physics",
    "astro-ph.GA": "Physics", "astro-ph.HE": "Physics", "astro-ph.IM": "Physics",
    "astro-ph.SR": "Physics",
    "cond-mat": "Physics", "cond-mat.dis-nn": "Physics",
    "cond-mat.mes-hall": "Physics", "cond-mat.mtrl-sci": "Physics",
    "cond-mat.other": "Physics", "cond-mat.quant-gas": "Physics",
    "cond-mat.soft": "Physics", "cond-mat.stat-mech": "Physics",
    "cond-mat.str-el": "Physics", "cond-mat.supr-con": "Physics",
    "gr-qc": "Physics", "hep-ex": "Physics", "hep-lat": "Physics",
    "hep-ph": "Physics", "hep-th": "Physics",
    "nucl-ex": "Physics", "nucl-th": "Physics", "quant-ph": "Physics",
    "physics.acc-ph": "Physics", "physics.ao-ph": "Physics",
    "physics.app-ph": "Physics", "physics.atom-ph": "Physics",
    "physics.bio-ph": "Biology", "physics.chem-ph": "Chemistry",
    "physics.class-ph": "Physics", "physics.comp-ph": "Physics",
    "physics.data-an": "Physics", "physics.ed-ph": "Education",
    "physics.flu-dyn": "Physics", "physics.gen-ph": "Physics",
    "physics.geo-ph": "Physics", "physics.hist-ph": "Social Sciences",
    "physics.ins-det": "Physics", "physics.med-ph": "Medicine",
    "physics.optics": "Physics", "physics.plasm-ph": "Physics",
    "physics.pop-ph": "Physics", "physics.soc-ph": "Social Sciences",
    "physics.space-ph": "Physics",
    # Mathematics
    "math": "Mathematics",
    "math.AC": "Mathematics", "math.AG": "Mathematics", "math.AP": "Mathematics",
    "math.AT": "Mathematics", "math.CA": "Mathematics", "math.CO": "Mathematics",
    "math.CT": "Mathematics", "math.CV": "Mathematics", "math.DG": "Mathematics",
    "math.DS": "Mathematics", "math.FA": "Mathematics", "math.GM": "Mathematics",
    "math.GN": "Mathematics", "math.GR": "Mathematics", "math.GT": "Mathematics",
    "math.HO": "Mathematics", "math.IT": "Mathematics", "math.KT": "Mathematics",
    "math.LO": "Mathematics", "math.MG": "Mathematics", "math.MP": "Mathematics",
    "math.NA": "Mathematics", "math.NT": "Mathematics", "math.OA": "Mathematics",
    "math.OC": "Mathematics", "math.PR": "Mathematics", "math.QA": "Mathematics",
    "math.RA": "Mathematics", "math.RT": "Mathematics", "math.SG": "Mathematics",
    "math.SP": "Mathematics", "math.ST": "Mathematics",
    # Statistics
    "stat": "Mathematics", "stat.AP": "Mathematics", "stat.CO": "Mathematics",
    "stat.ME": "Mathematics", "stat.ML": "Machine Learning",
    "stat.OT": "Mathematics", "stat.TH": "Mathematics",
    # Biology
    "q-bio": "Biology", "q-bio.BM": "Biology", "q-bio.CB": "Biology",
    "q-bio.GN": "Biology", "q-bio.MN": "Biology", "q-bio.NC": "Biology",
    "q-bio.OT": "Biology", "q-bio.PE": "Biology", "q-bio.QM": "Biology",
    "q-bio.SC": "Biology", "q-bio.TO": "Biology",
    # Economics / Finance
    "econ": "Economics", "econ.EM": "Economics", "econ.GN": "Economics",
    "econ.TH": "Economics",
    "q-fin": "Economics", "q-fin.CP": "Economics", "q-fin.EC": "Economics",
    "q-fin.GN": "Economics", "q-fin.MF": "Economics", "q-fin.PM": "Economics",
    "q-fin.PR": "Economics", "q-fin.RM": "Economics", "q-fin.ST": "Economics",
    "q-fin.TR": "Economics",
    # Engineering
    "eess": "Engineering", "eess.AS": "Engineering", "eess.IV": "Engineering",
    "eess.SP": "Engineering", "eess.SY": "Engineering",
    # Nonlinear
    "nlin": "Physics", "nlin.AO": "Physics", "nlin.CD": "Physics",
    "nlin.CG": "Physics", "nlin.PS": "Physics", "nlin.SI": "Physics",
    # Legacy
    "cmp-lg": "Computer Science", "alg-geom": "Mathematics",
    "chao-dyn": "Physics", "adap-org": "Physics", "patt-sol": "Physics",
    "funct-an": "Mathematics", "solv-int": "Physics", "supr-con": "Physics",
    "bayes-an": "Mathematics", "chem-ph": "Chemistry", "mtrl-th": "Physics",
    "ao-sci": "Physics", "atom-ph": "Physics", "plasm-ph": "Physics",
    "comp-gas": "Physics",
}

_FALLBACK_LABELS: List[str] = [
    "Computer Science", "Artificial Intelligence", "Machine Learning",
    "Biology", "Medicine", "Physics", "Chemistry", "Engineering",
    "Mathematics", "Social Sciences", "Environmental Science",
    "Economics", "Psychology", "Education",
]

ALL_POSSIBLE_LABELS: List[str] = _load_backend_labels() or _FALLBACK_LABELS

DOI_PATTERN = re.compile(r"^10\.\d{4,9}/[^\s]+$")
_WS_RE = re.compile(r"\s+")
_LATEX_INLINE = re.compile(r"\$[^$]+\$")
_LATEX_PAREN = re.compile(r"\\\((.+?)\\\)", re.DOTALL)
_LATEX_BRACKET = re.compile(r"\\\[(.+?)\\\]", re.DOTALL)
_ALLOWED_CHARS = re.compile(
    r"[^\w\s.,;:!?()\-'\"/$\\%+=<>@\[\]{}&*^~`|\u0080-\uFFFF]"
)

CSV_FIELDNAMES: List[str] = [
    "text", "label", "title", "abstract", "authors", "source", "source_id",
    "published", "doi", "url", "keywords", "language", "primary_category",
    "text_hash", "title_hash",
]

DEFAULT_OUTPUT_NAME = "arxiv_dataset.csv"


# ============================================================================
# ДЕРЕКТЕР МОДЕЛІ
# ============================================================================
def clean_text(text: Optional[str]) -> str:
    """LaTeX + артық бос орындар + басқару таңбалары."""
    if not text or not isinstance(text, str):
        return ""
    text = _LATEX_INLINE.sub(" ", text)
    text = _LATEX_PAREN.sub(" ", text)
    text = _LATEX_BRACKET.sub(" ", text)
    text = _WS_RE.sub(" ", text)
    text = _ALLOWED_CHARS.sub("", text)
    return text.strip()


def detect_language(text: str) -> Tuple[str, bool]:
    """(код, сенімді_ме). Сенімсіз болса ('unknown', False) → сүзгіден өтеді."""
    if not text or len(text) < 80:
        return "unknown", False
    if not LANGDETECT_AVAILABLE:
        return "unknown", False
    sample = text[:1200]
    sample = _LATEX_INLINE.sub(" ", sample)
    sample = re.sub(r"\d+", " ", sample)
    sample = re.sub(r"[^\w\s]", " ", sample)
    sample = _WS_RE.sub(" ", sample).strip()
    if len(sample) < 80:
        return "unknown", False
    try:
        probs = _langdetect.detect_langs(sample)
        if not probs:
            return "unknown", False
        best = probs[0]
        return str(best.lang), float(best.prob) >= 0.80
    except Exception:  # noqa: BLE001
        return "unknown", False


@dataclass
class Paper:
    text: str
    label: str
    title: str
    abstract: str
    authors: List[str]
    source: str
    source_id: str
    published: Optional[str] = None
    doi: Optional[str] = None
    url: Optional[str] = None
    keywords: List[str] = field(default_factory=list)
    language: Optional[str] = None
    primary_category: Optional[str] = None

    _text_hash: Optional[str] = field(default=None, init=False, repr=False)
    _title_hash: Optional[str] = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        if not self.source_id:
            raise ValueError("source_id бос болмауы тиіс")
        self.text = clean_text(self.text)
        self.title = clean_text(self.title)
        self.abstract = clean_text(self.abstract)
        self._text_hash = self._hash(self.text)
        self._title_hash = self._hash(self.title.lower())

    @staticmethod
    def _hash(value: str) -> str:
        normalized = _WS_RE.sub(" ", value).strip()
        return hashlib.sha1(normalized.encode("utf-8")).hexdigest()

    @property
    def text_hash(self) -> str:
        if self._text_hash is None:
            self._text_hash = self._hash(self.text)
        return self._text_hash

    @property
    def title_hash(self) -> str:
        if self._title_hash is None:
            self._title_hash = self._hash(self.title.lower())
        return self._title_hash

    def to_row(self) -> Dict[str, str]:
        return {
            "text": self.text,
            "label": self.label,
            "title": self.title,
            "abstract": self.abstract,
            "authors": ", ".join(self.authors),
            "source": self.source,
            "source_id": self.source_id,
            "published": self.published or "",
            "doi": self.doi or "",
            "url": self.url or "",
            "keywords": ", ".join(self.keywords),
            "language": self.language or "",
            "primary_category": self.primary_category or "",
            "text_hash": self.text_hash,
            "title_hash": self.title_hash,
        }


# ============================================================================
# ФАЙЛ БЛОКТАУЫ
# ============================================================================
class FileLock:
    """Контентия кезінде RuntimeError көтереді (үнсіз өтпейді)."""

    def __init__(self, lock_file: Path) -> None:
        self.lock_file = lock_file
        self._fd: Optional[int] = None

    def acquire(self) -> None:
        self.lock_file.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(self.lock_file), os.O_CREAT | os.O_RDWR, 0o644)
        try:
            if FCNTL_AVAILABLE:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            elif MSVCRT_AVAILABLE:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                logger.warning("Файл блоктау қолжетімсіз — параллель іске қоспаңыз")
        except (OSError, IOError) as exc:
            os.close(fd)
            raise RuntimeError(
                f"Басқа процесс жұмыс істеп жатыр ({self.lock_file}): {exc}"
            ) from exc
        self._fd = fd
        os.write(fd, str(os.getpid()).encode("ascii").ljust(16, b" "))

    def release(self) -> None:
        if self._fd is None:
            return
        try:
            if FCNTL_AVAILABLE:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            elif MSVCRT_AVAILABLE:
                try:
                    os.lseek(self._fd, 0, os.SEEK_SET)
                    msvcrt.locking(self._fd, msvcrt.LK_UNLCK, 1)
                except Exception:  # noqa: BLE001
                    pass
        finally:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None
            try:
                self.lock_file.unlink(missing_ok=True)
            except OSError:
                pass

    def __enter__(self) -> "FileLock":
        self.acquire()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.release()


# ============================================================================
# ЧЕКПОИНТ
# ============================================================================
class CheckpointManager:
    """Атомарлы сақтау; тек жолдар (hash/id) сақталады — жад үнемді."""

    def __init__(self, checkpoint_file: Path) -> None:
        self.path = checkpoint_file
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.is_symlink():
            self.path = self.path.resolve()
        self.temp = self.path.with_suffix(f".tmp.{os.getpid()}")
        self.backup = self.path.with_suffix(".backup")
        self.data = self._load()

    def _empty(self) -> Dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        return {
            "collected_ids": set(), "collected_hashes": set(),
            "title_hashes": set(), "dois": set(),
            "progress": {}, "start_time": now, "last_update": now,
        }

    def _load(self) -> Dict[str, Any]:
        if not self.path.exists():
            return self._empty()
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                raw = json.load(handle)
            if not {"collected_ids", "collected_hashes", "title_hashes"} <= set(raw):
                logger.warning("Чекпоинт құрылымы бұзылған — жаңасын жасаймыз")
                return self._empty()
            state = self._empty()
            for key in ("collected_ids", "collected_hashes", "title_hashes", "dois"):
                state[key] = set(raw.get(key, []))
            state["progress"] = dict(raw.get("progress", {}))
            state["start_time"] = raw.get("start_time", state["start_time"])
            logger.info(
                "Чекпоинт жүктелді: %d id, %d text-hash",
                len(state["collected_ids"]), len(state["collected_hashes"]),
            )
            return state
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Чекпоинт оқылмады: %s", exc)
            return self._empty()

    def save(self) -> None:
        self.data["last_update"] = datetime.now(timezone.utc).isoformat()
        payload = {
            "collected_ids": sorted(self.data["collected_ids"]),
            "collected_hashes": sorted(self.data["collected_hashes"]),
            "title_hashes": sorted(self.data["title_hashes"]),
            "dois": sorted(self.data["dois"]),
            "progress": self.data["progress"],
            "start_time": self.data["start_time"],
            "last_update": self.data["last_update"],
        }
        try:
            if self.path.exists():
                try:
                    self.backup.write_bytes(self.path.read_bytes())
                except OSError as exc:
                    logger.warning("Чекпоинт резерв көшірмесі сәтсіз: %s", exc)
            with self.temp.open("w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(self.temp, self.path)
        except OSError as exc:
            logger.error("Чекпоинт сақталмады: %s", exc)
            self.temp.unlink(missing_ok=True)

    def add(self, paper: Paper) -> None:
        self.data["collected_ids"].add(paper.source_id)
        self.data["collected_hashes"].add(paper.text_hash)
        self.data["title_hashes"].add(paper.title_hash)
        if paper.doi:
            self.data["dois"].add(paper.doi)

    def seen_id(self, value: str) -> bool:
        return bool(value) and value in self.data["collected_ids"]

    def seen_text(self, value: str) -> bool:
        return bool(value) and value in self.data["collected_hashes"]

    def seen_title(self, value: str) -> bool:
        return bool(value) and value in self.data["title_hashes"]

    def seen_doi(self, value: Optional[str]) -> bool:
        return bool(value) and value in self.data["dois"]

    def progress(self, category: str) -> int:
        return int(self.data["progress"].get(category, 0))

    def set_progress(self, category: str, count: int) -> None:
        self.data["progress"][category] = int(count)

    def stats(self) -> Dict[str, Any]:
        return {
            "total_ids": len(self.data["collected_ids"]),
            "total_text_hashes": len(self.data["collected_hashes"]),
            "total_title_hashes": len(self.data["title_hashes"]),
            "total_dois": len(self.data["dois"]),
            "progress": dict(self.data["progress"]),
            "start_time": self.data["start_time"],
            "last_update": self.data["last_update"],
        }


# ============================================================================
# CSV ЖАЗУШЫ (append + атомарлы қайта жазу)
# ============================================================================
class DatasetWriter:
    """
    Жадта тек ИНДЕКС сақталады, жолдар бірден дискіге қосылады.
    Сондықтан 'жадты тазалау' деректерді жоймайды.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.ids: Set[str] = set()
        self.text_hashes: Set[str] = set()
        self.title_hashes: Set[str] = set()
        self.dois: Set[str] = set()
        self.label_counts: Counter = Counter()
        self.category_counts: Counter = Counter()
        self.row_count = 0
        self._handle: Optional[Any] = None
        self._writer: Optional[csv.DictWriter] = None

    def index_existing(self) -> int:
        """Бар CSV-ді оқып индекс құрады (жолдарды жадта ҰСТАМАЙДЫ)."""
        if not self.path.exists():
            return 0
        count = 0
        with self.path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                sid = (row.get("source_id") or "").strip()
                if not sid:
                    continue
                self.ids.add(sid)
                if row.get("text_hash"):
                    self.text_hashes.add(row["text_hash"])
                if row.get("title_hash"):
                    self.title_hashes.add(row["title_hash"])
                if row.get("doi"):
                    self.dois.add(row["doi"])
                self.label_counts[row.get("label") or "unknown"] += 1
                self.category_counts[row.get("primary_category") or "unknown"] += 1
                count += 1
        self.row_count = count
        logger.info("Бар датасет индекстелді: %d жол", count)
        return count

    def _ensure_open(self) -> None:
        if self._handle is not None:
            return
        exists = self.path.exists() and self.path.stat().st_size > 0
        self._handle = self.path.open("a", encoding="utf-8", newline="")
        self._writer = csv.DictWriter(
            self._handle, fieldnames=CSV_FIELDNAMES, extrasaction="ignore"
        )
        if not exists:
            self._writer.writeheader()
            self._handle.flush()

    def append(self, papers: List[Paper]) -> int:
        if not papers:
            return 0
        self._ensure_open()
        assert self._writer is not None and self._handle is not None
        written = 0
        for paper in papers:
            row = paper.to_row()
            # Бір физикалық жол = бір жазба (балансирлеу offset арқылы оқиды)
            row = {k: _WS_RE.sub(" ", str(v)).strip() for k, v in row.items()}
            self._writer.writerow(row)
            self.ids.add(paper.source_id)
            self.text_hashes.add(paper.text_hash)
            self.title_hashes.add(paper.title_hash)
            if paper.doi:
                self.dois.add(paper.doi)
            self.label_counts[paper.label] += 1
            self.category_counts[paper.primary_category or "unknown"] += 1
            written += 1
        self._handle.flush()
        os.fsync(self._handle.fileno())
        self.row_count += written
        return written

    def close(self) -> None:
        if self._handle is not None:
            try:
                self._handle.flush()
                os.fsync(self._handle.fileno())
            except OSError:
                pass
            self._handle.close()
            self._handle = None
            self._writer = None

    def read_index(self) -> List[Tuple[int, str, str]]:
        """(offset, label, primary_category) — балансирлеу үшін жеңіл индекс."""
        out: List[Tuple[int, str, str]] = []
        with self.path.open("r", encoding="utf-8-sig", newline="") as handle:
            header = handle.readline()
            if not header:
                return out
            fields = next(csv.reader([header]))
            try:
                i_label = fields.index("label")
                i_cat = fields.index("primary_category")
            except ValueError:
                i_label, i_cat = 1, -1
            while True:
                offset = handle.tell()
                line = handle.readline()
                if not line:
                    break
                if not line.strip():
                    continue
                try:
                    values = next(csv.reader([line]))
                except (csv.Error, StopIteration):
                    continue
                label = values[i_label] if i_label < len(values) else "unknown"
                cat = (
                    values[i_cat]
                    if 0 <= i_cat < len(values) and values[i_cat]
                    else "unknown"
                )
                out.append((offset, label, cat))
        return out

    def rewrite(self, offsets: Iterable[int]) -> int:
        """Таңдалған offset-терді атомарлы түрде қайта жазады."""
        wanted = sorted(set(offsets))
        temp = self.path.with_suffix(f".tmp.{os.getpid()}")
        backup = self.path.with_suffix(".backup")
        self.close()
        if self.path.exists():
            try:
                backup.write_bytes(self.path.read_bytes())
            except OSError as exc:
                logger.warning("CSV резерв көшірмесі сәтсіз: %s", exc)

        kept = 0
        with self.path.open("r", encoding="utf-8-sig", newline="") as src:
            header = src.readline()
            with temp.open("w", encoding="utf-8", newline="") as dst:
                dst.write(header)
                for offset in wanted:
                    src.seek(offset)
                    line = src.readline()
                    if line:
                        dst.write(line)
                        kept += 1
                dst.flush()
                os.fsync(dst.fileno())
        os.replace(temp, self.path)

        self.ids.clear()
        self.text_hashes.clear()
        self.title_hashes.clear()
        self.dois.clear()
        self.label_counts.clear()
        self.category_counts.clear()
        self.row_count = 0
        self.index_existing()
        logger.info("CSV қайта жазылды: %d жол", kept)
        return kept


# ============================================================================
# ARXIV КОЛЛЕКТОРЫ
# ============================================================================
class ArxivCollector:
    MAX_RETRIES = 3
    BASE_DELAY = 5.0
    MAX_DELAY = 45.0

    def __init__(
        self,
        fetch_limit: int,
        checkpoint: CheckpointManager,
        writer: DatasetWriter,
        shutdown: threading.Event,
        rng: random.Random,
        *,
        max_authors: int = 10,
        min_text_length: int = 100,
        max_text_length: int = 10000,
        languages: Optional[Set[str]] = None,
        min_year: int = 2010,
        page_size: int = 100,
        delay_seconds: float = 3.0,
    ) -> None:
        if not ARXIV_AVAILABLE:
            raise ImportError("arxiv орнатылмаған: pip install arxiv")
        self.fetch_limit = max(1, fetch_limit)
        self.checkpoint = checkpoint
        self.writer = writer
        self.shutdown = shutdown
        self.rng = rng
        self.max_authors = max_authors
        self.min_text_length = min_text_length
        self.max_text_length = max_text_length
        self.languages = languages
        self.min_year = min_year
        self.client = arxiv.Client(
            page_size=min(page_size, 200),
            delay_seconds=delay_seconds,
            num_retries=2,
        )
        self.stats: Counter = Counter()

    def _backoff(self, attempt: int) -> None:
        delay = min(self.MAX_DELAY, self.BASE_DELAY * (2 ** (attempt - 1)))
        delay += self.rng.uniform(0, self.BASE_DELAY * 0.5)
        logger.debug("Күту %.2fs (талпыныс %d)", delay, attempt)
        deadline = time.monotonic() + delay
        while time.monotonic() < deadline and not self.shutdown.is_set():
            time.sleep(min(0.5, deadline - time.monotonic()))

    def _iter_results(self, category: str) -> Iterable[Any]:
        search = arxiv.Search(
            query=f"cat:{category}",
            max_results=self.fetch_limit,
            sort_by=arxiv.SortCriterion.SubmittedDate,
            sort_order=arxiv.SortOrder.Descending,
        )
        last_error: Optional[Exception] = None
        for attempt in range(1, self.MAX_RETRIES + 1):
            if self.shutdown.is_set():
                return
            try:
                yield from self.client.results(search)
                return
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                logger.warning(
                    "arXiv API қате (%s, талп. %d/%d): %s",
                    category, attempt, self.MAX_RETRIES, exc,
                )
                if attempt < self.MAX_RETRIES and not self.shutdown.is_set():
                    self._backoff(attempt)
        logger.error("%s: нәтиже алынбады (%s)", category, last_error)

    def collect(self, category: str, fallback_label: str, target: int) -> List[Paper]:
        logger.info("📚 %s → %s (мақсат %d, fetch %d)",
                    category, fallback_label, target, self.fetch_limit)
        papers: List[Paper] = []
        current_year = datetime.now(timezone.utc).year

        iterator = self._iter_results(category)
        if TQDM_AVAILABLE:
            iterator = tqdm(iterator, desc=f"arXiv {category}", unit="paper", leave=False)

        for result in iterator:
            if self.shutdown.is_set():
                logger.warning("Shutdown — %s тоқтатылды", category)
                break
            if len(papers) >= target:
                break
            self.stats["fetched"] += 1

            entry_id = getattr(result, "entry_id", None)
            if not entry_id:
                self.stats["no_id"] += 1
                continue
            if self.checkpoint.seen_id(entry_id) or entry_id in self.writer.ids:
                self.stats["dup_id"] += 1
                continue

            title = getattr(result, "title", "") or ""
            summary = getattr(result, "summary", "") or ""
            raw_text = f"{title} {summary}"
            if len(raw_text.strip()) < self.min_text_length:
                self.stats["too_short"] += 1
                continue
            if len(raw_text) > self.max_text_length:
                raw_text = raw_text[: self.max_text_length]

            published = getattr(result, "published", None)
            published_iso = None
            if published is not None:
                try:
                    published_iso = published.isoformat()
                    if not (self.min_year <= published.year <= current_year + 1):
                        self.stats["year_filter"] += 1
                        continue
                except (AttributeError, ValueError):
                    published_iso = None

            authors: List[str] = []
            for author in (getattr(result, "authors", None) or [])[: self.max_authors]:
                name = getattr(author, "name", None)
                if name:
                    authors.append(str(name))

            primary = getattr(result, "primary_category", None) or category
            categories = list(getattr(result, "categories", None) or [])
            keywords = [primary] + [c for c in categories[:5] if c != primary]

            doi = getattr(result, "doi", None)
            if doi:
                doi = str(doi).strip()
                if not DOI_PATTERN.match(doi):
                    self.stats["bad_doi"] += 1
                    doi = None
                elif self.checkpoint.seen_doi(doi) or doi in self.writer.dois:
                    self.stats["dup_doi"] += 1
                    continue

            language, confident = detect_language(summary or raw_text)
            if self.languages and confident and language not in self.languages:
                self.stats["lang_filter"] += 1
                continue

            label = ARXIV_CATEGORY_MAPPING.get(primary, fallback_label)
            try:
                paper = Paper(
                    text=raw_text, label=label, title=title, abstract=summary,
                    authors=authors, source="arxiv", source_id=str(entry_id),
                    published=published_iso, doi=doi, url=str(entry_id),
                    keywords=keywords,
                    language=language if language != "unknown" else "en",
                    primary_category=primary,
                )
            except ValueError:
                self.stats["invalid"] += 1
                continue

            if self.checkpoint.seen_text(paper.text_hash) or paper.text_hash in self.writer.text_hashes:
                self.stats["dup_text"] += 1
                continue
            if self.checkpoint.seen_title(paper.title_hash) or paper.title_hash in self.writer.title_hashes:
                self.stats["dup_title"] += 1
                continue

            papers.append(paper)
            self.checkpoint.add(paper)
            self.stats["accepted"] += 1

        if TQDM_AVAILABLE and hasattr(iterator, "close"):
            iterator.close()  # type: ignore[union-attr]
        logger.info("✅ %s: %d мақала қабылданды", category, len(papers))
        return papers


# ============================================================================
# МАҚСАТТАРДЫ ЕСЕПТЕУ
# ============================================================================
class TargetCalculator:
    def __init__(
        self,
        categories: List[str],
        total_max: Optional[int],
        balance_by: str,
        oversample: float,
        max_per_category: int,
        label_targets: Optional[Dict[str, int]] = None,
        category_targets: Optional[Dict[str, int]] = None,
    ) -> None:
        self.categories = categories
        self.total_max = total_max
        self.balance_by = balance_by
        self.oversample = max(1.0, oversample)
        self.max_per_category = max_per_category
        self.label_targets_input = label_targets or {}
        self.category_targets_input = category_targets or {}
        self.warnings: List[str] = []

    @staticmethod
    def _drop_broad(categories: List[str]) -> List[str]:
        cats = sorted(set(categories))
        out: List[str] = []
        for cat in cats:
            if "." not in cat and any(c.startswith(cat + ".") for c in cats):
                continue
            out.append(cat)
        return out

    def compute(self) -> Tuple[Dict[str, int], Dict[str, int], Optional[Dict[str, int]]]:
        cats = self._drop_broad(self.categories) or sorted(set(self.categories))
        by_label: Dict[str, List[str]] = defaultdict(list)
        for cat in cats:
            label = ARXIV_CATEGORY_MAPPING.get(cat)
            if label:
                by_label[label].append(cat)
            else:
                self.warnings.append(f"unmapped_category:{cat}")

        if self.balance_by == "label":
            per_label = self._compute_label_targets(dict(by_label))
            targets = self._spread_labels(per_label, dict(by_label))
        else:
            per_label = None
            targets = self._compute_category_targets(cats)

        limits = {
            cat: max(int(math.ceil(count * self.oversample)), count)
            for cat, count in targets.items()
        }
        return targets, limits, per_label

    def _compute_label_targets(self, by_label: Dict[str, List[str]]) -> Dict[str, int]:
        available = sorted(by_label)
        if self.label_targets_input:
            targets = {
                label: int(self.label_targets_input[label])
                for label in available
                if label in self.label_targets_input
            }
            missing = set(self.label_targets_input) - set(targets)
            if missing:
                self.warnings.append(f"labels_without_categories:{sorted(missing)}")
            return targets

        pool = ALL_POSSIBLE_LABELS if self.total_max else available
        pool = sorted(set(pool))
        if not self.total_max:
            return {label: self.max_per_category for label in available}

        count = len(pool)
        if count == 0:
            return {}
        base, rem = divmod(self.total_max, count)
        targets = {
            label: base + (1 if idx < rem else 0) for idx, label in enumerate(pool)
        }
        absent = [label for label in targets if not by_label.get(label)]
        if absent:
            redistributed = sum(targets.pop(label) for label in absent)
            self.warnings.append(f"labels_without_categories:{absent}")
            receivers = sorted(targets)
            if receivers and redistributed:
                extra_base, extra_rem = divmod(redistributed, len(receivers))
                for idx, label in enumerate(receivers):
                    targets[label] += extra_base + (1 if idx < extra_rem else 0)
        return targets

    def _spread_labels(
        self, per_label: Dict[str, int], by_label: Dict[str, List[str]]
    ) -> Dict[str, int]:
        targets: Dict[str, int] = {}
        for label, cats in by_label.items():
            goal = per_label.get(label, 0)
            overrides = {
                cat: int(self.category_targets_input[cat])
                for cat in cats
                if cat in self.category_targets_input
            }
            for cat, value in overrides.items():
                targets[cat] = value
            rest = sorted(c for c in cats if c not in overrides)
            remaining = max(0, goal - sum(overrides.values()))
            if rest:
                base, rem = divmod(remaining, len(rest))
                for idx, cat in enumerate(rest):
                    targets[cat] = base + (1 if idx < rem else 0)
        for cat in self.categories:
            targets.setdefault(cat, 0)
        return targets

    def _compute_category_targets(self, cats: List[str]) -> Dict[str, int]:
        if self.category_targets_input:
            return {cat: int(self.category_targets_input.get(cat, 0)) for cat in cats}
        if self.total_max and cats:
            base, rem = divmod(self.total_max, len(cats))
            return {
                cat: base + (1 if idx < rem else 0) for idx, cat in enumerate(cats)
            }
        return {cat: self.max_per_category for cat in cats}


# ============================================================================
# ИЕРАРХИЯЛЫҚ ТЕҢЕСТІРУ (offset негізінде, жад үнемді)
# ============================================================================
class HierarchicalBalancer:
    def __init__(
        self,
        writer: DatasetWriter,
        per_label: Dict[str, int],
        per_category: Dict[str, int],
        seed: int,
    ) -> None:
        self.writer = writer
        self.per_label = per_label
        self.per_category = per_category
        self.rng = random.Random(seed)
        self.shortfall: Dict[str, int] = {}

    def balance(self) -> int:
        index = self.writer.read_index()
        if not index:
            return 0
        logger.info("Теңестіру: %d жол индекстелді", len(index))

        buckets: Dict[str, Dict[str, List[int]]] = defaultdict(lambda: defaultdict(list))
        unassigned: Dict[str, List[int]] = defaultdict(list)
        for offset, label, category in index:
            if label not in self.per_label:
                continue
            if category in self.per_category:
                buckets[label][category].append(offset)
            else:
                unassigned[label].append(offset)

        chosen: List[int] = []
        extras: Dict[str, List[int]] = defaultdict(list)

        for label, cats in buckets.items():
            for category, offsets in cats.items():
                target = self.per_category.get(category, 0)
                if target <= 0:
                    extras[label].extend(offsets)
                    continue
                if len(offsets) <= target:
                    chosen.extend(offsets)
                else:
                    self.rng.shuffle(offsets)
                    chosen.extend(offsets[:target])
                    extras[label].extend(offsets[target:])

        picked = set(chosen)
        for label, goal in self.per_label.items():
            current = sum(
                1 for off, lab, _ in index if lab == label and off in picked
            )
            need = goal - current
            if need <= 0:
                continue
            pool = [o for o in extras.get(label, []) if o not in picked]
            self.rng.shuffle(pool)
            take = pool[:need]
            chosen.extend(take)
            picked.update(take)
            need -= len(take)
            if need > 0:
                pool2 = [o for o in unassigned.get(label, []) if o not in picked]
                self.rng.shuffle(pool2)
                take2 = pool2[:need]
                chosen.extend(take2)
                picked.update(take2)
                need -= len(take2)
            if need > 0:
                self.shortfall[label] = need
                logger.warning("%s: %d мақала жетпейді", label, need)

        return self.writer.rewrite(chosen)


# ============================================================================
# ДАТАСЕТ МЕНЕДЖЕРІ
# ============================================================================
class DatasetManager:
    def __init__(
        self,
        categories: List[str],
        *,
        max_per_category: int = 200,
        total_max: Optional[int] = None,
        oversample: float = 1.2,
        balance_by: str = "arxiv",
        label_targets: Optional[Dict[str, int]] = None,
        category_targets: Optional[Dict[str, int]] = None,
        output_dir: str = "data",
        output_filename: Optional[str] = None,
        resume: bool = False,
        min_text_length: int = 100,
        max_text_length: int = 10000,
        max_authors: int = 10,
        languages: Optional[Set[str]] = None,
        min_year: int = 2010,
        seed: int = 42,
        page_size: int = 100,
        delay_seconds: float = 3.0,
    ) -> None:
        self.categories = categories
        self.max_per_category = max_per_category
        self.total_max = total_max
        self.oversample = oversample
        self.balance_by = balance_by
        self.label_targets = label_targets
        self.category_targets = category_targets
        self.resume = resume
        self.min_text_length = min_text_length
        self.max_text_length = max_text_length
        self.max_authors = max_authors
        self.languages = languages
        self.min_year = min_year
        self.seed = seed
        self.page_size = page_size
        self.delay_seconds = delay_seconds
        self.rng = random.Random(seed)

        self.output_dir = Path(output_dir)
        if not self.output_dir.is_absolute():
            self.output_dir = (BASE_DIR / output_dir).resolve()
        self.output_dir.mkdir(parents=True, exist_ok=True)
        probe = self.output_dir / ".write_test"
        probe.touch()
        probe.unlink()

        name = output_filename or DEFAULT_OUTPUT_NAME
        if not name.endswith(".csv"):
            name += ".csv"
        self.output_path = self.output_dir / name

        self.checkpoint = CheckpointManager(self.output_dir / "collection_checkpoint.json")
        self.writer = DatasetWriter(self.output_path)
        self.lock = FileLock(self.output_dir / ".collection.lock")
        self.shutdown = threading.Event()
        self.collector_stats: Counter = Counter()
        self.shortfall: Dict[str, int] = {}

        if threading.current_thread() is threading.main_thread():
            signal.signal(signal.SIGINT, self._on_sigint)

    def _on_sigint(self, signum: int, frame: Any) -> None:
        if not self.shutdown.is_set():
            logger.warning("SIGINT — тоқтатылуда (қайта бассаңыз мәжбүрлі шығу)")
            self.shutdown.set()
        else:
            logger.error("Мәжбүрлі шығу")
            self.writer.close()
            self.checkpoint.save()
            sys.exit(130)

    def collect(self) -> int:
        started = time.perf_counter()
        logger.info("=" * 78)
        logger.info("Датасет жинау басталды → %s", self.output_path)
        logger.info("=" * 78)

        with self.lock:
            if self.resume or self.output_path.exists():
                self.writer.index_existing()

            calculator = TargetCalculator(
                self.categories, self.total_max, self.balance_by,
                self.oversample, self.max_per_category,
                self.label_targets, self.category_targets,
            )
            targets, limits, per_label = calculator.compute()
            for warning in calculator.warnings:
                logger.warning("Мақсат ескертуі: %s", warning)

            logger.info("Мақсаттар (санат): %s",
                        {k: v for k, v in targets.items() if v > 0})
            if per_label:
                logger.info("Мақсаттар (белгі): %s", per_label)

            order = self._order_categories(per_label)
            skipped_labels: Set[str] = set()

            for category in order:
                if self.shutdown.is_set():
                    break
                limit = limits.get(category, 0)
                target = targets.get(category, 0)
                if limit <= 0 or target <= 0:
                    continue

                label = ARXIV_CATEGORY_MAPPING.get(category, "Unknown")
                if per_label and label in skipped_labels:
                    continue

                already = self.checkpoint.progress(category)
                if already >= limit:
                    logger.info("%s: лимитке жеткен (%d)", category, already)
                    continue

                collector = ArxivCollector(
                    fetch_limit=limit,
                    checkpoint=self.checkpoint,
                    writer=self.writer,
                    shutdown=self.shutdown,
                    rng=self.rng,
                    max_authors=self.max_authors,
                    min_text_length=self.min_text_length,
                    max_text_length=self.max_text_length,
                    languages=self.languages,
                    min_year=self.min_year,
                    page_size=self.page_size,
                    delay_seconds=self.delay_seconds,
                )
                papers = collector.collect(category, label, target)
                self.collector_stats.update(collector.stats)

                written = self.writer.append(papers)
                self.checkpoint.set_progress(category, already + written)
                self.checkpoint.save()

                # Метка лимитіне жетсе — қалған категорияларын ШЫНМЕН өткізу
                if per_label and label in per_label:
                    siblings = [
                        c for c in order if ARXIV_CATEGORY_MAPPING.get(c) == label
                    ]
                    got = sum(
                        self.writer.category_counts.get(c, 0) for c in siblings
                    )
                    if got >= per_label[label]:
                        skipped_labels.add(label)
                        logger.info("%s: белгі мақсатына жетті (%d)", label, got)

            if per_label and self.balance_by == "label" and not self.shutdown.is_set():
                balancer = HierarchicalBalancer(
                    self.writer, per_label, targets, self.seed
                )
                balancer.balance()
                self.shortfall = balancer.shortfall

            self.writer.close()
            self.checkpoint.save()
            elapsed = time.perf_counter() - started
            self._report(elapsed, targets, per_label)
            self._write_manifest(elapsed, targets, per_label)
            return self.writer.row_count

    def _order_categories(self, per_label: Optional[Dict[str, int]]) -> List[str]:
        cats = sorted(set(self.categories))
        if not per_label:
            return cats
        ordered: List[str] = []
        for label in sorted(per_label):
            ordered.extend(
                sorted(c for c in cats if ARXIV_CATEGORY_MAPPING.get(c) == label)
            )
        ordered.extend(c for c in cats if c not in ordered)
        return ordered

    def _report(self, elapsed: float, targets: Dict[str, int],
                per_label: Optional[Dict[str, int]]) -> None:
        logger.info("=" * 78)
        logger.info("ҚОРЫТЫНДЫ")
        logger.info("  Жолдар: %d", self.writer.row_count)
        logger.info("  Уақыт: %.1f мин", elapsed / 60)
        if elapsed > 0:
            logger.info("  Жылдамдық: %.2f жол/сек", self.writer.row_count / elapsed)
        logger.info("  Белгілер бойынша:")
        for label in ALL_POSSIBLE_LABELS:
            got = self.writer.label_counts.get(label, 0)
            goal = (per_label or {}).get(label)
            suffix = f" / мақсат {goal}" if goal else ""
            if got or goal:
                logger.info("    %-26s %5d%s", label, got, suffix)
        logger.info("  Сүзгі статистикасы: %s", dict(self.collector_stats))
        if self.shortfall:
            logger.warning("  Жетіспейді: %s", self.shortfall)
        logger.info("=" * 78)

    def _write_manifest(self, elapsed: float, targets: Dict[str, int],
                        per_label: Optional[Dict[str, int]]) -> None:
        manifest = {
            "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "schema_version": 5,
            "output_file": str(self.output_path),
            "rows": self.writer.row_count,
            "categories_requested": sorted(set(self.categories)),
            "balance_by": self.balance_by,
            "total_max": self.total_max,
            "oversample": self.oversample,
            "seed": self.seed,
            "min_text_length": self.min_text_length,
            "max_text_length": self.max_text_length,
            "languages_filter": sorted(self.languages) if self.languages else None,
            "targets_category": targets,
            "targets_label": per_label,
            "actual_label_counts": dict(self.writer.label_counts),
            "actual_category_counts": dict(self.writer.category_counts),
            "filter_stats": dict(self.collector_stats),
            "shortfall": self.shortfall,
            "elapsed_seconds": round(elapsed, 2),
        }
        path = self.output_path.with_suffix(".manifest.json")
        temp = path.with_suffix(f".tmp.{os.getpid()}")
        try:
            with temp.open("w", encoding="utf-8") as handle:
                json.dump(manifest, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, path)
            logger.info("Манифест: %s", path)
        except OSError as exc:
            logger.error("Манифест жазылмады: %s", exc)
            temp.unlink(missing_ok=True)


# ============================================================================
# CLI
# ============================================================================
def _parse_targets(
    targets_file: Optional[str], target_flags: List[str]
) -> Tuple[Dict[str, int], Dict[str, int]]:
    label_targets: Dict[str, int] = {}
    category_targets: Dict[str, int] = {}
    known_labels = set(ALL_POSSIBLE_LABELS) | set(ARXIV_CATEGORY_MAPPING.values())

    def assign(key: str, value: int) -> None:
        if key in ARXIV_CATEGORY_MAPPING:
            category_targets[key] = value
            return
        if key in known_labels:
            label_targets[key] = value
            return
        matched = next((l for l in known_labels if l.lower() == key.lower()), None)
        if matched:
            label_targets[matched] = value
        else:
            logger.warning("Белгісіз мақсат кілті: %s", key)

    if targets_file:
        path = Path(targets_file)
        if not path.is_absolute():
            path = (BASE_DIR / path).resolve()
        with path.open("r", encoding="utf-8") as handle:
            raw = json.load(handle)
        for key, value in raw.items():
            if isinstance(value, bool) or not isinstance(value, int):
                logger.warning("Мақсат бүтін сан емес: %s=%s", key, value)
                continue
            assign(str(key), int(value))

    for entry in target_flags:
        if "=" not in entry:
            logger.warning("--target пішімі: key=N (%s)", entry)
            continue
        key, value = entry.split("=", 1)
        try:
            assign(key.strip(), int(value.strip()))
        except ValueError:
            logger.warning("Мақсат сан емес: %s", entry)

    return label_targets, category_targets


def main() -> int:
    parser = argparse.ArgumentParser(
        description="SciMeta ArXiv датасетін жинау (v5.0)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--categories", nargs="+",
                        default=["cs.AI", "cs.LG", "physics", "q-bio", "math"])
    parser.add_argument("--all-categories", action="store_true")
    parser.add_argument("--max", type=int, default=200)
    parser.add_argument("--total-max", type=int, default=None)
    parser.add_argument("--balance-by", choices=["arxiv", "label"], default="arxiv")
    parser.add_argument("--oversample-factor", type=float, default=1.2)
    parser.add_argument("--targets-file", default=None)
    parser.add_argument("--target", action="append", default=[])
    parser.add_argument("--label", default=None)
    parser.add_argument("--label-count", type=int, default=None)
    parser.add_argument("--output-dir", default="data")
    parser.add_argument("--output-filename", default=None)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--min-length", type=int, default=100)
    parser.add_argument("--max-length", type=int, default=10000)
    parser.add_argument("--max-authors", type=int, default=10)
    parser.add_argument("--min-year", type=int, default=2010)
    parser.add_argument("--languages", nargs="*", default=None,
                        help="Тіл сүзгісі (мыс. en ru). Бос → сүзгі жоқ")
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--delay-seconds", type=float, default=3.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--stats-only", action="store_true")
    parser.add_argument("--list-categories", action="store_true")
    args = parser.parse_args()

    if args.list_categories:
        grouped: Dict[str, List[str]] = defaultdict(list)
        for cat, label in ARXIV_CATEGORY_MAPPING.items():
            grouped[label].append(cat)
        for label in sorted(grouped):
            print(f"\n{label}:")
            for cat in sorted(grouped[label]):
                print(f"    • {cat}")
        return 0

    if "arxiv" in _MISSING and not (args.dry_run or args.stats_only):
        logger.error("arxiv кітапханасы жоқ. Орнату: pip install arxiv")
        return 1

    categories = (
        list(ARXIV_CATEGORY_MAPPING) if args.all_categories else list(args.categories)
    )

    try:
        label_targets, category_targets = _parse_targets(args.targets_file, args.target)
    except (OSError, json.JSONDecodeError) as exc:
        logger.error("targets-file оқылмады: %s", exc)
        return 1

    if args.label:
        matched = next(
            (l for l in ALL_POSSIBLE_LABELS if l.lower() == args.label.lower()), None
        )
        if not matched:
            logger.error("Белгі табылмады: %s", args.label)
            return 1
        if args.label_count is None:
            logger.error("--label-count қажет")
            return 1
        label_targets[matched] = args.label_count
        categories = [c for c, l in ARXIV_CATEGORY_MAPPING.items() if l == matched]
        if not categories:
            logger.error("%s белгісіне arXiv санаты жоқ", matched)
            return 1

    languages = set(args.languages) if args.languages else None

    if args.dry_run:
        calculator = TargetCalculator(
            categories, args.total_max, args.balance_by, args.oversample_factor,
            args.max, label_targets, category_targets,
        )
        targets, limits, per_label = calculator.compute()
        print("\n🔎 Dry run\n")
        if per_label:
            print("Белгі мақсаттары:")
            for label, value in sorted(per_label.items()):
                print(f"  {label:<26} {value}")
            print()
        print("Санат мақсаттары / fetch лимиттері:")
        for cat in sorted(targets):
            if targets[cat] or limits.get(cat):
                print(f"  {cat:<22} target={targets[cat]:<6} limit={limits.get(cat, 0)}")
        if calculator.warnings:
            print("\nЕскертулер:")
            for warning in calculator.warnings:
                print(f"  ⚠️  {warning}")
        print(f"\nБарлығы: target={sum(targets.values())}, fetch={sum(limits.values())}")
        return 0

    manager = DatasetManager(
        categories,
        max_per_category=args.max,
        total_max=args.total_max,
        oversample=args.oversample_factor,
        balance_by=args.balance_by,
        label_targets=label_targets or None,
        category_targets=category_targets or None,
        output_dir=args.output_dir,
        output_filename=args.output_filename,
        resume=args.resume,
        min_text_length=args.min_length,
        max_text_length=args.max_length,
        max_authors=args.max_authors,
        languages=languages,
        min_year=args.min_year,
        seed=args.seed,
        page_size=args.page_size,
        delay_seconds=args.delay_seconds,
    )

    if args.stats_only:
        print("\n📊 Чекпоинт статистикасы:\n")
        for key, value in manager.checkpoint.stats().items():
            print(f"  {key}: {value}")
        return 0

    try:
        rows = manager.collect()
        return 0 if rows > 0 else 1
    except KeyboardInterrupt:
        return 130
    except RuntimeError as exc:
        logger.error("%s", exc)
        return 1
    except Exception as exc:  # noqa: BLE001
        logger.error("Күтілмеген қате: %s", exc, exc_info=True)
        return 1


__all__ = [
    "Paper", "FileLock", "CheckpointManager", "DatasetWriter",
    "ArxivCollector", "TargetCalculator", "HierarchicalBalancer",
    "DatasetManager", "ARXIV_CATEGORY_MAPPING", "ALL_POSSIBLE_LABELS", "main",
]

if __name__ == "__main__":
    sys.exit(main())