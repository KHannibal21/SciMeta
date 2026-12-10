#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta — БД эмбеддингтерін қайта есептеу.
==========================================
Embedder дообученнен кейін МІНДЕТТІ: ескі векторлар жаңа модельдің
кеңістігімен сәйкес келмейді, іздеу бұзылады.

Мәтін пайплайнмен БІРДЕЙ құрастырылады (build_embedding_input),
сондықтан жаңа жүктемелер мен қайта индексация бірдей вектор береді.

Қолдану:
    python scripts/reembed_all.py --dry-run
    python scripts/reembed_all.py
    python scripts/reembed_all.py --include-deleted --batch-size 64
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))
from app import env as _env  # noqa: F401

LOGS_DIR = BASE_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(
            LOGS_DIR / f"reembed_{datetime.now():%Y%m%d_%H%M%S}.log",
            encoding="utf-8"),
    ],
)
logger = logging.getLogger("reembed")

from sqlmodel import select  # noqa: E402

from app.database import (  # noqa: E402
    Publication, backup_database, get_session, invalidate_embedding_cache,
)
from app.nlp import ensure_models, models  # noqa: E402
from app.nlp.embeddings import (  # noqa: E402
    build_embedding_input, embedding_info, get_embeddings_batch,
)


def compose_text(pub: Publication) -> str:
    """Пайплайнмен бірдей мәтін: title + abstract + keywords, fallback original."""
    try:
        md = json.loads(pub.metadata_json) if pub.metadata_json else {}
    except (json.JSONDecodeError, TypeError):
        md = {}
    if not isinstance(md, dict):
        md = {}
    return build_embedding_input(
        md.get("title") or pub.title,
        md.get("abstract"),
        md.get("keywords") or [],
        pub.original_text or "",
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="SciMeta БД эмбеддингтерін қайта есептеу",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--include-deleted", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--no-backup", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    started = time.perf_counter()

    logger.info("📥 Модельдер жүктелуде...")
    ensure_models()
    info = embedding_info()
    logger.info("🧠 Embedder: %s", info)
    if not info.get("loaded"):
        logger.error("❌ Embedder жүктелмеді — қайта есептеу мүмкін емес")
        return 1
    if not info.get("prefix_required"):
        logger.warning("⚠️ Префикстер ӨШІРУЛІ. E5 үшін бұл қате — "
                       "embeddings.py::_needs_prefix() тексеріңіз")

    with get_session() as session:
        stmt = select(Publication)
        if not args.include_deleted:
            stmt = stmt.where(Publication.deleted_at.is_(None))
        stmt = stmt.order_by(Publication.id)
        rows = session.exec(stmt).all()
        if args.limit:
            rows = rows[:args.limit]
        items: List[Tuple[int, str, bool]] = []
        for pub in rows:
            text = compose_text(pub)
            items.append((int(pub.id), text, bool(pub.embedding_json)))

    total = len(items)
    ready = [(pid, txt) for pid, txt, _ in items if len(txt.strip()) >= 40]
    skipped = total - len(ready)
    had = sum(1 for _, _, flag in items if flag)

    logger.info("📊 Барлығы: %d | мәтіні бар: %d | мәтінсіз: %d | ескі векторы бар: %d",
                total, len(ready), skipped, had)
    if not ready:
        logger.warning("⚠️ Қайта есептейтін ештеңе жоқ")
        return 0

    if args.dry_run:
        logger.info("🔍 Dry run. Үлгі мәтін: %.200s", ready[0][1])
        logger.info("   Есептелетін векторлар: %d", len(ready))
        return 0

    if not args.no_backup:
        path = backup_database()
        logger.info("💾 Бэкап: %s", path.name)

    updated = failed = 0
    dims: Dict[int, int] = {}
    for start in range(0, len(ready), args.batch_size):
        chunk = ready[start:start + args.batch_size]
        ids = [pid for pid, _ in chunk]
        texts = [txt for _, txt in chunk]
        vectors = get_embeddings_batch(texts, mode="passage",
                                       batch_size=args.batch_size)

        payload: Dict[int, str] = {}
        for pid, vector in zip(ids, vectors):
            if vector is None:
                failed += 1
                continue
            dims[len(vector)] = dims.get(len(vector), 0) + 1
            payload[pid] = json.dumps(vector)

        if payload:
            with get_session() as session:
                for pid, blob in payload.items():
                    pub = session.get(Publication, pid)
                    if pub is None:
                        failed += 1
                        continue
                    pub.embedding_json = blob
                    pub.updated_at = datetime.now(timezone.utc)
                    session.add(pub)
                    updated += 1

        done = min(start + args.batch_size, len(ready))
        logger.info("   %d/%d (жаңартылды %d, қате %d)",
                    done, len(ready), updated, failed)

    invalidate_embedding_cache()

    elapsed = time.perf_counter() - started
    logger.info("=" * 72)
    logger.info("✅ Аяқталды: %.1f сек", elapsed)
    logger.info("   Жаңартылды: %d | Қате: %d | Мәтінсіз: %d", updated, failed, skipped)
    logger.info("   Өлшемдер: %s", dims)
    if len(dims) > 1:
        logger.error("❌ ӘРТҮРЛІ ӨЛШЕМДЕР! Іздеу бұзылады — модельді тексеріңіз")
    logger.info("⚠️  Backend-ті қайта іске қосыңыз немесе /ml/reload шақырыңыз")
    logger.info("=" * 72)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())