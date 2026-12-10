#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta Backend API — Production v5.0
=====================================

FastAPI қабаты: nlp → database → HTTP → Android.

ТҮЗЕТІЛГЕН МӘСЕЛЕЛЕР:
    ✅ Импорттар жаңа nlp пакетімен сәйкес (nlp.config, models.reset())
    ✅ Домен қателерінің толық картасы (409/404/422/504/500)
    ✅ Іздеу нәтижелері dict екені ескеріледі (r["id"], r["title"])
    ✅ Query embedding — e5 "query: " префиксімен
    ✅ Оқыту: оқшауланған thread + job registry + status endpoint
    ✅ Trainer ленивый импорт + сигнатураға бейімделу
    ✅ Path traversal қауіпсіз (is_relative_to)
    ✅ /publications типтелген (createdAt/updatedAt/deleted Android-қа жетеді)
    ✅ Upload: атомды жазу, қате кезінде тазалау, replace режимі
    ✅ Analysis semaphore — параллель талдау OOM-нан қорғайды
    ✅ Request-ID, timing, қауіпсіз валидация қателері

Автор: SciMeta Team
Нұсқа: 5.0.0
"""

from __future__ import annotations
from app import env as _env
import asyncio
import csv
import hashlib
import importlib.util
import inspect
import json
import logging
import os
import shutil
import sys
import threading
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from .nlp.llm_extractor import llm_status
from fastapi import (
    Body,
    FastAPI,
    File,
    HTTPException,
    Query,
    Request,
    UploadFile,
    Depends, Header
)
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field
from .auth import (
    AuthError, AuthValidationError, EmailTakenError, InvalidCredentialsError,
    RateLimitedError, TokenInvalidError, User,
    change_password, cleanup_expired_sessions, init_auth, login as auth_login,
    logout as auth_logout, register_user, user_from_token, user_public_dict,
)
from .database import (
    DatabaseBackupError,
    DatabaseError,
    DatabaseIntegrityError,
    DuplicatePublicationError,
    PublicationNotFoundError,
    backup_database,
    count_feedback,
    count_publications,
    db_health,
    delete_publication,
    dispose_engine,
    get_all_feedback,
    get_feedback_for_training,
    get_publication,
    get_publication_by_filename,
    get_statistics,
    init_db,
    invalidate_embedding_cache,
    list_publications,
    save_feedback,
    save_publication,
    search_publications_text,
    semantic_search,
    update_publication,
    UNSCOPED, PublicationAccessError
)
from .extractor import (
    ExtractionError,
    ExtractionResult,
    ExtractionTimeout,
    FileValidationError,
    UnsupportedFormatError,
    async_extract_text_from_file,
    get_capabilities,
)
from .extractor import config as extractor_config
from .nlp import (
    ML_VERSION,
    analyze_document_async,
    available_classifiers,
    cache_stats,
    clear_cache,
    embedding_info,
    ensure_models,
    export_metadata,
    get_query_embedding,
    nlp_status,
    supported_formats,
)
from .nlp import models as nlp_models
from .nlp.config import BERT_MODEL_DIR, MODEL_DIR
from .nlp.config import settings as nlp_settings
from .schemas import (
    BackupResponse,
    DeleteResponse,
    FeedbackRequest,
    FeedbackResponse,
    HealthResponse,
    MLStatusResponse,
    ModelStatus,
    PublicationListItemOut,
    PublicationMetadata,
    SearchRequest,
    SearchResponse,
    SearchResult,
    StatisticsResponse,
    TrainRequest,
    TrainResponse,
    UploadResponse,
    create_empty_metadata,
    metadata_to_dict,
    normalize_export_format,
    validate_metadata_dict,
    AuthResponse, ChangePasswordRequest, LoginRequest, LogoutResponse,
    RegisterRequest, UserOut,
)
from fastapi.staticfiles import StaticFiles
from .admin.security import init_admin
from .admin.views import router as admin_router
from .profile import router as profile_router
from .documents import router as documents_router


# ============================================================================
# ЛОГТАУ
# ============================================================================
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
TRAINING_DIR = DATA_DIR / "training"
SCRIPTS_DIR = BASE_DIR / "scripts"

for _dir in (DATA_DIR, UPLOAD_DIR, TRAINING_DIR):
    _dir.mkdir(parents=True, exist_ok=True)

APP_VERSION = "5.0.0"
APP_TITLE = "SciMeta Backend API"


# ============================================================================
# КОНФИГУРАЦИЯ
# ============================================================================
def _env_int(name: str, default: int, minimum: int = 1) -> int:
    try:
        return max(minimum, int(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class AppConfig:
    MAX_UPLOAD_SIZE_MB: int = field(
        default_factory=lambda: _env_int("MAX_UPLOAD_SIZE_MB", 100)
    )
    MIN_TEXT_LENGTH: int = 50
    MAX_TEXT_SNIPPET_LENGTH: int = 2000
    MIN_SEARCH_QUERY_LENGTH: int = 2
    MAX_SEARCH_LIMIT: int = 100
    DEFAULT_SEARCH_LIMIT: int = 15
    MAX_LIST_LIMIT: int = 1000
    DEFAULT_LIST_LIMIT: int = 50
    MIN_TRAINING_SAMPLES: int = 10
    MAX_TRAINING_EPOCHS: int = 10
    ANALYSIS_CONCURRENCY: int = field(
        default_factory=lambda: _env_int("ANALYSIS_CONCURRENCY", 2)
    )
    UPLOAD_CHUNK_BYTES: int = 4 * 1024 * 1024
    ALLOWED_ORIGINS: List[str] = field(
        default_factory=lambda: [
            origin.strip()
            for origin in os.getenv(
                "CORS_ORIGINS",
                "http://localhost:3000,http://localhost:5173,http://localhost:8000",
            ).split(",")
            if origin.strip()
        ]
    )
    SUPPORTED_EXTENSIONS: frozenset = extractor_config.SUPPORTED_EXTENSIONS
    TRAINER_SCRIPT: Path = field(
        default_factory=lambda: Path(
            os.getenv("TRAINER_SCRIPT", str(SCRIPTS_DIR / "train_bert_classifier.py"))
        )
    )


config = AppConfig()

# ============================================================================
# AUTH DEPENDENCIES
# ============================================================================
def _bearer(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return None


async def viewer(
    authorization: Optional[str] = Header(default=None),
) -> Optional[User]:
    """Токен жоқ → гость (тек публичный корпус). Токен жарамсыз → 401."""
    token = _bearer(authorization)
    if token is None:
        return None
    return await asyncio.to_thread(user_from_token, token)


async def current_user(
    authorization: Optional[str] = Header(default=None),
) -> User:
    token = _bearer(authorization)
    if token is None:
        raise TokenInvalidError("Авторизация қажет")
    return await asyncio.to_thread(user_from_token, token)


def _scope(user: Optional[User]) -> Optional[int]:
    return user.id if user else None

# ============================================================================
# ОҚЫТУ JOB REGISTRY
# ============================================================================
@dataclass
class TrainingJob:
    job_id: str
    status: str = "queued"          # queued | running | completed | failed
    samples: int = 0
    epochs: int = 2
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    message: str = ""
    metrics: Optional[Dict[str, Any]] = None
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "job_id": self.job_id,
            "status": self.status,
            "samples": self.samples,
            "epochs": self.epochs,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "message": self.message,
            "metrics": self.metrics,
            "error": self.error,
        }


class TrainingManager:
    """Бір мезгілде бір оқыту. Thread + lock, статус сақталады."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: Dict[str, TrainingJob] = {}
        self._order: List[str] = []
        self._active: Optional[str] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def is_active(self) -> bool:
        with self._lock:
            return self._active is not None

    def submit(self, epochs: int, use_feedback: bool, additional_csv: Optional[str]) -> TrainingJob:
        with self._lock:
            if self._active is not None:
                raise HTTPException(
                    status_code=423,
                    detail=f"Модель оқытылуда (job {self._active}). Күтіңіз.",
                )
            job = TrainingJob(job_id=uuid.uuid4().hex[:12], epochs=epochs)
            self._jobs[job.job_id] = job
            self._order.append(job.job_id)
            self._active = job.job_id
            while len(self._order) > 50:
                old = self._order.pop(0)
                self._jobs.pop(old, None)

        thread = threading.Thread(
            target=self._run,
            args=(job.job_id, epochs, use_feedback, additional_csv),
            name=f"scimeta-train-{job.job_id}",
            daemon=True,
        )
        self._thread = thread
        thread.start()
        return job

    def get(self, job_id: str) -> Optional[TrainingJob]:
        with self._lock:
            return self._jobs.get(job_id)

    def latest(self) -> Optional[TrainingJob]:
        with self._lock:
            if not self._order:
                return None
            return self._jobs.get(self._order[-1])

    def _update(self, job_id: str, **fields: Any) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            for key, value in fields.items():
                setattr(job, key, value)

    def _release(self, job_id: str) -> None:
        with self._lock:
            if self._active == job_id:
                self._active = None

    def _run(
        self, job_id: str, epochs: int, use_feedback: bool, additional_csv: Optional[str]
    ) -> None:
        started = time.perf_counter()
        self._update(
            job_id,
            status="running",
            started_at=_now_iso(),
            message="Оқыту басталды",
        )
        temp_csv: Optional[Path] = None
        try:
            samples = _collect_training_samples(use_feedback, additional_csv)
            if len(samples) < config.MIN_TRAINING_SAMPLES:
                self._update(
                    job_id,
                    status="failed",
                    samples=len(samples),
                    finished_at=_now_iso(),
                    error="INSUFFICIENT_DATA",
                    message=f"Деректер жеткіліксіз: {len(samples)} < {config.MIN_TRAINING_SAMPLES}",
                )
                return

            self._update(job_id, samples=len(samples))
            temp_csv = _write_training_csv(samples)

            trainer = _load_trainer_module()
            _invoke_trainer(
                trainer,
                data_path=temp_csv,
                output_dir=BERT_MODEL_DIR,
                epochs=epochs,
                continue_training=(BERT_MODEL_DIR / "config.json").exists(),
            )

            # Модель кэшін толық тазалау (ескі _slots жойылады)
            nlp_models.reset()
            clear_cache()
            invalidate_embedding_cache()
            ensure_models()

            metrics = _read_training_metrics()
            self._update(
                job_id,
                status="completed",
                finished_at=_now_iso(),
                metrics=metrics,
                message=f"Оқыту аяқталды ({time.perf_counter() - started:.1f}с)",
            )
            logger.info("✅ Оқыту аяқталды: job=%s, samples=%d", job_id, len(samples))

        except SystemExit as exc:
            self._update(
                job_id, status="failed", finished_at=_now_iso(),
                error="TRAINER_EXIT",
                message=f"Trainer sys.exit({exc.code}) шақырды",
            )
            logger.error("❌ Trainer жүйеден шықты: %s", exc.code)
        except Exception as exc:  # noqa: BLE001
            self._update(
                job_id, status="failed", finished_at=_now_iso(),
                error=type(exc).__name__, message=str(exc)[:500],
            )
            logger.error("❌ Оқыту сәтсіз: %s", exc, exc_info=True)
        finally:
            if temp_csv is not None:
                temp_csv.unlink(missing_ok=True)
            self._release(job_id)


training_manager = TrainingManager()


# ============================================================================
# КӨМЕКШІЛЕР
# ============================================================================
def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_parse_metadata(metadata_json: Optional[str]) -> Dict[str, Any]:
    if not metadata_json:
        return {}
    try:
        parsed = json.loads(metadata_json)
        return parsed if isinstance(parsed, dict) else {}
    except (json.JSONDecodeError, TypeError):
        logger.warning("⚠️ metadata_json парсингі сәтсіз")
        return {}


def _metadata_response(raw: Dict[str, Any]) -> JSONResponse:
    """БД метадеректерін схема арқылы валидациялап қайтару."""
    validated = validate_metadata_dict(raw)
    return JSONResponse(content=metadata_to_dict(validated, by_alias=True))


def _is_within(path: Path, root: Path) -> bool:
    try:
        return path.resolve().is_relative_to(root.resolve())
    except (OSError, ValueError, AttributeError):
        return False


def _validate_csv_path(csv_path: Path) -> bool:
    resolved = csv_path if csv_path.is_absolute() else (TRAINING_DIR / csv_path)
    if not _is_within(resolved, TRAINING_DIR):
        logger.warning("⚠️ CSV жолы training директориясынан тыс: %s", csv_path)
        return False
    if not resolved.exists() or not resolved.is_file():
        logger.warning("⚠️ CSV файлы табылмады: %s", resolved)
        return False
    if resolved.suffix.lower() != ".csv":
        return False
    return True


def _safe_filename(name: str) -> str:
    cleaned = "".join(c if (c.isalnum() or c in "._-") else "_" for c in name)
    cleaned = cleaned.strip("._") or "document"
    return cleaned[:120]


def _collect_training_samples(
    use_feedback: bool, additional_csv: Optional[str]
) -> List[Dict[str, str]]:
    samples: List[Dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def push(text: str, label: str) -> None:
        text = (text or "").strip()
        label = (label or "").strip()
        if not text or not label:
            return
        key = (text[:500], label)
        if key in seen:
            return
        seen.add(key)
        samples.append({"text": text, "label": label})

    if use_feedback:
        for row in get_feedback_for_training():
            push(row.get("text", ""), row.get("label", ""))

    if additional_csv:
        candidate = Path(additional_csv)
        if _validate_csv_path(candidate):
            resolved = candidate if candidate.is_absolute() else (TRAINING_DIR / candidate)
            with resolved.open("r", encoding="utf-8", newline="") as handle:
                for row in csv.DictReader(handle):
                    push(row.get("text", ""), row.get("label", ""))
        else:
            logger.warning("⚠️ additional_csv қабылданбады: %s", additional_csv)

    return samples


def _write_training_csv(samples: List[Dict[str, str]]) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    path = TRAINING_DIR / f"training_{stamp}_{uuid.uuid4().hex[:6]}.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["text", "label"])
        writer.writeheader()
        writer.writerows(samples)
    return path


def _read_training_metrics() -> Optional[Dict[str, Any]]:
    metrics_path = BERT_MODEL_DIR / "metrics.json"
    if not metrics_path.exists():
        return None
    try:
        with metrics_path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("⚠️ metrics.json оқу сәтсіз: %s", exc)
        return None


def _load_trainer_module() -> Any:
    """
    Trainer-ді ЛЕНИВЫЙ жүктеу (torch сервер стартында жүктелмейді).
    importlib арқылы — scripts пакетінің __init__.py қажет емес.
    """
    script = config.TRAINER_SCRIPT
    if not script.exists():
        raise FileNotFoundError(
            f"Trainer скрипті табылмады: {script}. "
            f"TRAINER_SCRIPT env айнымалысын тексеріңіз."
        )
    if str(BASE_DIR) not in sys.path:
        sys.path.insert(0, str(BASE_DIR))

    module_name = f"scimeta_trainer_{uuid.uuid4().hex[:6]}"
    spec = importlib.util.spec_from_file_location(module_name, script)
    if spec is None or spec.loader is None:
        raise ImportError(f"Trainer спецификациясы жасалмады: {script}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _invoke_trainer(
    module: Any,
    *,
    data_path: Path,
    output_dir: Path,
    epochs: int,
    continue_training: bool,
) -> Any:
    """
    Trainer сигнатурасына бейімделу.
    Қолдайды: train_model(config, data_path, ...) және train_model(data_path, output_dir, epochs, ...)
    """
    fn = getattr(module, "train_model", None)
    if fn is None:
        fn = getattr(module, "train", None)
    if fn is None or not callable(fn):
        raise AttributeError(
            f"{config.TRAINER_SCRIPT.name} ішінде train_model() табылмады"
        )

    signature = inspect.signature(fn)
    parameters = signature.parameters
    accepts_kwargs = any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in parameters.values()
    )
    kwargs: Dict[str, Any] = {}

    # TrainingConfig стилі
    if "config" in parameters:
        cfg_cls = getattr(module, "TrainingConfig", None)
        if cfg_cls is None:
            raise TypeError(
                "train_model(config, ...) күтеді, бірақ TrainingConfig табылмады"
            )
        cfg_fields = getattr(cfg_cls, "__dataclass_fields__", {})
        cfg_kwargs: Dict[str, Any] = {}
        for name, value in (
            ("output_dir", str(output_dir)),
            ("num_epochs", epochs),
            ("epochs", epochs),
        ):
            if name in cfg_fields and name not in cfg_kwargs:
                cfg_kwargs[name] = value
        kwargs["config"] = cfg_cls(**cfg_kwargs)

    # Тікелей kwargs стилі
    candidates = (
        ("data_path", str(data_path)),
        ("data", str(data_path)),
        ("csv_path", str(data_path)),
        ("output_dir", str(output_dir)),
        ("output", str(output_dir)),
        ("epochs", epochs),
        ("num_epochs", epochs),
        ("continue_training", continue_training),
    )
    for name, value in candidates:
        if name in kwargs:
            continue
        param = parameters.get(name)
        if param is not None and param.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ):
            kwargs[name] = value
        elif accepts_kwargs and name in ("data_path", "output_dir", "epochs", "continue_training"):
            kwargs[name] = value

    logger.info("🎓 Trainer шақырылады: %s(%s)", fn.__name__, ", ".join(kwargs))
    return fn(**kwargs)


# ============================================================================
# LIFESPAN
# ============================================================================
_analysis_semaphore: Optional[asyncio.Semaphore] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _analysis_semaphore
    logger.info("=" * 60)
    logger.info("🚀 %s v%s іске қосылуда", APP_TITLE, APP_VERSION)
    logger.info("=" * 60)
    started = time.perf_counter()

    try:
        await asyncio.to_thread(init_db)
        await asyncio.to_thread(init_auth)           
        await asyncio.to_thread(init_admin)    
        await asyncio.to_thread(cleanup_expired_sessions)
        _analysis_semaphore = asyncio.Semaphore(config.ANALYSIS_CONCURRENCY)

        warmup = os.getenv("WARMUP_MODELS", "1").lower() in ("1", "true", "yes")
        if warmup:
            await asyncio.to_thread(ensure_models)
        else:
            logger.info("ℹ️ WARMUP_MODELS=0 — модельдер бірінші сұраныста жүктеледі")

        logger.info("✅ Іске қосу аяқталды (%.2fс)", time.perf_counter() - started)
        logger.info("🧠 NLP: %s | device=%s", ML_VERSION, nlp_models.device)
        logger.info("📚 Swagger: http://0.0.0.0:8000/docs")
        logger.info("=" * 60)
    except Exception as exc:  # noqa: BLE001
        logger.error("❌ Іске қосу сәтсіз: %s", exc, exc_info=True)
        raise

    try:
        yield
    finally:
        logger.info("=" * 60)
        logger.info("👋 Сервер тоқтатылуда...")
        if training_manager.is_active:
            logger.warning("⚠️ Оқыту жүріп жатыр — ол үзіледі")
        try:
            await asyncio.to_thread(dispose_engine)
            logger.info("✅ Ресурстар тазартылды")
        except Exception as exc:  # noqa: BLE001
            logger.warning("⚠️ Ресурстарды тазалау сәтсіз: %s", exc)
        logger.info("=" * 60)


# ============================================================================
# FASTAPI
# ============================================================================
app = FastAPI(
    title=APP_TITLE,
    version=APP_VERSION,
    description="Ғылыми жарияланымдарды автоматты мета-белгілеу API (EN/RU/KK)",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization", "Content-Type", "Accept",
        "X-Requested-With", "X-Client", "X-Request-ID",
    ],
    expose_headers=["X-Process-Time", "X-Request-ID", "Content-Disposition"],
)

app.mount(
    "/admin/static",
    StaticFiles(directory=str(BASE_DIR / "app" / "admin" / "static")),
    name="admin_static",
)

app.include_router(admin_router)
app.include_router(profile_router)

app.include_router(documents_router)


@app.middleware("http")
async def observability_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.error(
            "[%s] %s %s — өңделмеген қате", request_id, request.method, request.url.path
        )
        raise
    elapsed = time.perf_counter() - started
    response.headers["X-Process-Time"] = f"{elapsed:.3f}"
    response.headers["X-Request-ID"] = request_id
    if elapsed > 5.0:
        logger.warning(
            "[%s] баяу сұраныс: %s %s — %.2fс",
            request_id, request.method, request.url.path, elapsed,
        )
    return response


# ============================================================================
# ҚАТЕ ОБРАБОТЧИКТЕРІ
# ============================================================================
def _error(status: int, detail: str, code: str) -> JSONResponse:
    return JSONResponse(
        status_code=status, content={"detail": detail, "error_code": code}
    )


@app.exception_handler(PublicationNotFoundError)
async def handle_not_found(request: Request, exc: PublicationNotFoundError):
    return _error(404, str(exc), "PUBLICATION_NOT_FOUND")


@app.exception_handler(DuplicatePublicationError)
async def handle_duplicate(request: Request, exc: DuplicatePublicationError):
    return _error(409, str(exc), "DUPLICATE_PUBLICATION")


@app.exception_handler(DatabaseIntegrityError)
async def handle_integrity(request: Request, exc: DatabaseIntegrityError):
    logger.error("Дерекқор бүтіндігі: %s", exc)
    return _error(500, str(exc), "DATABASE_INTEGRITY_ERROR")


@app.exception_handler(DatabaseBackupError)
async def handle_backup(request: Request, exc: DatabaseBackupError):
    logger.error("Қорға көшірме қатесі: %s", exc)
    return _error(500, str(exc), "BACKUP_ERROR")


@app.exception_handler(DatabaseError)
async def handle_database(request: Request, exc: DatabaseError):
    logger.error("Дерекқор қатесі: %s", exc)
    return _error(500, f"Дерекқор қатесі: {exc}", "DATABASE_ERROR")


@app.exception_handler(UnsupportedFormatError)
async def handle_unsupported(request: Request, exc: UnsupportedFormatError):
    return _error(415, str(exc), "UNSUPPORTED_FORMAT")


@app.exception_handler(FileValidationError)
async def handle_file_validation(request: Request, exc: FileValidationError):
    return _error(400, str(exc), "FILE_VALIDATION_ERROR")


@app.exception_handler(ExtractionTimeout)
async def handle_extraction_timeout(request: Request, exc: ExtractionTimeout):
    return _error(504, str(exc), "EXTRACTION_TIMEOUT")


@app.exception_handler(ExtractionError)
async def handle_extraction(request: Request, exc: ExtractionError):
    return _error(422, str(exc), "EXTRACTION_ERROR")


@app.exception_handler(RequestValidationError)
async def handle_validation(request: Request, exc: RequestValidationError):
    # exc.body ҚАЙТАРЫЛМАЙДЫ — жүктелген файл мазмұны ағып кетпеуі үшін
    safe_errors = [
        {
            "loc": [str(part) for part in err.get("loc", [])],
            "msg": err.get("msg", ""),
            "type": err.get("type", ""),
        }
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={"detail": safe_errors, "error_code": "VALIDATION_ERROR"},
    )


@app.exception_handler(Exception)
async def handle_unexpected(request: Request, exc: Exception):
    logger.error("Өңделмеген ерекшелік: %s", exc, exc_info=True)
    return _error(500, "Ішкі сервер қатесі", "INTERNAL_SERVER_ERROR")


@app.exception_handler(PublicationAccessError)
async def handle_access(request: Request, exc: PublicationAccessError):
    return _error(403, str(exc), "PUBLICATION_ACCESS_DENIED")


@app.exception_handler(EmailTakenError)
async def handle_email_taken(request: Request, exc: EmailTakenError):
    return _error(409, str(exc), "EMAIL_TAKEN")


@app.exception_handler(InvalidCredentialsError)
async def handle_credentials(request: Request, exc: InvalidCredentialsError):
    return _error(401, str(exc), "INVALID_CREDENTIALS")


@app.exception_handler(TokenInvalidError)
async def handle_token(request: Request, exc: TokenInvalidError):
    return JSONResponse(
        status_code=401,
        content={"detail": str(exc), "error_code": "TOKEN_INVALID"},
        headers={"WWW-Authenticate": "Bearer"},
    )


@app.exception_handler(RateLimitedError)
async def handle_rate(request: Request, exc: RateLimitedError):
    return _error(429, str(exc), "RATE_LIMITED")


@app.exception_handler(AuthValidationError)
async def handle_auth_validation(request: Request, exc: AuthValidationError):
    return _error(422, str(exc), "AUTH_VALIDATION_ERROR")

# ============================================================================
# AUTH
# ============================================================================
@app.post("/auth/register", response_model=AuthResponse, status_code=201)
async def register(request: RegisterRequest, req: Request):
    user = await asyncio.to_thread(
        register_user, request.email, request.password, request.display_name
    )
    logged, token, expires = await asyncio.to_thread(
        auth_login, request.email, request.password, req.headers.get("user-agent")
    )
    return AuthResponse(
        token=token,
        expires_at=expires.replace(microsecond=0).isoformat(),
        user=UserOut(**user_public_dict(logged)),
    )


@app.post("/auth/login", response_model=AuthResponse)
async def login_endpoint(request: LoginRequest, req: Request):
    user, token, expires = await asyncio.to_thread(
        auth_login, request.email, request.password, req.headers.get("user-agent")
    )
    return AuthResponse(
        token=token,
        expires_at=expires.replace(microsecond=0).isoformat(),
        user=UserOut(**user_public_dict(user)),
    )


@app.post("/auth/logout", response_model=LogoutResponse)
async def logout_endpoint(authorization: Optional[str] = Header(default=None)):
    token = _bearer(authorization)
    ok = await asyncio.to_thread(auth_logout, token or "")
    return LogoutResponse(success=ok, message="Сессия аяқталды" if ok else "Сессия табылмады")


@app.get("/auth/me", response_model=UserOut)
async def me(user: User = Depends(current_user)):
    return UserOut(**user_public_dict(user))


@app.post("/auth/password", response_model=LogoutResponse)
async def password_change(
    request: ChangePasswordRequest, user: User = Depends(current_user)
):
    revoked = await asyncio.to_thread(
        change_password, user.id, request.old_password, request.new_password
    )
    return LogoutResponse(
        success=True,
        message=f"Құпиясөз өзгертілді. {revoked} сессия аяқталды — қайта кіріңіз.",
    )

# ============================================================================
# UPLOAD
# ============================================================================
@app.post("/upload", response_model=UploadResponse, status_code=201)
async def upload(
    file: UploadFile = File(...),
    replace: bool = Query(False),
    user: User = Depends(current_user),          # ← ЖҮКТЕУ ТЕК АВТОРИЗАЦИЯМЕН
):
    started = time.perf_counter()
    original_name = file.filename or "document"
    extension = Path(original_name).suffix.lower().lstrip(".")
    if extension not in config.SUPPORTED_EXTENSIONS:
        raise HTTPException(415, f"Қолдау көрсетілмейтін файл түрі: '{extension}'")

    max_bytes = config.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    temp_path: Optional[Path] = None
    digest = hashlib.sha256()
    total_bytes = 0
    try:
        temp_path = UPLOAD_DIR / f".incoming_{uuid.uuid4().hex}"
        with temp_path.open("wb") as buffer:
            while True:
                chunk = await file.read(config.UPLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise HTTPException(413, f"Максимум {config.MAX_UPLOAD_SIZE_MB}MB")
                digest.update(chunk)
                buffer.write(chunk)
        if total_bytes == 0:
            raise HTTPException(400, "Файл бос")

        file_hash = digest.hexdigest()
        stored_name = f"{file_hash[:16]}_{_safe_filename(original_name)}"
        dest = UPLOAD_DIR / stored_name
        temp_path.replace(dest)
        temp_path = None

        extraction = await async_extract_text_from_file(str(dest))
        if not extraction.success:
            raise HTTPException(422, f"Мәтінді шығару сәтсіз: {extraction.error}")
        text = extraction.text
        if len(text.strip()) < config.MIN_TEXT_LENGTH:
            raise HTTPException(422, "Мәтін тым қысқа")

        semaphore = _analysis_semaphore or asyncio.Semaphore(1)
        async with semaphore:
            metadata_dict = await analyze_document_async(
                text, original_name, extraction.metadata or {}, include_diagnostics=True
            )
        metadata_dict["file_hash"] = file_hash
        metadata_dict["file_size"] = total_bytes
        metadata = validate_metadata_dict(metadata_dict)
        payload = metadata_to_dict(metadata, by_alias=True)
        embedding = metadata.embedding

        try:
            pub = await asyncio.to_thread(
                save_publication,
                filename=original_name, metadata=payload, original_text=text,
                embedding=list(embedding) if embedding else None,
                owner_id=user.id,                       # ← ИЕСІ
            )
            server_id = pub.id
        except DuplicatePublicationError:
            existing = await asyncio.to_thread(
                get_publication_by_filename, original_name, False, user.id
            )
            if not replace or existing is None:
                raise HTTPException(
                    409,
                    f"'{original_name}' бұрыннан бар (ID {existing.id if existing else '?'}). "
                    f"?replace=true қолданыңыз.",
                )
            await asyncio.to_thread(
                update_publication, existing.id,
                {"metadata": payload,
                 "embedding": list(embedding) if embedding else None},
                user.id,
            )
            server_id = existing.id

        invalidate_embedding_cache()
        logger.info("✅ #%s жүктелді (owner=%s, %.2fс)",
                    server_id, user.id, time.perf_counter() - started)
        return UploadResponse(id=server_id, filename=stored_name, metadata=metadata)
    finally:
        await file.close()
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


# ============================================================================
# METADATA CRUD
# ============================================================================
@app.get("/metadata/{pub_id}")
async def get_meta(pub_id: int, user: Optional[User] = Depends(viewer)):
    pub = await asyncio.to_thread(get_publication, pub_id, False, _scope(user))
    if pub is None:
        raise PublicationNotFoundError(f"#{pub_id} табылмады")
    return _metadata_response(_safe_parse_metadata(pub.metadata_json))


@app.get("/metadata/{pub_id}/raw", response_class=PlainTextResponse)
async def get_raw(pub_id: int, user: Optional[User] = Depends(viewer)):
    pub = await asyncio.to_thread(get_publication, pub_id, False, _scope(user))
    if pub is None:
        raise PublicationNotFoundError(f"#{pub_id} табылмады")
    return PlainTextResponse(pub.original_text or "",
                             media_type="text/plain; charset=utf-8")


@app.patch("/metadata/{pub_id}")
async def patch_metadata(
    pub_id: int, updates: Dict[str, Any] = Body(...),
    user: User = Depends(current_user),
):
    if not updates:
        raise HTTPException(400, "Бос жаңарту денесі")
    pub = await asyncio.to_thread(update_publication, pub_id, updates, user.id)
    invalidate_embedding_cache()
    clear_cache()
    return _metadata_response(_safe_parse_metadata(pub.metadata_json))


@app.delete("/metadata/{pub_id}", response_model=DeleteResponse)
async def delete_meta(
    pub_id: int, hard: bool = Query(False), user: User = Depends(current_user)
):
    success = await asyncio.to_thread(delete_publication, pub_id, not hard, user.id)
    if not success:
        raise PublicationNotFoundError(f"#{pub_id} табылмады")
    invalidate_embedding_cache()
    clear_cache()
    return DeleteResponse(success=True, deleted=pub_id, hard=hard,
                          message="Публикация сәтті жойылды")


@app.post("/reanalyze/{pub_id}")
async def reanalyze(pub_id: int, user: User = Depends(current_user)):
    pub = await asyncio.to_thread(get_publication, pub_id, False, user.id)
    if pub is None:
        raise PublicationNotFoundError(f"#{pub_id} табылмады")
    if pub.owner_id != user.id:
        raise PublicationAccessError("Публичный жазбаны қайта талдауға болмайды")
    if not pub.original_text:
        raise HTTPException(400, "Бастапқы мәтін жоқ")

    semaphore = _analysis_semaphore or asyncio.Semaphore(1)
    async with semaphore:
        metadata_dict = await analyze_document_async(
            pub.original_text, filename=pub.filename,
            use_cache=False, include_diagnostics=True,
        )
    existing = _safe_parse_metadata(pub.metadata_json)
    for key in ("file_hash", "file_size"):
        if key in existing and key not in metadata_dict:
            metadata_dict[key] = existing[key]

    metadata = validate_metadata_dict(metadata_dict)
    payload = metadata_to_dict(metadata, by_alias=True)
    embedding = metadata.embedding
    await asyncio.to_thread(
        update_publication, pub_id,
        {"metadata": payload, "embedding": list(embedding) if embedding else None},
        user.id,
    )
    invalidate_embedding_cache()
    return JSONResponse(content=payload)


# ============================================================================
# EXPORT
# ============================================================================
_EXPORT_MEDIA = {
    "json": "application/json",
    "xml": "application/xml",
    "bibtex": "application/x-bibtex",
    "dublin_core": "application/xml",
    "ris": "application/x-research-info-systems",
}
_EXPORT_EXT = {
    "json": "json", "xml": "xml", "bibtex": "bib",
    "dublin_core": "xml", "ris": "ris",
}


@app.get("/metadata/{pub_id}/export")
async def export_meta(
    pub_id: int,
    format: str = Query("json"),
    download: bool = Query(False),
    user: Optional[User] = Depends(viewer),
):
    normalized = normalize_export_format(format)
    if normalized not in _EXPORT_MEDIA:
        raise HTTPException(400, f"Белгісіз формат: '{format}'")
    pub = await asyncio.to_thread(get_publication, pub_id, False, _scope(user))
    if pub is None:
        raise PublicationNotFoundError(f"#{pub_id} табылмады")
    payload = metadata_to_dict(
        validate_metadata_dict(_safe_parse_metadata(pub.metadata_json)), by_alias=True
    )
    try:
        rendered = export_metadata(payload, normalized)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    headers: Dict[str, str] = {}
    if download:
        stem = _safe_filename(Path(pub.filename).stem)[:60] or f"publication_{pub_id}"
        headers["Content-Disposition"] = \
            f'attachment; filename="{stem}.{_EXPORT_EXT[normalized]}"'
    return Response(rendered,
                    media_type=f"{_EXPORT_MEDIA[normalized]}; charset=utf-8",
                    headers=headers)



# ============================================================================
# ІЗДЕУ
# ============================================================================
@app.post("/search", response_model=SearchResponse)
async def search_semantic(
    request: SearchRequest, user: Optional[User] = Depends(viewer)
):
    query = request.query.strip()
    if len(query) < config.MIN_SEARCH_QUERY_LENGTH:
        raise HTTPException(400, "Сұраныс тым қысқа")
    scope = _scope(user)
    embedding_result = await asyncio.to_thread(get_query_embedding, query)
    if not embedding_result.value:
        rows = await asyncio.to_thread(
            search_publications_text, query, request.limit, 0, scope
        )
        return SearchResponse(results=[
            SearchResult(serverId=int(r["id"]), id=int(r["id"]),
                         similarity=0.0, title=r.get("title"))
            for r in rows[: request.limit]
        ])
    matches = await asyncio.to_thread(
        semantic_search, embedding_result.value,
        request.limit, request.threshold, scope
    )
    return SearchResponse(results=[
        SearchResult(serverId=int(m["serverId"]),
                     id=int(m.get("id") or m["serverId"]),
                     similarity=float(m["similarity"]), title=m.get("title"))
        for m in matches
    ])


@app.get("/search", response_model=List[PublicationListItemOut])
async def search_text(
    q: str = Query(..., min_length=2, max_length=200),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: Optional[User] = Depends(viewer),
):
    return await asyncio.to_thread(
        search_publications_text, q, limit, offset, _scope(user)
    )


# ============================================================================
# ТІЗІМ
# ============================================================================
@app.get("/publications", response_model=List[PublicationListItemOut])
async def publications_list(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=1000),
    q: Optional[str] = Query(None, min_length=2, max_length=200),
    include_deleted: bool = Query(False),
    order_by: str = Query("created_at", pattern="^(created_at|updated_at|id|title)$"),
    order_desc: bool = Query(True),
    user: Optional[User] = Depends(viewer),
):
    scope = _scope(user)
    if q:
        return await asyncio.to_thread(search_publications_text, q, limit, offset, scope)
    return await asyncio.to_thread(
        list_publications, offset, limit, include_deleted, order_by, order_desc, scope
    )


@app.get("/publications/count")
async def publications_count(
    include_deleted: bool = Query(False), user: Optional[User] = Depends(viewer)
):
    total = await asyncio.to_thread(count_publications, include_deleted, _scope(user))
    return {"count": total, "include_deleted": include_deleted}


# ============================================================================
# КЕРІ БАЙЛАНЫС
# ============================================================================
@app.post("/feedback", response_model=FeedbackResponse)
async def submit_feedback(
    request: FeedbackRequest, user: User = Depends(current_user)
):
    pub = await asyncio.to_thread(get_publication, request.publication_id, False, user.id)
    if pub is None:
        raise PublicationNotFoundError(f"#{request.publication_id} табылмады")

    metadata = _safe_parse_metadata(pub.metadata_json)
    classification = metadata.get("classification") or {}
    original_label = classification.get("label")

    feedback = await asyncio.to_thread(
        save_feedback, request.publication_id, original_label,
        request.corrected_label,
        (pub.original_text or "")[: config.MAX_TEXT_SNIPPET_LENGTH],
        user.id,
    )

    classification["label"] = request.corrected_label
    classification["user_corrected"] = True
    classification["confidence"] = 1.0
    classification["model_used"] = "none"
    metadata["classification"] = classification

    # Публичный жазба болса — түзету тек feedback-те қалады, жазба өзгермейді
    if pub.owner_id == user.id:
        await asyncio.to_thread(
            update_publication, request.publication_id, {"metadata": metadata}, user.id
        )
    clear_cache()
    return FeedbackResponse(success=True, feedback_id=feedback.id,
                            message="Кері байланыс сақталды")


@app.get("/feedback")
async def list_feedback(
    limit: int = Query(1000, ge=1, le=10000),
    user: User = Depends(current_user),
):
    rows = await asyncio.to_thread(get_all_feedback, limit, user.id)
    distribution = await asyncio.to_thread(count_feedback, user.id)
    return {"feedback": rows, "count": len(rows), "by_label": distribution}


# ============================================================================
# ОҚЫТУ
# ============================================================================
class TrainAcceptedResponse(BaseModel):
    success: bool
    job_id: str
    status: str
    samples: int = 0
    metrics: Optional[Dict[str, Any]] = None
    message: str


class TrainJobStatusResponse(BaseModel):
    job_id: str
    status: str
    samples: int = 0
    epochs: int = 2
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    message: str = ""
    metrics: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


@app.post("/train", response_model=TrainAcceptedResponse, status_code=202)
async def train_model_endpoint(
    request: TrainRequest, user: User = Depends(current_user)
):
    if not config.TRAINER_SCRIPT.exists():
        raise HTTPException(503, f"Trainer скрипті жоқ: {config.TRAINER_SCRIPT}")
    job = training_manager.submit(
        epochs=min(request.epochs, config.MAX_TRAINING_EPOCHS),
        use_feedback=request.use_feedback,
        additional_csv=request.additional_csv,
    )
    return TrainAcceptedResponse(
        success=True, job_id=job.job_id, status=job.status,
        message=f"Оқыту іске қосылды. Статус: /train/status/{job.job_id}",
    )


@app.get("/train/status/{job_id}", response_model=TrainJobStatusResponse)
async def train_status(job_id: str):
    job = training_manager.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' табылмады")
    return TrainJobStatusResponse(**job.to_dict())


@app.get("/train/status", response_model=TrainJobStatusResponse)
async def train_status_latest():
    job = training_manager.latest()
    if job is None:
        raise HTTPException(status_code=404, detail="Оқыту тапсырмалары жоқ")
    return TrainJobStatusResponse(**job.to_dict())


@app.get("/train/result/{job_id}", response_model=TrainResponse)
async def train_result(job_id: str):
    job = training_manager.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' табылмады")
    return TrainResponse(
        success=job.status == "completed",
        samples=job.samples,
        metrics=job.metrics,
        message=job.message or job.status,
    )


# ============================================================================
# СТАТИСТИКА
# ============================================================================
@app.get("/statistics", response_model=StatisticsResponse)
async def get_stats(user: Optional[User] = Depends(viewer)):
    stats = await asyncio.to_thread(get_statistics, _scope(user))
    return StatisticsResponse(**stats)


# ============================================================================
# ДЕНСАУЛЫҚ / МОДЕЛЬ КҮЙІ
# ============================================================================
@app.get("/health", response_model=HealthResponse)
async def health():
    database = await asyncio.to_thread(db_health)
    status = nlp_models.status()
    model_flags = {
        "bert_classifier": bool(status["bert_classifier"]["loaded"]),
        "keybert": bool(status["keybert"]["loaded"]),
        "spacy_ner": bool(status["spacy"]["loaded"]),
        "embedder": bool(status["embedder"]["loaded"]),
        "fallback_tfidf": bool(status["fallback_tfidf"]["loaded"]),
        "database": bool(database.get("ok", False)),
    }
    healthy = model_flags["database"] and (
        model_flags["bert_classifier"] or model_flags["fallback_tfidf"]
    )
    return HealthResponse(
        status="ok" if healthy else "degraded",
        version=APP_VERSION,
        models=model_flags,
    )


@app.get("/health/detailed")
async def health_detailed():
    database = await asyncio.to_thread(db_health)
    return {
        "version": APP_VERSION,
        "ml_version": ML_VERSION,
        "database": database,
        "nlp": nlp_status(),
        "extractor": get_capabilities(),
        "training_active": training_manager.is_active,
        "uptime_checks": True,
    }


@app.get("/ml/status", response_model=MLStatusResponse)
async def ml_status():
    status = nlp_models.status()
    return MLStatusResponse(
        device=status.get("device"),
        bert_classifier=ModelStatus(**status["bert_classifier"]),
        keybert=ModelStatus(**status["keybert"]),
        spacy=ModelStatus(**status["spacy"]),
        embedder=ModelStatus(**status["embedder"]),
        fallback_tfidf=ModelStatus(**status["fallback_tfidf"]),
    )


@app.post("/ml/reload")
async def ml_reload():
    def _reload() -> Dict[str, Any]:
        nlp_models.reset()
        clear_cache()
        invalidate_embedding_cache()
        ensure_models()
        return nlp_models.status()

    status = await asyncio.to_thread(_reload)
    logger.info("🔄 Модельдер қайта жүктелді")
    return {
        "success": True,
        "message": "Модельдер қайта жүктелді",
        "bert_loaded": status["bert_classifier"]["loaded"],
        "embedder": status["embedder"]["model"],
    }


@app.get("/ml/classifier")
async def ml_classifier_info():
    return await asyncio.to_thread(available_classifiers)


@app.get("/ml/embedder")
async def ml_embedder_info():
    return await asyncio.to_thread(embedding_info)


@app.get("/cache/stats")
async def get_cache_stats():
    return cache_stats()


@app.post("/cache/clear")
async def clear_analysis_cache():
    cleared = await asyncio.to_thread(_clear_all_caches)
    return {"success": True, "message": "Кэш тазартылды", "cleared": cleared}


def _clear_all_caches() -> Dict[str, bool]:
    clear_cache()
    invalidate_embedding_cache()
    return {"analysis": True, "embeddings": True}


# ============================================================================
# ҚОРҒА КӨШІРМЕ
# ============================================================================
@app.post("/backup", response_model=BackupResponse)
async def create_backup(user: User = Depends(current_user)):
    path = await asyncio.to_thread(backup_database)
    return BackupResponse(success=True, backup_path=str(path),
                          message="Қорға көшірме жасалды")


# ============================================================================
# ТҮБІР
# ============================================================================
@app.get("/")
async def root():
    status = nlp_models.status()
    return {
        "name": APP_TITLE,
        "version": APP_VERSION,
        "ml_version": ML_VERSION,
        "docs": "/docs",
        "health": "/health",
        "device": status.get("device"),
        "languages": sorted(nlp_settings.SUPPORTED_LANGUAGES),
        "models": {
            "bert_classifier": status["bert_classifier"]["loaded"],
            "keybert": status["keybert"]["loaded"],
            "spacy_ner": status["spacy"]["loaded"],
            "embedder": status["embedder"]["loaded"],
            "fallback_tfidf": status["fallback_tfidf"]["loaded"],
        },
        "endpoints": {
            "upload": "POST /upload",
            "publications": "GET /publications",
            "metadata": "GET /metadata/{id}",
            "export": "GET /metadata/{id}/export?format=bibtex",
            "search": "POST /search",
            "feedback": "POST /feedback",
            "train": "POST /train",
            "train_status": "GET /train/status/{job_id}",
        },
    }


# ============================================================================
# ТІКЕЛЕЙ ІСКЕ ҚОСУ
# ============================================================================
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=os.getenv("HOST", "0.0.0.0"),
        port=_env_int("PORT", 8000),
        reload=_env_int("RELOAD", 0) == 1,
        log_level=os.getenv("LOG_LEVEL", "info").lower(),
    )