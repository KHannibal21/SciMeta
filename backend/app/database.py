from __future__ import annotations

import json
import logging
import time
import shutil
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from functools import wraps
from pathlib import Path
from typing import (
    Any,
    Callable,
    Dict,
    Generator,
    List,
    Optional,
    Tuple,
    TypedDict,
    TypeVar,
)

import numpy as np
from sqlalchemy import event, Index, delete as sa_delete
from sqlalchemy.exc import (
    IntegrityError,
    OperationalError,
    SQLAlchemyError,
)
from sqlmodel import (
    Field,
    Session,
    SQLModel,
    create_engine,
    func,
    select,
    text,
)

# ============================================================================
# ЛОГТАУ
# ============================================================================
logger = logging.getLogger(__name__)

# ============================================================================
# КОНФИГУРАЦИЯ
# ============================================================================
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_FILE = DATA_DIR / "db.sqlite"
BACKUP_DIR = DATA_DIR / "backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = f"sqlite:///{DB_FILE}"

engine = create_engine(
    DATABASE_URL,
    echo=False,
    connect_args={
        "check_same_thread": False,
        "timeout": 30,
    },
    pool_pre_ping=True,
)

# ============================================================================
# ТИПТЕР
# ============================================================================
class PublicationListItem(TypedDict, total=False):
    id: int
    serverId: int
    filename: str
    title: Optional[str]
    metadata: Dict[str, Any]
    createdAt: str
    updatedAt: str
    deleted: bool

class FeedbackItem(TypedDict, total=False):
    id: int
    publication_id: int
    original_label: Optional[str]
    corrected_label: str
    text_snippet: Optional[str]
    created_at: str

class TrainingSample(TypedDict):
    text: str
    label: str

class StatisticsData(TypedDict):
    total_publications: int
    with_embeddings: int
    feedback_count: int
    recent_30d: int
    avg_per_day: float

# ============================================================================
# ЕРЕКШЕЛІКТЕР
# ============================================================================
class DatabaseError(Exception):
    pass

class PublicationNotFoundError(DatabaseError):
    pass

class DuplicatePublicationError(DatabaseError):
    pass

class DatabaseIntegrityError(DatabaseError):
    pass

# ============================================================================
# ДЕРЕКТЕР МОДЕЛДЕРІ
# ============================================================================
class Publication(SQLModel, table=True):
    __tablename__ = "publications"
    __table_args__ = (
        Index("ix_publications_deleted_at", "deleted_at"),
        Index("ix_publications_created_at", "created_at"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    filename: str = Field(..., index=True, max_length=500)
    title: Optional[str] = Field(default=None, index=True, max_length=1000)
    authors: Optional[str] = Field(default=None, description="JSON массив түрінде сақталады")
    metadata_json: Optional[str] = Field(default=None)
    embedding_json: Optional[str] = Field(default=None)
    original_text: Optional[str] = Field(default=None)

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    deleted_at: Optional[datetime] = Field(default=None, index=True)

class UserFeedback(SQLModel, table=True):
    __tablename__ = "user_feedback"
    __table_args__ = (
        Index("ix_user_feedback_created_at", "created_at"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    publication_id: int = Field(foreign_key="publications.id", index=True)
    original_label: Optional[str] = Field(default=None, max_length=200)
    corrected_label: str = Field(..., index=True, max_length=200)
    text_snippet: Optional[str] = Field(default=None, max_length=5000)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)

class SchemaVersion(SQLModel, table=True):
    __tablename__ = "schema_version"

    id: Optional[int] = Field(default=None, primary_key=True)
    version: int = Field(unique=True)
    applied_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    description: Optional[str] = Field(default=None, max_length=500)

# ============================================================================
# УТИЛИТАЛАР
# ============================================================================
def _utcnow() -> datetime:
    return datetime.now(timezone.utc)

T = TypeVar("T")

def with_retry(
    max_attempts: int = 3,
    base_delay: float = 0.05,
    backoff_factor: float = 2.0,
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    def decorator(fn: Callable[..., T]) -> Callable[..., T]:
        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> T:
            last_error: Optional[Exception] = None
            delay = base_delay
            for attempt in range(1, max_attempts + 1):
                try:
                    return fn(*args, **kwargs)
                except OperationalError as e:
                    error_msg = str(e).lower()
                    is_retryable = any(
                        marker in error_msg
                        for marker in (
                            "database is locked",
                            "cannot start a transaction",
                        )
                    )
                    if not is_retryable or attempt >= max_attempts:
                        raise
                    last_error = e
                    logger.warning(
                        f"⚠️ SQLite transient қате (әрекет {attempt}/{max_attempts}): {e}. {delay:.2f}с кейін қайталау..."
                    )
                    time.sleep(delay)
                    delay *= backoff_factor
            raise DatabaseError(f"{max_attempts} әрекеттен кейін операция сәтсіз: {last_error}")
        return wrapper
    return decorator

def _safe_json_dumps(obj: Any, fallback: Optional[str] = None) -> Optional[str]:
    try:
        return json.dumps(obj, ensure_ascii=False, default=str)
    except (TypeError, ValueError) as e:
        logger.warning(f"⚠️ JSON сериализация сәтсіз: {e}. Fallback қолданылады.")
        return fallback

# ============================================================================
# ДЕРЕКТЕРҚОР ИНИЦИАЛИЗАЦИЯСЫ
# ============================================================================
def init_db() -> None:
    logger.info("🗄️ Дерекқор инициализациялануда...")
    try:
        SQLModel.metadata.create_all(engine)
        _configure_sqlite()
        _apply_migrations()
        logger.info("✅ Дерекқор сәтті инициализацияланды")
    except Exception as e:
        logger.error(f"❌ Дерекқор инициализациясы сәтсіз: {e}", exc_info=True)
        raise DatabaseError(f"Дерекқор инициализациясы сәтсіз: {e}") from e

def _configure_sqlite() -> None:
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection: Any, connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        pragmas = [
            ("journal_mode", "WAL"),
            ("synchronous", "NORMAL"),
            ("cache_size", "-100000"),
            ("foreign_keys", "ON"),
            ("temp_store", "MEMORY"),
            ("busy_timeout", "30000"),
        ]
        for name, value in pragmas:
            cursor.execute(f"PRAGMA {name}={value}")
        cursor.close()
    logger.info("⚙️ SQLite бапталды (WAL, NORMAL sync, 100MB cache, 30s timeout)")

def _apply_migrations() -> None:
    migrations: List[Tuple[int, str, Callable[[Session], None]]] = [
        (1, "Бастапқы схема", lambda s: None),
        (2, "Индекстер қосу", lambda s: None),
        (3, "UserFeedback.created_at индексі", lambda s: None),
        (4, "Timezone-aware datetime көшу", lambda s: None),
    ]
    with get_session() as session:
        current_version = session.exec(select(func.max(SchemaVersion.version))).first() or 0
        for version, description, migration_func in migrations:
            if version > current_version:
                try:
                    logger.info(f"🔄 {version}-миграция қолданылуда: {description}")
                    migration_func(session)
                    session.add(SchemaVersion(version=version, description=description))
                    logger.info(f"✅ {version}-миграция сәтті қолданылды")
                except Exception as e:
                    logger.error(f"❌ {version}-миграция сәтсіз: {e}")
                    raise DatabaseError(f"{version}-миграция сәтсіз: {e}") from e

# ============================================================================
# СЕССИЯ БАСҚАРУ
# ============================================================================
@contextmanager
def get_session() -> Generator[Session, None, None]:
    session = Session(engine, expire_on_commit=False)
    try:
        yield session
        session.commit()
    except Exception as e:
        session.rollback()
        logger.error(f"❌ Дерекқор қатесі (rollback жасалды): {e}")
        raise DatabaseError(f"Дерекқор операциясы сәтсіз: {e}") from e
    finally:
        session.close()

# ============================================================================
# CRUD: ПУБЛИКАЦИЯЛАР
# ============================================================================
@with_retry(max_attempts=3)
def save_publication(
    filename: str,
    metadata: Dict[str, Any],
    original_text: str = "",
    embedding: Optional[List[float]] = None,
) -> Publication:
    start_time = time.time()
    try:
        with get_session() as session:
            # Дубликатты тексеру
            existing = session.exec(
                select(Publication).where(
                    Publication.filename == filename,
                    Publication.deleted_at.is_(None)
                )
            ).first()
            if existing:
                raise DuplicatePublicationError(f"Файл '{filename}' бұрыннан бар (ID {existing.id})")

            embedding_json: Optional[str] = None
            if embedding:
                if len(embedding) > 2000:
                    logger.warning(f"⚠️ Эмбеддинг үлкен ({len(embedding)} өлшем), сақталмайды")
                else:
                    embedding_json = _safe_json_dumps(embedding)

            metadata_json = _safe_json_dumps(metadata)

            pub = Publication(
                filename=filename,
                title=metadata.get("title"),
                authors=_safe_json_dumps(metadata.get("authors", []), fallback="[]"),
                metadata_json=metadata_json,
                embedding_json=embedding_json,
                original_text=original_text,
            )
            session.add(pub)
            session.flush()
            session.refresh(pub)
            session.expunge(pub)

            duration = time.time() - start_time
            logger.info(f"✅ #{pub.id} публикация сақталды ({duration:.3f}сек): {(pub.title or '')[:50]}")
            return pub
    except DuplicatePublicationError:
        raise
    except IntegrityError as e:
        logger.error(f"❌ Публикация қайталанбасы: {e}")
        raise DuplicatePublicationError(f"Публикация бұрыннан бар: {e}") from e
    except SQLAlchemyError as e:
        logger.error(f"❌ Дерекқор қатесі: {e}")
        raise DatabaseError(f"Публикацияны сақтау сәтсіз: {e}") from e

@with_retry(max_attempts=2)
def get_publication(pub_id: int, include_deleted: bool = False) -> Optional[Publication]:
    with Session(engine) as session:
        query = select(Publication).where(Publication.id == pub_id)
        if not include_deleted:
            query = query.where(Publication.deleted_at.is_(None))
        pub = session.exec(query).first()
        if pub is not None:
            session.expunge(pub)
        return pub

@with_retry(max_attempts=3)
def update_publication(pub_id: int, updates: Dict[str, Any]) -> Optional[Publication]:
    start_time = time.time()
    METADATA_KEYS = (
        "title", "authors", "abstract", "keywords", "year", "doi",
        "classification", "entities", "summary", "domain", "status",
    )
    try:
        with get_session() as session:
            pub = session.get(Publication, pub_id)
            if not pub or pub.deleted_at:
                raise PublicationNotFoundError(f"#{pub_id} публикация табылмады")

            try:
                md: Dict[str, Any] = json.loads(pub.metadata_json) if pub.metadata_json else {}
            except (json.JSONDecodeError, TypeError):
                md = {}

            if "metadata" in updates and isinstance(updates["metadata"], dict):
                md.update(updates["metadata"])
            else:
                for key in METADATA_KEYS:
                    if key in updates:
                        md[key] = updates[key]

            pub.metadata_json = _safe_json_dumps(md)
            pub.title = md.get("title")
            pub.authors = _safe_json_dumps(md.get("authors", []), fallback="[]")

            if "embedding" in updates and updates["embedding"]:
                emb = updates["embedding"]
                if isinstance(emb, list) and len(emb) <= 2000:
                    pub.embedding_json = _safe_json_dumps(emb)

            pub.updated_at = _utcnow()
            session.add(pub)
            session.flush()
            session.refresh(pub)
            session.expunge(pub)

            duration = time.time() - start_time
            logger.info(f"✅ #{pub_id} публикация жаңартылды ({duration:.3f}сек)")
            return pub
    except PublicationNotFoundError:
        raise
    except SQLAlchemyError as e:
        logger.error(f"❌ Дерекқор қатесі: {e}")
        raise DatabaseError(f"Публикацияны жаңарту сәтсіз: {e}") from e

@with_retry(max_attempts=2)
def delete_publication(pub_id: int, soft: bool = True) -> bool:
    try:
        with get_session() as session:
            pub = session.get(Publication, pub_id)
            if not pub:
                return False
            if soft:
                pub.deleted_at = _utcnow()
                session.add(pub)
                logger.info(f"🗑️ #{pub_id} публикация жұмсақ жойылды")
            else:
                session.exec(sa_delete(UserFeedback).where(UserFeedback.publication_id == pub_id))
                session.delete(pub)
                logger.info(f"🗑️ #{pub_id} публикация толық жойылды")
            return True
    except SQLAlchemyError as e:
        logger.error(f"❌ Дерекқор қатесі: {e}")
        raise DatabaseError(f"Публикацияны жою сәтсіз: {e}") from e

def list_publications(
    offset: int = 0,
    limit: int = 50,
    include_deleted: bool = False,
    order_by: str = "created_at",
    order_desc: bool = True,
) -> List[PublicationListItem]:
    limit = max(1, min(limit, 1000))
    offset = max(0, offset)
    with Session(engine) as session:
        query = select(Publication)
        if not include_deleted:
            query = query.where(Publication.deleted_at.is_(None))
        allowed_order_columns = {
            "created_at": Publication.created_at,
            "updated_at": Publication.updated_at,
            "id": Publication.id,
            "title": Publication.title,
        }
        order_column = allowed_order_columns.get(order_by, Publication.created_at)
        if order_desc:
            query = query.order_by(order_column.desc())
        else:
            query = query.order_by(order_column.asc())
        query = query.offset(offset).limit(limit)
        results = session.exec(query).all()

        out: List[PublicationListItem] = []
        for pub in results:
            try:
                md: Dict[str, Any] = json.loads(pub.metadata_json) if pub.metadata_json else {}
            except (json.JSONDecodeError, TypeError):
                md = {}
            created_iso = pub.created_at.isoformat() if pub.created_at else ""
            updated_iso = pub.updated_at.isoformat() if pub.updated_at else ""
            item: PublicationListItem = {
                "id": pub.id,
                "serverId": pub.id,
                "filename": pub.filename,
                "title": pub.title,
                "metadata": md,
                "createdAt": created_iso,
                "updatedAt": updated_iso,
                "deleted": pub.deleted_at is not None,
            }
            out.append(item)
        return out

def count_publications(include_deleted: bool = False) -> int:
    with Session(engine) as session:
        query = select(func.count(Publication.id))
        if not include_deleted:
            query = query.where(Publication.deleted_at.is_(None))
        result = session.exec(query).first()
        return result or 0

# ============================================================================
# ІЗДЕУ
# ============================================================================
def search_publications_text(query: str, limit: int = 50, offset: int = 0) -> List[PublicationListItem]:
    start_time = time.time()
    if not query or not query.strip():
        return []
    query_clean = query.strip()[:200]
    like_pattern = f"%{query_clean}%"
    limit = max(1, min(limit, 200))
    offset = max(0, offset)

    with Session(engine) as session:
        search_query = (
            select(Publication)
            .where(
                Publication.deleted_at.is_(None)
                & (
                    Publication.title.like(like_pattern)
                    | Publication.authors.like(like_pattern)
                    | Publication.metadata_json.like(like_pattern)
                )
            )
            .offset(offset)
            .limit(limit)
        )
        results = session.exec(search_query).all()

        out: List[PublicationListItem] = []
        for pub in results:
            try:
                md: Dict[str, Any] = json.loads(pub.metadata_json) if pub.metadata_json else {}
            except (json.JSONDecodeError, TypeError):
                md = {}
            created_iso = pub.created_at.isoformat() if pub.created_at else ""
            item: PublicationListItem = {
                "id": pub.id,
                "serverId": pub.id,
                "filename": pub.filename,
                "title": pub.title,
                "metadata": md,
                "createdAt": created_iso,
                "updatedAt": "",
                "deleted": False,
            }
            out.append(item)
        duration = time.time() - start_time
        logger.info(f"🔍 Мәтінді іздеу '{query_clean}': {len(out)} нәтиже ({duration:.3f}сек)")
        return out

def get_all_embeddings() -> List[Tuple[int, List[float]]]:
    with Session(engine) as session:
        query = select(Publication.id, Publication.embedding_json).where(
            Publication.embedding_json.isnot(None) & Publication.deleted_at.is_(None)
        )
        results = session.exec(query).all()
        embeddings: List[Tuple[int, List[float]]] = []
        for pub_id, emb_json in results:
            if not emb_json:
                continue
            try:
                emb = json.loads(emb_json)
                if isinstance(emb, list) and len(emb) > 0 and len(emb) <= 2000:
                    embeddings.append((pub_id, emb))
            except (json.JSONDecodeError, TypeError):
                continue
        return embeddings

def semantic_search(
    query_embedding: List[float],
    limit: int = 15,
    threshold: float = 0.0,
) -> List[Dict[str, Any]]:
    start_time = time.time()
    if not query_embedding or not isinstance(query_embedding, list):
        return []
    limit = max(1, min(limit, 100))
    all_embeddings = get_all_embeddings()
    if not all_embeddings:
        return []

    query_vec = np.array(query_embedding, dtype=np.float32)
    query_norm = np.linalg.norm(query_vec)
    if query_norm == 0:
        return []
    query_vec = query_vec / query_norm

    ids_list, emb_lists = zip(*all_embeddings)
    embeddings_matrix = np.array(emb_lists, dtype=np.float32)
    norms = np.linalg.norm(embeddings_matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    normalized_embeddings = embeddings_matrix / norms
    similarities = np.dot(normalized_embeddings, query_vec)

    mask = similarities >= threshold
    filtered_ids = np.array(ids_list)[mask]
    filtered_similarities = similarities[mask]
    if len(filtered_ids) == 0:
        return []

    k = min(limit, len(filtered_ids))
    top_indices = np.argsort(filtered_similarities)[::-1][:k]
    top_ids = filtered_ids[top_indices].tolist()
    top_similarities = filtered_similarities[top_indices].tolist()

    with Session(engine) as session:
        pubs = session.exec(select(Publication).where(Publication.id.in_(top_ids))).all()
        pub_map = {p.id: p for p in pubs}
        results = []
        for pub_id, similarity in zip(top_ids, top_similarities):
            pub = pub_map.get(int(pub_id))
            if pub is None:
                continue
            try:
                md = json.loads(pub.metadata_json) if pub.metadata_json else {}
            except (json.JSONDecodeError, TypeError):
                md = {}
            results.append({
                "serverId": pub.id,
                "id": pub.id,
                "similarity": round(float(similarity), 4),
                "title": md.get("title", pub.title),
                "metadata": md,
            })
    duration = time.time() - start_time
    logger.info(f"🔍 Семантикалық іздеу: {len(results)} нәтиже ({duration:.3f}сек)")
    return results

# ============================================================================
# КЕРІ БАЙЛАНЫС
# ============================================================================
@with_retry(max_attempts=3)
def save_feedback(
    publication_id: int,
    original_label: Optional[str],
    corrected_label: str,
    text_snippet: Optional[str] = None,
) -> UserFeedback:
    try:
        with get_session() as session:
            fb = UserFeedback(
                publication_id=publication_id,
                original_label=original_label,
                corrected_label=corrected_label,
                text_snippet=text_snippet,
            )
            session.add(fb)
            session.flush()
            session.refresh(fb)
            session.expunge(fb)
            logger.info(f"💬 #{fb.id} кері байланыс сақталды: {original_label} → {corrected_label}")
            return fb
    except SQLAlchemyError as e:
        logger.error(f"❌ Дерекқор қатесі: {e}")
        raise DatabaseError(f"Кері байланысты сақтау сәтсіз: {e}") from e

def get_all_feedback() -> List[FeedbackItem]:
    with Session(engine) as session:
        results = session.exec(select(UserFeedback).order_by(UserFeedback.created_at.desc())).all()
        return [
            {
                "id": fb.id,
                "publication_id": fb.publication_id,
                "original_label": fb.original_label,
                "corrected_label": fb.corrected_label,
                "text_snippet": fb.text_snippet,
                "created_at": fb.created_at.isoformat() if fb.created_at else "",
            }
            for fb in results
        ]

def get_feedback_for_training() -> List[TrainingSample]:
    with Session(engine) as session:
        feedbacks = session.exec(select(UserFeedback)).all()
        if not feedbacks:
            return []
        pub_ids = [fb.publication_id for fb in feedbacks]
        pubs = session.exec(select(Publication).where(Publication.id.in_(pub_ids))).all()
        pub_map = {p.id: p for p in pubs}
        training_data: List[TrainingSample] = []
        for fb in feedbacks:
            if fb.text_snippet:
                text = fb.text_snippet
            else:
                pub = pub_map.get(fb.publication_id)
                if pub and pub.original_text:
                    text = pub.original_text[:2000]
                else:
                    continue
            training_data.append({"text": text, "label": fb.corrected_label})
        return training_data

def count_feedback() -> Dict[str, int]:
    with Session(engine) as session:
        results = session.exec(
            select(UserFeedback.corrected_label, func.count(UserFeedback.id))
            .group_by(UserFeedback.corrected_label)
        ).all()
        return {label: count for label, count in results}

# ============================================================================
# СТАТИСТИКА
# ============================================================================
def get_statistics() -> StatisticsData:
    with Session(engine) as session:
        total = session.exec(
            select(func.count(Publication.id)).where(Publication.deleted_at.is_(None))
        ).first() or 0
        with_embeddings = session.exec(
            select(func.count(Publication.id)).where(
                Publication.embedding_json.isnot(None) & Publication.deleted_at.is_(None)
            )
        ).first() or 0
        feedback_count = session.exec(select(func.count(UserFeedback.id))).first() or 0
        thirty_days_ago = _utcnow() - timedelta(days=30)
        recent = session.exec(
            select(func.count(Publication.id)).where(
                Publication.created_at >= thirty_days_ago,
                Publication.deleted_at.is_(None)
            )
        ).first() or 0
        avg_per_day = round(recent / 30, 2) if recent > 0 else 0.0
        return StatisticsData(
            total_publications=int(total),
            with_embeddings=int(with_embeddings),
            feedback_count=int(feedback_count),
            recent_30d=int(recent),
            avg_per_day=avg_per_day,
        )

# ============================================================================
# ҚОРҒА КӨШІРМЕ ЖӘНЕ ТАЗАЛАУ
# ============================================================================
def backup_database(backup_name: Optional[str] = None) -> Path:
    if not DB_FILE.exists():
        raise DatabaseError(f"Дерекқор файлы табылмады: {DB_FILE}")
    if backup_name is None:
        timestamp = _utcnow().strftime("%Y%m%d_%H%M%S")
        backup_name = f"backup_{timestamp}"
    safe_name = "".join(c for c in backup_name if c.isalnum() or c in "-_")[:100]
    backup_path = BACKUP_DIR / f"{safe_name}.sqlite"
    try:
        with engine.connect() as conn:
            conn.execute(text("PRAGMA wal_checkpoint(TRUNCATE)"))
        shutil.copy2(DB_FILE, backup_path)
        if not backup_path.exists() or backup_path.stat().st_size == 0:
            raise DatabaseError("Қорға көшірме файлы бос немесе жасалмады")
        logger.info(f"💾 Дерекқор қорға көшірілді: {backup_path}")
        return backup_path
    except shutil.Error as e:
        logger.error(f"❌ Қорға көшірме сәтсіз: {e}")
        raise DatabaseError(f"Қорға көшірме жасау сәтсіз: {e}") from e

def restore_database(backup_path: Path) -> bool:
    if not backup_path.exists():
        logger.error(f"❌ Қорға көшірме файлы табылмады: {backup_path}")
        return False
    try:
        if DB_FILE.exists():
            pre_restore_backup = BACKUP_DIR / f"pre_restore_{_utcnow().strftime('%Y%m%d_%H%M%S')}.sqlite"
            shutil.copy2(DB_FILE, pre_restore_backup)
            logger.info(f"🛡️ Pre-restore backup жасалды: {pre_restore_backup}")
        engine.dispose()
        shutil.copy2(backup_path, DB_FILE)
        logger.info(f"♻️ Дерекқор қалпына келтірілді: {backup_path}")
        return True
    except (shutil.Error, OSError) as e:
        logger.error(f"❌ Қалпына келтіру сәтсіз: {e}")
        raise DatabaseError(f"Қалпына келтіру сәтсіз: {e}") from e

def vacuum_database() -> None:
    try:
        with engine.connect() as conn:
            conn.execute(text("VACUUM"))
            conn.commit()
        logger.info("🧹 Дерекқор оңтайландырылды (VACUUM)")
    except SQLAlchemyError as e:
        logger.error(f"❌ VACUUM сәтсіз: {e}")
        raise DatabaseError(f"VACUUM сәтсіз: {e}") from e

def cleanup_old_feedback(days: int = 90) -> int:
    cutoff_date = _utcnow() - timedelta(days=days)
    try:
        with get_session() as session:
            count_result = session.exec(
                select(func.count(UserFeedback.id)).where(UserFeedback.created_at < cutoff_date)
            ).first()
            count = count_result or 0
            if count == 0:
                logger.info(f"🧹 Ескі кері байланыс жоқ (>{days} күн)")
                return 0
            session.exec(sa_delete(UserFeedback).where(UserFeedback.created_at < cutoff_date))
            logger.info(f"🧹 {count} ескі кері байланыс тазартылды (>{days} күн)")
            return count
    except SQLAlchemyError as e:
        logger.error(f"❌ Тазалау сәтсіз: {e}")
        raise DatabaseError(f"Тазалау сәтсіз: {e}") from e

def integrity_check() -> bool:
    try:
        with engine.connect() as conn:
            result = conn.execute(text("PRAGMA integrity_check")).fetchone()
            if result and result[0] == "ok":
                logger.info("✅ Дерекқор бүтіндігі тексерілді: OK")
                return True
            error_msg = result[0] if result else "unknown"
            logger.error(f"❌ Дерекқор бүлінген: {error_msg}")
            raise DatabaseIntegrityError(f"Дерекқор бүтіндігі бұзылды: {error_msg}")
    except SQLAlchemyError as e:
        logger.error(f"❌ Integrity check сәтсіз: {e}")
        raise DatabaseIntegrityError(f"Integrity check сәтсіз: {e}") from e

def get_db_size_mb() -> float:
    if not DB_FILE.exists():
        return 0.0
    return round(DB_FILE.stat().st_size / (1024 * 1024), 2)

def export_publications_json(output_path: Path, include_deleted: bool = False) -> int:
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        publications = []
        chunk_size = 1000
        offset = 0
        with Session(engine) as session:
            while True:
                query = select(Publication).offset(offset).limit(chunk_size)
                if not include_deleted:
                    query = query.where(Publication.deleted_at.is_(None))
                results = session.exec(query).all()
                if not results:
                    break
                for pub in results:
                    try:
                        md = json.loads(pub.metadata_json) if pub.metadata_json else {}
                    except (json.JSONDecodeError, TypeError):
                        md = {}
                    publications.append({
                        "id": pub.id,
                        "serverId": pub.id,
                        "filename": pub.filename,
                        "title": pub.title,
                        "metadata": md,
                        "createdAt": pub.created_at.isoformat() if pub.created_at else "",
                        "updatedAt": pub.updated_at.isoformat() if pub.updated_at else "",
                        "deleted": pub.deleted_at is not None,
                    })
                offset += chunk_size
                if len(results) < chunk_size:
                    break
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(publications, f, ensure_ascii=False, indent=2)
        logger.info(f"📤 {len(publications)} публикация экспортталды: {output_path}")
        return len(publications)
    except (OSError, IOError, TypeError) as e:
        logger.error(f"❌ Экспорт сәтсіз: {e}")
        raise DatabaseError(f"Экспорт сәтсіз: {e}") from e

def dispose_engine() -> None:
    try:
        engine.dispose()
        logger.info("🔌 Дерекқор қосылымдары жабылды")
    except Exception as e:
        logger.warning(f"⚠️ Engine жабу сәтсіз: {e}")