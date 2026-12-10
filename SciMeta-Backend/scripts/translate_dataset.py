#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta — датасетті аудару (Production v5.0)
============================================

ТҮЗЕТІЛГЕН МӘСЕЛЕЛЕР:
    ✅ Чекпоинт ӘР ТІЛГЕ бөлек → kk ешқашан ru-дың прогресін көрмейді
    ✅ Ағылшын оригинал САҚТАЛАДЫ, аударма {field}_{lang} бағанына жазылады
    ✅ Per-field статус: ok | partial | fallback | skipped
    ✅ Скрипт тексеруі: кириллица жоқ болса — аударма болмады деп есептеледі
    ✅ Rate limiter: sleep ЛОКТАН ТЫС → шынайы параллелизм
    ✅ Бір ThreadPoolExecutor бүкіл прогонға
    ✅ Қысқартуларды қорғайтын сөйлем бөлу + өлшем бойынша чанкинг
    ✅ LaTeX маскасы толерантты қалпына келтірумен
    ✅ Streaming append + flush/fsync → crash кезінде деректер сақталады
    ✅ Graceful shutdown (SIGINT) + --retry-failed режимі
    ✅ text_{lang} = title_{lang} + abstract_{lang} (қайта аудармайды)

Қолдану:
    python scripts/translate_dataset.py --input data/arxiv_dataset.csv --dry-run
    python scripts/translate_dataset.py --input data/arxiv_dataset.csv --limit 20
    python scripts/translate_dataset.py --input data/arxiv_dataset.csv --languages ru kk
    python scripts/translate_dataset.py --input data/arxiv_dataset.csv --resume
    python scripts/translate_dataset.py --input data/arxiv_dataset.csv --retry-failed
    python scripts/translate_dataset.py --input data/arxiv_dataset.csv --sample 5000 --seed 42

Автор: SciMeta Team
Нұсқа: 5.0.0
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import random
import re
import signal
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

try:
    from app import env as _env  # noqa: F401
except Exception:
    pass

# ============================================================================
# ТӘУЕЛДІЛІКТЕР
# ============================================================================
_MISSING: List[str] = []


def _try_import(name: str) -> Any:
    try:
        return __import__(name, fromlist=["*"])
    except Exception as exc:  # noqa: BLE001
        _MISSING.append(f"{name} ({exc.__class__.__name__})")
        return None


_deep = _try_import("deep_translator")
GoogleTranslator = getattr(_deep, "GoogleTranslator", None) if _deep else None
GOOGLE_AVAILABLE = GoogleTranslator is not None

_tqdm_mod = _try_import("tqdm")
tqdm = getattr(_tqdm_mod, "tqdm", None) if _tqdm_mod else None
TQDM_AVAILABLE = tqdm is not None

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
            LOGS_DIR / f"translate_{datetime.now():%Y%m%d_%H%M%S}.log", encoding="utf-8"
        ),
    ],
)
logger = logging.getLogger("translate_dataset")

DATA_DIR = BASE_DIR / "data"
CHECKPOINT_DIR = DATA_DIR / "checkpoints"
CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_FIELDS = ("title", "abstract")
SUPPORTED_LANGUAGES = ("ru", "kk")

STATUS_OK = "ok"
STATUS_PARTIAL = "partial"
STATUS_FALLBACK = "fallback"
STATUS_SKIPPED = "skipped"
_STATUS_RANK = {STATUS_SKIPPED: 0, STATUS_OK: 1, STATUS_PARTIAL: 2, STATUS_FALLBACK: 3}

_CYRILLIC_RE = re.compile(r"[а-яёәіңғүұқөһ]", re.IGNORECASE)
_LETTER_RE = re.compile(r"[^\W\d_]", re.UNICODE)
_WS_RE = re.compile(r"\s+")


# ============================================================================
# МӘТІН БӨЛУ (қысқартуларды қорғау)
# ============================================================================
_ABBREVIATIONS = (
    "et al.", "e.g.", "i.e.", "cf.", "vs.", "etc.", "Fig.", "Figs.", "Eq.", "Eqs.",
    "Ref.", "Refs.", "Vol.", "No.", "pp.", "p.", "Dr.", "Prof.", "Mr.", "Ms.",
    "approx.", "Sec.", "Ch.", "St.", "Inc.", "Ltd.", "J.", "Proc.", "Trans.",
    "т.д.", "т.п.", "т.б.", "см.", "рис.", "табл.", "ж.т.б.", "ғ.", "б.з.",
)
_DOT_GUARD = "\x01"
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+")
_CLAUSE_SPLIT_RE = re.compile(r"(?<=[,;:—–])\s+")


class TextChunker:
    """Сөйлем шекарасын сақтап, өлшемге сай чанктерге бөлу."""

    def __init__(self, max_chars: int = 4200) -> None:
        self.max_chars = max(600, max_chars)

    @staticmethod
    def _protect(text: str) -> str:
        guarded = text
        for abbr in _ABBREVIATIONS:
            if abbr in guarded:
                guarded = guarded.replace(abbr, abbr.replace(".", _DOT_GUARD))
        # Инициалдар: "J. R. R."
        guarded = re.sub(r"\b([A-ZА-ЯЁ])\.", rf"\1{_DOT_GUARD}", guarded)
        return guarded

    @staticmethod
    def _restore(text: str) -> str:
        return text.replace(_DOT_GUARD, ".")

    def sentences(self, text: str) -> List[str]:
        guarded = self._protect(text)
        parts = _SENTENCE_SPLIT_RE.split(guarded)
        return [self._restore(p).strip() for p in parts if p.strip()]

    def _split_oversized(self, sentence: str) -> List[str]:
        """Бір сөйлем лимиттен үлкен → клауза, содан кейін сөз шекарасы."""
        if len(sentence) <= self.max_chars:
            return [sentence]

        pieces: List[str] = []
        buffer = ""
        for clause in _CLAUSE_SPLIT_RE.split(sentence):
            if len(clause) > self.max_chars:
                if buffer:
                    pieces.append(buffer)
                    buffer = ""
                words = clause.split()
                word_buf = ""
                for word in words:
                    candidate = f"{word_buf} {word}".strip()
                    if len(candidate) > self.max_chars and word_buf:
                        pieces.append(word_buf)
                        word_buf = word
                    else:
                        word_buf = candidate
                if word_buf:
                    pieces.append(word_buf)
                continue
            candidate = f"{buffer} {clause}".strip()
            if len(candidate) > self.max_chars and buffer:
                pieces.append(buffer)
                buffer = clause
            else:
                buffer = candidate
        if buffer:
            pieces.append(buffer)
        return pieces

    def chunk(self, text: str) -> List[str]:
        if not text or not text.strip():
            return []
        if len(text) <= self.max_chars:
            return [text]

        chunks: List[str] = []
        buffer = ""
        for sentence in self.sentences(text):
            for piece in self._split_oversized(sentence):
                candidate = f"{buffer} {piece}".strip()
                if len(candidate) > self.max_chars and buffer:
                    chunks.append(buffer)
                    buffer = piece
                else:
                    buffer = candidate
        if buffer:
            chunks.append(buffer)
        return chunks


# ============================================================================
# LATEX ҚОРҒАУ
# ============================================================================
_MATH_PATTERNS = (
    re.compile(r"\$\$[\s\S]+?\$\$"),
    re.compile(r"(?<!\$)\$(?!\$)(?:[^$\\]|\\.)+\$(?!\$)"),
    re.compile(r"\\\([\s\S]+?\\\)"),
    re.compile(r"\\\[[\s\S]+?\\\]"),
)


class LatexGuard:
    """
    Формулаларды ZXQ{i}QXZ маркерімен ауыстырады.
    Қалпына келтіру пробел/регистрге толерантты.
    """

    @staticmethod
    def mask(text: str) -> Tuple[str, List[str]]:
        tokens: List[str] = []

        def repl(match: re.Match) -> str:
            tokens.append(match.group(0))
            return f" ZXQ{len(tokens) - 1}QXZ "

        masked = text
        for pattern in _MATH_PATTERNS:
            masked = pattern.sub(repl, masked)
        return _WS_RE.sub(" ", masked).strip(), tokens

    @staticmethod
    def unmask(text: str, tokens: Sequence[str]) -> Tuple[str, int]:
        restored = text
        missing = 0
        for index, token in enumerate(tokens):
            pattern = re.compile(
                r"Z\s*X\s*Q\s*" + str(index) + r"\s*Q\s*X\s*Z", re.IGNORECASE
            )
            if pattern.search(restored):
                restored = pattern.sub(lambda _m: token, restored, count=1)
            else:
                missing += 1
        return restored, missing


# ============================================================================
# RATE LIMITER (sleep ЛОКТАН ТЫС)
# ============================================================================
class RateLimiter:
    """Глобалды сұраныс аралығы. Слот локта резервтеледі, күту локтан тыс."""

    def __init__(self, min_interval: float) -> None:
        self.min_interval = max(0.0, min_interval)
        self._lock = threading.Lock()
        self._next_at = 0.0

    def acquire(self) -> None:
        if self.min_interval <= 0:
            return
        with self._lock:
            now = time.monotonic()
            wait = max(0.0, self._next_at - now)
            self._next_at = max(now, self._next_at) + self.min_interval
        if wait > 0:
            time.sleep(wait)


# ============================================================================
# НӘТИЖЕ
# ============================================================================
@dataclass
class FieldResult:
    text: str
    status: str
    attempts: int = 0
    chunks_total: int = 0
    chunks_failed: int = 0
    math_missing: int = 0
    error: Optional[str] = None

    @property
    def rank(self) -> int:
        return _STATUS_RANK.get(self.status, 3)


_RETRYABLE_MARKERS = (
    "too many requests", "rate limit", "429", "timeout", "timed out",
    "connection", "temporarily", "service unavailable", "502", "503", "504",
    "reset by peer", "remote end closed", "ssl",
)


def _is_retryable(message: str) -> bool:
    lowered = message.lower()
    return any(marker in lowered for marker in _RETRYABLE_MARKERS)


def _script_ok(text: str, lang: str) -> bool:
    """
    Аударма шынымен болды ма?
    ru/kk үшін кириллица болуы МІНДЕТТІ — әйтпесе Google исходникті қайтарды.
    """
    if lang not in ("ru", "kk"):
        return True
    if not text or not text.strip():
        return False
    letters = len(_LETTER_RE.findall(text))
    if letters < 4:
        return True  # қысқа техникалық жол (сан/формула) — тексермейміз
    cyrillic = len(_CYRILLIC_RE.findall(text))
    return (cyrillic / max(1, letters)) >= 0.30


# ============================================================================
# BACKENDS
# ============================================================================
class GoogleBackend:
    """deep-translator арқылы Google Translate (thread-local клиент)."""

    name = "google"

    def __init__(self, source: str, target: str) -> None:
        if not GOOGLE_AVAILABLE:
            raise ImportError("deep-translator орнатылмаған: pip install deep-translator")
        self.source = source
        self.target = target
        self._local = threading.local()

    def _client(self) -> Any:
        client = getattr(self._local, "client", None)
        if client is None:
            client = GoogleTranslator(source=self.source, target=self.target)
            self._local.client = client
        return client

    def translate(self, text: str) -> str:
        result = self._client().translate(text)
        if not result or not str(result).strip():
            raise RuntimeError("empty response from Google")
        return str(result)


class OllamaBackend:
    """Жергілікті Ollama (бан жоқ, бірақ баяу)."""

    name = "ollama"

    def __init__(
        self,
        source: str,
        target: str,
        model: str,
        url: str,
        timeout: float = 180.0,
    ) -> None:
        self.source = source
        self.target = target
        self.model = model
        self.url = url.rstrip("/")
        self.timeout = timeout
        self._lang_names = {"ru": "Russian", "kk": "Kazakh", "en": "English"}

    def translate(self, text: str) -> str:
        target_name = self._lang_names.get(self.target, self.target)
        source_name = self._lang_names.get(self.source, self.source)
        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        f"You are a scientific translator. Translate the user text from "
                        f"{source_name} to {target_name}. Preserve technical terms, "
                        "numbers, formulas and placeholders like ZXQ0QXZ exactly. "
                        "Output ONLY the translation, no explanations, no quotes."
                    ),
                },
                {"role": "user", "content": text},
            ],
            "stream": False,
            "options": {"temperature": 0.0, "num_predict": 2048},
        }
        request = urllib.request.Request(
            f"{self.url}/api/chat",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                envelope = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"Ollama HTTP {exc.code}: {exc.reason}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Ollama connection: {exc.reason}") from exc

        content = (envelope.get("message") or {}).get("content", "")
        if not content or not content.strip():
            raise RuntimeError("empty response from Ollama")
        return content.strip()


# ============================================================================
# АУДАРМАШЫ
# ============================================================================
class Translator:
    def __init__(
        self,
        backend: Any,
        lang: str,
        limiter: RateLimiter,
        chunker: TextChunker,
        max_retries: int = 4,
        base_delay: float = 3.0,
        max_delay: float = 60.0,
        shutdown: Optional[threading.Event] = None,
        verify_script: bool = True,
    ) -> None:
        self.backend = backend
        self.lang = lang
        self.limiter = limiter
        self.chunker = chunker
        self.max_retries = max(1, max_retries)
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.shutdown = shutdown or threading.Event()
        self.verify_script = verify_script
        self.stats: Dict[str, int] = {
            "requests": 0, "retries": 0, "errors": 0,
            "ok": 0, "partial": 0, "fallback": 0, "skipped": 0,
            "math_missing": 0,
        }
        self._stats_lock = threading.Lock()

    def _bump(self, key: str, amount: int = 1) -> None:
        with self._stats_lock:
            self.stats[key] = self.stats.get(key, 0) + amount

    def _sleep_backoff(self, attempt: int) -> None:
        delay = min(self.max_delay, self.base_delay * (2 ** (attempt - 1)))
        delay += random.uniform(0, self.base_delay * 0.4)
        deadline = time.monotonic() + delay
        while time.monotonic() < deadline and not self.shutdown.is_set():
            time.sleep(min(0.4, max(0.0, deadline - time.monotonic())))

    def _translate_chunk(self, chunk: str) -> Tuple[Optional[str], int, Optional[str]]:
        last_error: Optional[str] = None
        for attempt in range(1, self.max_retries + 1):
            if self.shutdown.is_set():
                return None, attempt, "shutdown"
            try:
                self.limiter.acquire()
                self._bump("requests")
                result = self.backend.translate(chunk)
                if self.verify_script and not _script_ok(result, self.lang):
                    raise RuntimeError("script check failed (no Cyrillic in output)")
                with self._stats_lock:
                    done = self.stats["requests"]
                if done == 1:
                    logger.info("🌐 Бірінші сәтті аударма: %.70s", result)
                elif done % 50 == 0:
                    logger.info("🌐 %d сұраныс орындалды", done)
                return result, attempt, None
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
                retryable = _is_retryable(last_error) or "script check" in last_error
                if not retryable or attempt >= self.max_retries:
                    self._bump("errors")
                    return None, attempt, last_error
                self._bump("retries")
                logger.debug(
                    "Аудару қатесі (%d/%d): %s — қайталау", attempt, self.max_retries, last_error
                )
                self._sleep_backoff(attempt)
        return None, self.max_retries, last_error

    def translate(self, text: str) -> FieldResult:
        if not text or not str(text).strip():
            self._bump("skipped")
            return FieldResult(text="", status=STATUS_SKIPPED)

        original = _WS_RE.sub(" ", unicodedata.normalize("NFC", str(text))).strip()
        masked, tokens = LatexGuard.mask(original)
        chunks = self.chunker.chunk(masked)

        if not chunks:
            self._bump("skipped")
            return FieldResult(text=original, status=STATUS_SKIPPED)

        translated_parts: List[str] = []
        failed = 0
        attempts_total = 0
        last_error: Optional[str] = None

        for chunk in chunks:
            result, attempts, error = self._translate_chunk(chunk)
            attempts_total += attempts
            if result is None:
                failed += 1
                last_error = error
                translated_parts.append(chunk)  # оригинал чанк
            else:
                translated_parts.append(result)
            if self.shutdown.is_set():
                # қалған чанктерді оригинал күйінде қалдырамыз
                idx = chunks.index(chunk) + 1
                translated_parts.extend(chunks[idx:])
                failed += len(chunks) - idx
                break

        merged = " ".join(translated_parts)
        restored, missing = LatexGuard.unmask(merged, tokens)
        if missing:
            self._bump("math_missing", missing)

        if failed == len(chunks):
            status = STATUS_FALLBACK
            self._bump("fallback")
            restored = original  # толық сәтсіз → түпнұсқа
        elif failed > 0 or missing > 0:
            status = STATUS_PARTIAL
            self._bump("partial")
        else:
            status = STATUS_OK
            self._bump("ok")

        return FieldResult(
            text=restored,
            status=status,
            attempts=attempts_total,
            chunks_total=len(chunks),
            chunks_failed=failed,
            math_missing=missing,
            error=last_error,
        )


# ============================================================================
# ШЫҒЫС ЖАЗУШЫ (streaming append)
# ============================================================================
class OutputWriter:
    def __init__(self, path: Path, fieldnames: Sequence[str], append: bool) -> None:
        self.path = path
        self.fieldnames = list(fieldnames)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._handle: Optional[Any] = None
        self._writer: Optional[csv.DictWriter] = None
        self.rows_written = 0
        self._open(append)

    def _open(self, append: bool) -> None:
        need_header = not (append and self.path.exists() and self.path.stat().st_size > 0)
        mode = "a" if append else "w"
        self._handle = self.path.open(mode, encoding="utf-8-sig", newline="")
        self._writer = csv.DictWriter(
            self._handle, fieldnames=self.fieldnames, extrasaction="ignore"
        )
        if need_header:
            self._writer.writeheader()
            self._handle.flush()

    def write(self, rows: Iterable[Dict[str, Any]]) -> int:
        assert self._writer is not None and self._handle is not None
        count = 0
        for row in rows:
            clean = {
                key: _WS_RE.sub(" ", str(value)) if value is not None else ""
                for key, value in row.items()
            }
            self._writer.writerow(clean)
            count += 1
        self._handle.flush()
        os.fsync(self._handle.fileno())
        self.rows_written += count
        return count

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


# ============================================================================
# ЧЕКПОИНТ (ӘР ТІЛГЕ БӨЛЕК)
# ============================================================================
class ProgressStore:
    def __init__(self, input_stem: str, lang: str) -> None:
        self.path = CHECKPOINT_DIR / f"translate_{input_stem}_{lang}.json"
        self.temp = self.path.with_suffix(f".tmp.{os.getpid()}")
        self.data: Dict[str, Any] = {
            "lang": lang,
            "done": [],
            "stats": {},
            "started_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": None,
        }
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                raw = json.load(handle)
            if raw.get("lang") != self.data["lang"]:
                logger.warning("Чекпоинт тілі сәйкес емес — жаңасын жасаймыз")
                return
            self.data["done"] = list(raw.get("done", []))
            self.data["stats"] = dict(raw.get("stats", {}))
            self.data["started_at"] = raw.get("started_at", self.data["started_at"])
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Чекпоинт оқылмады: %s", exc)

    def save(self, done: Set[str], stats: Dict[str, Any]) -> None:
        self.data["done"] = sorted(done)
        self.data["stats"] = dict(stats)
        self.data["updated_at"] = datetime.now(timezone.utc).isoformat()
        try:
            with self.temp.open("w", encoding="utf-8") as handle:
                json.dump(self.data, handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(self.temp, self.path)
        except OSError as exc:
            logger.warning("Чекпоинт сақталмады: %s", exc)
            self.temp.unlink(missing_ok=True)


# ============================================================================
# КӨМЕКШІЛЕР
# ============================================================================
def _read_header(path: Path) -> List[str]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        try:
            return next(reader)
        except StopIteration:
            return []


def _iter_rows(path: Path) -> Iterable[Dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            yield row


def _batched(rows: Iterable[Dict[str, str]], size: int) -> Iterable[List[Dict[str, str]]]:
    batch: List[Dict[str, str]] = []
    for row in rows:
        batch.append(row)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


def _row_key(row: Dict[str, Any], index: int) -> str:
    sid = (row.get("source_id") or "").strip()
    if sid:
        return sid
    doi = (row.get("doi") or "").strip()
    if doi:
        return f"doi:{doi}"
    title = _WS_RE.sub(" ", (row.get("title") or "")).strip().lower()
    return f"idx:{index}:{title[:80]}"


def _load_existing(path: Path) -> Dict[str, Dict[str, str]]:
    if not path.exists():
        return {}
    existing: Dict[str, Dict[str, str]] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for index, row in enumerate(csv.DictReader(handle)):
            existing[_row_key(row, index)] = row
    return existing


def _worst_status(statuses: Sequence[str]) -> str:
    relevant = [s for s in statuses if s and s != STATUS_SKIPPED]
    if not relevant:
        return STATUS_SKIPPED
    return max(relevant, key=lambda s: _STATUS_RANK.get(s, 3))


def _build_fieldnames(
    header: Sequence[str], lang: str, fields: Sequence[str], derive_text: bool
) -> Tuple[List[str], List[str]]:
    suffix = f"_{lang}"
    base = [c for c in header if not c.endswith(suffix)]
    dropped = [c for c in header if c.endswith(suffix)]
    if dropped:
        logger.info("ℹ️ Кірісте бар %s бағандары қайта жазылады: %s", suffix, dropped)

    generated: List[str] = []
    for name in fields:
        generated.extend([f"{name}{suffix}", f"{name}{suffix}_status"])
    if derive_text:
        generated.extend([f"text{suffix}", f"text{suffix}_status"])
    generated.extend(["translation_lang", "translation_backend", "translation_status"])

    fieldnames = base + [c for c in generated if c not in base]
    return fieldnames, base


# ============================================================================
# НЕГІЗГІ ПРОЦЕС
# ============================================================================
class TranslationJob:
    def __init__(
        self,
        input_path: Path,
        output_dir: Path,
        languages: Sequence[str],
        fields: Sequence[str],
        *,
        backend_name: str = "google",
        ollama_model: str = "qwen2.5:3b-instruct",
        ollama_url: str = "http://127.0.0.1:11434",
        source_lang: str = "en",
        rate_limit: float = 1.2,
        workers: int = 3,
        max_retries: int = 4,
        chunk_chars: int = 4200,
        batch_rows: int = 24,
        derive_text: bool = True,
        verify_script: bool = True,
        resume: bool = True,
        overwrite: bool = False,
        retry_failed: bool = False,
        limit: Optional[int] = None,
        sample: Optional[int] = None,
        per_label: Optional[int] = None,
        seed: int = 42,
        dry_run: bool = False,
    ) -> None:
        self.input_path = input_path
        self.output_dir = output_dir
        self.languages = list(languages)
        self.fields = list(fields)
        self.backend_name = backend_name
        self.ollama_model = ollama_model
        self.ollama_url = ollama_url
        self.source_lang = source_lang
        self.rate_limit = rate_limit
        self.workers = max(1, workers)
        self.max_retries = max_retries
        self.chunk_chars = chunk_chars
        self.batch_rows = max(1, batch_rows)
        self.derive_text = derive_text
        self.verify_script = verify_script
        self.resume = resume and not overwrite
        self.overwrite = overwrite
        self.retry_failed = retry_failed
        self.limit = limit
        self.sample = sample
        self.seed = seed
        self.dry_run = dry_run

        self.shutdown = threading.Event()
        self.header = _read_header(input_path)
        if not self.header:
            raise ValueError(f"Кіріс CSV бос немесе тақырыбы жоқ: {input_path}")
        for required in ("label",):
            if required not in self.header:
                raise ValueError(f"'{required}' бағаны жоқ: {input_path}")
        missing_fields = [f for f in self.fields if f not in self.header]
        if missing_fields:
            raise ValueError(f"Аударылатын бағандар жоқ: {missing_fields}")
            
        self.per_label = per_label
        self._sample_keys: Optional[Set[str]] = None
        if self.per_label:
            self._sample_keys = self._select_per_label(self.per_label)
        elif self.sample:
            self._sample_keys = self._select_sample(self.sample)

    def _on_sigint(self, signum: int, frame: Any) -> None:
        if not self.shutdown.is_set():
            logger.warning("⚠️ SIGINT — ағымдағы батч аяқталып, тоқтайды (қайта Ctrl+C = шығу)")
            self.shutdown.set()
        else:
            logger.error("❌ Мәжбүрлі шығу")
            sys.exit(130)

    def _select_sample(self, size: int) -> Set[str]:
        keys: List[str] = []
        for index, row in enumerate(_iter_rows(self.input_path)):
            keys.append(_row_key(row, index))
        rng = random.Random(self.seed)
        if size >= len(keys):
            return set(keys)
        chosen = set(rng.sample(keys, size))
        logger.info("🎲 Sample: %d / %d жол (seed=%d)", len(chosen), len(keys), self.seed)
        return chosen

    def _select_per_label(self, per_label: int) -> Set[str]:
        """Стратифицированная выборка: N мақаладан ӘР меткаға."""
        buckets: Dict[str, List[str]] = {}
        for index, row in enumerate(_iter_rows(self.input_path)):
            label = (row.get("label") or "").strip()
            if not label:
                continue
            buckets.setdefault(label, []).append(_row_key(row, index))

        rng = random.Random(self.seed)
        chosen: Set[str] = set()
        report: List[str] = []
        for label in sorted(buckets):
            keys = buckets[label]
            take = min(per_label, len(keys))
            picked = keys if take >= len(keys) else rng.sample(keys, take)
            chosen.update(picked)
            report.append(f"{label}={take}/{len(keys)}")

        logger.info("🎲 Стратифицированная: %d жол", len(chosen))
        for line in report:
            logger.info("   %s", line)
        return chosen

    def _make_backend(self, lang: str) -> Any:
        if self.backend_name == "ollama":
            return OllamaBackend(
                self.source_lang, lang, self.ollama_model, self.ollama_url
            )
        return GoogleBackend(self.source_lang, lang)

    def _output_path(self, lang: str) -> Path:
        return self.output_dir / f"{self.input_path.stem}_{lang}.csv"

    def run(self) -> Dict[str, Any]:
        summary: Dict[str, Any] = {
            "input": str(self.input_path),
            "backend": self.backend_name,
            "fields": self.fields,
            "derive_text": self.derive_text,
            "languages": {},
        }
        for lang in self.languages:
            if self.shutdown.is_set():
                break
            logger.info("=" * 78)
            logger.info("🌍 %s тіліне аудару", lang.upper())
            logger.info("=" * 78)
            summary["languages"][lang] = self._run_language(lang)
        return summary

    def _run_language(self, lang: str) -> Dict[str, Any]:
        started = time.perf_counter()
        output_path = self._output_path(lang)
        fieldnames, base_fields = _build_fieldnames(
            self.header, lang, self.fields, self.derive_text
        )

        existing: Dict[str, Dict[str, str]] = {}
        done_ok: Set[str] = set()
        if not self.overwrite:
            existing = _load_existing(output_path)
            status_col = "translation_status"
            for key, row in existing.items():
                if (row.get(status_col) or "").strip() == STATUS_OK:
                    done_ok.add(key)
            logger.info("📂 Бар шығыс: %d жол, оның ішінде ok=%d", len(existing), len(done_ok))

        store = ProgressStore(self.input_path.stem, lang)
        if self.dry_run:
            total = sum(1 for _ in _iter_rows(self.input_path))
            planned = 0
            for index, row in enumerate(_iter_rows(self.input_path)):
                key = _row_key(row, index)
                if self._sample_keys is not None and key not in self._sample_keys:
                    continue
                if self.resume and not self.retry_failed and key in done_ok:
                    continue
                planned += 1
                if self.limit and planned >= self.limit:
                    break
            requests_estimate = planned * len(self.fields)
            logger.info("🔍 Dry run [%s]: жоспарланған жол=%d, шамамен сұраныс=%d",
                        lang, planned, requests_estimate)
            if self.rate_limit > 0:
                logger.info("   Бағалау: %.1f сағат (rate_limit=%.2fs)",
                            requests_estimate * self.rate_limit / 3600, self.rate_limit)
            return {"dry_run": True, "planned_rows": planned,
                    "estimated_requests": requests_estimate}

        backend = self._make_backend(lang)
        limiter = RateLimiter(self.rate_limit if self.backend_name == "google" else 0.0)
        chunker = TextChunker(self.chunk_chars)
        translator = Translator(
            backend, lang, limiter, chunker,
            max_retries=self.max_retries,
            shutdown=self.shutdown,
            verify_script=self.verify_script,
        )

        append_mode = self.resume and not self.retry_failed and not self.overwrite
        writer = OutputWriter(output_path, fieldnames, append=append_mode)

        processed = 0
        skipped = 0
        passed_through = 0
        row_status_counts: Dict[str, int] = {}
        seen_keys: Set[str] = set(done_ok) if append_mode else set()

        planned = 0
        for index, row in enumerate(_iter_rows(self.input_path)):
            key = _row_key(row, index)
            if self._sample_keys is not None and key not in self._sample_keys:
                continue
            if append_mode and key in done_ok:
                continue
            planned += 1
            if self.limit and planned >= self.limit:
                break

        est_min = planned * len(self.fields) * self.rate_limit / 60.0
        logger.info("📋 Жоспар: %d жол ≈ %d сұраныс ≈ %.0f мин",
                    planned, planned * len(self.fields), est_min)

        progress = None
        if TQDM_AVAILABLE:
            progress = tqdm(total=planned, desc=f"translate[{lang}]",
                            unit="row", smoothing=0.05, mininterval=1.0)

        def source_rows() -> Iterable[Tuple[int, Dict[str, str]]]:
            for index, row in enumerate(_iter_rows(self.input_path)):
                yield index, row

        try:
            with ThreadPoolExecutor(max_workers=self.workers) as pool:
                for batch in _batched(
                    (r for _, r in source_rows()), self.batch_rows
                ):
                    if self.shutdown.is_set():
                        break

                    to_translate: List[Tuple[str, Dict[str, str]]] = []
                    out_rows: List[Optional[Dict[str, Any]]] = [None] * len(batch)

                    for position, row in enumerate(batch):
                        key = _row_key(row, position)
                        if self._sample_keys is not None and key not in self._sample_keys:
                            skipped += 1
                            continue
                        if self.limit and processed >= self.limit:
                            break

                        prior = existing.get(key)
                        if self.retry_failed and prior is not None:
                            if (prior.get("translation_status") or "") == STATUS_OK:
                                out_rows[position] = prior
                                passed_through += 1
                                processed += 1
                                continue
                        elif append_mode and key in done_ok:
                            skipped += 1
                            continue

                        to_translate.append((key, row))
                        out_rows[position] = None  # толтырылады

                    futures: Dict[Any, Tuple[int, str]] = {}
                    position_of = {id(row): pos for pos, row in enumerate(batch)}
                    for key, row in to_translate:
                        pos = position_of[id(row)]
                        for name in self.fields:
                            future = pool.submit(translator.translate, row.get(name, ""))
                            futures[future] = (pos, name)

                    results: Dict[int, Dict[str, FieldResult]] = {}
                    for future in as_completed(futures):
                        pos, name = futures[future]
                        try:
                            results.setdefault(pos, {})[name] = future.result()
                        except Exception as exc:  # noqa: BLE001
                            logger.error("Аудару тапсырмасы құлады: %s", exc)
                            results.setdefault(pos, {})[name] = FieldResult(
                                text="", status=STATUS_FALLBACK, error=str(exc)
                            )

                    for key, row in to_translate:
                        pos = position_of[id(row)]
                        field_results = results.get(pos, {})
                        out_row: Dict[str, Any] = {c: row.get(c, "") for c in base_fields}
                        statuses: List[str] = []

                        for name in self.fields:
                            result = field_results.get(
                                name, FieldResult(text=row.get(name, ""), status=STATUS_FALLBACK)
                            )
                            out_row[f"{name}_{lang}"] = result.text
                            out_row[f"{name}_{lang}_status"] = result.status
                            statuses.append(result.status)

                        if self.derive_text:
                            title_res = field_results.get("title")
                            abstract_res = field_results.get("abstract")
                            parts: List[str] = []
                            for candidate in (title_res, abstract_res):
                                if candidate is not None and candidate.text.strip():
                                    parts.append(candidate.text.strip())
                            if parts:
                                out_row[f"text_{lang}"] = " ".join(parts)
                                out_row[f"text_{lang}_status"] = _worst_status(
                                    [r.status for r in (title_res, abstract_res) if r]
                                )
                            else:
                                out_row[f"text_{lang}"] = row.get("text", "")
                                out_row[f"text_{lang}_status"] = STATUS_FALLBACK
                            statuses.append(out_row[f"text_{lang}_status"])

                        row_status = _worst_status(statuses)
                        out_row["translation_lang"] = lang
                        out_row["translation_backend"] = self.backend_name
                        out_row["translation_status"] = row_status

                        out_rows[pos] = out_row
                        seen_keys.add(key)
                        processed += 1
                        row_status_counts[row_status] = row_status_counts.get(row_status, 0) + 1

                    ready = [r for r in out_rows if r is not None]
                    if ready:
                        writer.write(ready)
                        store.save(seen_keys, translator.stats)
                    if progress is not None:
                        progress.update(len(ready))
                    if self.limit and processed >= self.limit:
                        break
        finally:
            if progress is not None:
                progress.close()
            writer.close()
            store.save(seen_keys, translator.stats)

        elapsed = time.perf_counter() - started
        result = {
            "output": str(output_path),
            "rows_written": writer.rows_written,
            "rows_processed": processed,
            "rows_skipped": skipped,
            "rows_passed_through": passed_through,
            "row_status": row_status_counts,
            "translator_stats": dict(translator.stats),
            "elapsed_seconds": round(elapsed, 1),
            "interrupted": self.shutdown.is_set(),
        }

        logger.info("✅ [%s] %d жол жазылды (%.1f мин)",
                    lang, writer.rows_written, elapsed / 60)
        logger.info("   Статус: %s", row_status_counts)
        logger.info("   Сұраныс: %d, қайталау: %d, қате: %d",
                    translator.stats["requests"], translator.stats["retries"],
                    translator.stats["errors"])
        if row_status_counts.get(STATUS_FALLBACK, 0) or row_status_counts.get(STATUS_PARTIAL, 0):
            logger.warning(
                "⚠️ Толық емес аудармалар бар. Қайталау: --retry-failed --languages %s", lang
            )
        return result


# ============================================================================
# CLI
# ============================================================================
def main() -> int:
    parser = argparse.ArgumentParser(
        description="SciMeta датасетті аудару (v5.0)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", default=str(DATA_DIR / "translated"))
    parser.add_argument("--languages", nargs="+", default=list(SUPPORTED_LANGUAGES))
    parser.add_argument("--fields", nargs="+", default=list(DEFAULT_FIELDS))
    parser.add_argument("--source-lang", default="en")
    parser.add_argument("--backend", choices=["google", "ollama"], default="google")
    parser.add_argument("--ollama-model", default=os.getenv("SCIMETA_LLM_MODEL", "qwen2.5:3b-instruct"))
    parser.add_argument("--ollama-url", default=os.getenv("SCIMETA_LLM_URL", "http://127.0.0.1:11434"))
    parser.add_argument("--rate-limit", type=float, default=1.2)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--max-retries", type=int, default=4)
    parser.add_argument("--chunk-chars", type=int, default=4200)
    parser.add_argument("--batch-rows", type=int, default=24)
    parser.add_argument("--no-derive-text", action="store_true",
                        help="text бағанын жеке аудару (title+abstract-тан құрамау)")
    parser.add_argument("--no-script-check", action="store_true")
    parser.add_argument("--resume", action="store_true", default=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--sample", type=int, default=None)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--per-label", type=int, default=None,
                        help="N мақаладан әр меткаға (стратифицированная выборка)")
    args = parser.parse_args()

    if args.backend == "google" and not GOOGLE_AVAILABLE:
        logger.error("❌ deep-translator жоқ. Орнату: pip install deep-translator")
        return 1

    input_path = Path(args.input)
    if not input_path.is_absolute():
        input_path = (BASE_DIR / input_path).resolve()
    if not input_path.exists():
        logger.error("❌ Кіріс файл табылмады: %s", input_path)
        return 1

    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = (BASE_DIR / output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    unsupported = [l for l in args.languages if l not in SUPPORTED_LANGUAGES]
    if unsupported:
        logger.warning("⚠️ Қолдау көрсетілмейтін тілдер: %s", unsupported)

    derive_text = (not args.no_derive_text) and "text" not in args.fields

    try:
        job = TranslationJob(
            input_path=input_path,
            output_dir=output_dir,
            languages=args.languages,
            fields=args.fields,
            backend_name=args.backend,
            ollama_model=args.ollama_model,
            ollama_url=args.ollama_url,
            source_lang=args.source_lang,
            rate_limit=args.rate_limit,
            workers=args.workers,
            max_retries=args.max_retries,
            chunk_chars=args.chunk_chars,
            batch_rows=args.batch_rows,
            derive_text=derive_text,
            verify_script=not args.no_script_check,
            resume=args.resume,
            overwrite=args.overwrite,
            retry_failed=args.retry_failed,
            limit=args.limit,
            sample=args.sample,
            per_label=args.per_label,
            seed=args.seed,
            dry_run=args.dry_run,
        )
        summary = job.run()
    except KeyboardInterrupt:
        logger.warning("⚠️ Пайдаланушы үзді")
        return 130
    except Exception as exc:  # noqa: BLE001
        logger.error("❌ Қате: %s", exc, exc_info=True)
        return 1

    if not args.dry_run:
        manifest = output_dir / f"{input_path.stem}_translation.manifest.json"
        payload = {
            "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "schema_version": 5,
            **summary,
        }
        temp = manifest.with_suffix(f".tmp.{os.getpid()}")
        try:
            with temp.open("w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, manifest)
            logger.info("📋 Манифест: %s", manifest)
        except OSError as exc:
            logger.warning("Манифест жазылмады: %s", exc)
            temp.unlink(missing_ok=True)

    print("\n" + "=" * 78)
    print("✅ АУДАРУ АЯҚТАЛДЫ")
    for lang, info in summary.get("languages", {}).items():
        if info.get("dry_run"):
            print(f"  {lang}: dry-run, жоспар={info['planned_rows']}")
        else:
            print(f"  {lang}: {info['rows_written']} жол → {info['output']}")
            print(f"      статус: {info['row_status']}")
    print("=" * 78)
    return 0


__all__ = [
    "TranslationJob", "Translator", "TextChunker", "LatexGuard",
    "RateLimiter", "GoogleBackend", "OllamaBackend", "FieldResult",
    "main",
]

if __name__ == "__main__":
    sys.exit(main())