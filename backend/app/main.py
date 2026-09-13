from __future__ import annotations

import asyncio
import csv
import json
import logging
import os
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import (
    BackgroundTasks,
    Body,
    FastAPI,
    File,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from .database import (
    DatabaseError,
    PublicationNotFoundError,
    backup_database,
    delete_publication,
    dispose_engine,
    get_all_feedback,
    get_feedback_for_training,
    get_publication,
    get_statistics,
    init_db,
    list_publications,
    save_feedback,
    save_publication,
    search_publications_text,
    semantic_search,
    update_publication,
)
from .extractor import ExtractionResult, extract_text_from_file
from .nlp import (
    BERT_MODEL_DIR,
    analyze_document,
    ensure_models,
    export_as_bibtex,
    export_as_dublin_core,
    export_as_xml,
    get_embedding,
    models as nlp_models,
)
from .schemas import (
    FeedbackRequest,
    FeedbackResponse,
    HealthResponse,
    MLStatusResponse,
    ModelStatus,
    PublicationMetadata,
    SearchRequest,
    SearchResponse,
    SearchResult,
    StatisticsResponse,
    TrainRequest,
    TrainResponse,
    UploadResponse,
    metadata_to_dict,
    validate_metadata_dict,
)
from scripts.train_bert_classifier import train_model as bert_train_model

# ============================================================================
# ЛОГТАУ ЖӘНЕ КОНФИГУРАЦИЯ
# ============================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_DIR = BASE_DIR / "data" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
TRAINING_DIR = BASE_DIR / "data" / "training"
TRAINING_DIR.mkdir(parents=True, exist_ok=True)

APP_VERSION = "4.1.0"
APP_TITLE = "SciMeta Backend API"

class AppConfig:
    MAX_UPLOAD_SIZE_MB: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "100"))
    MIN_TEXT_LENGTH: int = 50
    MAX_TEXT_SNIPPET_LENGTH: int = 2000
    MIN_SEARCH_QUERY_LENGTH: int = 2
    MAX_SEARCH_LIMIT: int = 100
    DEFAULT_SEARCH_LIMIT: int = 50
    MAX_LIST_LIMIT: int = 1000
    DEFAULT_LIST_LIMIT: int = 50
    MIN_TRAINING_SAMPLES: int = 10
    MAX_TRAINING_EPOCHS: int = 10
    DEFAULT_TRAINING_EPOCHS: int = 2
    ALLOWED_ORIGINS: List[str] = os.getenv(
        "CORS_ORIGINS", "http://localhost:3000,http://localhost:5173"
    ).split(",")
    SUPPORTED_EXTENSIONS: frozenset = frozenset(
        {"pdf", "docx", "doc", "txt", "text", "md", "rst"}
    )
    EXPORT_FORMATS: frozenset = frozenset({"json", "xml", "bibtex", "dublin"})

config = AppConfig()

# ============================================================================
# ГЛОБАЛЬНОЕ СОСТОЯНИЕ
# ============================================================================
is_training_active: bool = False

# ============================================================================
# LIFESPAN
# ============================================================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("=" * 60)
    logger.info(f"🚀 {APP_TITLE} v{APP_VERSION} іске қосылуда")
    logger.info("=" * 60)
    start_time = time.time()

    try:
        await asyncio.to_thread(init_db)
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        TRAINING_DIR.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(ensure_models)

        duration = time.time() - start_time
        logger.info(f"✅ Іске қосу аяқталды ({duration:.2f}сек)")
        logger.info("🌐 API қолжетімді: http://0.0.0.0:8000")
        logger.info("📚 Swagger UI: http://0.0.0.0:8000/docs")
        logger.info("=" * 60)
    except Exception as e:
        logger.error(f"❌ Іске қосу сәтсіз: {e}", exc_info=True)
        raise

    yield

    logger.info("=" * 60)
    logger.info("👋 Сервер тоқтатылуда (graceful shutdown)...")
    logger.info("=" * 60)
    try:
        await asyncio.to_thread(dispose_engine)
        logger.info("✅ Ресурстар тазартылды")
    except Exception as e:
        logger.warning(f"⚠️ Ресурстарды тазалау сәтсіз: {e}")

# ============================================================================
# FASTAPI ҚОСЫМШАСЫ
# ============================================================================
app = FastAPI(
    title=APP_TITLE,
    version=APP_VERSION,
    description="Ғылыми жарияланымдарды автоматты мета-белгілеу API",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-Requested-With"],
)

@app.middleware("http")
async def add_timing_header(request: Request, call_next):
    start = time.time()
    response = await call_next(request)
    response.headers["X-Process-Time"] = f"{time.time() - start:.3f}"
    return response

# ============================================================================
# ҚАТЕЛЕРДІ ӨҢДЕУШІЛЕР
# ============================================================================
@app.exception_handler(PublicationNotFoundError)
async def publication_not_found_handler(request: Request, exc: PublicationNotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc), "error_code": "PUBLICATION_NOT_FOUND"})

@app.exception_handler(DatabaseError)
async def database_error_handler(request: Request, exc: DatabaseError):
    logger.error(f"Дерекқор қатесі: {exc}")
    return JSONResponse(status_code=500, content={"detail": f"Дерекқор қатесі: {str(exc)}", "error_code": "DATABASE_ERROR"})

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": exc.errors(), "body": str(exc.body) if hasattr(exc, "body") else None, "error_code": "VALIDATION_ERROR"})

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Өңделмеген ерекшелік: {exc}", exc_info=True)
    return JSONResponse(status_code=500, content={"detail": "Ішкі сервер қатесі", "error_code": "INTERNAL_SERVER_ERROR"})

# ============================================================================
# УТИЛИТАЛАР
# ============================================================================
def _safe_parse_metadata(metadata_json: Optional[str]) -> Dict[str, Any]:
    if not metadata_json:
        return {}
    try:
        return json.loads(metadata_json)
    except (json.JSONDecodeError, TypeError):
        logger.warning("⚠️ metadata_json парсингі сәтсіз, бос dict қайтарылды")
        return {}

def _validate_csv_path(csv_path: Path) -> bool:
    try:
        resolved = csv_path.resolve()
        return str(resolved).startswith(str(TRAINING_DIR.resolve())) and resolved.exists() and resolved.is_file()
    except (OSError, ValueError) as e:
        logger.warning(f"⚠️ CSV жолы жарамсыз: {e}")
        return False

# ============================================================================
# UPLOAD
# ============================================================================
@app.post("/upload", response_model=UploadResponse, status_code=201)
async def upload(file: UploadFile = File(...)):
    start_time = time.time()
    filename = file.filename or "unknown"
    ext = Path(filename).suffix.lower().lstrip(".")
    if ext not in config.SUPPORTED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Қолдау көрсетілмейтін файл түрі: {ext}")

    file_id = os.urandom(6).hex()
    saved_name = f"{file_id}_{filename}"
    dest = UPLOAD_DIR / saved_name
    max_size = config.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    bytes_written = 0
    try:
        with dest.open("wb") as buffer:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                bytes_written += len(chunk)
                if bytes_written > max_size:
                    dest.unlink(missing_ok=True)
                    raise HTTPException(status_code=413, detail=f"Файл тым үлкен: максимум {config.MAX_UPLOAD_SIZE_MB}MB")
                await asyncio.to_thread(buffer.write, chunk)
    finally:
        await file.close()

    extraction_result: ExtractionResult = await asyncio.to_thread(extract_text_from_file, str(dest))
    if not extraction_result.success:
        raise HTTPException(status_code=422, detail=f"Мәтінді шығару сәтсіз: {extraction_result.error}")
    text = extraction_result.text
    if len(text.strip()) < config.MIN_TEXT_LENGTH:
        raise HTTPException(status_code=422, detail="Мәтін тым қысқа")

    metadata_dict = await asyncio.to_thread(analyze_document, text, filename, extraction_result.metadata or {})
    metadata = validate_metadata_dict(metadata_dict)
    embedding = metadata.embedding
    pub = await asyncio.to_thread(
        save_publication,
        filename=saved_name,
        metadata=metadata_to_dict(metadata, by_alias=True),
        original_text=text,
        embedding=list(embedding) if embedding else None,
    )
    logger.info(f"✅ Жүктеу аяқталды: #{pub.id} ({time.time() - start_time:.2f}сек)")
    return UploadResponse(id=pub.id, filename=saved_name, metadata=metadata)

# ============================================================================
# METADATA CRUD
# ============================================================================
@app.get("/metadata/{pub_id}")
async def get_meta(pub_id: int):
    pub = await asyncio.to_thread(get_publication, pub_id)
    if pub is None:
        raise PublicationNotFoundError(f"#{pub_id} табылмады")
    return JSONResponse(content=_safe_parse_metadata(pub.metadata_json))

@app.get("/metadata/{pub_id}/raw")
async def get_raw(pub_id: int):
    pub = await asyncio.to_thread(get_publication, pub_id)
    if pub is None:
        raise PublicationNotFoundError(f"#{pub_id} табылмады")
    return PlainTextResponse(content=pub.original_text or "", media_type="text/plain")

@app.patch("/metadata/{pub_id}")
async def patch_metadata(pub_id: int, updates: dict = Body(...)):
    pub = await asyncio.to_thread(update_publication, pub_id, updates)
    if pub is None:
        raise PublicationNotFoundError(f"#{pub_id} табылмады")
    return JSONResponse(content=_safe_parse_metadata(pub.metadata_json))

@app.delete("/metadata/{pub_id}")
async def delete_meta(pub_id: int, hard: bool = Query(False)):
    success = await asyncio.to_thread(delete_publication, pub_id, soft=not hard)
    if not success:
        raise PublicationNotFoundError(f"#{pub_id} табылмады")
    return {"success": True, "deleted": pub_id, "hard": hard, "message": "Публикация сәтті жойылды"}

@app.post("/reanalyze/{pub_id}")
async def reanalyze(pub_id: int):
    pub = await asyncio.to_thread(get_publication, pub_id)
    if pub is None:
        raise PublicationNotFoundError(f"#{pub_id} табылмады")
    if not pub.original_text:
        raise HTTPException(status_code=400, detail="Бастапқы мәтін жоқ")
    logger.info(f"🔄 #{pub_id} қайта талдануда...")
    metadata_dict = await asyncio.to_thread(analyze_document, pub.original_text, filename=pub.filename)
    metadata = validate_metadata_dict(metadata_dict)
    embedding = metadata.embedding
    await asyncio.to_thread(update_publication, pub_id, {
        "metadata": metadata_to_dict(metadata, by_alias=True),
        "embedding": list(embedding) if embedding else None,
    })
    logger.info(f"✅ #{pub_id} қайта талдау аяқталды")
    return JSONResponse(content=metadata_to_dict(metadata, by_alias=True))

# ============================================================================
# EXPORT
# ============================================================================
@app.get("/metadata/{pub_id}/export")
async def export_meta(pub_id: int, format: str = Query("json", regex="^(json|xml|bibtex|dublin)$")):
    pub = await asyncio.to_thread(get_publication, pub_id)
    if pub is None:
        raise PublicationNotFoundError(f"#{pub_id} табылмады")
    md = _safe_parse_metadata(pub.metadata_json)
    if format == "json":
        return JSONResponse(content=md)
    elif format == "xml":
        return PlainTextResponse(export_as_xml(md), media_type="application/xml")
    elif format == "bibtex":
        return PlainTextResponse(export_as_bibtex(md))
    elif format == "dublin":
        return PlainTextResponse(export_as_dublin_core(md), media_type="application/xml")
    raise HTTPException(400, detail="Белгісіз формат")

# ============================================================================
# SEARCH
# ============================================================================
@app.post("/search", response_model=SearchResponse)
async def semantic_search_endpoint(request: SearchRequest):
    if len(request.query.strip()) < config.MIN_SEARCH_QUERY_LENGTH:
        raise HTTPException(status_code=400, detail="Сұраныс тым қысқа")
    embedding_result = await asyncio.to_thread(get_embedding, request.query)
    query_embedding = embedding_result.value
    if not query_embedding:
        results = await asyncio.to_thread(search_publications_text, request.query, limit=request.limit)
        return SearchResponse(results=[SearchResult(serverId=r.id, similarity=0.5, title=r.title) for r in results[:request.limit]])
    matches = await asyncio.to_thread(semantic_search, query_embedding, limit=request.limit)
    return SearchResponse(results=[SearchResult(serverId=m["serverId"], similarity=m["similarity"], title=m.get("title")) for m in matches])

@app.get("/search")
async def search_text(q: str = Query(..., min_length=2), limit: int = Query(50, ge=1, le=100)):
    results = await asyncio.to_thread(search_publications_text, q, limit=limit)
    return JSONResponse(content=results)

# ============================================================================
# LIST
# ============================================================================
@app.get("/publications")
async def publications_list(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=1000), q: Optional[str] = Query(None, min_length=2)):
    if q:
        results = await asyncio.to_thread(search_publications_text, q, limit=limit)
        return JSONResponse(content=results)
    results = await asyncio.to_thread(list_publications, offset=offset, limit=limit)
    return JSONResponse(content=results)

# ============================================================================
# FEEDBACK & TRAINING
# ============================================================================
@app.post("/feedback", response_model=FeedbackResponse)
async def submit_feedback(req: FeedbackRequest):
    pub = await asyncio.to_thread(get_publication, req.publication_id)
    if pub is None:
        raise PublicationNotFoundError(f"#{req.publication_id} табылмады")
    md = _safe_parse_metadata(pub.metadata_json)
    original_label = (md.get("classification") or {}).get("label")
    text_snippet = (pub.original_text or "")[: config.MAX_TEXT_SNIPPET_LENGTH]
    fb = await asyncio.to_thread(save_feedback, publication_id=req.publication_id, original_label=original_label,
                                 corrected_label=req.corrected_label, text_snippet=text_snippet)
    md["classification"] = md.get("classification") or {}
    md["classification"]["label"] = req.corrected_label
    md["classification"]["user_corrected"] = True
    await asyncio.to_thread(update_publication, req.publication_id, {"metadata": md})
    logger.info(f"💬 Кері байланыс сақталды: {original_label} → {req.corrected_label}")
    return FeedbackResponse(success=True, feedback_id=fb.id, message="Кері байланыс сақталды")

@app.get("/feedback")
async def list_feedback():
    feedback = await asyncio.to_thread(get_all_feedback)
    return {"feedback": feedback, "count": len(feedback)}

def _run_training_job(request: TrainRequest, result_holder: Dict[str, Any]):
    global is_training_active
    is_training_active = True
    temp_csv = None
    try:
        logger.info("🎓 Оқыту тапсырмасы басталды")
        feedback_data = get_feedback_for_training() if request.use_feedback else []
        if request.additional_csv:
            csv_path = Path(request.additional_csv)
            if _validate_csv_path(csv_path):
                with csv_path.open("r", encoding="utf-8") as f:
                    for row in csv.DictReader(f):
                        if row.get("text") and row.get("label"):
                            feedback_data.append({"text": row["text"], "label": row["label"]})
        if len(feedback_data) < config.MIN_TRAINING_SAMPLES:
            result_holder["success"] = False
            result_holder["message"] = f"Деректер жеткіліксіз: {len(feedback_data)}"
            return

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        temp_csv = TRAINING_DIR / f"training_{timestamp}.csv"
        with temp_csv.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["text", "label"])
            writer.writeheader()
            writer.writerows(feedback_data)

        bert_train_model(
            data_path=str(temp_csv),
            output_dir=str(BERT_MODEL_DIR),
            epochs=request.epochs,
            continue_training=BERT_MODEL_DIR.exists() and (BERT_MODEL_DIR / "config.json").exists(),
        )
        nlp_models._bert_classifier = None
        ensure_models()
        metrics_path = BERT_MODEL_DIR / "metrics.json"
        metrics = None
        if metrics_path.exists():
            with metrics_path.open() as f:
                metrics = json.load(f)
        result_holder["success"] = True
        result_holder["samples"] = len(feedback_data)
        result_holder["metrics"] = metrics
        result_holder["message"] = "Оқыту аяқталды"
    except Exception as e:
        logger.error(f"❌ Оқыту сәтсіз: {e}", exc_info=True)
        result_holder["success"] = False
        result_holder["message"] = f"Оқыту қатесі: {str(e)}"
    finally:
        is_training_active = False
        if temp_csv and temp_csv.exists():
            temp_csv.unlink(missing_ok=True)
        logger.info("✅ Оқыту тапсырмасы аяқталды")

@app.post("/train", response_model=TrainResponse)
async def train_model(request: TrainRequest, background_tasks: BackgroundTasks):
    if is_training_active:
        raise HTTPException(status_code=423, detail="Модель қазіргі уақытта оқытылуда")
    result_holder: Dict[str, Any] = {}
    background_tasks.add_task(_run_training_job, request, result_holder)
    return TrainResponse(success=True, samples=0, metrics=None, message="Оқыту тапсырмасы фондық режимде іске қосылды")

# ============================================================================
# STATISTICS
# ============================================================================
@app.get("/statistics", response_model=StatisticsResponse)
async def get_stats():
    stats = await asyncio.to_thread(get_statistics)
    return StatisticsResponse(**stats)

# ============================================================================
# HEALTH & STATUS
# ============================================================================
@app.get("/health", response_model=HealthResponse)
async def health():
    return HealthResponse(status="ok", version=APP_VERSION, models={
        "bert_classifier": nlp_models.bert_classifier is not None,
        "keybert": nlp_models.keybert is not None,
        "spacy_ner": nlp_models.nlp is not None,
        "embedder": nlp_models.embedder is not None,
    })

@app.get("/ml/status", response_model=MLStatusResponse)
async def ml_status():
    return MLStatusResponse(
        bert_classifier=ModelStatus(loaded=nlp_models.bert_classifier is not None, model_path=str(BERT_MODEL_DIR), exists=BERT_MODEL_DIR.exists()),
        keybert=ModelStatus(loaded=nlp_models.keybert is not None),
        spacy=ModelStatus(loaded=nlp_models.nlp is not None),
        embedder=ModelStatus(loaded=nlp_models.embedder is not None, model="all-MiniLM-L6-v2"),
        fallback_tfidf=ModelStatus(loaded=bool(nlp_models._tfidf_vec and nlp_models._tfidf_clf)),
    )

@app.post("/backup")
async def create_backup():
    backup_path = await asyncio.to_thread(backup_database)
    return {"success": True, "backup_path": str(backup_path)}

@app.get("/")
async def root():
    return {
        "name": APP_TITLE, "version": APP_VERSION,
        "docs": "/docs", "health": "/health",
        "models": {
            "bert_classifier": nlp_models.bert_classifier is not None,
            "keybert": nlp_models.keybert is not None,
            "spacy_ner": nlp_models.nlp is not None,
            "embedder": nlp_models.embedder is not None,
        },
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)