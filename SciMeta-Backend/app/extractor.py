#!/usr/bin/env python3
# -*- coding: utf-8 -*-


from __future__ import annotations

import asyncio
import io
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
import zipfile
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

# ============================================================================
# ЛОГТАУ
# ============================================================================
logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent


# ============================================================================
# МИНДЕТТІ ЕМЕС ТӘУЕЛДІЛІКТЕР (lazy probe, кең except)
# ============================================================================
def _try_import(name: str) -> Any:
    """Қауіпсіз импорт: кез келген қате None қайтарады (ImportError ғана емес)."""
    try:
        module = __import__(name)
        for part in name.split(".")[1:]:
            module = getattr(module, part)
        return module
    except Exception as exc:  # noqa: BLE001
        logger.debug("Қолжетімсіз: %s (%s)", name, exc)
        return None


fitz = _try_import("fitz")
PYMUPDF_AVAILABLE = fitz is not None

_pdfminer = _try_import("pdfminer.high_level")
pdfminer_extract = getattr(_pdfminer, "extract_text", None) if _pdfminer else None
PDFMINER_AVAILABLE = pdfminer_extract is not None

_pdfpage = _try_import("pdfminer.pdfpage")
PDFPage = getattr(_pdfpage, "PDFPage", None) if _pdfpage else None

docx = _try_import("docx")
DOCX_AVAILABLE = docx is not None

chardet = _try_import("chardet")
CHARDET_AVAILABLE = chardet is not None

_charset_normalizer = _try_import("charset_normalizer")
CHARSET_NORMALIZER_AVAILABLE = _charset_normalizer is not None

_pil = _try_import("PIL.Image")
Image = _pil
PIL_AVAILABLE = _pil is not None

pytesseract = _try_import("pytesseract")
PYTESSERACT_AVAILABLE = pytesseract is not None

# Tesseract пробы — тек бірінші OCR шақыруында (импортта subprocess жоқ)
_TESSERACT_PROBED = False
_TESSERACT_OK = False
_TESSERACT_VERSION: Optional[str] = None


def _probe_tesseract() -> bool:
    global _TESSERACT_PROBED, _TESSERACT_OK, _TESSERACT_VERSION
    if _TESSERACT_PROBED:
        return _TESSERACT_OK
    _TESSERACT_PROBED = True
    if not (PYTESSERACT_AVAILABLE and PIL_AVAILABLE):
        _TESSERACT_OK = False
        return False
    try:
        _TESSERACT_VERSION = str(pytesseract.get_tesseract_version())
        _TESSERACT_OK = True
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ Tesseract қолжетімсіз: %s", exc)
        _TESSERACT_OK = False
    return _TESSERACT_OK


def _ocr_available() -> bool:
    return PYMUPDF_AVAILABLE and PIL_AVAILABLE and _probe_tesseract()


# ============================================================================
# ЕРЕКШЕЛІКТЕР
# ============================================================================
class ExtractionError(Exception):
    """Шығару қабатының базалық қатесі."""


class ExtractionTimeout(ExtractionError):
    """Уақыт бюджеті таусылды."""


class UnsupportedFormatError(ExtractionError):
    """Формат қолдау көрсетілмейді."""


class FileValidationError(ExtractionError):
    """Файл валидациядан өтпеді."""


# ============================================================================
# КОНФИГУРАЦИЯ
# ============================================================================
def _env_int(name: str, default: int, minimum: int = 1) -> int:
    try:
        return max(minimum, int(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        logger.warning("⚠️ %s жарамсыз, әдепкі %d қолданылады", name, default)
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _default_roots() -> Tuple[Path, ...]:
    raw = os.getenv("EXTRACTOR_ALLOWED_ROOTS")
    if raw:
        roots = [Path(p).expanduser().resolve() for p in raw.split(os.pathsep) if p.strip()]
        if roots:
            return tuple(roots)
    return (
        Path(tempfile.gettempdir()).resolve(),
        (BASE_DIR / "data").resolve(),
        Path.cwd().resolve(),
    )


@dataclass(frozen=True)
class ExtractorConfig:
    """Шығару баптаулары (env арқылы override)."""

    # Файл шектеулері
    MAX_FILE_SIZE_MB: int = 100
    MAX_TEXT_LENGTH: int = 500_000
    MIN_TEXT_LENGTH: int = 50
    MAX_PAGES: int = 400

    # Уақыт бюджеті
    EXTRACTION_TIMEOUT: float = 120.0
    ASYNC_TIMEOUT: float = 180.0

    # Қауіпсіздік
    ALLOWED_ROOTS: Tuple[Path, ...] = field(default_factory=_default_roots)
    ALLOW_SYMLINKS: bool = False
    SNIFF_FORMAT_CORRECTION: bool = True
    DOCX_MAX_UNCOMPRESSED_MB: int = 300

    # Кодтау
    MIN_CONFIDENCE_ENCODING: float = 0.7
    DEFAULT_ENCODING: str = "utf-8"
    CHARDET_SAMPLE_SIZE: int = 65_536

    # OCR
    OCR_ENABLED: bool = True
    OCR_LANGUAGE: str = "eng+rus"
    OCR_DPI: int = 300
    OCR_MAX_PAGES: int = 10
    OCR_TIMEOUT: int = 30
    OCR_MIN_TEXT_LENGTH: int = 20

    # Мәтін жөндеу
    ENABLE_DEHYPHENATION: bool = True
    ENABLE_UNWRAP_LINES: bool = True
    ENABLE_SPACED_LINE_FIX: bool = True
    ENABLE_HEADER_DEDUPE: bool = True
    HEADER_DEDUPE_MIN_PAGES: int = 4

    # PDF
    PDF_SORT_TEXT: bool = False
    PDF_PROGRESS_LOG_INTERVAL: int = 25

    # Legacy .doc
    DOC_CONVERSION_ENABLED: bool = True
    DOC_CONVERSION_TIMEOUT: int = 60
    SOFFICE_PATH: Optional[str] = None

    SUPPORTED_EXTENSIONS: frozenset = frozenset(
        {"pdf", "docx", "doc", "txt", "text", "md", "rst"}
    )
    PLAIN_TEXT_EXTENSIONS: frozenset = frozenset({"txt", "text", "md", "rst"})
    STRUCTURED_TEXT_EXTENSIONS: frozenset = frozenset({"md", "rst"})

    @classmethod
    def from_env(cls) -> "ExtractorConfig":
        extra = os.getenv("EXTRACTOR_EXTRA_TEXT_EXTENSIONS", "")
        extra_set = frozenset(
            e.strip().lower().lstrip(".") for e in extra.split(",") if e.strip()
        )
        base = cls()
        return replace(
            base,
            MAX_FILE_SIZE_MB=_env_int("EXTRACTOR_MAX_FILE_SIZE_MB", 100),
            MAX_TEXT_LENGTH=_env_int("EXTRACTOR_MAX_TEXT_LENGTH", 500_000, 100),
            MIN_TEXT_LENGTH=_env_int("EXTRACTOR_MIN_TEXT_LENGTH", 50, 1),
            MAX_PAGES=_env_int("EXTRACTOR_MAX_PAGES", 400),
            EXTRACTION_TIMEOUT=_env_float("EXTRACTOR_TIMEOUT", 120.0),
            ASYNC_TIMEOUT=_env_float("EXTRACTOR_ASYNC_TIMEOUT", 180.0),
            ALLOW_SYMLINKS=_env_bool("EXTRACTOR_ALLOW_SYMLINKS", False),
            SNIFF_FORMAT_CORRECTION=_env_bool("EXTRACTOR_SNIFF_CORRECTION", True),
            OCR_ENABLED=_env_bool("EXTRACTOR_OCR_ENABLED", True),
            OCR_LANGUAGE=os.getenv("EXTRACTOR_OCR_LANGUAGE", "eng+rus"),
            OCR_DPI=_env_int("EXTRACTOR_OCR_DPI", 300, 72),
            OCR_MAX_PAGES=_env_int("EXTRACTOR_OCR_MAX_PAGES", 10),
            OCR_TIMEOUT=_env_int("EXTRACTOR_OCR_TIMEOUT", 30),
            ENABLE_DEHYPHENATION=_env_bool("EXTRACTOR_DEHYPHENATION", True),
            ENABLE_UNWRAP_LINES=_env_bool("EXTRACTOR_UNWRAP", True),
            ENABLE_SPACED_LINE_FIX=_env_bool("EXTRACTOR_SPACED_FIX", True),
            ENABLE_HEADER_DEDUPE=_env_bool("EXTRACTOR_HEADER_DEDUPE", True),
            PDF_SORT_TEXT=_env_bool("EXTRACTOR_PDF_SORT", False),
            DOC_CONVERSION_ENABLED=_env_bool("EXTRACTOR_DOC_CONVERSION", True),
            SOFFICE_PATH=os.getenv("EXTRACTOR_SOFFICE_PATH") or None,
            SUPPORTED_EXTENSIONS=base.SUPPORTED_EXTENSIONS | extra_set,
            PLAIN_TEXT_EXTENSIONS=base.PLAIN_TEXT_EXTENSIONS | extra_set,
        )


config = ExtractorConfig.from_env()


def configure(**overrides: Any) -> ExtractorConfig:
    """Runtime баптау (тесттер / admin endpoint үшін)."""
    global config
    config = replace(config, **overrides)
    logger.info("⚙️ Extractor конфигурациясы жаңартылды: %s", list(overrides))
    return config


# ============================================================================
# УАҚЫТ БЮДЖЕТІ
# ============================================================================
class Deadline:
    """Монотонды уақыт бюджеті. Цикл ішінде тексеріледі."""

    __slots__ = ("_start", "_budget")

    def __init__(self, budget_seconds: Optional[float] = None) -> None:
        self._start = time.perf_counter()
        self._budget = budget_seconds

    @property
    def elapsed(self) -> float:
        return time.perf_counter() - self._start

    @property
    def remaining(self) -> Optional[float]:
        if self._budget is None:
            return None
        return max(0.0, self._budget - self.elapsed)

    def expired(self) -> bool:
        return self._budget is not None and self.elapsed >= self._budget

    def check(self, stage: str = "") -> None:
        if self.expired():
            raise ExtractionTimeout(
                f"Уақыт бюджеті таусылды ({self._budget:.1f}с){': ' + stage if stage else ''}"
            )


# ============================================================================
# МЕТРИКА ЖӘНЕ НӘТИЖЕ
# ============================================================================
@dataclass
class ExtractionMetrics:
    start_time: float = field(default_factory=time.perf_counter)
    end_time: Optional[float] = None
    file_size_bytes: int = 0
    text_length: int = 0
    num_pages: int = 0
    pages_processed: int = 0
    num_tables: int = 0
    num_paragraphs: int = 0
    method_used: str = "unknown"
    fallback_attempts: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    encoding: Optional[str] = None
    truncated: bool = False
    declared_format: Optional[str] = None
    detected_format: Optional[str] = None

    @property
    def duration_seconds(self) -> float:
        end = self.end_time if self.end_time is not None else time.perf_counter()
        return max(0.0, end - self.start_time)

    def finish(self) -> None:
        if self.end_time is None:
            self.end_time = time.perf_counter()

    def attempt(self, method: str, outcome: str) -> None:
        """Әр әрекеттің нәтижесін тіркеу (сәтсіз де)."""
        self.fallback_attempts.append(f"{method}:{outcome}")

    def warn(self, code: str) -> None:
        if code not in self.warnings:
            self.warnings.append(code)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "duration_seconds": round(self.duration_seconds, 3),
            "file_size_kb": round(self.file_size_bytes / 1024, 2),
            "text_length": self.text_length,
            "num_pages": self.num_pages,
            "pages_processed": self.pages_processed,
            "num_tables": self.num_tables,
            "num_paragraphs": self.num_paragraphs,
            "method_used": self.method_used,
            "fallback_attempts": list(self.fallback_attempts),
            "warnings": list(self.warnings),
            "encoding": self.encoding,
            "truncated": self.truncated,
            "declared_format": self.declared_format,
            "detected_format": self.detected_format,
        }


@dataclass
class ExtractionResult:
    text: str
    success: bool
    format: str
    metadata: Dict[str, Any] = field(default_factory=dict)
    metrics: ExtractionMetrics = field(default_factory=ExtractionMetrics)
    error: Optional[str] = None

    @property
    def is_valid(self) -> bool:
        return self.success and len(self.text.strip()) >= config.MIN_TEXT_LENGTH

    def to_dict(self, include_text: bool = False) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "success": self.success,
            "format": self.format,
            "metadata": self.metadata,
            "metrics": self.metrics.to_dict(),
            "error": self.error,
        }
        if include_text:
            payload["text"] = self.text
        return payload


# ============================================================================
# UNICODE ЖӘНЕ МӘТІН ҚАЛЫПҚА КЕЛТІРУ
# ============================================================================
_LIGATURES = {
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi",
    "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st",
    "\u0132": "IJ", "\u0133": "ij", "\u0152": "OE", "\u0153": "oe",
    "\u00c6": "AE", "\u00e6": "ae",
}

_INVISIBLE = (
    "\u00ad"          # soft hyphen
    "\u200b\u200c\u200d\u200e\u200f"  # zero width / marks
    "\u2060\ufeff"    # word joiner / BOM
    "\u180e"
)

_SPACES = {
    "\u00a0": " ", "\u1680": " ", "\u2000": " ", "\u2001": " ",
    "\u2002": " ", "\u2003": " ", "\u2004": " ", "\u2005": " ",
    "\u2006": " ", "\u2007": " ", "\u2008": " ", "\u2009": " ",
    "\u200a": " ", "\u202f": " ", "\u205f": " ", "\u3000": " ",
}

_DASHES = {"\u2010": "-", "\u2011": "-", "\u2212": "-"}

_TRANSLATE_TABLE: Dict[int, Any] = {}
for _src, _dst in _LIGATURES.items():
    _TRANSLATE_TABLE[ord(_src)] = _dst
for _ch in _INVISIBLE:
    _TRANSLATE_TABLE[ord(_ch)] = None
for _src, _dst in {**_SPACES, **_DASHES}.items():
    _TRANSLATE_TABLE[ord(_src)] = _dst

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_MULTI_SPACE_RE = re.compile(r"[^\S\n]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_TRAILING_SPACE_RE = re.compile(r"[^\S\n]+\n")
_LEADING_SPACE_RE = re.compile(r"\n[^\S\n]+")


def normalize_text(text: str) -> str:
    """Қауіпсіз нормализация: құрылымды бұзбайды."""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = unicodedata.normalize("NFC", text)
    text = text.translate(_TRANSLATE_TABLE)
    text = _CONTROL_RE.sub("", text)
    text = _MULTI_SPACE_RE.sub(" ", text)
    text = _TRAILING_SPACE_RE.sub("\n", text)
    text = _LEADING_SPACE_RE.sub("\n", text)
    text = _MULTI_NEWLINE_RE.sub("\n\n", text)
    return text.strip()


# --- Дефисация (консервативті) ---
_HYPHEN_PREFIXES = frozenset({
    "self", "non", "pre", "post", "multi", "cross", "inter", "intra",
    "anti", "semi", "sub", "super", "trans", "cis", "co", "de", "re",
    "un", "e", "x", "t", "u", "p", "n", "well", "ill", "high", "low",
    "long", "short", "state", "end", "user", "data", "model",
})
_HYPHEN_BREAK_RE = re.compile(r"([A-Za-zА-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі]+)-\n([^\W\d_]+)", re.UNICODE)


def dehyphenate(text: str) -> str:
    """Тасымалданған сөздерді біріктіру, нақты дефистерді сақтау."""
    if not text or "-" not in text:
        return text

    def _repl(match: re.Match) -> str:
        left, right = match.group(1), match.group(2)
        if left.lower() in _HYPHEN_PREFIXES:
            return f"{left}-{right}"
        if right[:1].isupper():
            return f"{left}-{right}"
        return f"{left}{right}"

    return _HYPHEN_BREAK_RE.sub(_repl, text)


# --- Жолдарды біріктіру (тек PDF) ---
_BLOCK_START_RE = re.compile(
    r"^\s*(?:"
    r"\d+(?:\.\d+)*[.)]?\s+"      # 1. / 2.3) / 4)
    r"|\[\d+\]"                   # [12]
    r"|[-*•▪◦–—]\s+"              # bullet
    r"|[A-Za-z]\)\s+"             # a)
    r"|(?:Abstract|Keywords|References|Аннотация|Ключевые|Түйін|Аңдатпа)\b"
    r")",
    re.IGNORECASE,
)
_SENTENCE_END = (".", "!", "?", ":", ";", "。", "！", "？")


def _is_block_start(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return True
    if _BLOCK_START_RE.match(line):
        return True
    letters = [c for c in stripped if c.isalpha()]
    if len(letters) >= 3 and len(stripped) <= 80:
        if all(c.isupper() for c in letters):
            return True
    return False


def unwrap_lines(text: str) -> str:
    """PDF-те үзілген жолдарды біріктіру (абзац шекарасын сақтап)."""
    if not text:
        return text
    out: List[str] = []
    for raw in text.split("\n"):
        line = raw.rstrip()
        if not out:
            out.append(line)
            continue
        prev = out[-1]
        if not line.strip() or not prev.strip():
            out.append(line)
            continue
        if _is_block_start(line):
            out.append(line)
            continue
        first = line.lstrip()[:1]
        continues = first.islower() or first in "([{"
        prev_wrapped = len(prev.strip()) >= 40
        prev_open = not prev.rstrip().endswith(_SENTENCE_END)
        if continues and (prev_wrapped or prev_open):
            out[-1] = prev.rstrip() + " " + line.lstrip()
        else:
            out.append(line)
    return "\n".join(out)


def collapse_spaced_lines(text: str) -> str:
    """
    PDF артефактісі: 'R E A S O N I N G' → 'REASONING'.
    Тек ТОЛЫҚ жол бір таңбалы әріптерден тұрса ғана (прозаға тимейді).
    """
    if not text:
        return text
    out: List[str] = []
    for line in text.split("\n"):
        stripped = line.strip()
        tokens = stripped.split()
        if len(tokens) >= 4 and all(len(t) == 1 and t.isalpha() for t in tokens):
            indent = line[: len(line) - len(line.lstrip())]
            out.append(indent + "".join(tokens))
        else:
            out.append(line)
    return "\n".join(out)


_PURE_NUMBER_RE = re.compile(r"^\s*(?:[0-9]{1,4}|[ivxlcdm]{1,7})\s*$", re.IGNORECASE)
_PAGE_LABEL_RE = re.compile(r"^\s*(?:page|стр\.?|бет)\s*\d+(?:\s*(?:of|из|/)\s*\d+)?\s*$", re.IGNORECASE)


def strip_running_lines(pages: Sequence[str], min_pages: int = 4) -> List[str]:
    """Қайталанатын header/footer және бет нөмірлерін алып тастау."""
    if len(pages) < min_pages:
        return list(pages)

    edge_counter: Counter = Counter()
    for page in pages:
        lines = [ln.strip() for ln in page.split("\n") if ln.strip()]
        if not lines:
            continue
        edges = lines[:2] + lines[-2:]
        for line in set(edges):
            if 3 <= len(line) <= 120:
                edge_counter[line] += 1

    threshold = max(3, int(len(pages) * 0.6))
    boilerplate = {line for line, count in edge_counter.items() if count >= threshold}

    cleaned: List[str] = []
    for page in pages:
        lines = page.split("\n")
        kept: List[str] = []
        total = len(lines)
        for idx, line in enumerate(lines):
            stripped = line.strip()
            at_edge = idx < 2 or idx >= total - 2
            if at_edge and stripped:
                if stripped in boilerplate:
                    continue
                if _PURE_NUMBER_RE.match(stripped) or _PAGE_LABEL_RE.match(stripped):
                    continue
            kept.append(line)
        cleaned.append("\n".join(kept))
    return cleaned


def repair_pdf_text(pages: Sequence[str], metrics: ExtractionMetrics) -> str:
    """PDF repair профильі."""
    working = list(pages)
    if config.ENABLE_HEADER_DEDUPE:
        before = sum(len(p) for p in working)
        working = strip_running_lines(working, config.HEADER_DEDUPE_MIN_PAGES)
        after = sum(len(p) for p in working)
        if before - after > 200:
            metrics.warn("running_headers_removed")
    text = "\n\n".join(working)
    if config.ENABLE_DEHYPHENATION:
        text = dehyphenate(text)
    if config.ENABLE_UNWRAP_LINES:
        text = unwrap_lines(text)
    if config.ENABLE_SPACED_LINE_FIX:
        text = collapse_spaced_lines(text)
    return text


def repair_plain_text(text: str, structured: bool) -> str:
    """TXT/MD/RST: жол үзілістері семантикалық — сақтаймыз."""
    if structured:
        return text
    return dehyphenate(text) if config.ENABLE_DEHYPHENATION else text


# ============================================================================
# КОДТАУ АНЫҚТАУ (BOM-first)
# ============================================================================
_BOMS: Tuple[Tuple[bytes, str], ...] = (
    (b"\xef\xbb\xbf", "utf-8-sig"),
    (b"\xff\xfe\x00\x00", "utf-32-le"),
    (b"\x00\x00\xfe\xff", "utf-32-be"),
    (b"\xff\xfe", "utf-16-le"),
    (b"\xfe\xff", "utf-16-be"),
)


def detect_encoding(file_path: Path) -> Tuple[str, float]:
    """(encoding, confidence). BOM бірінші тексеріледі."""
    try:
        with open(file_path, "rb") as handle:
            raw = handle.read(config.CHARDET_SAMPLE_SIZE)
    except OSError as exc:
        logger.warning("⚠️ Кодтау үшін оқу сәтсіз: %s", exc)
        return config.DEFAULT_ENCODING, 0.0

    if not raw:
        return config.DEFAULT_ENCODING, 1.0

    for bom, encoding in _BOMS:
        if raw.startswith(bom):
            return encoding, 1.0

    if CHARSET_NORMALIZER_AVAILABLE:
        try:
            best = _charset_normalizer.from_bytes(raw).best()
            if best is not None and best.encoding:
                return best.encoding, 0.9
        except Exception as exc:  # noqa: BLE001
            logger.debug("charset_normalizer сәтсіз: %s", exc)

    if CHARDET_AVAILABLE:
        try:
            result = chardet.detect(raw) or {}
            encoding = result.get("encoding")
            confidence = float(result.get("confidence") or 0.0)
            if encoding and confidence >= config.MIN_CONFIDENCE_ENCODING:
                return encoding, confidence
        except Exception as exc:  # noqa: BLE001
            logger.debug("chardet сәтсіз: %s", exc)

    for candidate in ("utf-8", "cp1251", "latin-1"):
        try:
            raw.decode(candidate)
            return candidate, 0.5
        except UnicodeDecodeError:
            continue

    return config.DEFAULT_ENCODING, 0.0


# ============================================================================
# ФАЙЛ ВАЛИДАЦИЯСЫ
# ============================================================================
_MAGIC_OLE2 = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_MAGIC_ZIP = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")


def _sniff_format(file_path: Path) -> Optional[str]:
    """Magic bytes бойынша нақты формат."""
    try:
        with open(file_path, "rb") as handle:
            head = handle.read(4096)
    except OSError:
        return None
    if not head:
        return None
    if b"%PDF-" in head[:1024]:
        return "pdf"
    if head.startswith(_MAGIC_OLE2):
        return "doc"
    if head.startswith(_MAGIC_ZIP):
        try:
            with zipfile.ZipFile(file_path) as archive:
                names = archive.namelist()
            if any(n.startswith("word/") for n in names):
                return "docx"
        except Exception:  # noqa: BLE001
            return None
        return None
    if head.startswith(b"{\\rtf"):
        return "rtf"
    return None


def _looks_binary(file_path: Path) -> bool:
    try:
        with open(file_path, "rb") as handle:
            sample = handle.read(4096)
    except OSError:
        return True
    if not sample:
        return False
    if any(sample.startswith(bom) for bom, _ in _BOMS):
        return False
    if b"\x00" in sample:
        return True
    text_chars = bytes(range(0x20, 0x7F)) + b"\n\r\t\f\b"
    nontext = sum(1 for byte in sample if byte not in text_chars and byte < 0x80)
    return nontext / max(1, len(sample)) > 0.30


def _is_within_roots(path: Path, roots: Sequence[Path]) -> bool:
    for root in roots:
        try:
            if path.is_relative_to(root):
                return True
        except (AttributeError, ValueError):
            if str(path).startswith(str(root) + os.sep):
                return True
    return False


def validate_file(file_path: Path) -> Path:
    """Валидациядан өткен resolve()-талған жолды қайтарады немесе қате көтереді."""
    try:
        raw_path = Path(file_path).expanduser()
    except (TypeError, ValueError) as exc:
        raise FileValidationError(f"Жол жарамсыз: {exc}") from exc

    if raw_path.is_symlink():
        if not config.ALLOW_SYMLINKS:
            raise FileValidationError("Симлинк рұқсат етілмеген")
        try:
            target = raw_path.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise FileValidationError("Симлинк мақсаты анықталмады") from exc
        if not _is_within_roots(target, config.ALLOWED_ROOTS):
            raise FileValidationError("Симлинк рұқсат етілген түбірден тыс")
        resolved = target
    else:
        try:
            resolved = raw_path.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise FileValidationError(f"Файл табылмады: {raw_path.name}") from exc

    if not _is_within_roots(resolved, config.ALLOWED_ROOTS):
        raise FileValidationError("Файл рұқсат етілген директориядан тыс")
    if not resolved.is_file():
        raise FileValidationError("Бұл файл емес")

    size = resolved.stat().st_size
    if size == 0:
        raise FileValidationError("Файл бос")
    limit = config.MAX_FILE_SIZE_MB * 1024 * 1024
    if size > limit:
        raise FileValidationError(
            f"Файл үлкен: {size / 1048576:.1f}MB > {config.MAX_FILE_SIZE_MB}MB"
        )
    return resolved


def _resolve_extension(path: Path, metrics: ExtractionMetrics) -> str:
    declared = path.suffix.lower().lstrip(".")
    metrics.declared_format = declared or None

    if declared not in config.SUPPORTED_EXTENSIONS:
        raise UnsupportedFormatError(
            f"'{declared or '?'}' форматы қолдау көрсетілмейді. "
            f"Рұқсат: {', '.join(sorted(config.SUPPORTED_EXTENSIONS))}"
        )

    sniffed = _sniff_format(path)
    metrics.detected_format = sniffed

    if sniffed == "rtf":
        raise UnsupportedFormatError("RTF қолдау көрсетілмейді (DOCX/PDF-ке түрлендіріңіз)")

    if sniffed and sniffed != declared:
        if not config.SNIFF_FORMAT_CORRECTION:
            raise FileValidationError(
                f"Кеңейтім '{declared}' мазмұнға сәйкес емес (нақты: {sniffed})"
            )
        metrics.warn(f"format_corrected:{declared}->{sniffed}")
        logger.warning("⚠️ Формат түзетілді: %s → %s", declared, sniffed)
        return sniffed

    if declared in config.PLAIN_TEXT_EXTENSIONS and _looks_binary(path):
        raise FileValidationError("Бинарлы файл мәтін ретінде қабылданбайды")

    return declared


# ============================================================================
# PDF: МЕТАДЕРЕКТЕР
# ============================================================================
def _open_pdf(file_path: Path) -> Any:
    doc = fitz.open(str(file_path))
    if getattr(doc, "needs_pass", False):
        if not doc.authenticate(""):
            doc.close()
            raise ExtractionError("PDF құпиясөзбен қорғалған")
    return doc


def extract_pdf_metadata(file_path: Path, doc: Any = None) -> Dict[str, Any]:
    metadata: Dict[str, Any] = {}
    owned = False
    if doc is None and PYMUPDF_AVAILABLE:
        try:
            doc = _open_pdf(file_path)
            owned = True
        except Exception as exc:  # noqa: BLE001
            logger.debug("PyMuPDF metadata қолжетімсіз: %s", exc)
            doc = None
    if doc is not None:
        try:
            raw = doc.metadata or {}
            candidate = {
                "title": (raw.get("title") or "").strip() or None,
                "author": (raw.get("author") or "").strip() or None,
                "subject": (raw.get("subject") or "").strip() or None,
                "creator": (raw.get("creator") or "").strip() or None,
                "page_count": int(doc.page_count),
            }
            metadata = {k: v for k, v in candidate.items() if v}
        except Exception as exc:  # noqa: BLE001
            logger.debug("PDF metadata оқу сәтсіз: %s", exc)
        finally:
            if owned:
                doc.close()
        if metadata:
            return metadata

    if PDFPage is not None:
        try:
            with open(file_path, "rb") as handle:
                metadata["page_count"] = sum(1 for _ in PDFPage.get_pages(handle))
        except Exception as exc:  # noqa: BLE001
            logger.debug("pdfminer metadata сәтсіз: %s", exc)
    return metadata


# ============================================================================
# PDF: PYMUPDF
# ============================================================================
def extract_pdf_pymupdf(
    file_path: Path, metrics: ExtractionMetrics, deadline: Deadline
) -> Optional[str]:
    if not PYMUPDF_AVAILABLE:
        metrics.attempt("pymupdf", "unavailable")
        return None
    doc = None
    try:
        doc = _open_pdf(file_path)
        total_pages = int(doc.page_count)
        metrics.num_pages = total_pages
        page_limit = min(total_pages, config.MAX_PAGES)

        pages: List[str] = []
        collected = 0
        for index in range(page_limit):
            deadline.check(f"pymupdf page {index + 1}")
            page = doc[index]
            try:
                page_text = page.get_text("text", sort=config.PDF_SORT_TEXT)
            except TypeError:
                page_text = page.get_text("text")
            pages.append(page_text or "")
            collected += len(page_text or "")
            metrics.pages_processed = index + 1
            if collected >= config.MAX_TEXT_LENGTH:
                metrics.truncated = True
                metrics.warn("text_length_cap_reached")
                break
            if (index + 1) % config.PDF_PROGRESS_LOG_INTERVAL == 0:
                logger.debug("PDF бет %d/%d", index + 1, page_limit)

        if metrics.pages_processed < total_pages:
            metrics.warn(f"pages_limited:{metrics.pages_processed}/{total_pages}")

        text = repair_pdf_text(pages, metrics)
        if len(text.strip()) < config.MIN_TEXT_LENGTH:
            metrics.attempt("pymupdf", "empty")
            return None

        metrics.method_used = "pymupdf"
        metrics.attempt("pymupdf", "ok")
        return text[: config.MAX_TEXT_LENGTH]
    except ExtractionTimeout:
        metrics.attempt("pymupdf", "timeout")
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ PyMuPDF қате: %s", exc)
        metrics.attempt("pymupdf", "error")
        metrics.warn("pymupdf_error")
        return None
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:  # noqa: BLE001
                pass


# ============================================================================
# PDF: PDFMINER
# ============================================================================
def extract_pdf_pdfminer(
    file_path: Path, metrics: ExtractionMetrics, deadline: Deadline
) -> Optional[str]:
    if not PDFMINER_AVAILABLE:
        metrics.attempt("pdfminer", "unavailable")
        return None
    deadline.check("pdfminer start")
    try:
        text = pdfminer_extract(
            str(file_path),
            codec="utf-8",
            maxpages=min(config.MAX_PAGES, 200),
        )
        if not text or len(text.strip()) < config.MIN_TEXT_LENGTH:
            metrics.attempt("pdfminer", "empty")
            return None
        if metrics.num_pages == 0:
            meta = extract_pdf_metadata(file_path)
            metrics.num_pages = int(meta.get("page_count") or 0)
        metrics.pages_processed = metrics.pages_processed or min(
            metrics.num_pages, config.MAX_PAGES, 200
        )
        if len(text) > config.MAX_TEXT_LENGTH:
            text = text[: config.MAX_TEXT_LENGTH]
            metrics.truncated = True
            metrics.warn("text_length_cap_reached")
        metrics.method_used = "pdfminer"
        metrics.attempt("pdfminer", "ok")
        return repair_pdf_text([text], metrics)
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ pdfMiner қате: %s", exc)
        metrics.attempt("pdfminer", "error")
        metrics.warn("pdfminer_error")
        return None


# ============================================================================
# PDF: OCR (temp-файлсыз)
# ============================================================================
def _pixmap_to_image(pixmap: Any) -> Any:
    """PyMuPDF pixmap → PIL Image (PNG encode/decode жоқ)."""
    mode = "RGBA" if pixmap.alpha else "RGB"
    if pixmap.n == 1:
        mode = "L"
    return Image.frombytes(mode, (pixmap.width, pixmap.height), pixmap.samples)


def _render_page(page: Any) -> Any:
    try:
        return page.get_pixmap(dpi=config.OCR_DPI, colorspace=fitz.csRGB, alpha=False)
    except TypeError:
        zoom = config.OCR_DPI / 72.0
        return page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)


def extract_pdf_ocr(
    file_path: Path, metrics: ExtractionMetrics, deadline: Deadline
) -> Optional[str]:
    if not config.OCR_ENABLED:
        metrics.attempt("ocr", "disabled")
        return None
    if not _ocr_available():
        metrics.attempt("ocr", "unavailable")
        metrics.warn("ocr_unavailable")
        return None

    doc = None
    parts: List[str] = []
    processed = 0
    try:
        doc = _open_pdf(file_path)
        total_pages = int(doc.page_count)
        metrics.num_pages = metrics.num_pages or total_pages
        page_limit = min(total_pages, config.OCR_MAX_PAGES)

        for index in range(page_limit):
            deadline.check(f"ocr page {index + 1}")
            remaining = deadline.remaining
            page_timeout = config.OCR_TIMEOUT
            if remaining is not None:
                page_timeout = max(3, min(page_timeout, int(remaining)))

            pixmap = _render_page(doc[index])
            image = None
            try:
                image = _pixmap_to_image(pixmap)
                page_text = pytesseract.image_to_string(
                    image,
                    lang=config.OCR_LANGUAGE,
                    config="--oem 3 --psm 6",
                    timeout=page_timeout,
                )
            finally:
                if image is not None:
                    try:
                        image.close()
                    except Exception:  # noqa: BLE001
                        pass
                del pixmap

            processed += 1
            if page_text and len(page_text.strip()) > config.OCR_MIN_TEXT_LENGTH:
                parts.append(page_text)

        metrics.pages_processed = processed
        if processed < total_pages:
            metrics.warn(f"ocr_pages_limited:{processed}/{total_pages}")

        text = repair_pdf_text(parts, metrics)
        if len(text.strip()) < config.MIN_TEXT_LENGTH:
            metrics.attempt("ocr", "empty")
            return None

        metrics.method_used = "ocr"
        metrics.attempt("ocr", "ok")
        metrics.warn("ocr_fallback_used")
        return text[: config.MAX_TEXT_LENGTH]
    except ExtractionTimeout:
        metrics.attempt("ocr", "timeout")
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ OCR қате: %s", exc)
        metrics.attempt("ocr", "error")
        metrics.warn("ocr_error")
        return None
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:  # noqa: BLE001
                pass


# ============================================================================
# PDF: ДИСПЕТЧЕР
# ============================================================================
_PDF_PIPELINE: Tuple[Callable[[Path, ExtractionMetrics, Deadline], Optional[str]], ...] = (
    extract_pdf_pymupdf,
    extract_pdf_pdfminer,
    extract_pdf_ocr,
)


def extract_pdf(file_path: Path, metrics: ExtractionMetrics, deadline: Deadline) -> ExtractionResult:
    metadata: Dict[str, Any] = {}
    doc = None
    if PYMUPDF_AVAILABLE:
        try:
            doc = _open_pdf(file_path)
            metadata = extract_pdf_metadata(file_path, doc)
        except Exception as exc:  # noqa: BLE001
            logger.debug("PDF ашу сәтсіз (metadata): %s", exc)
        finally:
            if doc is not None:
                try:
                    doc.close()
                except Exception:  # noqa: BLE001
                    pass
    if not metadata:
        metadata = extract_pdf_metadata(file_path)

    last_error: Optional[str] = None
    for extractor in _PDF_PIPELINE:
        try:
            text = extractor(file_path, metrics, deadline)
        except ExtractionTimeout as exc:
            last_error = str(exc)
            metrics.warn("extraction_timeout")
            break
        if text:
            normalized = normalize_text(text)
            metrics.finish()
            return ExtractionResult(
                text=normalized,
                success=True,
                format="pdf",
                metadata=metadata,
                metrics=metrics,
            )

    metrics.finish()
    return ExtractionResult(
        text="",
        success=False,
        format="pdf",
        metadata=metadata,
        metrics=metrics,
        error=last_error or "Барлық PDF әдістері нәтиже бермеді (сканерленген немесе қорғалған)",
    )


# ============================================================================
# LEGACY .DOC → .DOCX (optional soffice)
# ============================================================================
def _find_soffice() -> Optional[str]:
    if config.SOFFICE_PATH:
        candidate = Path(config.SOFFICE_PATH)
        return str(candidate) if candidate.exists() else None
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    return None


def _convert_doc_to_docx(file_path: Path, deadline: Deadline) -> Optional[Path]:
    if not config.DOC_CONVERSION_ENABLED:
        return None
    binary = _find_soffice()
    if not binary:
        return None
    remaining = deadline.remaining
    timeout = config.DOC_CONVERSION_TIMEOUT
    if remaining is not None:
        timeout = max(5, min(timeout, int(remaining)))
    out_dir = Path(tempfile.mkdtemp(prefix="scimeta_doc_"))
    try:
        completed = subprocess.run(
            [binary, "--headless", "--norestore", "--convert-to", "docx",
             "--outdir", str(out_dir), str(file_path)],
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        if completed.returncode != 0:
            logger.warning("⚠️ soffice returncode=%s", completed.returncode)
            return None
        produced = next(out_dir.glob("*.docx"), None)
        return produced
    except (subprocess.TimeoutExpired, OSError) as exc:
        logger.warning("⚠️ .doc түрлендіру сәтсіз: %s", exc)
        return None


# ============================================================================
# DOCX
# ============================================================================
def _check_docx_bomb(file_path: Path) -> None:
    try:
        with zipfile.ZipFile(file_path) as archive:
            total = sum(info.file_size for info in archive.infolist())
    except zipfile.BadZipFile as exc:
        raise FileValidationError("DOCX бүлінген (ZIP оқылмайды)") from exc
    limit = config.DOCX_MAX_UNCOMPRESSED_MB * 1024 * 1024
    if total > limit:
        raise FileValidationError(
            f"DOCX ашылған көлемі тым үлкен: {total / 1048576:.0f}MB > "
            f"{config.DOCX_MAX_UNCOMPRESSED_MB}MB"
        )


def extract_docx(
    file_path: Path, metrics: ExtractionMetrics, deadline: Deadline
) -> ExtractionResult:
    if not DOCX_AVAILABLE:
        metrics.attempt("python-docx", "unavailable")
        metrics.finish()
        return ExtractionResult(
            text="", success=False, format="docx", metrics=metrics,
            error="python-docx орнатылмаған (pip install python-docx)",
        )
    try:
        _check_docx_bomb(file_path)
        deadline.check("docx open")
        document = docx.Document(str(file_path))

        metadata: Dict[str, Any] = {}
        try:
            core = document.core_properties
            candidate = {
                "title": (core.title or "").strip() or None,
                "author": (core.author or "").strip() or None,
                "subject": (core.subject or "").strip() or None,
            }
            metadata = {k: v for k, v in candidate.items() if v}
        except Exception:  # noqa: BLE001
            pass

        paragraphs: List[str] = []
        collected = 0
        for para in document.paragraphs:
            deadline.check("docx paragraphs")
            value = (para.text or "").strip()
            if not value:
                continue
            paragraphs.append(value)
            collected += len(value)
            if collected >= config.MAX_TEXT_LENGTH:
                metrics.truncated = True
                metrics.warn("text_length_cap_reached")
                break

        tables: List[str] = []
        if not metrics.truncated:
            for table in document.tables:
                deadline.check("docx tables")
                rows: List[str] = []
                for row in table.rows:
                    cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
                    if cells:
                        rows.append(" | ".join(cells))
                if rows:
                    tables.append("\n".join(rows))
                collected += sum(len(r) for r in rows)
                if collected >= config.MAX_TEXT_LENGTH:
                    metrics.truncated = True
                    metrics.warn("text_length_cap_reached")
                    break

        parts: List[str] = []
        if paragraphs:
            parts.append("\n\n".join(paragraphs))
        if tables:
            parts.append("[TABLES]\n" + "\n\n".join(tables))
        text = normalize_text("\n\n".join(parts))

        metrics.num_paragraphs = len(paragraphs)
        metrics.num_tables = len(tables)

        if len(text) < config.MIN_TEXT_LENGTH:
            metrics.attempt("python-docx", "empty")
            metrics.finish()
            return ExtractionResult(
                text="", success=False, format="docx", metadata=metadata,
                metrics=metrics, error="DOCX мәтіні тым қысқа",
            )

        metrics.method_used = "python-docx"
        metrics.attempt("python-docx", "ok")
        metrics.finish()
        return ExtractionResult(
            text=text[: config.MAX_TEXT_LENGTH],
            success=True,
            format="docx",
            metadata=metadata,
            metrics=metrics,
        )
    except ExtractionTimeout as exc:
        metrics.attempt("python-docx", "timeout")
        metrics.finish()
        return ExtractionResult(
            text="", success=False, format="docx", metrics=metrics, error=str(exc)
        )
    except FileValidationError as exc:
        metrics.attempt("python-docx", "invalid")
        metrics.finish()
        return ExtractionResult(
            text="", success=False, format="docx", metrics=metrics, error=str(exc)
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("❌ DOCX қате: %s", exc)
        metrics.attempt("python-docx", "error")
        metrics.finish()
        return ExtractionResult(
            text="", success=False, format="docx", metrics=metrics,
            error=f"DOCX оқу сәтсіз: {exc}",
        )


def extract_doc(
    file_path: Path, metrics: ExtractionMetrics, deadline: Deadline
) -> ExtractionResult:
    """Legacy OLE2 .doc — soffice арқылы түрлендіру әрекеті."""
    converted = _convert_doc_to_docx(file_path, deadline)
    if converted is not None:
        try:
            metrics.warn("doc_converted_to_docx")
            result = extract_docx(converted, metrics, deadline)
            result.format = "doc"
            if result.success:
                result.metrics.method_used = "soffice+python-docx"
            return result
        finally:
            shutil.rmtree(converted.parent, ignore_errors=True)

    metrics.attempt("doc", "unsupported")
    metrics.finish()
    return ExtractionResult(
        text="", success=False, format="doc", metrics=metrics,
        error=(
            "Legacy .doc оқылмайды. DOCX немесе PDF-ке түрлендіріңіз "
            "(немесе LibreOffice орнатып, EXTRACTOR_SOFFICE_PATH көрсетіңіз)."
        ),
    )


# ============================================================================
# PLAIN TEXT
# ============================================================================
def extract_txt(
    file_path: Path, metrics: ExtractionMetrics, deadline: Deadline, fmt: str = "txt"
) -> ExtractionResult:
    encoding, confidence = detect_encoding(file_path)
    metrics.encoding = encoding
    if confidence < config.MIN_CONFIDENCE_ENCODING:
        metrics.warn("low_encoding_confidence")

    structured = fmt in config.STRUCTURED_TEXT_EXTENSIONS
    chunks: List[str] = []
    collected = 0
    try:
        deadline.check("txt open")
        with open(file_path, "r", encoding=encoding, errors="replace", newline="") as handle:
            while True:
                deadline.check("txt read")
                block = handle.read(65_536)
                if not block:
                    break
                chunks.append(block)
                collected += len(block)
                if collected >= config.MAX_TEXT_LENGTH:
                    metrics.truncated = True
                    metrics.warn("text_length_cap_reached")
                    break

        text = "".join(chunks)
        if text.startswith("\ufeff"):
            text = text[1:]
        text = repair_plain_text(text, structured)
        text = normalize_text(text)

        if len(text) < config.MIN_TEXT_LENGTH:
            metrics.attempt(f"txt_{encoding}", "empty")
            metrics.finish()
            return ExtractionResult(
                text="", success=False, format=fmt, metrics=metrics,
                metadata={"encoding": encoding},
                error=f"Мәтін тым қысқа ({len(text)} < {config.MIN_TEXT_LENGTH})",
            )

        metrics.method_used = f"txt_{encoding}"
        metrics.num_paragraphs = text.count("\n\n") + 1
        metrics.attempt(f"txt_{encoding}", "ok")
        metrics.finish()
        return ExtractionResult(
            text=text[: config.MAX_TEXT_LENGTH],
            success=True,
            format=fmt,
            metadata={"encoding": encoding, "encoding_confidence": round(confidence, 2)},
            metrics=metrics,
        )
    except ExtractionTimeout as exc:
        metrics.attempt("txt", "timeout")
        metrics.finish()
        return ExtractionResult(
            text="", success=False, format=fmt, metrics=metrics, error=str(exc)
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("❌ TXT қате: %s", exc)
        metrics.attempt("txt", "error")
        metrics.finish()
        return ExtractionResult(
            text="", success=False, format=fmt, metrics=metrics,
            error=f"Мәтін оқу сәтсіз: {exc}",
        )


# ============================================================================
# НЕГІЗГІ ДИСПЕТЧЕР
# ============================================================================
def extract_text_from_file(
    file_path: str,
    timeout: Optional[float] = None,
) -> ExtractionResult:
    """
    Файлдан мәтін шығару (синхронды).

    Args:
        file_path: файл жолы
        timeout: уақыт бюджеті (сек). None → config.EXTRACTION_TIMEOUT
    """
    metrics = ExtractionMetrics()
    budget = config.EXTRACTION_TIMEOUT if timeout is None else timeout
    deadline = Deadline(budget)

    try:
        resolved = validate_file(Path(file_path))
    except FileValidationError as exc:
        metrics.finish()
        metrics.warn("validation_failed")
        logger.warning("⚠️ Валидация: %s", exc)
        return ExtractionResult(
            text="", success=False, format="unknown", metrics=metrics, error=str(exc)
        )

    metrics.file_size_bytes = resolved.stat().st_size

    try:
        fmt = _resolve_extension(resolved, metrics)
    except (UnsupportedFormatError, FileValidationError) as exc:
        metrics.finish()
        metrics.warn("format_rejected")
        return ExtractionResult(
            text="", success=False,
            format=metrics.declared_format or "unknown",
            metrics=metrics, error=str(exc),
        )

    logger.info("📄 Шығару: %s (%s, %.1f KB)",
                resolved.name, fmt, metrics.file_size_bytes / 1024)

    try:
        if fmt == "pdf":
            result = extract_pdf(resolved, metrics, deadline)
        elif fmt == "docx":
            result = extract_docx(resolved, metrics, deadline)
        elif fmt == "doc":
            result = extract_doc(resolved, metrics, deadline)
        else:
            result = extract_txt(resolved, metrics, deadline, fmt)
    except ExtractionTimeout as exc:
        metrics.finish()
        metrics.warn("extraction_timeout")
        result = ExtractionResult(
            text="", success=False, format=fmt, metrics=metrics, error=str(exc)
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("❌ Күтпеген шығару қатесі: %s", exc, exc_info=True)
        metrics.finish()
        metrics.warn("unexpected_error")
        result = ExtractionResult(
            text="", success=False, format=fmt, metrics=metrics,
            error=f"Шығару сәтсіз: {exc}",
        )

    if result.success and len(result.text.strip()) < config.MIN_TEXT_LENGTH:
        result.success = False
        result.error = (
            f"Мәтін тым қысқа ({len(result.text.strip())} < {config.MIN_TEXT_LENGTH})"
        )
        result.text = ""

    metrics.finish()
    result.metrics.text_length = len(result.text)
    logger.info(
        "✅ Нәтиже: success=%s әдіс=%s ұзындық=%d уақыт=%.3fс",
        result.success, result.metrics.method_used,
        result.metrics.text_length, result.metrics.duration_seconds,
    )
    return result


async def async_extract_text_from_file(
    file_path: str,
    timeout: Optional[float] = None,
) -> ExtractionResult:
    """
    Async обёртка. Deadline жұмыс ағынын да тоқтатады (cancel ғана емес).
    """
    budget = config.EXTRACTION_TIMEOUT if timeout is None else timeout
    outer = config.ASYNC_TIMEOUT if timeout is None else max(budget + 15.0, timeout + 15.0)
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(extract_text_from_file, file_path, budget),
            timeout=outer,
        )
    except asyncio.TimeoutError:
        metrics = ExtractionMetrics()
        metrics.finish()
        metrics.warn("async_timeout")
        logger.error("❌ Async timeout: %s", Path(file_path).name)
        return ExtractionResult(
            text="", success=False, format="unknown", metrics=metrics,
            error=f"Шығару {outer:.0f}с ішінде аяқталмады",
        )


# ============================================================================
# ДИАГНОСТИКА
# ============================================================================
def get_capabilities() -> Dict[str, Any]:
    """/health және admin диагностика үшін."""
    return {
        "pymupdf": PYMUPDF_AVAILABLE,
        "pdfminer": PDFMINER_AVAILABLE,
        "python_docx": DOCX_AVAILABLE,
        "chardet": CHARDET_AVAILABLE,
        "charset_normalizer": CHARSET_NORMALIZER_AVAILABLE,
        "pillow": PIL_AVAILABLE,
        "pytesseract": PYTESSERACT_AVAILABLE,
        "tesseract_binary": _probe_tesseract(),
        "tesseract_version": _TESSERACT_VERSION,
        "ocr_ready": config.OCR_ENABLED and _ocr_available(),
        "ocr_language": config.OCR_LANGUAGE,
        "soffice": _find_soffice(),
        "supported_extensions": sorted(config.SUPPORTED_EXTENSIONS),
        "limits": {
            "max_file_size_mb": config.MAX_FILE_SIZE_MB,
            "max_text_length": config.MAX_TEXT_LENGTH,
            "max_pages": config.MAX_PAGES,
            "extraction_timeout": config.EXTRACTION_TIMEOUT,
        },
    }


# ============================================================================
# ЭКСПОРТ
# ============================================================================
__all__ = [
    "ExtractionResult",
    "ExtractionMetrics",
    "ExtractorConfig",
    "ExtractionError",
    "ExtractionTimeout",
    "UnsupportedFormatError",
    "FileValidationError",
    "config",
    "configure",
    "extract_text_from_file",
    "async_extract_text_from_file",
    "extract_pdf_metadata",
    "normalize_text",
    "get_capabilities",
]