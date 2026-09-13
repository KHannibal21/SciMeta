from __future__ import annotations

import asyncio
import gc
import logging
import os
import re
import tempfile
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ============================================================================
# ОПЦИОНАЛДЫ ТӘУЕЛДІЛІКТЕР (graceful fallback)
# ============================================================================
try:
    import fitz  # PyMuPDF
    PYMUPDF_AVAILABLE = True
except ImportError:
    fitz = None
    PYMUPDF_AVAILABLE = False

try:
    from pdfminer.high_level import extract_text as pdfminer_extract
    PDFMINER_AVAILABLE = True
except ImportError:
    pdfminer_extract = None
    PDFMINER_AVAILABLE = False

try:
    import docx
    DOCX_AVAILABLE = True
except ImportError:
    docx = None
    DOCX_AVAILABLE = False

try:
    import chardet
    CHARDET_AVAILABLE = True
except ImportError:
    chardet = None
    CHARDET_AVAILABLE = False

try:
    from PIL import Image
    import pytesseract
    pytesseract.get_tesseract_version()
    OCR_AVAILABLE = True
except ImportError:
    pytesseract = None
    Image = None
    OCR_AVAILABLE = False
except pytesseract.TesseractNotFoundError:
    pytesseract = None
    Image = None
    OCR_AVAILABLE = False

# ============================================================================
# ЛОГТАУ
# ============================================================================
logger = logging.getLogger(__name__)

# ============================================================================
# ДЕРЕКТЕР ҚҰРЫЛЫМДАРЫ
# ============================================================================
@dataclass
class ExtractionMetrics:
    start_time: float = field(default_factory=time.time)
    end_time: Optional[float] = None
    file_size_bytes: int = 0
    text_length: int = 0
    num_pages: int = 0
    num_tables: int = 0
    num_paragraphs: int = 0
    method_used: str = "unknown"
    fallback_attempts: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def duration_seconds(self) -> float:
        if self.end_time is None:
            return time.time() - self.start_time
        return self.end_time - self.start_time

    def finish(self) -> None:
        self.end_time = time.time()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "duration_seconds": round(self.duration_seconds, 3),
            "file_size_kb": round(self.file_size_bytes / 1024, 2),
            "text_length": self.text_length,
            "num_pages": self.num_pages,
            "num_tables": self.num_tables,
            "num_paragraphs": self.num_paragraphs,
            "method_used": self.method_used,
            "fallback_attempts": self.fallback_attempts,
            "warnings": self.warnings,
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
        return self.success and len(self.text.strip()) >= 50

# ============================================================================
# КОНФИГУРАЦИЯ (қоршаған орта айнымалылары арқылы override)
# ============================================================================
class ExtractorConfig:
    MAX_FILE_SIZE_MB: int = int(os.getenv("EXTRACTOR_MAX_FILE_SIZE_MB", "100"))
    MAX_TEXT_LENGTH: int = int(os.getenv("EXTRACTOR_MAX_TEXT_LENGTH", "500000"))
    MIN_TEXT_LENGTH: int = int(os.getenv("EXTRACTOR_MIN_TEXT_LENGTH", "50"))

    MIN_CONFIDENCE_ENCODING: float = 0.7
    DEFAULT_ENCODING: str = "utf-8"
    CHARDET_SAMPLE_SIZE: int = 100_000

    OCR_ENABLED: bool = os.getenv("EXTRACTOR_OCR_ENABLED", "1").lower() in ("1", "true", "yes")
    OCR_LANGUAGE: str = os.getenv("EXTRACTOR_OCR_LANGUAGE", "eng+rus")
    OCR_DPI: int = 300
    OCR_MAX_PAGES: int = int(os.getenv("EXTRACTOR_OCR_MAX_PAGES", "10"))
    OCR_TIMEOUT: int = 30
    OCR_MIN_TEXT_LENGTH: int = 20

    ENABLE_FIX_SPACED_LETTERS: bool = True
    ENABLE_MERGE_HYPHENATION: bool = True
    ENABLE_REJOIN_SPLIT_LINES: bool = True

    SUPPORTED_EXTENSIONS: frozenset = frozenset({"pdf", "docx", "doc", "txt", "text", "md", "rst"})
    PDF_PROGRESS_LOG_INTERVAL: int = 10

config = ExtractorConfig()

# ============================================================================
# МӘТІНДІ ТАЗАЛАУ
# ============================================================================
def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = unicodedata.normalize("NFC", text)
    text = "".join(c for c in text if unicodedata.category(c)[0] != "C" or c in "\n\r\t")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r" +\n", "\n", text)
    text = re.sub(r"\n +", "\n", text)
    return text.strip()

def fix_spaced_letters(text: str) -> str:
    if not text:
        return text
    letters = "A-Za-zА-Яа-яЁёІіҢңҮүӘәҒғҚқӨөҰұҺһ"
    text = re.sub(rf"(?<=[{letters}]),(?=[{letters}])", "", text)
    text = re.sub(rf"(?:[{letters}]\s+){{2,}}[{letters}]", lambda m: m.group(0).replace(" ", ""), text)
    text = re.sub(r"(\w)\s*-\s*(\w)", r"\1-\2", text)
    return text

def merge_hyphenation(text: str) -> str:
    return re.sub(r"(\w)-\n(\w)", r"\1\2", text)

def rejoin_split_lines(text: str) -> str:
    lines = text.splitlines()
    out = []
    for line in lines:
        if not out:
            out.append(line)
            continue
        prev = out[-1]
        if line and not re.match(r"^\s*(?:\d+[.)]\s+|\[\d+\]\s*)", line) and re.match(r"^[a-zа-яёіңүәғқөұһ0-9([{]", line):
            out[-1] = prev.rstrip() + " " + line.lstrip()
        else:
            out.append(line)
    return "\n".join(out)

def repair_text(text: str) -> str:
    if config.ENABLE_FIX_SPACED_LETTERS:
        text = fix_spaced_letters(text)
    if config.ENABLE_MERGE_HYPHENATION:
        text = merge_hyphenation(text)
    if config.ENABLE_REJOIN_SPLIT_LINES:
        text = rejoin_split_lines(text)
    return text

# ============================================================================
# ФАЙЛ ВАЛИДАЦИЯСЫ
# ============================================================================
def detect_encoding(file_path: Path) -> str:
    if not CHARDET_AVAILABLE:
        return config.DEFAULT_ENCODING
    try:
        with open(file_path, "rb") as f:
            raw = f.read(config.CHARDET_SAMPLE_SIZE)
        result = chardet.detect(raw)
        encoding = result.get("encoding", config.DEFAULT_ENCODING)
        if result.get("confidence", 0) < config.MIN_CONFIDENCE_ENCODING:
            return config.DEFAULT_ENCODING
        if raw.startswith(b"\xef\xbb\xbf"):
            return "utf-8-sig"
        return encoding or config.DEFAULT_ENCODING
    except Exception as e:
        logger.warning(f"⚠️ Кодтау анықталмады: {e}")
        return config.DEFAULT_ENCODING

def validate_file(file_path: Path) -> Tuple[bool, Optional[str]]:
    try:
        resolved_path = file_path.resolve()
    except (OSError, ValueError) as e:
        return False, f"Жол жарамсыз: {e}"
    if file_path.is_symlink():
        try:
            target = file_path.resolve()
            if not str(target).startswith(str(resolved_path.parent.parent)):
                return False, "Симлинк қауіпті"
        except (OSError, ValueError):
            return False, "Симлинк мақсатын анықтау мүмкін емес"
    if not resolved_path.exists():
        return False, f"Файл табылмады: {file_path}"
    if not resolved_path.is_file():
        return False, f"Файл емес: {file_path}"
    file_size = resolved_path.stat().st_size
    if file_size > config.MAX_FILE_SIZE_MB * 1024 * 1024:
        return False, f"Файл үлкен ({file_size / 1024 / 1024:.1f}MB > {config.MAX_FILE_SIZE_MB}MB)"
    if file_size == 0:
        return False, "Файл бос"
    return True, None

# ============================================================================
# PDF ШЫҒАРУ
# ============================================================================
def extract_pdf_metadata(file_path: Path) -> Dict[str, Any]:
    metadata = {}
    if PYMUPDF_AVAILABLE and fitz:
        try:
            doc = fitz.open(str(file_path))
            try:
                meta = doc.metadata
                if meta:
                    metadata = {
                        "title": meta.get("title"),
                        "author": meta.get("author"),
                        "page_count": doc.page_count,
                    }
                    metadata = {k: v for k, v in metadata.items() if v}
            finally:
                doc.close()
            return metadata
        except Exception as e:
            logger.debug(f"PyMuPDF metadata failed: {e}")
    if PDFMINER_AVAILABLE:
        try:
            from pdfminer.pdfpage import PDFPage
            with open(file_path, "rb") as f:
                metadata["page_count"] = sum(1 for _ in PDFPage.get_pages(f))
        except Exception as e:
            logger.debug(f"pdfminer metadata failed: {e}")
    return metadata

def extract_pdf_pymupdf(file_path: Path, metrics: ExtractionMetrics) -> Optional[str]:
    if not PYMUPDF_AVAILABLE:
        return None
    try:
        doc = fitz.open(str(file_path))
        try:
            pages_text = [page.get_text("text") for page in doc]
            text = "\n\n".join(pages_text)
            if len(text.strip()) < config.MIN_TEXT_LENGTH:
                return None
            metrics.method_used = "pymupdf"
            metrics.num_pages = len(pages_text)
            metrics.fallback_attempts.append("pymupdf")
            return repair_text(text)
        finally:
            doc.close()
    except Exception as e:
        logger.warning(f"PyMuPDF қате: {e}")
        return None

def extract_pdf_pdfminer(file_path: Path, metrics: ExtractionMetrics) -> Optional[str]:
    if not PDFMINER_AVAILABLE:
        return None
    try:
        text = pdfminer_extract(str(file_path), codec="utf-8", maxpages=0)
        if not text or len(text.strip()) < config.MIN_TEXT_LENGTH:
            return None
        metrics.method_used = "pdfminer"
        metrics.fallback_attempts.append("pdfminer")
        return repair_text(text)
    except Exception as e:
        logger.warning(f"pdfMiner қате: {e}")
        return None

def extract_pdf_ocr(file_path: Path, metrics: ExtractionMetrics) -> Optional[str]:
    if not (OCR_AVAILABLE and config.OCR_ENABLED and PYMUPDF_AVAILABLE):
        return None
    try:
        doc = fitz.open(str(file_path))
        text_parts = []
        pages_processed = 0
        try:
            for page_num in range(min(len(doc), config.OCR_MAX_PAGES)):
                page = doc[page_num]
                pix = page.get_pixmap(dpi=config.OCR_DPI)
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                    tmp.write(pix.tobytes("png"))
                    tmp_path = tmp.name
                try:
                    page_text = pytesseract.image_to_string(
                        Image.open(tmp_path),
                        lang=config.OCR_LANGUAGE,
                        config="--oem 3 --psm 6",
                        timeout=config.OCR_TIMEOUT,
                    )
                finally:
                    Path(tmp_path).unlink(missing_ok=True)
                if page_text and len(page_text.strip()) > config.OCR_MIN_TEXT_LENGTH:
                    text_parts.append(page_text)
                    pages_processed += 1
        finally:
            doc.close()
            gc.collect()
        text = "\n\n".join(text_parts)
        if len(text.strip()) < config.MIN_TEXT_LENGTH:
            return None
        metrics.method_used = "ocr"
        metrics.num_pages = pages_processed
        metrics.fallback_attempts.append("ocr")
        metrics.warnings.append("ocr_fallback_used")
        return repair_text(text)
    except Exception as e:
        logger.warning(f"OCR қате: {e}")
        return None

def extract_pdf(file_path: Path, metrics: ExtractionMetrics) -> ExtractionResult:
    metrics.file_size_bytes = file_path.stat().st_size
    metadata = extract_pdf_metadata(file_path)

    for extractor in (extract_pdf_pymupdf, extract_pdf_pdfminer, extract_pdf_ocr):
        text = extractor(file_path, metrics)
        if text:
            metrics.finish()
            return ExtractionResult(
                text=normalize_text(text),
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
        error="Барлық PDF әдістері сәтсіз",
    )

# ============================================================================
# DOCX ШЫҒАРУ
# ============================================================================
def extract_docx(file_path: Path, metrics: ExtractionMetrics) -> ExtractionResult:
    if not DOCX_AVAILABLE:
        return ExtractionResult(
            text="", success=False, format="docx", metrics=metrics,
            error="python-docx орнатылмаған"
        )
    metrics.file_size_bytes = file_path.stat().st_size
    try:
        doc = docx.Document(str(file_path))
        metadata = {}
        try:
            core = doc.core_properties
            metadata = {
                "title": core.title,
                "author": core.author,
            }
        except Exception:
            pass
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        tables = []
        for table in doc.tables:
            rows = []
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    rows.append(" | ".join(cells))
            if rows:
                tables.append("\n".join(rows))
        parts = ["\n\n".join(paragraphs)]
        if tables:
            parts.append("\n\n[КЕСТЕЛЕР]\n" + "\n\n".join(tables))
        text = "\n\n".join(parts)
        text = repair_text(text)
        if len(text.strip()) < config.MIN_TEXT_LENGTH:
            metrics.finish()
            return ExtractionResult(
                text="", success=False, format="docx", metadata=metadata,
                metrics=metrics, error="Тым қысқа"
            )
        metrics.method_used = "python-docx"
        metrics.num_paragraphs = len(paragraphs)
        metrics.num_tables = len(tables)
        metrics.finish()
        return ExtractionResult(
            text=normalize_text(text),
            success=True,
            format="docx",
            metadata=metadata,
            metrics=metrics,
        )
    except Exception as e:
        logger.error(f"DOCX қате: {e}")
        metrics.finish()
        return ExtractionResult(
            text="", success=False, format="docx", metrics=metrics,
            error=f"DOCX қатесі: {str(e)}"
        )

# ============================================================================
# TXT ШЫҒАРУ
# ============================================================================
def extract_txt(file_path: Path, metrics: ExtractionMetrics) -> ExtractionResult:
    metrics.file_size_bytes = file_path.stat().st_size
    try:
        encoding = detect_encoding(file_path)
        with open(file_path, "r", encoding=encoding, errors="replace") as f:
            text = f.read()
        if text.startswith("\ufeff"):
            text = text[1:]
        text = repair_text(text)
        if len(text.strip()) < config.MIN_TEXT_LENGTH:
            metrics.finish()
            return ExtractionResult(
                text="", success=False, format="txt", metrics=metrics,
                error="Тым қысқа"
            )
        metrics.method_used = f"txt_{encoding}"
        metrics.finish()
        return ExtractionResult(
            text=normalize_text(text),
            success=True,
            format="txt",
            metadata={"encoding": encoding},
            metrics=metrics,
        )
    except Exception as e:
        logger.error(f"TXT қате: {e}")
        metrics.finish()
        return ExtractionResult(
            text="", success=False, format="txt", metrics=metrics,
            error=f"TXT қатесі: {str(e)}"
        )

# ============================================================================
# НЕГІЗГІ ФУНКЦИЯ
# ============================================================================
def extract_text_from_file(file_path: str) -> ExtractionResult:
    path = Path(file_path)
    is_valid, error = validate_file(path)
    if not is_valid:
        return ExtractionResult(
            text="", success=False, format="unknown", error=error
        )
    ext = path.suffix.lower().lstrip(".")
    logger.info(f"Шығару: {path.name} ({ext})")
    metrics = ExtractionMetrics()
    if ext == "pdf":
        result = extract_pdf(path, metrics)
    elif ext in ("docx", "doc"):
        result = extract_docx(path, metrics)
    else:
        result = extract_txt(path, metrics)
        if ext not in config.SUPPORTED_EXTENSIONS:
            result.format = ext
    if result.success and not result.is_valid:
        result.success = False
        result.error = f"Мәтін тым қысқа ({len(result.text)} таңба)"
    result.metrics.text_length = len(result.text)
    logger.info(f"Нәтиже: {result.success}, әдіс: {result.metrics.method_used}")
    return result

async def async_extract_text_from_file(file_path: str) -> ExtractionResult:
    return await asyncio.to_thread(extract_text_from_file, file_path)

# ============================================================================
# ЭКСПОРТ
# ============================================================================
__all__ = [
    "ExtractionResult",
    "ExtractionMetrics",
    "ExtractorConfig",
    "extract_text_from_file",
    "async_extract_text_from_file",
]