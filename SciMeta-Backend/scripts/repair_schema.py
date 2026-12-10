#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SciMeta — схема қалпына келтіру (owner_id + индекстер).
Идемпотентті: қайта іске қосуға болады.

Қолдану:
    python scripts/repair_schema.py
    python scripts/repair_schema.py --db data/db.sqlite --dry-run
"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB = BASE_DIR / "data" / "db.sqlite"
BACKUP_DIR = BASE_DIR / "data" / "backups"

TARGET_VERSION = 7


def columns(conn: sqlite3.Connection, table: str) -> set:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def indexes(conn: sqlite3.Connection, table: str) -> set:
    return {row[1] for row in conn.execute(f"PRAGMA index_list({table})")}


def tables(conn: sqlite3.Connection) -> set:
    return {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    )}


def main() -> int:
    parser = argparse.ArgumentParser(description="SciMeta schema repair")
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.is_absolute():
        db_path = (BASE_DIR / db_path).resolve()
    if not db_path.exists():
        print(f"❌ Дерекқор табылмады: {db_path}")
        return 1

    print("=" * 72)
    print(f"🔧 Schema repair: {db_path}")
    print("=" * 72)

    if not args.dry_run:
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        backup = BACKUP_DIR / f"pre_repair_{stamp}.sqlite"
        shutil.copy2(db_path, backup)
        print(f"🛡️  Backup: {backup}")

    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys=OFF")
    actions: list[str] = []

    try:
        existing_tables = tables(conn)
        for required in ("publications", "user_feedback"):
            if required not in existing_tables:
                print(f"❌ Кесте жоқ: {required}. Алдымен backend-ті іске қосыңыз.")
                return 1

        # ── 1. owner_id бағандары ──
        for table in ("publications", "user_feedback"):
            cols = columns(conn, table)
            if "owner_id" in cols:
                print(f"✅ {table}.owner_id бар")
            else:
                print(f"➕ {table}.owner_id қосылады")
                actions.append(f"ALTER TABLE {table} ADD COLUMN owner_id INTEGER")

        # ── 2. Ескі бірегей индексті алып тастау ──
        pub_indexes = indexes(conn, "publications")
        if "ux_publications_active_filename" in pub_indexes:
            print("➖ ux_publications_active_filename жойылады (owner-ға көшу)")
            actions.append("DROP INDEX IF EXISTS ux_publications_active_filename")

        # ── 3. Индекстер ──
        wanted = [
            ("ux_publications_active_owner_filename",
             "CREATE UNIQUE INDEX IF NOT EXISTS ux_publications_active_owner_filename "
             "ON publications (filename, COALESCE(owner_id, 0)) "
             "WHERE deleted_at IS NULL"),
            ("ix_publications_owner_id",
             "CREATE INDEX IF NOT EXISTS ix_publications_owner_id "
             "ON publications (owner_id)"),
            ("ix_publications_owner_created",
             "CREATE INDEX IF NOT EXISTS ix_publications_owner_created "
             "ON publications (owner_id, created_at)"),
            ("ix_publications_active_created",
             "CREATE INDEX IF NOT EXISTS ix_publications_active_created "
             "ON publications (deleted_at, created_at)"),
        ]
        pub_indexes = indexes(conn, "publications")
        for name, sql in wanted:
            if name in pub_indexes:
                print(f"✅ {name} бар")
            else:
                print(f"➕ {name} құрылады")
                actions.append(sql)

        fb_indexes = indexes(conn, "user_feedback")
        for name, sql in [
            ("ix_user_feedback_owner_id",
             "CREATE INDEX IF NOT EXISTS ix_user_feedback_owner_id "
             "ON user_feedback (owner_id)"),
            ("ix_user_feedback_pub_created",
             "CREATE INDEX IF NOT EXISTS ix_user_feedback_pub_created "
             "ON user_feedback (publication_id, created_at)"),
        ]:
            if name in fb_indexes:
                print(f"✅ {name} бар")
            else:
                print(f"➕ {name} құрылады")
                actions.append(sql)

        # ── 4. schema_version ──
        if "schema_version" not in tables(conn):
            actions.append(
                "CREATE TABLE IF NOT EXISTS schema_version ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "version INTEGER NOT NULL UNIQUE, "
                "applied_at DATETIME NOT NULL, "
                "description VARCHAR(500))"
            )
        row = conn.execute(
            "SELECT MAX(version) FROM schema_version"
        ).fetchone() if "schema_version" in tables(conn) else (None,)
        current = row[0] or 0
        print(f"📌 schema_version: {current} → {TARGET_VERSION}")
        if current < TARGET_VERSION:
            actions.append(
                "INSERT OR IGNORE INTO schema_version (version, applied_at, description) "
                f"VALUES ({TARGET_VERSION}, "
                f"'{datetime.now(timezone.utc).isoformat()}', 'owner_id repair')"
            )

        # ── 5. Орындау ──
        if args.dry_run:
            print("\n🔍 Dry run. Орындалатын SQL:")
            for sql in actions:
                print(f"   {sql}")
            return 0

        for sql in actions:
            conn.execute(sql)
        conn.commit()

        # ── 6. Тексеру ──
        print("\n" + "=" * 72)
        ok = True
        for table in ("publications", "user_feedback"):
            has = "owner_id" in columns(conn, table)
            print(f"{'✅' if has else '❌'} {table}.owner_id")
            ok = ok and has

        total = conn.execute(
            "SELECT COUNT(*) FROM publications WHERE deleted_at IS NULL"
        ).fetchone()[0]
        public = conn.execute(
            "SELECT COUNT(*) FROM publications "
            "WHERE deleted_at IS NULL AND owner_id IS NULL"
        ).fetchone()[0]
        print(f"📊 Белсенді жазбалар: {total} (публичный: {public})")

        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        print(f"{'✅' if integrity == 'ok' else '❌'} integrity: {integrity}")
        ok = ok and integrity == "ok"

        auth_tables = tables(conn)
        for t in ("users", "auth_sessions"):
            print(f"{'✅' if t in auth_tables else 'ℹ️ '} {t}"
                  + ("" if t in auth_tables else " — backend іске қосылғанда жасалады"))

        print("=" * 72)
        print("✅ Дайын. Backend-ті қайта іске қосыңыз." if ok else "❌ Проблемалар бар")
        return 0 if ok else 1

    except sqlite3.Error as exc:
        conn.rollback()
        print(f"❌ SQLite қатесі: {exc}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())