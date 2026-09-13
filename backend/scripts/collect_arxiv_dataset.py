#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ArXiv ғылыми мақалалар датасетін жинау скрипті (Senior деңгей).

Мүмкіндіктер:
  - Барлық arXiv санаттарын немесе таңдаулыларын жинау.
  - Жалпы шектеу (--total-max) негізгі белгілер бойынша тең,
    содан соң ішкі санаттарға тең тарату (--balance-by label).
  - Чекпоинт арқылы үзілген жерден жалғастыру.
  - Дубликаттарды жою (мәтін, тақырып, DOI, ID).
  - Өндірістік деңгейдегі қате өңдеу, логтау, атомарлы сақтау.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import os
import random
import signal
import sys
import threading
import time
import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
import re

# ============================================================================
# КІТАПХАНАЛАРДЫ ЖҰМСАҚ ЖҮКТЕУ
# ============================================================================
try:
    import arxiv
    ARXIV_AVAILABLE = True
except ImportError:
    arxiv = None
    ARXIV_AVAILABLE = False

try:
    from langdetect import DetectorFactory, detect
    LANGDETECT_AVAILABLE = True
    DetectorFactory.seed = 0
except ImportError:
    detect = None
    LANGDETECT_AVAILABLE = False

try:
    from tqdm import tqdm
    TQDM_AVAILABLE = True
except ImportError:
    tqdm = None
    TQDM_AVAILABLE = False

# Файл блоктау (POSIX/Windows)
try:
    import fcntl
    FCNTL_AVAILABLE = True
except ImportError:
    fcntl = None
    FCNTL_AVAILABLE = False

try:
    import msvcrt
    MSVCRT_AVAILABLE = True
except ImportError:
    msvcrt = None
    MSVCRT_AVAILABLE = False

# ============================================================================
# ЛОГТАУ
# ============================================================================
def setup_logging(log_dir: str = "logs") -> logging.Logger:
    """Логтауды консольға және файлға баптайды."""
    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)
    fmt = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    date_fmt = "%Y-%m-%d %H:%M:%S"

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(logging.Formatter(fmt, date_fmt))
    root_logger.addHandler(console_handler)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = log_path / f"collection_{timestamp}.log"
    file_handler = logging.FileHandler(log_file, encoding="utf-8", mode="a")
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(logging.Formatter(fmt, date_fmt))
    root_logger.addHandler(file_handler)

    logger = logging.getLogger(__name__)
    logger.info("Логтау басталды: %s", log_file)
    return logger

logger = setup_logging()

# ============================================================================
# КОНСТАНТТАР: ARXIV КАТЕГОРИЯЛАРЫ МЕН ІШКІ БЕЛГІЛЕР
# ============================================================================
ARXIV_CATEGORY_MAPPING: Dict[str, str] = {
    # Computer Science
    "cs": "Computer Science",
    "cs.AI": "Artificial Intelligence",
    "cs.AR": "Computer Science",
    "cs.CC": "Computer Science",
    "cs.CE": "Computer Science",
    "cs.CG": "Computer Science",
    "cs.CL": "Computer Science",
    "cs.CR": "Computer Science",
    "cs.CV": "Computer Science",
    "cs.CY": "Computer Science",
    "cs.DB": "Computer Science",
    "cs.DC": "Computer Science",
    "cs.DL": "Computer Science",
    "cs.DM": "Computer Science",
    "cs.DS": "Computer Science",
    "cs.ET": "Computer Science",
    "cs.FL": "Computer Science",
    "cs.GL": "Computer Science",
    "cs.GR": "Computer Science",
    "cs.GT": "Computer Science",
    "cs.HC": "Computer Science",
    "cs.IR": "Computer Science",
    "cs.IT": "Computer Science",
    "cs.LG": "Machine Learning",
    "cs.LO": "Computer Science",
    "cs.MA": "Computer Science",
    "cs.MM": "Computer Science",
    "cs.MS": "Computer Science",
    "cs.NA": "Computer Science",
    "cs.NE": "Computer Science",
    "cs.NI": "Computer Science",
    "cs.OH": "Computer Science",
    "cs.OS": "Computer Science",
    "cs.PF": "Computer Science",
    "cs.PL": "Computer Science",
    "cs.RO": "Engineering",
    "cs.SC": "Computer Science",
    "cs.SD": "Computer Science",
    "cs.SE": "Computer Science",
    "cs.SI": "Computer Science",
    "cs.SY": "Engineering",
    # Physics
    "physics": "Physics",
    "astro-ph": "Physics",
    "astro-ph.CO": "Physics",
    "astro-ph.EP": "Physics",
    "astro-ph.GA": "Physics",
    "astro-ph.HE": "Physics",
    "astro-ph.IM": "Physics",
    "astro-ph.SR": "Physics",
    "cond-mat": "Physics",
    "cond-mat.dis-nn": "Physics",
    "cond-mat.mes-hall": "Physics",
    "cond-mat.mtrl-sci": "Physics",
    "cond-mat.other": "Physics",
    "cond-mat.quant-gas": "Physics",
    "cond-mat.soft": "Physics",
    "cond-mat.stat-mech": "Physics",
    "cond-mat.str-el": "Physics",
    "cond-mat.supr-con": "Physics",
    "gr-qc": "Physics",
    "hep-ex": "Physics",
    "hep-lat": "Physics",
    "hep-ph": "Physics",
    "hep-th": "Physics",
    "nucl-ex": "Physics",
    "nucl-th": "Physics",
    "quant-ph": "Physics",
    "physics.acc-ph": "Physics",
    "physics.ao-ph": "Physics",
    "physics.app-ph": "Physics",
    "physics.atom-ph": "Physics",
    "physics.bio-ph": "Biology",
    "physics.chem-ph": "Chemistry",
    "physics.class-ph": "Physics",
    "physics.comp-ph": "Physics",
    "physics.data-an": "Physics",
    "physics.ed-ph": "Education",
    "physics.flu-dyn": "Physics",
    "physics.gen-ph": "Physics",
    "physics.geo-ph": "Physics",
    "physics.hist-ph": "Social Sciences",
    "physics.ins-det": "Physics",
    "physics.med-ph": "Medicine",
    "physics.optics": "Physics",
    "physics.plasm-ph": "Physics",
    "physics.pop-ph": "Physics",
    "physics.soc-ph": "Social Sciences",
    "physics.space-ph": "Physics",
    # Mathematics
    "math": "Mathematics",
    "math.AC": "Mathematics",
    "math.AG": "Mathematics",
    "math.AP": "Mathematics",
    "math.AT": "Mathematics",
    "math.CA": "Mathematics",
    "math.CO": "Mathematics",
    "math.CT": "Mathematics",
    "math.CV": "Mathematics",
    "math.DG": "Mathematics",
    "math.DS": "Mathematics",
    "math.FA": "Mathematics",
    "math.GM": "Mathematics",
    "math.GN": "Mathematics",
    "math.GR": "Mathematics",
    "math.GT": "Mathematics",
    "math.HO": "Mathematics",
    "math.IT": "Mathematics",
    "math.KT": "Mathematics",
    "math.LO": "Mathematics",
    "math.MG": "Mathematics",
    "math.MP": "Mathematics",
    "math.NA": "Mathematics",
    "math.NT": "Mathematics",
    "math.OA": "Mathematics",
    "math.OC": "Mathematics",
    "math.PR": "Mathematics",
    "math.QA": "Mathematics",
    "math.RA": "Mathematics",
    "math.RT": "Mathematics",
    "math.SG": "Mathematics",
    "math.SP": "Mathematics",
    "math.ST": "Mathematics",
    # Statistics
    "stat": "Mathematics",
    "stat.AP": "Mathematics",
    "stat.CO": "Mathematics",
    "stat.ME": "Mathematics",
    "stat.ML": "Machine Learning",
    "stat.OT": "Mathematics",
    "stat.TH": "Mathematics",
    # Biology
    "q-bio": "Biology",
    "q-bio.BM": "Biology",
    "q-bio.CB": "Biology",
    "q-bio.GN": "Biology",
    "q-bio.MN": "Biology",
    "q-bio.NC": "Biology",
    "q-bio.OT": "Biology",
    "q-bio.PE": "Biology",
    "q-bio.QM": "Biology",
    "q-bio.SC": "Biology",
    "q-bio.TO": "Biology",
    # Economics & Quantitative Finance
    "econ": "Economics",
    "econ.EM": "Economics",
    "econ.GN": "Economics",
    "econ.TH": "Economics",
    "q-fin": "Economics",
    "q-fin.CP": "Economics",
    "q-fin.EC": "Economics",
    "q-fin.GN": "Economics",
    "q-fin.MF": "Economics",
    "q-fin.PM": "Economics",
    "q-fin.PR": "Economics",
    "q-fin.RM": "Economics",
    "q-fin.ST": "Economics",
    "q-fin.TR": "Economics",
    # Engineering
    "eess": "Engineering",
    "eess.AS": "Engineering",
    "eess.IV": "Engineering",
    "eess.SP": "Engineering",
    "eess.SY": "Engineering",
    # Nonlinear Sciences
    "nlin": "Physics",
    "nlin.AO": "Physics",
    "nlin.CD": "Physics",
    "nlin.CG": "Physics",
    "nlin.PS": "Physics",
    "nlin.SI": "Physics",
    # Legacy
    "cmp-lg": "Computer Science",
    "alg-geom": "Mathematics",
    "chao-dyn": "Physics",
    "adap-org": "Physics",
    "patt-sol": "Physics",
    "funct-an": "Mathematics",
    "solv-int": "Physics",
    "supr-con": "Physics",
    "bayes-an": "Mathematics",
    "chem-ph": "Chemistry",
    "mtrl-th": "Physics",
    "ao-sci": "Physics",
    "atom-ph": "Physics",
    "plasm-ph": "Physics",
    "comp-gas": "Physics",
}

# Барлық мүмкін ішкі белгілер (14 негізгі санат)
ALL_POSSIBLE_LABELS: List[str] = [
    "Computer Science",
    "Artificial Intelligence",
    "Machine Learning",
    "Biology",
    "Medicine",
    "Physics",
    "Chemistry",
    "Engineering",
    "Mathematics",
    "Social Sciences",
    "Environmental Science",
    "Economics",
    "Psychology",
    "Education",
]

DOI_PATTERN = re.compile(r"^10\.\d{4,9}/[^\s]+$")

# ============================================================================
# ДЕРЕКТЕР МОДЕЛІ
# ============================================================================
@dataclass
class Paper:
    """
    Бір ғылыми мақаланы сипаттайтын деректер класы.

    Атрибуттар:
        text: Толық мәтін (тақырып + аннотация)
        label: Ішкі белгі (категория)
        title: Тақырыбы
        abstract: Аннотация
        authors: Авторлар тізімі
        source: Дереккөз (arxiv, т.б.)
        source_id: Дереккөздегі бірегей идентификатор
        published: Жарияланған күні (ISO пішімі)
        doi: DOI идентификатор
        url: Мақала сілтемесі
        keywords: Кілт сөздер / категориялар
        language: Мақала тілі
    """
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

    _text_hash: Optional[str] = field(default=None, init=False, repr=False)
    _title_hash: Optional[str] = field(default=None, init=False, repr=False)

    def __post_init__(self):
        if not self.source_id:
            raise ValueError("source_id бос болмауы тиіс")
        self.text = self._clean_text(self.text)
        self.title = self._clean_text(self.title)
        self.abstract = self._clean_text(self.abstract)
        if self.language is None and LANGDETECT_AVAILABLE:
            self.language = self._detect_language(self.abstract or self.text)
        self._text_hash = self._compute_text_hash()
        self._title_hash = self._compute_title_hash()

    @staticmethod
    def _clean_text(text: Optional[str]) -> str:
        """Мәтінді LaTeX, артық бос орындардан тазартады."""
        if not text or not isinstance(text, str):
            return ""
        text = re.sub(r"\$[^$]+\$", "", text)
        text = re.sub(r"\s+", " ", text)
        text = re.sub(r"[^\w\s.,;:!?()\-'\"/$\\%+=<>@[\]{}&*^~`|\u0080-\uFFFF]", "", text)
        return text.strip()

    @staticmethod
    def _detect_language(text: str) -> Optional[str]:
        """Мәтін тілін анықтайды (langdetect көмегімен)."""
        if not text or len(text) < 50:
            return None
        try:
            sample = text[:1000]
            sample = re.sub(r"\$[^$]+\$", "", sample)
            sample = re.sub(r"\d+", "", sample)
            sample = re.sub(r"[^\w\s]", "", sample)
            sample = re.sub(r"\s+", " ", sample).strip()
            if len(sample) < 50:
                return None
            return detect(sample)
        except Exception:
            return None

    def _compute_text_hash(self) -> str:
        if not self.text:
            return hashlib.md5(b"empty").hexdigest()
        return hashlib.md5(self.text.encode("utf-8")).hexdigest()

    def _compute_title_hash(self) -> str:
        if not self.title:
            return hashlib.md5(b"empty_title").hexdigest()
        return hashlib.md5(self.title.lower().encode("utf-8")).hexdigest()

    @property
    def text_hash(self) -> str:
        if self._text_hash is None:
            self._text_hash = self._compute_text_hash()
        return self._text_hash

    @property
    def title_hash(self) -> str:
        if self._title_hash is None:
            self._title_hash = self._compute_title_hash()
        return self._title_hash

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text or "",
            "label": self.label or "",
            "title": self.title or "",
            "abstract": self.abstract or "",
            "authors": ", ".join(self.authors) if self.authors else "",
            "source": self.source or "",
            "source_id": self.source_id or "",
            "published": self.published or "",
            "doi": self.doi or "",
            "url": self.url or "",
            "keywords": ", ".join(self.keywords) if self.keywords else "",
            "language": self.language or "",
            "text_hash": self.text_hash,
            "title_hash": self.title_hash,
        }

# ============================================================================
# ФАЙЛДЫҚ БЛОКТАУ (ПАРАЛЛЕЛЬ ЖҰМЫСТЫ БОЛДЫРМАУ)
# ============================================================================
class FileLock:
    """Параллель іске қосылуды болдырмайтын файлдық блоктау."""
    def __init__(self, lock_file: Path):
        self.lock_file = lock_file
        self._fd: Optional[int] = None

    def acquire(self) -> bool:
        try:
            self._fd = os.open(str(self.lock_file), os.O_CREAT | os.O_RDWR, 0o644)
            if FCNTL_AVAILABLE:
                try:
                    fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return True
                except (IOError, OSError):
                    os.close(self._fd)
                    self._fd = None
                    return False
            elif MSVCRT_AVAILABLE:
                try:
                    msvcrt.locking(self._fd, msvcrt.LK_NBLCK, 1)
                    return True
                except (IOError, OSError):
                    os.close(self._fd)
                    self._fd = None
                    return False
            else:
                logger.warning("Файл блоктау қолданылмады, жалғастырамыз")
                return True
        except Exception as e:
            logger.error("Блоктау алынбады: %s", e)
            return False

    def release(self) -> None:
        if self._fd is not None:
            try:
                if FCNTL_AVAILABLE:
                    fcntl.flock(self._fd, fcntl.LOCK_UN)
                elif MSVCRT_AVAILABLE:
                    try:
                        msvcrt.locking(self._fd, msvcrt.LK_UNLCK, 1)
                    except Exception:
                        pass
                os.close(self._fd)
                self._fd = None
                try:
                    self.lock_file.unlink(missing_ok=True)
                except Exception:
                    pass
            except Exception as e:
                logger.warning("Блоктау босатылмады: %s", e)

    def __enter__(self):
        if not self.acquire():
            raise RuntimeError(f"Басқа процесс {self.lock_file} файлын қолдануда")
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.release()

# ============================================================================
# ЧЕКПОИНТ МЕНЕДЖЕРІ
# ============================================================================
class CheckpointManager:
    """Атомарлы сақтаумен жұмыс істейтін чекпоинт менеджері."""
    def __init__(self, checkpoint_file: str):
        self.checkpoint_file = Path(checkpoint_file)
        self.checkpoint_file.parent.mkdir(parents=True, exist_ok=True)
        if self.checkpoint_file.is_symlink():
            logger.warning("Чекпоинт симболдық сілтеме, шешілуде...")
            self.checkpoint_file = self.checkpoint_file.resolve()
        self.temp_file = self.checkpoint_file.with_suffix(f".tmp.{os.getpid()}")
        self.backup_file = self.checkpoint_file.with_suffix(".backup")
        self.data = self._load()

    def _load(self) -> Dict[str, Any]:
        if self.checkpoint_file.exists():
            try:
                with open(self.checkpoint_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                required_keys = {"collected_ids", "collected_hashes", "title_hashes"}
                if not required_keys.issubset(data.keys()):
                    logger.warning("Чекпоинт зақымдалған, жаңасын жасаймыз")
                    return self._create_empty()
                data["collected_ids"] = set(data.get("collected_ids", []))
                data["collected_hashes"] = set(data.get("collected_hashes", []))
                data["title_hashes"] = set(data.get("title_hashes", []))
                data["dois"] = set(data.get("dois", []))
                logger.info("Чекпоинт жүктелді: %d ID, %d хеш", len(data["collected_ids"]), len(data["collected_hashes"]))
                return data
            except (json.JSONDecodeError, IOError, OSError) as e:
                logger.warning("Чекпоинт жүктелмеді: %s", e)
        return self._create_empty()

    def _create_empty(self) -> Dict[str, Any]:
        now = datetime.now().isoformat()
        return {
            "collected_ids": set(),
            "collected_hashes": set(),
            "title_hashes": set(),
            "dois": set(),
            "progress": {},
            "start_time": now,
            "last_update": now,
        }

    def save(self):
        """Атомарлы түрде чекпоинтті сақтайды."""
        try:
            self.data["last_update"] = datetime.now().isoformat()
            if self.checkpoint_file.exists():
                try:
                    import shutil
                    shutil.copy2(self.checkpoint_file, self.backup_file)
                except Exception as e:
                    logger.warning("Резерв көшірме сәтсіз: %s", e)
            with open(self.temp_file, "w", encoding="utf-8") as f:
                data_for_json = {
                    "collected_ids": list(self.data["collected_ids"]),
                    "collected_hashes": list(self.data["collected_hashes"]),
                    "title_hashes": list(self.data["title_hashes"]),
                    "dois": list(self.data["dois"]),
                    "progress": self.data["progress"],
                    "start_time": self.data["start_time"],
                    "last_update": self.data["last_update"],
                }
                json.dump(data_for_json, f, indent=2, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            try:
                os.replace(self.temp_file, self.checkpoint_file)
            except (OSError, PermissionError) as e:
                logger.error("Атомарлы ауыстыру сәтсіз: %s", e)
                if self.checkpoint_file.exists():
                    self.checkpoint_file.unlink()
                self.temp_file.rename(self.checkpoint_file)
        except (IOError, OSError) as e:
            logger.error("Чекпоинт сақталмады: %s", e)
            try:
                if self.temp_file.exists():
                    self.temp_file.unlink()
            except Exception:
                pass

    def add_paper(self, paper: Paper):
        if paper.source_id:
            self.data["collected_ids"].add(paper.source_id)
        if paper.text_hash:
            self.data["collected_hashes"].add(paper.text_hash)
        if paper.title_hash:
            self.data["title_hashes"].add(paper.title_hash)
        if paper.doi:
            self.data["dois"].add(paper.doi)

    def is_collected(self, paper_id: str) -> bool:
        return paper_id in self.data["collected_ids"] if paper_id else False

    def is_duplicate(self, text_hash: str) -> bool:
        return text_hash in self.data["collected_hashes"] if text_hash else False

    def is_title_duplicate(self, title_hash: str) -> bool:
        return title_hash in self.data["title_hashes"] if title_hash else False

    def is_doi_duplicate(self, doi: Optional[str]) -> bool:
        return doi in self.data["dois"] if doi else False

    def update_progress(self, category: str, count: int):
        self.data["progress"][category] = count
        self.save()

    def get_progress(self, category: str) -> int:
        return self.data["progress"].get(category, 0)

    def get_total_collected(self) -> int:
        return len(self.data["collected_ids"])

    def get_stats(self) -> Dict[str, Any]:
        return {
            "total_ids": len(self.data["collected_ids"]),
            "total_hashes": len(self.data["collected_hashes"]),
            "total_titles": len(self.data["title_hashes"]),
            "total_dois": len(self.data["dois"]),
            "progress": self.data["progress"],
            "start_time": self.data.get("start_time"),
            "last_update": self.data.get("last_update"),
        }

# ============================================================================
# ARXIV КОЛЛЕКТОР
# ============================================================================
class ArxivCollector:
    """ArXiv-тен мақалаларды жинайтын класс (retry, jitter)."""
    MAX_RETRIES = 3
    BASE_DELAY = 4.0
    MAX_DELAY = 30.0

    def __init__(self, max_per_category: int, checkpoint: CheckpointManager,
                 shutdown_event: threading.Event, max_authors: int = 10):
        self.max_per_category = max_per_category
        self.checkpoint = checkpoint
        self.shutdown_event = shutdown_event
        self.max_authors = max_authors
        if not ARXIV_AVAILABLE:
            raise ImportError("arxiv кітапханасы орнатылмаған: pip install arxiv")
        self.client = arxiv.Client(page_size=100, delay_seconds=4.0, num_retries=3)

    def _sleep_with_jitter(self, base_delay: float, attempt: int) -> None:
        exponential = min(self.MAX_DELAY, base_delay * (2 ** (attempt - 1)))
        jitter = random.uniform(0, base_delay * 0.5)
        delay = exponential + jitter
        logger.debug("Күту %.2fс (талпыныс %d)", delay, attempt)
        time.sleep(delay)

    def collect_category(self, arxiv_category: str, our_category: str) -> List[Paper]:
        papers: List[Paper] = []
        logger.info("%s санатынан жинау (макс. %d)", arxiv_category, self.max_per_category)
        results = None
        last_error = None
        for attempt in range(1, self.MAX_RETRIES + 1):
            if self.shutdown_event.is_set():
                return papers
            try:
                search = arxiv.Search(
                    query=f"cat:{arxiv_category}",
                    max_results=self.max_per_category * 2,
                    sort_by=arxiv.SortCriterion.SubmittedDate,
                    sort_order=arxiv.SortOrder.Descending,
                )
                results = list(self.client.results(search))
                break
            except Exception as e:
                last_error = e
                logger.warning("ArXiv API қате (талп. %d/%d): %s", attempt, self.MAX_RETRIES, e)
                if attempt < self.MAX_RETRIES:
                    self._sleep_with_jitter(self.BASE_DELAY, attempt)
        if results is None:
            logger.error("%s санатынан нәтиже алынбады: %s", arxiv_category, last_error)
            return papers
        if not results:
            logger.warning("%s санаты бос", arxiv_category)
            return papers

        logger.info("ArXiv-тен %d мақала алынды", len(results))
        iterator = results if not TQDM_AVAILABLE else tqdm(results, desc=f"ArXiv {arxiv_category}", unit="paper", leave=False)
        for result in iterator:
            if self.shutdown_event.is_set():
                break
            if not result.entry_id:
                continue
            if self.checkpoint.is_collected(result.entry_id):
                continue
            title = result.title or ""
            summary = result.summary or ""
            text = f"{title}\n{summary}"
            if len(text.strip()) < 100:
                continue
            if len(text) > 10000:
                text = text[:10000]
            published_date = None
            if result.published:
                published_date = result.published.isoformat()
                year = result.published.year
                current_year = datetime.now().year
                if year < 2010 or year > current_year:
                    continue
            authors = [a.name for a in result.authors[:self.max_authors] if hasattr(a, "name") and a.name] if result.authors else []
            keywords = []
            if hasattr(result, "primary_category") and result.primary_category:
                keywords.append(result.primary_category)
            if hasattr(result, "categories") and result.categories:
                keywords.extend(result.categories[:5])
            doi = None
            if hasattr(result, "doi") and result.doi:
                doi = result.doi
                if not DOI_PATTERN.match(doi):
                    logger.warning("Қате DOI форматы: %s", doi)
                    doi = None
                elif self.checkpoint.is_doi_duplicate(doi):
                    continue
            primary_cat = result.primary_category if hasattr(result, "primary_category") and result.primary_category else arxiv_category
            paper_label = ARXIV_CATEGORY_MAPPING.get(primary_cat, our_category)
            paper = Paper(
                text=text, label=paper_label, title=title, abstract=summary,
                authors=authors, source="arxiv", source_id=result.entry_id,
                published=published_date, doi=doi, url=result.entry_id,
                keywords=keywords,
            )
            if self.checkpoint.is_duplicate(paper.text_hash):
                continue
            if self.checkpoint.is_title_duplicate(paper.title_hash):
                continue
            if paper.language and paper.language not in ("en", "ru"):
                continue
            papers.append(paper)
            self.checkpoint.add_paper(paper)
            time.sleep(0.05)
        logger.info("✅ %s санатынан %d мақала жиналды", arxiv_category, len(papers))
        return papers

# ============================================================================
# ТЕҢЕСТІРУШІ / МАҚСАТТАРДЫ ЕСЕПТЕГІШ
# ============================================================================
class TargetCalculator:
    """Мақсатты сандарды (белгі бойынша, санат бойынша) есептейді."""
    def __init__(self, categories: List[str], total_max: Optional[int],
                 balance_by: str, oversample_factor: float,
                 label_targets: Optional[Dict[str, int]] = None,
                 category_targets: Optional[Dict[str, int]] = None,
                 max_per_category: int = 0):
        self.categories = categories
        self.total_max = total_max
        self.balance_by = balance_by
        self.oversample_factor = oversample_factor
        self.label_targets_input = label_targets
        self.category_targets_input = category_targets
        self.max_per_category = max_per_category

    def compute(self) -> Tuple[Dict[str, int], Dict[str, int], Optional[Dict[str, int]]]:
        """Есептейді: (per_category_targets, per_category_limits, per_label_targets)."""
        filtered = self._filter_broad_categories(self.categories)
        cats = sorted(filtered) if filtered else sorted(self.categories)
        arxiv_per_label = self._map_labels_to_cats(cats)

        if self.balance_by == "label":
            per_label = self._label_targets(arxiv_per_label)
            per_cat_targets, per_cat_limits = self._distribute_labels_to_cats(per_label, arxiv_per_label)
        else:
            per_label = None
            per_cat_targets, per_cat_limits = self._arxiv_targets(cats, arxiv_per_label)

        # Түзету: егер total_max жоқ болса, әдепкі max_per_category пайдаланылады
        if not per_cat_targets:
            per_cat_targets = {cat: self.max_per_category for cat in cats}
        if not per_cat_limits:
            per_cat_limits = {cat: max(int(math.ceil(per_cat_targets[cat] * self.oversample_factor)), per_cat_targets[cat]) for cat in cats}

        return per_cat_targets, per_cat_limits, per_label

    def _filter_broad_categories(self, categories: List[str]) -> List[str]:
        """Кең санаттарды (мысалы, 'cs') алып тастайды, егер олардың ішкі санаттары сұралса."""
        cats = sorted(set(categories))
        result = []
        for cat in cats:
            if "." not in cat:
                prefix = cat + "."
                if any(c.startswith(prefix) for c in cats):
                    continue
            result.append(cat)
        return result

    def _map_labels_to_cats(self, cats: List[str]) -> Dict[str, List[str]]:
        mapping: Dict[str, List[str]] = {}
        for cat in cats:
            lab = ARXIV_CATEGORY_MAPPING.get(cat)
            if lab:
                mapping.setdefault(lab, []).append(cat)
        return mapping

    def _label_targets(self, arxiv_per_label: Dict[str, List[str]]) -> Dict[str, int]:
        """Белгілер үшін мақсатты сандарды анықтайды."""
        use_all = set(self.categories) == set(ARXIV_CATEGORY_MAPPING.keys())
        if use_all:
            unique_labels = sorted(ALL_POSSIBLE_LABELS)
        else:
            unique_labels = sorted(arxiv_per_label.keys())

        # Пайдаланушы берген мақсаттар
        if self.label_targets_input:
            targets = {lab: int(cnt) for lab, cnt in self.label_targets_input.items()}
            # Егер сұралған белгілер тізімде жоқ болса, оларды өткізіп жібереміз
            return {lab: targets[lab] for lab in unique_labels if lab in targets}
        elif self.total_max:
            L = len(unique_labels)
            if L == 0:
                return {}
            base = self.total_max // L
            rem = self.total_max % L
            targets = {lab: base + (1 if idx < rem else 0) for idx, lab in enumerate(unique_labels)}
            # Белгіге сәйкес arXiv санаты жоқ болса, оны тарату
            missing = [lab for lab in targets if lab not in arxiv_per_label or not arxiv_per_label[lab]]
            if missing:
                logger.warning("Мына белгілерде arXiv санаттары жоқ, үлестері қайта бөлінеді: %s", missing)
                missing_sum = sum(targets[lab] for lab in missing)
                for lab in missing:
                    del targets[lab]
                remaining_labels = list(targets.keys())
                if remaining_labels and missing_sum > 0:
                    base_extra = missing_sum // len(remaining_labels)
                    rem_extra = missing_sum % len(remaining_labels)
                    for idx, lab in enumerate(sorted(remaining_labels)):
                        targets[lab] += base_extra + (1 if idx < rem_extra else 0)
            return targets
        else:
            return {lab: 0 for lab in unique_labels}

    def _distribute_labels_to_cats(self, per_label: Dict[str, int],
                                   arxiv_per_label: Dict[str, List[str]]) -> Tuple[Dict[str, int], Dict[str, int]]:
        """Белгі мақсаттарын ішкі санаттарға таратады."""
        per_cat_targets: Dict[str, int] = {}
        for lab, cats in arxiv_per_label.items():
            label_target = per_label.get(lab, 0)
            if not cats or label_target == 0:
                for cat in cats:
                    per_cat_targets[cat] = 0
                continue
            cat_overrides = {}
            if self.category_targets_input:
                cat_overrides = {c: int(self.category_targets_input[c]) for c in cats if c in self.category_targets_input}
            sum_over = sum(cat_overrides.values())
            remaining = max(0, label_target - sum_over)
            remaining_cats = [c for c in sorted(cats) if c not in cat_overrides]
            if remaining_cats:
                base = remaining // len(remaining_cats)
                rem = remaining % len(remaining_cats)
                for idx, cat in enumerate(remaining_cats):
                    per_cat_targets[cat] = base + (1 if idx < rem else 0)
            for cat, val in cat_overrides.items():
                per_cat_targets[cat] = val
        for cat in self.categories:
            per_cat_targets.setdefault(cat, 0)

        per_cat_limits = {
            cat: max(int(math.ceil(per_cat_targets[cat] * self.oversample_factor)), per_cat_targets[cat])
            for cat in per_cat_targets
        }
        return per_cat_targets, per_cat_limits

    def _arxiv_targets(self, cats: List[str], arxiv_per_label: Dict[str, List[str]]) -> Tuple[Dict[str, int], Dict[str, int]]:
        """Санат бойынша теңестіру (balance_by='arxiv')."""
        if self.total_max and cats:
            if self.category_targets_input:
                targets = {cat: int(self.category_targets_input.get(cat, 0)) for cat in cats}
            else:
                k = len(cats)
                base = self.total_max // k
                rem = self.total_max % k
                targets = {cat: base + (1 if idx < rem else 0) for idx, cat in enumerate(sorted(cats))}
        elif self.category_targets_input:
            targets = {cat: int(self.category_targets_input.get(cat, 0)) for cat in cats}
        else:
            targets = {cat: self.max_per_category for cat in cats}
        limits = {cat: max(int(math.ceil(targets[cat] * self.oversample_factor)), targets[cat]) for cat in targets}
        return targets, limits

# ============================================================================
# ИЕРАРХИЯЛЫҚ ТЕҢЕСТІРУ
# ============================================================================
class HierarchicalBalancer:
    """Жиналған мақалаларды иерархиялық түрде теңестіреді."""
    def __init__(self, papers: List[Paper], per_label_targets: Dict[str, int],
                 per_category_targets: Dict[str, int],
                 all_categories: List[str]):
        self.papers = papers
        self.per_label_targets = per_label_targets
        self.per_category_targets = per_category_targets
        self.all_categories = all_categories
        random.seed(42)

    def balance(self) -> List[Paper]:
        logger.info("Иерархиялық теңестіру басталды")
        # Белгі -> санат -> мақалалар
        label_cat_papers: Dict[str, Dict[str, List[Paper]]] = {lab: {} for lab in self.per_label_targets}
        unknown: List[Paper] = []

        for p in self.papers:
            primary = self._find_primary_cat(p)
            if primary is None:
                unknown.append(p)
                continue
            lab = ARXIV_CATEGORY_MAPPING.get(primary, p.label)
            if lab not in label_cat_papers:
                unknown.append(p)
                continue
            label_cat_papers.setdefault(lab, {}).setdefault(primary, []).append(p)

        final: List[Paper] = []
        extras_by_label: Dict[str, List[Paper]] = {lab: [] for lab in self.per_label_targets}

        # Бірінші өту: санат мақсатына дейін таңдау
        for lab, cats_dict in label_cat_papers.items():
            for cat, papers_cat in cats_dict.items():
                target = self.per_category_targets.get(cat, 0)
                if len(papers_cat) <= target:
                    final.extend(papers_cat)
                else:
                    selected = random.sample(papers_cat, target)
                    final.extend(selected)
                    extras = [pp for pp in papers_cat if pp not in selected]
                    extras_by_label[lab].extend(extras)

        # Белгі ішінде толтыру
        for lab, label_target in self.per_label_targets.items():
            cur = sum(1 for p in final if p.label == lab)
            need = label_target - cur
            if need <= 0:
                continue
            pool = extras_by_label.get(lab, [])
            if pool:
                take = min(need, len(pool))
                final.extend(random.sample(pool, take))
                need -= take
            if need > 0:
                candidates = [p for p in unknown if p.label == lab]
                if candidates:
                    take = min(need, len(candidates))
                    chosen = random.sample(candidates, take)
                    final.extend(chosen)
                    for c in chosen:
                        unknown.remove(c)
                    need -= take
            if need > 0:
                take = min(need, len(unknown))
                if take:
                    chosen = random.sample(unknown, take)
                    final.extend(chosen)
                    for c in chosen:
                        unknown.remove(c)
                    need -= take
            if need > 0:
                logger.warning("%s белгісіне %d мақала жетпейді", lab, need)

        total_target = sum(self.per_label_targets.values())
        logger.info("Теңестіру аяқталды: %d мақала (мақсат %d)", len(final), total_target)
        return final

    def _find_primary_cat(self, paper: Paper) -> Optional[str]:
        if paper.keywords:
            for kw in paper.keywords:
                if kw in self.per_category_targets:
                    return kw
        for cat in self.all_categories:
            if ARXIV_CATEGORY_MAPPING.get(cat) == paper.label:
                return cat
        return None

# ============================================================================
# ДАТАСЕТ МЕНЕДЖЕРІ
# ============================================================================
class DatasetManager:
    """Бүкіл жинау процесін басқаратын негізгі класс."""
    def __init__(self, categories: List[str], max_per_category: int,
                 output_dir: str, output_filename: Optional[str],
                 resume: bool, total_max: Optional[int] = None,
                 oversample_factor: float = 1.2,
                 balance_by: str = "arxiv",
                 label_targets: Optional[Dict[str, int]] = None,
                 category_targets: Optional[Dict[str, int]] = None,
                 min_text_length: int = 100, max_text_length: int = 10000,
                 max_authors: int = 10):
        self.categories = categories
        self.max_per_category = max_per_category
        self.output_dir = Path(output_dir)
        self.output_filename = output_filename
        self.resume = resume
        self.total_max = total_max
        self.oversample_factor = oversample_factor
        self.balance_by = balance_by
        self.label_targets_input = label_targets
        self.category_targets_input = category_targets
        self.min_text_length = min_text_length
        self.max_text_length = max_text_length
        self.max_authors = max_authors

        self.output_dir.mkdir(parents=True, exist_ok=True)
        # Жазылу тексеру
        test_file = self.output_dir / ".write_test"
        test_file.touch()
        test_file.unlink()

        checkpoint_file = self.output_dir / "collection_checkpoint.json"
        self.checkpoint = CheckpointManager(str(checkpoint_file))
        self._shutdown_event = threading.Event()
        self._lock = FileLock(self.output_dir / ".collection.lock")
        self.papers: List[Paper] = []

        if threading.current_thread() is threading.main_thread():
            signal.signal(signal.SIGINT, self._signal_handler)

    def _signal_handler(self, signum, frame):
        if not self._shutdown_event.is_set():
            logger.warning("SIGINT алынды, жұмысты тоқтатамыз... (қайта бассаңыз мәжбүрлі шығу)")
            self._shutdown_event.set()
            self._save()
        else:
            sys.exit(130)

    def collect(self) -> List[Paper]:
        logger.info("=" * 80)
        logger.info("Датасет жинау басталды")
        logger.info("=" * 80)
        start_time = time.time()
        try:
            self._lock.acquire()
        except RuntimeError as e:
            logger.error("Блоктау қате: %s", e)
            return []

        try:
            if self.resume:
                self._load_existing()

            if not ARXIV_AVAILABLE:
                logger.error("arxiv кітапханасы жоқ")
                return []

            # Мақсаттарды есептеу
            calc = TargetCalculator(
                self.categories, self.total_max, self.balance_by,
                self.oversample_factor, self.label_targets_input,
                self.category_targets_input, self.max_per_category
            )
            per_cat_targets, per_cat_limits, per_label_targets = calc.compute()

            logger.info("Мақсаттар (санат бойынша): %s", per_cat_targets)
            logger.info("Жинау лимиттері (oversample): %s", per_cat_limits)
            if per_label_targets:
                logger.info("Мақсаттар (белгі бойынша): %s", per_label_targets)

            # Ішкі санаттарды дұрыс ретпен жинау
            cats_to_collect = self._order_categories(per_label_targets)
            for arxiv_cat in cats_to_collect:
                if self._shutdown_event.is_set():
                    break
                if arxiv_cat not in per_cat_limits:
                    continue
                limit = per_cat_limits[arxiv_cat]
                if limit <= 0:
                    continue
                collected = self.checkpoint.get_progress(arxiv_cat)
                if collected >= limit:
                    continue
                our_cat = ARXIV_CATEGORY_MAPPING.get(arxiv_cat, "Unknown")
                collector = ArxivCollector(limit, self.checkpoint, self._shutdown_event, self.max_authors)
                new_papers = collector.collect_category(arxiv_cat, our_cat)
                self.papers.extend(new_papers)
                self.checkpoint.update_progress(arxiv_cat, collected + len(new_papers))
                self._deduplicate()
                self._save()
                if len(self.papers) > 15000:
                    self.papers = []  # жадты босату

                # Егер осы белгінің мақсатына жетсек, басқа санаттарын өткізіп жіберу
                if per_label_targets:
                    lab = ARXIV_CATEGORY_MAPPING.get(arxiv_cat)
                    if lab and lab in per_label_targets:
                        # Белгі бойынша барлық санаттардың жиынтығын тексереміз
                        label_cats = [c for c in cats_to_collect if ARXIV_CATEGORY_MAPPING.get(c) == lab]
                        total_collected = sum(self.checkpoint.get_progress(c) for c in label_cats)
                        if total_collected >= per_label_targets[lab] * self.oversample_factor:
                            logger.info("%s белгісінің жинау лимитіне жеттік", lab)

            # Соңғы теңестіру
            if per_label_targets and self.balance_by == "label":
                # Қайтадан жадқа қажет мақалаларды жүктеу (егер тазартылған болса)
                self._load_existing()
                balancer = HierarchicalBalancer(
                    self.papers, per_label_targets, per_cat_targets, self.categories
                )
                self.papers = balancer.balance()
                self._deduplicate()
                self._save()

            duration = time.time() - start_time
            self._print_statistics(duration)
            self._validate_output()
            logger.info("✅ Датасет жинау аяқталды")
            return self.papers
        finally:
            self._lock.release()

    def _order_categories(self, per_label_targets: Optional[Dict[str, int]]) -> List[str]:
        """Санаттарды өңдеу ретін анықтайды (белгі бойынша топтастырып)."""
        if not per_label_targets:
            return sorted(set(self.categories))
        ordered = []
        for lab in sorted(per_label_targets.keys()):
            # Бұл белгіге тиесілі санаттар
            cats = [c for c in self.categories if ARXIV_CATEGORY_MAPPING.get(c) == lab]
            ordered.extend(sorted(cats))
        # Қалғандары
        for c in sorted(self.categories):
            if c not in ordered:
                ordered.append(c)
        return ordered

    def _load_existing(self):
        output_path = self.output_dir / self._get_output_filename()
        if not output_path.exists():
            return
        logger.info("Бар датасет жүктелуде: %s", output_path)
        try:
            with open(output_path, "r", encoding="utf-8", errors="replace") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    source_id = row.get("source_id", "").strip()
                    if not source_id:
                        continue
                    authors = [a.strip() for a in row.get("authors", "").split(",") if a.strip()] if row.get("authors") else []
                    keywords = [k.strip() for k in row.get("keywords", "").split(",") if k.strip()] if row.get("keywords") else []
                    paper = Paper(
                        text=row.get("text", ""),
                        label=row.get("label", ""),
                        title=row.get("title", ""),
                        abstract=row.get("abstract", ""),
                        authors=authors,
                        source=row.get("source", ""),
                        source_id=source_id,
                        published=row.get("published") or None,
                        doi=row.get("doi") or None,
                        url=row.get("url") or None,
                        keywords=keywords,
                        language=row.get("language") or None,
                    )
                    self.papers.append(paper)
                    self.checkpoint.add_paper(paper)
            logger.info("%d мақала жүктелді", len(self.papers))
        except Exception as e:
            logger.error("Бар датасет жүктелмеді: %s", e)

    def _deduplicate(self):
        """Мәтін және тақырып бойынша дубликаттарды жояды."""
        logger.info("Дубликаттар жойылуда...")
        initial = len(self.papers)
        seen_text, seen_title = set(), set()
        write_idx = 0
        for paper in self.papers:
            if paper.text_hash in seen_text or paper.title_hash in seen_title:
                continue
            seen_text.add(paper.text_hash)
            seen_title.add(paper.title_hash)
            if write_idx != self.papers.index(paper):
                self.papers[write_idx] = paper
            write_idx += 1
        del self.papers[write_idx:]
        logger.info("%d дубликат жойылды, %d қалды", initial - len(self.papers), len(self.papers))

    def _save(self):
        output_path = self.output_dir / self._get_output_filename()
        logger.info("Датасет сақталуда: %s", output_path)
        if not self.papers:
            return
        try:
            if output_path.exists():
                import shutil
                shutil.copy2(output_path, output_path.with_suffix(".backup"))
            temp_path = output_path.with_suffix(f".tmp.{os.getpid()}")
            fieldnames = list(self.papers[0].to_dict().keys())
            with open(temp_path, "w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                for paper in self.papers:
                    writer.writerow(paper.to_dict())
                f.flush()
                os.fsync(f.fileno())
            try:
                os.replace(temp_path, output_path)
            except (OSError, PermissionError) as e:
                logger.error("Атомарлы ауыстыру сәтсіз: %s", e)
                if output_path.exists():
                    output_path.unlink()
                temp_path.rename(output_path)
            logger.info("Датасет сақталды (%d мақала)", len(self.papers))
        except Exception as e:
            logger.error("Сақтау қате: %s", e)

    def _get_output_filename(self) -> str:
        if self.output_filename:
            name = self.output_filename
        else:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            name = f"scientific_papers_{timestamp}_{os.getpid()}"
        if not name.endswith(".csv"):
            name += ".csv"
        return name

    def _validate_output(self):
        output_path = self.output_dir / self._get_output_filename()
        if not output_path.exists():
            return
        logger.info("Шығыс файлы тексерілуде...")
        try:
            with open(output_path, "r", encoding="utf-8", errors="replace") as f:
                reader = csv.DictReader(f)
                if reader.fieldnames is None:
                    logger.error("CSV тақырыбы жоқ")
                    return
                missing = {"text", "label", "title"} - set(reader.fieldnames)
                if missing:
                    logger.error("Міндетті бағандар жоқ: %s", missing)
                    return
                row_count = 0
                for row in reader:
                    row_count += 1
                    if not row.get("text", "").strip():
                        logger.warning("Бос мәтінді жазба табылды")
                logger.info("Валидация сәтті: %d жазба", row_count)
        except Exception as e:
            logger.error("Валидация сәтсіз: %s", e)

    def _print_statistics(self, duration: float):
        logger.info("=" * 80)
        logger.info("Статистика")
        logger.info("=" * 80)
        if not self.papers:
            logger.info("Мақала жоқ")
            return
        logger.info("Барлығы: %d мақала", len(self.papers))
        cats = Counter(p.label for p in self.papers)
        logger.info("Белгілер бойынша:")
        for lab, cnt in cats.most_common():
            logger.info("  %s: %d", lab, cnt)
        logger.info("Жинау уақыты: %.1f мин", duration / 60)
        if duration > 0:
            logger.info("Жылдамдық: %.2f мақала/сек", len(self.papers) / duration)

# ============================================================================
# НЕГІЗГІ ФУНКЦИЯ
# ============================================================================
def main():
    parser = argparse.ArgumentParser(description="ArXiv датасетін жинау (Senior+)")
    parser.add_argument("--categories", nargs="+", default=["cs.AI", "cs.LG", "physics", "q-bio", "math"])
    parser.add_argument("--max", type=int, default=200, help="Санатқа макс. саны")
    parser.add_argument("--output-dir", default="data")
    parser.add_argument("--output-filename", default=None)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--stats-only", action="store_true")
    parser.add_argument("--min-length", type=int, default=100)
    parser.add_argument("--max-length", type=int, default=10000)
    parser.add_argument("--max-authors", type=int, default=10)
    parser.add_argument("--total-max", type=int, default=None)
    parser.add_argument("--oversample-factor", type=float, default=1.2)
    parser.add_argument("--all-categories", action="store_true")
    parser.add_argument("--balance-by", choices=["arxiv", "label"], default="arxiv")
    parser.add_argument("--targets-file", type=str, default=None)
    parser.add_argument("--target", action="append", default=[])
    parser.add_argument("--label", type=str, default=None)
    parser.add_argument("--label-count", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--list-categories", action="store_true")
    args = parser.parse_args()

    if args.list_categories:
        groups: Dict[str, List[str]] = {}
        for arc, lab in ARXIV_CATEGORY_MAPPING.items():
            groups.setdefault(lab, []).append(arc)
        for lab in sorted(groups):
            print(f"\n{lab}:")
            for arc in sorted(groups[lab]):
                print(f"    • {arc}")
        return 0

    if getattr(args, "all_categories", False):
        args.categories = list(ARXIV_CATEGORY_MAPPING.keys())

    # Мақсаттар файлын және --target жалаушаларын талдау
    label_targets = None
    category_targets = None
    if args.targets_file:
        try:
            with open(args.targets_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
            label_targets = {}
            category_targets = {}
            internal = set(ALL_POSSIBLE_LABELS) | set(ARXIV_CATEGORY_MAPPING.values())
            for k, v in raw.items():
                if not isinstance(v, int):
                    logger.warning("Мақсат бүтін сан болуы керек: %s=%s", k, v)
                    continue
                if k in ARXIV_CATEGORY_MAPPING:
                    category_targets[k] = v
                elif k in internal:
                    label_targets[k] = v
                else:
                    matched = next((lab for lab in internal if lab.lower() == k.lower()), None)
                    if matched:
                        label_targets[matched] = v
                    else:
                        logger.warning("Белгісіз кілт: %s", k)
        except Exception as e:
            logger.error("targets-file оқылмады: %s", e)
            return 1

    for entry in args.target:
        if "=" not in entry:
            continue
        k, v = entry.split("=", 1)
        k, v = k.strip(), v.strip()
        try:
            v_int = int(v)
        except ValueError:
            logger.warning("Мақсат сан емес: %s=%s", k, v)
            continue
        if k in ARXIV_CATEGORY_MAPPING:
            if category_targets is None: category_targets = {}
            category_targets[k] = v_int
        elif k in (set(ALL_POSSIBLE_LABELS) | set(ARXIV_CATEGORY_MAPPING.values())):
            if label_targets is None: label_targets = {}
            label_targets[k] = v_int
        else:
            matched = next((lab for lab in ALL_POSSIBLE_LABELS if lab.lower() == k.lower()), None)
            if matched:
                if label_targets is None: label_targets = {}
                label_targets[matched] = v_int
            else:
                logger.warning("Белгісіз --target кілті: %s", k)

    if args.label:
        matched = next((lab for lab in ALL_POSSIBLE_LABELS if lab.lower() == args.label.lower()), None)
        if not matched:
            logger.error("Белгі табылмады: %s", args.label)
            return 1
        if args.label_count is None:
            logger.error("--label-count көрсетілуі керек")
            return 1
        if label_targets is None: label_targets = {}
        label_targets[matched] = int(args.label_count)
        args.categories = [cat for cat, lab in ARXIV_CATEGORY_MAPPING.items() if lab == matched]
        if not args.categories:
            logger.error("Бұл белгіге сәйкес arXiv санаты жоқ")
            return 1

    manager = DatasetManager(
        categories=args.categories,
        max_per_category=args.max,
        total_max=args.total_max,
        oversample_factor=args.oversample_factor,
        balance_by=args.balance_by,
        label_targets=label_targets,
        category_targets=category_targets,
        output_dir=args.output_dir,
        output_filename=args.output_filename,
        resume=args.resume,
        min_text_length=args.min_length,
        max_text_length=args.max_length,
        max_authors=args.max_authors,
    )

    if args.dry_run:
        calc = TargetCalculator(
            args.categories, args.total_max, args.balance_by,
            args.oversample_factor, label_targets, category_targets, args.max
        )
        per_cat_t, per_cat_l, per_lab = calc.compute()
        print("\n🔎 Dry run: мақсаттар мен лимиттер:\n")
        if per_lab:
            print("Белгілер бойынша мақсаттар:")
            for lab, t in sorted(per_lab.items()):
                print(f"  {lab}: {t}")
            print()
        print("arXiv санаттары бойынша мақсаттар мен лимиттер:")
        for cat in sorted(per_cat_t.keys()):
            print(f"  {cat}: target={per_cat_t[cat]}, limit={per_cat_l.get(cat, per_cat_t[cat])}")
        return 0

    if args.stats_only:
        stats = manager.checkpoint.get_stats()
        print("\n📊 Чекпоинт статистикасы:\n")
        for k, v in stats.items():
            print(f"  {k}: {v}")
        return 0

    try:
        papers = manager.collect()
        return 0 if papers else 1
    except KeyboardInterrupt:
        return 130
    except Exception as e:
        logger.exception("Күтілмеген қате")
        return 1

if __name__ == "__main__":
    sys.exit(main())