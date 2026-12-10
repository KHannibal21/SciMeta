#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import json
import logging
import re
import shutil
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from typing import (
    Any,
    Callable,
    Dict,
    Generator,
    Iterator,
    List,
    Optional,
    Sequence,
    Tuple,
    TypeVar,
    TypedDict,
)

import numpy as np
from sqlalchemy import Column, DateTime, Index, event, text
from sqlalchemy import delete as sa_delete
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.types import TypeDecorator
from sqlmodel import Field, Session, SQLModel, create_engine, func, select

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

MAX_EMBEDDING_DIM = 4096
MAX_LIST_LIMIT = 1000
MAX_SEARCH_LIMIT = 200
EXPORT_CHUNK = 500

T = TypeVar("T")

# Әкімшілік операциялар (backup/restore/vacuum) тізбектелуі тиіс
_ADMIN_LOCK = threading.RLock()


# ============================================================================
# УАҚЫТ ТИПІ (UTC-aware, бірақ схема DATETIME күйінде қалады)
# ============================================================================
class UTCDateTime(TypeDecorator):
    """
    Барлық datetime UTC-де сақталады (naive wall-time),
    оқығанда timezone.utc қосылады. SQLite баған типі өзгермейді.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: Optional[datetime], dialect: Any) -> Optional[datetime]:
        if value is None:
            return None
        if not isinstance(value, datetime):
            raise TypeError(f"datetime күтілді, алынды: {type(value).__name__}")
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value: Optional[datetime], dialect: Any) -> Optional[datetime]:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: Optional[datetime]) -> str:
    """ISO 8601, микросекундсыз — клиент SimpleDateFormat-пен үйлесімді."""
    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat()


# ============================================================================
# ЕРЕКШЕЛІКТЕР
# ============================================================================
class DatabaseError(Exception):
    """Дерекқор қабатының базалық қатесі."""


class PublicationNotFoundError(DatabaseError):
    """Публикация табылмады → HTTP 404."""


class DuplicatePublicationError(DatabaseError):
    """Файл бұрыннан бар → HTTP 409."""


class DatabaseIntegrityError(DatabaseError):
    """Дерекқор бүтіндігі бұзылды → HTTP 500."""


class DatabaseBackupError(DatabaseError):
    """Қорға көшірме операциясы сәтсіз."""

class PublicationAccessError(DatabaseError):
    """Жазба басқа пайдаланушыға тиесілі → HTTP 403."""


# Ішкі шақырулар (экспорт, backup, оқыту) — иелік сүзгісіз
UNSCOPED = -1


def visibility_clause(owner_id: Optional[int]):
    """Көрінетін жолдар: өзінікі + публичный корпус."""
    if owner_id == UNSCOPED:
        return text("1=1")
    if owner_id is None:
        return Publication.owner_id.is_(None)
    return (Publication.owner_id == owner_id) | (Publication.owner_id.is_(None))


def feedback_visibility_clause(owner_id: Optional[int]):
    if owner_id == UNSCOPED:
        return text("1=1")
    if owner_id is None:
        return UserFeedback.owner_id.is_(None)
    return UserFeedback.owner_id == owner_id


def owns_publication(pub: "Publication", owner_id: Optional[int]) -> bool:
    if owner_id == UNSCOPED:
        return True
    if owner_id is None:
        return False
    return pub.owner_id == owner_id


def _require_ownership(pub: "Publication", owner_id: Optional[int]) -> None:
    if not owns_publication(pub, owner_id):
        raise PublicationAccessError(
            f"#{pub.id} басқа пайдаланушыға тиесілі немесе публичный (read-only)"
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
# ДЕРЕКТЕР МОДЕЛДЕРІ
# ============================================================================
class Publication(SQLModel, table=True):
    __tablename__ = "publications"
    __table_args__ = (
        Index("ix_publications_deleted_at", "deleted_at"),
        Index("ix_publications_created_at", "created_at"),
        Index("ix_publications_active_created", "deleted_at", "created_at"),
        Index("ix_publications_owner_id", "owner_id"),
        Index("ix_publications_owner_created", "owner_id", "created_at"),
        Index(
            "ux_publications_active_owner_filename",
            "filename",
            text("COALESCE(owner_id, 0)"),
            unique=True,
            sqlite_where=text("deleted_at IS NULL"),
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    filename: str = Field(index=True, max_length=500)
    title: Optional[str] = Field(default=None, index=True, max_length=1000)
    authors: Optional[str] = None
    metadata_json: Optional[str] = None
    embedding_json: Optional[str] = None
    original_text: Optional[str] = None

    # NULL = публичный корпус, N = жеке жүктеме
    owner_id: Optional[int] = Field(default=None, index=True)

    created_at: datetime = Field(default_factory=_utcnow,
                                 sa_column=Column(UTCDateTime, nullable=False))
    updated_at: datetime = Field(default_factory=_utcnow,
                                 sa_column=Column(UTCDateTime, nullable=False))
    deleted_at: Optional[datetime] = Field(default=None,
                                           sa_column=Column(UTCDateTime, nullable=True))

class UserFeedback(SQLModel, table=True):
    __tablename__ = "user_feedback"
    __table_args__ = (
        Index("ix_user_feedback_created_at", "created_at"),
        Index("ix_user_feedback_pub_created", "publication_id", "created_at"),
        Index("ix_user_feedback_owner_id", "owner_id"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    publication_id: int = Field(foreign_key="publications.id", index=True)
    original_label: Optional[str] = Field(default=None, max_length=200)
    corrected_label: str = Field(index=True, max_length=200)
    text_snippet: Optional[str] = Field(default=None, max_length=5000)
    owner_id: Optional[int] = Field(default=None, index=True)
    created_at: datetime = Field(default_factory=_utcnow,
                                 sa_column=Column(UTCDateTime, nullable=False))

class SchemaVersion(SQLModel, table=True):
    __tablename__ = "schema_version"

    id: Optional[int] = Field(default=None, primary_key=True)
    version: int = Field(unique=True)
    applied_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(UTCDateTime, nullable=False),
    )
    description: Optional[str] = Field(default=None, max_length=500)


class AdminSession(SQLModel, table=True):
    __tablename__ = "admin_sessions"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    token_hash: str = Field(index=True, unique=True, max_length=64)
    csrf: str = Field(max_length=64)
    created_at: datetime = Field(default_factory=_utcnow)
    expires_at: datetime = Field(index=True)
    revoked_at: Optional[datetime] = Field(default=None)
    ip: Optional[str] = Field(default=None, max_length=64)
    user_agent: Optional[str] = Field(default=None, max_length=200)


class AdminAudit(SQLModel, table=True):
    __tablename__ = "admin_audit"
    __table_args__ = (Index("ix_admin_audit_created", "created_at"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    actor_id: Optional[int] = Field(default=None, index=True)
    actor_email: Optional[str] = Field(default=None, max_length=254)
    action: str = Field(index=True, max_length=60)
    target_type: Optional[str] = Field(default=None, max_length=30)
    target_id: Optional[str] = Field(default=None, max_length=60)
    details: Optional[str] = None
    ip: Optional[str] = Field(default=None, max_length=64)
    created_at: datetime = Field(default_factory=_utcnow)

# ============================================================================
# ENGINE + PRAGMA (create_all-ға ДЕЙІН орнатылады)
# ============================================================================
engine = create_engine(
    DATABASE_URL,
    echo=False,
    connect_args={"check_same_thread": False, "timeout": 30},
    pool_pre_ping=True,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection: Any, connection_record: Any) -> None:
    """Әр жаңа қосылымға PRAGMA. WAL — бір рет, файл деңгейінде сақталады."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.execute("PRAGMA temp_store=MEMORY")
        cursor.execute("PRAGMA cache_size=-100000")   # ~100 MB
        cursor.execute("PRAGMA mmap_size=268435456")  # 256 MB
    finally:
        cursor.close()


# ============================================================================
# ҚАТЕ КӨМЕКШІЛЕРІ
# ============================================================================
_RETRY_MARKERS = (
    "database is locked",
    "database table is locked",
    "cannot start a transaction",
    "busy",
)


def _iter_cause_chain(exc: BaseException) -> Iterator[BaseException]:
    seen: set[int] = set()
    current: Optional[BaseException] = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        current = current.__cause__ or current.__context__


def _is_retryable(exc: BaseException) -> bool:
    """DatabaseError-ға оралған OperationalError-ды да таниды."""
    for link in _iter_cause_chain(exc):
        if isinstance(link, OperationalError):
            message = str(link).lower()
            if any(marker in message for marker in _RETRY_MARKERS):
                return True
        if isinstance(link, sqlite3.OperationalError):
            message = str(link).lower()
            if any(marker in message for marker in _RETRY_MARKERS):
                return True
    return False


def with_retry(
    max_attempts: int = 4,
    base_delay: float = 0.05,
    backoff_factor: float = 2.0,
    max_delay: float = 2.0,
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """Transient SQLite қателерінде exponential backoff."""

    def decorator(fn: Callable[..., T]) -> Callable[..., T]:
        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> T:
            delay = base_delay
            for attempt in range(1, max_attempts + 1):
                try:
                    return fn(*args, **kwargs)
                except Exception as exc:  # noqa: BLE001 — қайта лақтырылады
                    if not _is_retryable(exc) or attempt >= max_attempts:
                        raise
                    logger.warning(
                        "⚠️ SQLite transient қате (%s, әрекет %d/%d), %.2fс кейін қайталау",
                        fn.__name__, attempt, max_attempts, delay,
                    )
                    time.sleep(delay)
                    delay = min(delay * backoff_factor, max_delay)
            raise DatabaseError(f"{fn.__name__}: {max_attempts} әрекеттен кейін сәтсіз")

        return wrapper

    return decorator


def _safe_json_dumps(obj: Any, fallback: Optional[str] = None) -> Optional[str]:
    try:
        return json.dumps(obj, ensure_ascii=False, default=str)
    except (TypeError, ValueError) as exc:
        logger.error("❌ JSON сериализация сәтсіз: %s", exc)
        return fallback


def _safe_json_loads(raw: Optional[str], fallback: Any) -> Any:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        logger.warning("⚠️ JSON оқу сәтсіз (қысқартылған жазба?)")
        return fallback


# ============================================================================
# СЕССИЯ
# ============================================================================
@contextmanager
def get_session() -> Generator[Session, None, None]:
    """
    Транзакциялық сессия.

    МАҢЫЗДЫ: домен қателері (PublicationNotFoundError, DuplicatePublicationError)
    өзгеріссіз таралады — HTTP статус кодтары дұрыс анықталады.
    """
    session = Session(engine, expire_on_commit=False)
    try:
        yield session
        session.commit()
    except DatabaseError:
        session.rollback()
        raise
    except SQLAlchemyError as exc:
        session.rollback()
        logger.error("❌ Дерекқор қатесі (rollback): %s", exc)
        raise DatabaseError(f"Дерекқор операциясы сәтсіз: {exc}") from exc
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# ============================================================================
# ЭМБЕДДИНГ КЭШІ
# ============================================================================
class _EmbeddingCache:
    """
    Нормализацияланған матрица + id тізімі.
    Жазу операцияларында invalidate етіледі.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._ids: Optional[np.ndarray] = None
        self._matrix: Optional[np.ndarray] = None
        self._dirty = True

    def invalidate(self) -> None:
        with self._lock:
            self._dirty = True

    def get(self) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
        with self._lock:
            if not self._dirty and self._matrix is not None:
                return self._ids, self._matrix
            self._rebuild()
            return self._ids, self._matrix

    def _rebuild(self) -> None:
        rows = _load_embeddings_raw()
        if not rows:
            self._ids = np.empty(0, dtype=np.int64)
            self._matrix = np.empty((0, 0), dtype=np.float32)
            self._dirty = False
            return

        dim = len(rows[0][1])
        ids: List[int] = []
        vectors: List[List[float]] = []
        for pub_id, vec in rows:
            if len(vec) != dim:
                logger.warning("⚠️ #%s эмбеддинг өлшемі сәйкес емес — өткізілді", pub_id)
                continue
            arr = np.asarray(vec, dtype=np.float32)
            if not np.all(np.isfinite(arr)):
                continue
            norm = float(np.linalg.norm(arr))
            if norm == 0.0:
                continue
            ids.append(pub_id)
            vectors.append(arr / norm)

        if not vectors:
            self._ids = np.empty(0, dtype=np.int64)
            self._matrix = np.empty((0, 0), dtype=np.float32)
        else:
            self._ids = np.asarray(ids, dtype=np.int64)
            self._matrix = np.vstack(vectors).astype(np.float32, copy=False)
        self._dirty = False
        logger.debug("🧠 Эмбеддинг кэші жаңартылды: %d вектор", len(ids))


_EMBEDDINGS = _EmbeddingCache()


def invalidate_embedding_cache() -> None:
    """Сырттан шақыруға болады (мысалы, тікелей SQL жазудан кейін)."""
    _EMBEDDINGS.invalidate()


def _load_embeddings_raw() -> List[Tuple[int, List[float]]]:
    with Session(engine) as session:
        rows = session.exec(
            select(Publication.id, Publication.embedding_json).where(
                Publication.embedding_json.is_not(None),
                Publication.deleted_at.is_(None),
            )
        ).all()

    out: List[Tuple[int, List[float]]] = []
    for pub_id, raw in rows:
        vec = _safe_json_loads(raw, None)
        if isinstance(vec, list) and 0 < len(vec) <= MAX_EMBEDDING_DIM:
            out.append((int(pub_id), vec))
    return out


# ============================================================================
# FTS5 / JSON1 ҚОЛЖЕТІМДІЛІГІ
# ============================================================================
_FTS_AVAILABLE = False
_JSON1_AVAILABLE = False
_TOKEN_RE = re.compile(r"[^\w]+", re.UNICODE)


def _probe_capabilities() -> None:
    global _JSON1_AVAILABLE, _FTS_AVAILABLE
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("SELECT json_extract('{\"a\":1}', '$.a')").fetchone()
        _JSON1_AVAILABLE = True
    except Exception:  # noqa: BLE001
        _JSON1_AVAILABLE = False
        logger.warning("⚠️ SQLite JSON1 қолжетімсіз — іздеу LIKE режимінде")

    try:
        with engine.connect() as conn:
            conn.exec_driver_sql(
                "CREATE VIRTUAL TABLE IF NOT EXISTS temp.__fts_probe USING fts5(x)"
            )
            conn.exec_driver_sql("DROP TABLE IF EXISTS temp.__fts_probe")
        _FTS_AVAILABLE = True
    except Exception:  # noqa: BLE001
        _FTS_AVAILABLE = False
        logger.warning("⚠️ SQLite FTS5 қолжетімсіз — іздеу LIKE режимінде")


def _fts_query(raw: str) -> str:
    """Пайдаланушы мәтінін қауіпсіз FTS MATCH жолына айналдыру."""
    tokens = [t for t in _TOKEN_RE.split(raw.strip()) if t]
    if not tokens:
        return ""
    parts = [f'"{t}"' for t in tokens[:-1]]
    parts.append(f'"{tokens[-1]}"*')
    return " AND ".join(parts)


# ============================================================================
# ИНИЦИАЛИЗАЦИЯ ЖӘНЕ МИГРАЦИЯЛАР
# ============================================================================
def init_db() -> None:
    logger.info("🗄️ Дерекқор инициализациялануда...")
    try:
        _probe_capabilities()
        SQLModel.metadata.create_all(engine)
        _apply_migrations()
        _EMBEDDINGS.invalidate()
        logger.info("✅ Дерекқор дайын: %s", DB_FILE)
    except Exception as exc:  # noqa: BLE001
        logger.error("❌ Дерекқор инициализациясы сәтсіз: %s", exc, exc_info=True)
        raise DatabaseError(f"Дерекқор инициализациясы сәтсіз: {exc}") from exc


def _migration_05_indexes(session: Session) -> None:
    """Белсенді filename бойынша бірегейлік + көмекші индекстер."""
    now = _utcnow().replace(tzinfo=None).isoformat(sep=" ", timespec="microseconds")

    # Бірегей индекс құрмас бұрын қайталанбастарды жұмсақ жою
    session.exec(text("""
        UPDATE publications
           SET deleted_at = :now
         WHERE deleted_at IS NULL
           AND id IN (
                SELECT p.id
                  FROM publications p
                  JOIN (
                        SELECT filename, MIN(id) AS keep_id
                          FROM publications
                         WHERE deleted_at IS NULL
                         GROUP BY filename
                        HAVING COUNT(*) > 1
                  ) d ON p.filename = d.filename
                 WHERE p.deleted_at IS NULL
                   AND p.id <> d.keep_id
           )
    """).bindparams(now=now))

    session.exec(text("""
        CREATE UNIQUE INDEX IF NOT EXISTS ux_publications_active_filename
            ON publications (filename)
         WHERE deleted_at IS NULL
    """))
    session.exec(text("""
        CREATE INDEX IF NOT EXISTS ix_publications_active_created
            ON publications (deleted_at, created_at)
    """))
    session.exec(text("""
        CREATE INDEX IF NOT EXISTS ix_user_feedback_pub_created
            ON user_feedback (publication_id, created_at)
    """))


def _migration_06_fts(session: Session) -> None:
    """FTS5 іздеу индексі + триггерлер (қолжетімді болса)."""
    if not _FTS_AVAILABLE:
        logger.info("ℹ️ FTS5 жоқ — миграция өткізілді")
        return

    abstract_expr = (
        "COALESCE(json_extract(NEW.metadata_json, '$.abstract'), '')"
        if _JSON1_AVAILABLE else "''"
    )
    keywords_expr = (
        "COALESCE(json_extract(NEW.metadata_json, '$.keywords'), '')"
        if _JSON1_AVAILABLE else "''"
    )

    session.exec(text("""
        CREATE VIRTUAL TABLE IF NOT EXISTS publications_fts USING fts5(
            title, abstract, authors, keywords,
            tokenize = 'unicode61 remove_diacritics 2'
        )
    """))

    session.exec(text("DROP TRIGGER IF EXISTS trg_publications_fts_insert"))
    session.exec(text("DROP TRIGGER IF EXISTS trg_publications_fts_update"))
    session.exec(text("DROP TRIGGER IF EXISTS trg_publications_fts_delete"))

    session.exec(text(f"""
        CREATE TRIGGER trg_publications_fts_insert
        AFTER INSERT ON publications
        WHEN NEW.deleted_at IS NULL
        BEGIN
            INSERT INTO publications_fts (rowid, title, abstract, authors, keywords)
            VALUES (
                NEW.id,
                COALESCE(NEW.title, ''),
                {abstract_expr},
                COALESCE(NEW.authors, ''),
                {keywords_expr}
            );
        END
    """))

    session.exec(text(f"""
        CREATE TRIGGER trg_publications_fts_update
        AFTER UPDATE ON publications
        BEGIN
            DELETE FROM publications_fts WHERE rowid = OLD.id;
            INSERT INTO publications_fts (rowid, title, abstract, authors, keywords)
            SELECT
                NEW.id,
                COALESCE(NEW.title, ''),
                {abstract_expr},
                COALESCE(NEW.authors, ''),
                {keywords_expr}
            WHERE NEW.deleted_at IS NULL;
        END
    """))

    session.exec(text("""
        CREATE TRIGGER trg_publications_fts_delete
        AFTER DELETE ON publications
        BEGIN
            DELETE FROM publications_fts WHERE rowid = OLD.id;
        END
    """))

    # Бастапқы толтыру
    session.exec(text("DELETE FROM publications_fts"))
    if _JSON1_AVAILABLE:
        session.exec(text("""
            INSERT INTO publications_fts (rowid, title, abstract, authors, keywords)
            SELECT id,
                   COALESCE(title, ''),
                   COALESCE(json_extract(metadata_json, '$.abstract'), ''),
                   COALESCE(authors, ''),
                   COALESCE(json_extract(metadata_json, '$.keywords'), '')
              FROM publications
             WHERE deleted_at IS NULL
        """))
    else:
        session.exec(text("""
            INSERT INTO publications_fts (rowid, title, abstract, authors, keywords)
            SELECT id, COALESCE(title, ''), '', COALESCE(authors, ''), ''
              FROM publications
             WHERE deleted_at IS NULL
        """))


def _migration_07_ownership(session: Session) -> None:
    """
    owner_id + бірегейлікті (filename, owner) жұбына көшіру.
    Қате ЖҰТЫЛМАЙДЫ: ALTER сәтсіз болса — миграция құлайды, версия жазылмайды.
    """
    def _columns(table: str) -> set:
        rows = session.exec(text(f"PRAGMA table_info({table})")).all()
        return {row[1] for row in rows}

    for table in ("publications", "user_feedback"):
        if "owner_id" not in _columns(table):
            session.exec(text(f"ALTER TABLE {table} ADD COLUMN owner_id INTEGER"))
            logger.info("➕ %s.owner_id қосылды", table)

    # Міндетті түрде тексеру — әйтпесе версия жалған жазылады
    for table in ("publications", "user_feedback"):
        if "owner_id" not in _columns(table):
            raise DatabaseError(
                f"{table}.owner_id қосылмады — миграция тоқтатылды"
            )

    session.exec(text("DROP INDEX IF EXISTS ux_publications_active_filename"))
    session.exec(text(
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_publications_active_owner_filename "
        "ON publications (filename, COALESCE(owner_id, 0)) "
        "WHERE deleted_at IS NULL"
    ))
    session.exec(text(
        "CREATE INDEX IF NOT EXISTS ix_publications_owner_id ON publications (owner_id)"
    ))
    session.exec(text(
        "CREATE INDEX IF NOT EXISTS ix_publications_owner_created "
        "ON publications (owner_id, created_at)"
    ))
    session.exec(text(
        "CREATE INDEX IF NOT EXISTS ix_user_feedback_owner_id ON user_feedback (owner_id)"
    ))

def _migration_08_admin(session: Session) -> None:
    """users.is_admin + admin кестелері."""
    tables = {r[0] for r in session.exec(text(
        "SELECT name FROM sqlite_master WHERE type='table'"
    )).all()}

    if "users" in tables:
        cols = {r[1] for r in session.exec(text("PRAGMA table_info(users)")).all()}
        if "is_admin" not in cols:
            session.exec(text(
                "ALTER TABLE users ADD COLUMN is_admin BOOLEAN NOT NULL DEFAULT 0"
            ))
            logger.info("➕ users.is_admin қосылды")
        session.exec(text(
            "CREATE INDEX IF NOT EXISTS ix_users_is_admin ON users (is_admin)"
        ))

def _apply_migrations() -> None:
    migrations: List[Tuple[int, str, Callable[[Session], None]]] = [
        (1, "Бастапқы схема", lambda s: None),
        (2, "Негізгі индекстер", lambda s: None),
        (3, "UserFeedback.created_at индексі", lambda s: None),
        (4, "UTC datetime", lambda s: None),
        (5, "Белсенді filename UNIQUE индекс + дедупликация", _migration_05_indexes),
        (6, "FTS5 іздеу индексі", _migration_06_fts),
        (7, "owner_id — multi-user isolation", _migration_07_ownership),
        (8, "admin flag + admin sessions/audit", _migration_08_admin),
    ]

    with get_session() as session:
        current = session.exec(select(func.max(SchemaVersion.version))).first() or 0
        seen: set = set()
        for version, description, migrate in migrations:
            if version in seen:
                raise DatabaseError(f"Миграция нөмірі қайталанды: {version}")
            seen.add(version)
            if version <= current:
                continue
            logger.info("🔄 Миграция %d: %s", version, description)
            migrate(session)
            session.add(SchemaVersion(version=version, description=description))
            session.flush()
            logger.info("✅ Миграция %d қолданылды", version)


# ============================================================================
# КӨМЕКШІЛЕР
# ============================================================================
def _to_item(pub: Publication) -> PublicationListItem:
    return PublicationListItem(
        id=pub.id,
        serverId=pub.id,
        filename=pub.filename,
        title=pub.title,
        metadata=_safe_json_loads(pub.metadata_json, {}),
        createdAt=_iso(pub.created_at),
        updatedAt=_iso(pub.updated_at),
        deleted=pub.deleted_at is not None,
    )


def _normalize_embedding(embedding: Optional[Sequence[float]]) -> Optional[str]:
    if not embedding:
        return None
    if len(embedding) > MAX_EMBEDDING_DIM:
        logger.warning("⚠️ Эмбеддинг тым үлкен (%d) — сақталмайды", len(embedding))
        return None
    arr = np.asarray(embedding, dtype=np.float32)
    if not np.all(np.isfinite(arr)):
        logger.warning("⚠️ Эмбеддингте NaN/Inf — сақталмайды")
        return None
    return _safe_json_dumps(arr.tolist())


# ============================================================================
# CRUD: ПУБЛИКАЦИЯЛАР
# ============================================================================
@with_retry()
def save_publication(
    filename: str,
    metadata: Dict[str, Any],
    original_text: str = "",
    embedding: Optional[Sequence[float]] = None,
    owner_id: Optional[int] = None,
) -> Publication:
    start = time.time()
    with get_session() as session:
        owner_filter = (
            Publication.owner_id.is_(None) if owner_id is None
            else Publication.owner_id == owner_id
        )
        existing = session.exec(
            select(Publication).where(
                Publication.filename == filename,
                Publication.deleted_at.is_(None),
                owner_filter,
            )
        ).first()
        if existing:
            raise DuplicatePublicationError(
                f"Файл '{filename}' бұрыннан бар (ID {existing.id})"
            )

        pub = Publication(
            filename=filename,
            title=metadata.get("title"),
            authors=_safe_json_dumps(metadata.get("authors", []), fallback="[]"),
            metadata_json=_safe_json_dumps(metadata, fallback="{}"),
            embedding_json=_normalize_embedding(embedding),
            original_text=original_text,
            owner_id=owner_id,
        )
        session.add(pub)
        try:
            session.flush()
        except IntegrityError as exc:
            raise DuplicatePublicationError(
                f"Файл '{filename}' бұрыннан бар (параллель сұраныс)"
            ) from exc
        session.refresh(pub)
        session.expunge(pub)

    _EMBEDDINGS.invalidate()
    logger.info("✅ #%s сақталды (owner=%s, %.3fс)", pub.id, owner_id, time.time() - start)
    return pub


@with_retry()
def get_publication(
    pub_id: int, include_deleted: bool = False, owner_id: Optional[int] = UNSCOPED
) -> Optional[Publication]:
    with get_session() as session:
        query = select(Publication).where(
            Publication.id == pub_id, visibility_clause(owner_id)
        )
        if not include_deleted:
            query = query.where(Publication.deleted_at.is_(None))
        pub = session.exec(query).first()
        if pub is not None:
            session.expunge(pub)
        return pub


@with_retry()
def get_publication_by_filename(
    filename: str, include_deleted: bool = False, owner_id: Optional[int] = UNSCOPED
) -> Optional[Publication]:
    """ДӘЛ иесі бойынша іздеу (публичный жазбаны қоспайды)."""
    with get_session() as session:
        query = select(Publication).where(Publication.filename == filename)
        if owner_id != UNSCOPED:
            query = query.where(
                Publication.owner_id.is_(None) if owner_id is None
                else Publication.owner_id == owner_id
            )
        if not include_deleted:
            query = query.where(Publication.deleted_at.is_(None))
        pub = session.exec(query).first()
        if pub is not None:
            session.expunge(pub)
        return pub


METADATA_KEYS = (
    "title", "authors", "abstract", "keywords", "year", "doi",
    "classification", "entities", "summary", "domain", "status",
    "sections", "references", "num_references", "journal", "language",
    "ml_version", "_confidence", "_methods",
)


@with_retry()
def update_publication(
    pub_id: int, updates: Dict[str, Any], owner_id: Optional[int] = UNSCOPED
) -> Publication:
    start = time.time()
    with get_session() as session:
        pub = session.get(Publication, pub_id)
        if pub is None or pub.deleted_at is not None:
            raise PublicationNotFoundError(f"#{pub_id} публикация табылмады")
        _require_ownership(pub, owner_id)

        metadata: Dict[str, Any] = _safe_json_loads(pub.metadata_json, {})
        if isinstance(updates.get("metadata"), dict):
            metadata.update(updates["metadata"])
        else:
            for key in METADATA_KEYS:
                if key in updates:
                    metadata[key] = updates[key]

        pub.metadata_json = _safe_json_dumps(metadata, fallback=pub.metadata_json)
        pub.title = metadata.get("title")
        pub.authors = _safe_json_dumps(metadata.get("authors", []), fallback="[]")
        if updates.get("embedding"):
            normalized = _normalize_embedding(updates["embedding"])
            if normalized:
                pub.embedding_json = normalized
        if isinstance(updates.get("original_text"), str):
            pub.original_text = updates["original_text"]

        pub.updated_at = _utcnow()
        session.add(pub)
        session.flush()
        session.refresh(pub)
        session.expunge(pub)

    _EMBEDDINGS.invalidate()
    logger.info("✅ #%s жаңартылды (%.3fс)", pub_id, time.time() - start)
    return pub


@with_retry()
def delete_publication(
    pub_id: int, soft: bool = True, owner_id: Optional[int] = UNSCOPED
) -> bool:
    with get_session() as session:
        pub = session.get(Publication, pub_id)
        if pub is None:
            return False
        _require_ownership(pub, owner_id)
        if soft:
            if pub.deleted_at is not None:
                return True
            pub.deleted_at = _utcnow()
            pub.updated_at = _utcnow()
            session.add(pub)
        else:
            session.exec(sa_delete(UserFeedback).where(UserFeedback.publication_id == pub_id))
            session.delete(pub)
    _EMBEDDINGS.invalidate()
    logger.info("🗑️ #%s жойылды (soft=%s)", pub_id, soft)
    return True


@with_retry()
def restore_publication(pub_id: int, owner_id: Optional[int] = UNSCOPED) -> bool:
    with get_session() as session:
        pub = session.get(Publication, pub_id)
        if pub is None or pub.deleted_at is None:
            return False
        _require_ownership(pub, owner_id)
        conflict = session.exec(
            select(Publication).where(
                Publication.filename == pub.filename,
                Publication.deleted_at.is_(None),
                Publication.id != pub_id,
                (Publication.owner_id.is_(None) if pub.owner_id is None
                 else Publication.owner_id == pub.owner_id),
            )
        ).first()
        if conflict:
            raise DuplicatePublicationError(f"'{pub.filename}' атымен белсенді жазба бар")
        pub.deleted_at = None
        pub.updated_at = _utcnow()
        session.add(pub)
    _EMBEDDINGS.invalidate()
    return True


_ORDER_COLUMNS = {
    "created_at": Publication.created_at,
    "updated_at": Publication.updated_at,
    "id": Publication.id,
    "title": Publication.title,
}


@with_retry()
def list_publications(
    offset: int = 0, limit: int = 50, include_deleted: bool = False,
    order_by: str = "created_at", order_desc: bool = True,
    owner_id: Optional[int] = UNSCOPED,
) -> List[PublicationListItem]:
    limit = max(1, min(limit, MAX_LIST_LIMIT))
    offset = max(0, offset)
    with Session(engine) as session:
        query = select(Publication).where(visibility_clause(owner_id))
        if not include_deleted:
            query = query.where(Publication.deleted_at.is_(None))
        column = _ORDER_COLUMNS.get(order_by, Publication.created_at)
        query = query.order_by(column.desc() if order_desc else column.asc())
        query = query.order_by(Publication.id.desc()).offset(offset).limit(limit)
        return [_to_item(pub) for pub in session.exec(query).all()]


@with_retry()
def count_publications(
    include_deleted: bool = False, owner_id: Optional[int] = UNSCOPED
) -> int:
    with Session(engine) as session:
        query = select(func.count(Publication.id)).where(visibility_clause(owner_id))
        if not include_deleted:
            query = query.where(Publication.deleted_at.is_(None))
        return int(session.exec(query).first() or 0)


# ============================================================================
# ІЗДЕУ
# ============================================================================
@with_retry()
def search_publications_text(
    query: str, limit: int = 50, offset: int = 0,
    owner_id: Optional[int] = UNSCOPED,
) -> List[PublicationListItem]:
    cleaned = (query or "").strip()[:200]
    if not cleaned:
        return []
    limit = max(1, min(limit, MAX_SEARCH_LIMIT))
    offset = max(0, offset)
    if _FTS_AVAILABLE:
        items = _search_fts(cleaned, limit, offset, owner_id)
        if items:
            return items
    return _search_like(cleaned, limit, offset, owner_id)


def _search_fts(query: str, limit: int, offset: int,
                owner_id: Optional[int]) -> List[PublicationListItem]:
    match = _fts_query(query)
    if not match:
        return []
    owner_sql = ""
    params: Dict[str, Any] = {"match": match, "limit": limit, "offset": offset}
    if owner_id != UNSCOPED:
        if owner_id is None:
            owner_sql = " AND p.owner_id IS NULL"
        else:
            owner_sql = " AND (p.owner_id = :owner OR p.owner_id IS NULL)"
            params["owner"] = owner_id
    try:
        with Session(engine) as session:
            rows = session.exec(text(
                "SELECT p.id FROM publications_fts f "
                "JOIN publications p ON p.id = f.rowid "
                "WHERE publications_fts MATCH :match AND p.deleted_at IS NULL"
                + owner_sql +
                " ORDER BY f.rank LIMIT :limit OFFSET :offset"
            ).bindparams(**params)).all()
            ids = [int(r[0]) for r in rows]
            if not ids:
                return []
            pubs = session.exec(select(Publication).where(Publication.id.in_(ids))).all()
            by_id = {p.id: p for p in pubs}
            return [_to_item(by_id[i]) for i in ids if i in by_id]
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ FTS сәтсіз, LIKE fallback: %s", exc)
        return []


def _search_like(query: str, limit: int, offset: int,
                 owner_id: Optional[int]) -> List[PublicationListItem]:
    from sqlalchemy import or_
    pattern = f"%{query}%"
    with Session(engine) as session:
        conditions = [
            Publication.title.ilike(pattern),
            Publication.authors.ilike(pattern),
        ]
        if _JSON1_AVAILABLE:
            conditions.append(text("json_extract(publications.metadata_json, '$.abstract') LIKE :p"))
            conditions.append(text("json_extract(publications.metadata_json, '$.keywords') LIKE :p"))
        stmt = (
            select(Publication)
            .where(Publication.deleted_at.is_(None),
                   visibility_clause(owner_id), or_(*conditions))
            .order_by(Publication.created_at.desc(), Publication.id.desc())
            .offset(offset).limit(limit)
        )
        if _JSON1_AVAILABLE:
            stmt = stmt.params(p=pattern)
        return [_to_item(pub) for pub in session.exec(stmt).all()]


def _visible_embedding_ids(owner_id: Optional[int]) -> Optional[set]:
    if owner_id == UNSCOPED:
        return None
    with Session(engine) as session:
        rows = session.exec(
            select(Publication.id).where(
                Publication.embedding_json.is_not(None),
                Publication.deleted_at.is_(None),
                visibility_clause(owner_id),
            )
        ).all()
    return {int(r) for r in rows}

@with_retry()
def get_all_embeddings() -> List[Tuple[int, List[float]]]:
    """Кері үйлесімділік үшін сақталған (кэшсіз тікелей оқу)."""
    return _load_embeddings_raw()


def semantic_search(
    query_embedding: Sequence[float], limit: int = 15, threshold: float = 0.0,
    owner_id: Optional[int] = UNSCOPED,
) -> List[Dict[str, Any]]:
    start = time.time()
    if not query_embedding:
        return []
    limit = max(1, min(limit, 100))
    ids, matrix = _EMBEDDINGS.get()
    if ids is None or matrix is None or matrix.size == 0:
        return []

    query = np.asarray(query_embedding, dtype=np.float32)
    if query.shape[0] != matrix.shape[1] or not np.all(np.isfinite(query)):
        return []
    norm = float(np.linalg.norm(query))
    if norm == 0.0:
        return []
    similarities = matrix @ (query / norm)

    allowed = _visible_embedding_ids(owner_id)
    visible = (np.ones(len(ids), dtype=bool) if allowed is None
               else np.isin(ids, list(allowed)))
    mask = (similarities >= threshold) & visible
    if not np.any(mask):
        return []

    idx = np.flatnonzero(mask)
    k = min(limit, idx.size)
    if k < idx.size:
        idx = idx[np.argpartition(similarities[idx], -k)[-k:]]
    idx = idx[np.argsort(similarities[idx])[::-1]]

    top_ids = [int(ids[i]) for i in idx]
    scores = {int(ids[i]): float(similarities[i]) for i in idx}
    with Session(engine) as session:
        pubs = session.exec(
            select(Publication).where(
                Publication.id.in_(top_ids),
                Publication.deleted_at.is_(None),
                visibility_clause(owner_id),
            )
        ).all()
        by_id = {p.id: p for p in pubs}

    results = []
    for pub_id in top_ids:
        pub = by_id.get(pub_id)
        if pub is None:
            continue
        md = _safe_json_loads(pub.metadata_json, {})
        results.append({
            "serverId": pub.id, "id": pub.id,
            "similarity": round(scores[pub_id], 4),
            "title": md.get("title", pub.title), "metadata": md,
        })
    logger.info("🔍 Семантикалық: %d нәтиже (%.3fс)", len(results), time.time() - start)
    return results


# ============================================================================
# КЕРІ БАЙЛАНЫС
# ============================================================================
@with_retry()
def save_feedback(
    publication_id: int, original_label: Optional[str], corrected_label: str,
    text_snippet: Optional[str] = None, owner_id: Optional[int] = None,
) -> UserFeedback:
    with get_session() as session:
        pub = session.get(Publication, publication_id)
        if pub is None:
            raise PublicationNotFoundError(f"#{publication_id} публикация табылмады")
        if owner_id != UNSCOPED and not (
            pub.owner_id == owner_id or pub.owner_id is None
        ):
            raise PublicationAccessError("Бұл жазба қолжетімсіз")
        fb = UserFeedback(
            publication_id=publication_id, original_label=original_label,
            corrected_label=corrected_label,
            text_snippet=(text_snippet or "")[:5000] or None,
            owner_id=None if owner_id == UNSCOPED else owner_id,
        )
        session.add(fb)
        session.flush()
        session.refresh(fb)
        session.expunge(fb)
    return fb


@with_retry()
def get_all_feedback(limit: int = 1000,
                     owner_id: Optional[int] = UNSCOPED) -> List[FeedbackItem]:
    limit = max(1, min(limit, 10000))
    with Session(engine) as session:
        rows = session.exec(
            select(UserFeedback).where(feedback_visibility_clause(owner_id))
            .order_by(UserFeedback.created_at.desc()).limit(limit)
        ).all()
        return [FeedbackItem(
            id=fb.id, publication_id=fb.publication_id,
            original_label=fb.original_label, corrected_label=fb.corrected_label,
            text_snippet=fb.text_snippet, created_at=_iso(fb.created_at),
        ) for fb in rows]


@with_retry()
def get_feedback_for_training() -> List[TrainingSample]:
    with Session(engine) as session:
        feedbacks = session.exec(
            select(UserFeedback).order_by(UserFeedback.created_at.asc())
        ).all()
        if not feedbacks:
            return []

        pub_ids = list({fb.publication_id for fb in feedbacks})
        pubs = session.exec(
            select(Publication).where(Publication.id.in_(pub_ids))
        ).all()
        by_id = {p.id: p for p in pubs}

    samples: List[TrainingSample] = []
    seen: set[Tuple[str, str]] = set()
    for fb in feedbacks:
        text_value = fb.text_snippet
        if not text_value:
            pub = by_id.get(fb.publication_id)
            if pub and pub.original_text:
                text_value = pub.original_text[:2000]
        if not text_value:
            continue
        key = (text_value, fb.corrected_label)
        if key in seen:
            continue
        seen.add(key)
        samples.append(TrainingSample(text=text_value, label=fb.corrected_label))
    return samples


@with_retry()
def count_feedback(owner_id: Optional[int] = UNSCOPED) -> Dict[str, int]:
    with Session(engine) as session:
        rows = session.exec(
            select(UserFeedback.corrected_label, func.count(UserFeedback.id))
            .where(feedback_visibility_clause(owner_id))
            .group_by(UserFeedback.corrected_label)
        ).all()
        return {label: int(count) for label, count in rows}


# ============================================================================
# СТАТИСТИКА
# ============================================================================
@with_retry()
def get_statistics(owner_id: Optional[int] = UNSCOPED) -> StatisticsData:
    cutoff = _utcnow() - timedelta(days=30)
    with Session(engine) as session:
        vis = visibility_clause(owner_id)
        total = session.exec(select(func.count(Publication.id)).where(
            Publication.deleted_at.is_(None), vis)).first() or 0
        with_emb = session.exec(select(func.count(Publication.id)).where(
            Publication.embedding_json.is_not(None),
            Publication.deleted_at.is_(None), vis)).first() or 0
        fb = session.exec(select(func.count(UserFeedback.id)).where(
            feedback_visibility_clause(owner_id))).first() or 0
        recent = session.exec(select(func.count(Publication.id)).where(
            Publication.created_at >= cutoff,
            Publication.deleted_at.is_(None), vis)).first() or 0
    return StatisticsData(
        total_publications=int(total), with_embeddings=int(with_emb),
        feedback_count=int(fb), recent_30d=int(recent),
        avg_per_day=round(int(recent) / 30.0, 2),
    )


def db_health() -> Dict[str, Any]:
    """Healthcheck / диагностика."""
    info: Dict[str, Any] = {
        "db_file": str(DB_FILE),
        "size_mb": get_db_size_mb(),
        "fts5": _FTS_AVAILABLE,
        "json1": _JSON1_AVAILABLE,
    }
    try:
        with engine.connect() as conn:
            info["journal_mode"] = conn.exec_driver_sql("PRAGMA journal_mode").scalar()
            info["integrity"] = conn.exec_driver_sql("PRAGMA quick_check").scalar()
        info["publications"] = count_publications()
        info["ok"] = info.get("integrity") == "ok"
    except Exception as exc:  # noqa: BLE001
        info["ok"] = False
        info["error"] = str(exc)
    return info


# ============================================================================
# ҚОРҒА КӨШІРМЕ / ҚАЛПЫНА КЕЛТІРУ
# ============================================================================
def _sqlite_backup(source: Path, target: Path) -> None:
    """SQLite Backup API — WAL мазмұнын толық қамтиды, атомды."""
    target.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(source))
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def _sqlite_integrity(path: Path) -> str:
    conn = sqlite3.connect(str(path))
    try:
        row = conn.execute("PRAGMA integrity_check").fetchone()
        return str(row[0]) if row else "unknown"
    finally:
        conn.close()


def backup_database(backup_name: Optional[str] = None) -> Path:
    with _ADMIN_LOCK:
        if not DB_FILE.exists():
            raise DatabaseBackupError(f"Дерекқор файлы табылмады: {DB_FILE}")

        if backup_name is None:
            backup_name = f"backup_{_utcnow().strftime('%Y%m%d_%H%M%S')}"
        safe = "".join(c for c in backup_name if c.isalnum() or c in "-_")[:100]
        target = BACKUP_DIR / f"{safe or 'backup'}.sqlite"

        try:
            _sqlite_backup(DB_FILE, target)
            status = _sqlite_integrity(target)
            if status != "ok":
                target.unlink(missing_ok=True)
                raise DatabaseBackupError(f"Көшірме бүтін емес: {status}")
            logger.info("💾 Қорға көшірме: %s (%.2f MB)",
                        target, target.stat().st_size / 1024 / 1024)
            return target
        except DatabaseBackupError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise DatabaseBackupError(f"Қорға көшірме сәтсіз: {exc}") from exc


def restore_database(backup_path: Path) -> bool:
    backup_path = Path(backup_path)
    if not backup_path.exists():
        logger.error("❌ Көшірме табылмады: %s", backup_path)
        return False

    with _ADMIN_LOCK:
        status = _sqlite_integrity(backup_path)
        if status != "ok":
            raise DatabaseIntegrityError(f"Көшірме бүтін емес: {status}")

        try:
            if DB_FILE.exists():
                safety = BACKUP_DIR / f"pre_restore_{_utcnow().strftime('%Y%m%d_%H%M%S')}.sqlite"
                _sqlite_backup(DB_FILE, safety)
                logger.info("🛡️ Pre-restore көшірме: %s", safety)

            engine.dispose()

            # МАҢЫЗДЫ: ескі WAL/SHM жойылмаса — дерек бүлінеді
            for suffix in ("-wal", "-shm", "-journal"):
                Path(str(DB_FILE) + suffix).unlink(missing_ok=True)

            shutil.copy2(backup_path, DB_FILE)

            for suffix in ("-wal", "-shm", "-journal"):
                Path(str(DB_FILE) + suffix).unlink(missing_ok=True)

            _EMBEDDINGS.invalidate()
            logger.info("♻️ Дерекқор қалпына келтірілді: %s", backup_path)
            return True
        except Exception as exc:  # noqa: BLE001
            raise DatabaseError(f"Қалпына келтіру сәтсіз: {exc}") from exc


def vacuum_database() -> None:
    with _ADMIN_LOCK:
        try:
            with engine.connect() as conn:
                conn = conn.execution_options(isolation_level="AUTOCOMMIT")
                conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
                conn.exec_driver_sql("VACUUM")
            logger.info("🧹 VACUUM орындалды")
        except SQLAlchemyError as exc:
            raise DatabaseError(f"VACUUM сәтсіз: {exc}") from exc


def integrity_check() -> bool:
    try:
        with engine.connect() as conn:
            row = conn.exec_driver_sql("PRAGMA integrity_check").fetchone()
        status = str(row[0]).strip().lower() if row else "unknown"
        if status == "ok":
            logger.info("✅ Дерекқор бүтіндігі: OK")
            return True
        raise DatabaseIntegrityError(f"Дерекқор бүлінген: {status}")
    except SQLAlchemyError as exc:
        raise DatabaseIntegrityError(f"Integrity check сәтсіз: {exc}") from exc


@with_retry()
def cleanup_old_feedback(days: int = 90) -> int:
    cutoff = _utcnow() - timedelta(days=max(1, days))
    with get_session() as session:
        count = session.exec(
            select(func.count(UserFeedback.id))
            .where(UserFeedback.created_at < cutoff)
        ).first() or 0
        if count == 0:
            return 0
        session.exec(sa_delete(UserFeedback).where(UserFeedback.created_at < cutoff))
    logger.info("🧹 %d ескі кері байланыс тазартылды (>%d күн)", count, days)
    return int(count)


def get_db_size_mb() -> float:
    total = 0
    for suffix in ("", "-wal", "-shm"):
        path = Path(str(DB_FILE) + suffix)
        if path.exists():
            total += path.stat().st_size
    return round(total / (1024 * 1024), 2)


# ============================================================================
# ЭКСПОРТ (streaming + keyset pagination)
# ============================================================================
def _iter_items(
    include_deleted: bool = False, chunk: int = EXPORT_CHUNK
) -> Iterator[PublicationListItem]:
    last_id = 0
    while True:
        with Session(engine) as session:
            query = select(Publication).where(Publication.id > last_id)
            if not include_deleted:
                query = query.where(Publication.deleted_at.is_(None))
            rows = session.exec(
                query.order_by(Publication.id.asc()).limit(chunk)
            ).all()
            if not rows:
                return
            items = [_to_item(p) for p in rows]
            last_id = int(rows[-1].id)
        yield from items


def export_publications_json(
    output_path: Path, include_deleted: bool = False
) -> int:
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = output_path.with_suffix(output_path.suffix + ".tmp")

    count = 0
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write("[\n")
            for item in _iter_items(include_deleted):
                if count:
                    handle.write(",\n")
                handle.write(json.dumps(item, ensure_ascii=False, indent=2))
                count += 1
            handle.write("\n]\n")
            handle.flush()
        tmp.replace(output_path)
        logger.info("📤 %d публикация экспортталды: %s", count, output_path)
        return count
    except (OSError, TypeError, ValueError) as exc:
        tmp.unlink(missing_ok=True)
        raise DatabaseError(f"Экспорт сәтсіз: {exc}") from exc


# ============================================================================
# ЖАБУ
# ============================================================================
def dispose_engine() -> None:
    try:
        with _ADMIN_LOCK:
            engine.dispose()
        logger.info("🔌 Дерекқор қосылымдары жабылды")
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️ Engine жабу сәтсіз: %s", exc)


__all__ = [
    # Модельдер
    "Publication", "UserFeedback", "SchemaVersion",
    # Типтер
    "PublicationListItem", "FeedbackItem", "TrainingSample", "StatisticsData",
    # Қателер
    "DatabaseError", "PublicationNotFoundError", "DuplicatePublicationError",
    "DatabaseIntegrityError", "DatabaseBackupError",
    # Негізгі
    "engine", "BASE_DIR", "DATA_DIR", "DB_FILE", "BACKUP_DIR", "DATABASE_URL",
    "init_db", "get_session", "dispose_engine",
    # CRUD
    "save_publication", "get_publication", "get_publication_by_filename",
    "update_publication", "delete_publication", "restore_publication",
    "list_publications", "count_publications",
    # Іздеу
    "search_publications_text", "semantic_search", "get_all_embeddings",
    "invalidate_embedding_cache",
    # Кері байланыс
    "save_feedback", "get_all_feedback", "get_feedback_for_training",
    "count_feedback", "cleanup_old_feedback",
    # Статистика / қызмет
    "get_statistics", "db_health", "integrity_check", "get_db_size_mb",
    "backup_database", "restore_database", "vacuum_database",
    "export_publications_json",
]