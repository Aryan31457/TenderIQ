import sqlite3
from pathlib import Path
from typing import Dict

from core.db_backend import is_postgres_url, open_db_connection


_SERIAL_TABLES = (
    "tenders",
    "tender_matches",
    "cron_runs",
    "portal_scrape_audit",
    "kb_keywords",
    "kb_authorities",
    "kb_tender_types",
    "kb_category_mappings",
    "kb_boolean_queries",
)


def migrate_sqlite_to_postgres(
    sqlite_path: Path,
    database_url: str,
    only_if_empty: bool = False,
) -> Dict[str, int]:
    """
    Idempotently copies data from local SQLite into PostgreSQL and resets SERIAL sequences.
    Returns a dict of table -> migrated row count.
    """
    src_path = Path(sqlite_path)
    if not src_path.exists():
        raise FileNotFoundError(f"Source SQLite DB not found: {src_path}")
    if not is_postgres_url(database_url):
        raise ValueError("A valid postgresql:// DATABASE_URL is required.")

    src = sqlite3.connect(src_path, timeout=30.0)
    src.row_factory = sqlite3.Row
    pg_conn, _ = open_db_connection(database_url=database_url)
    migrated: Dict[str, int] = {}

    try:
        with pg_conn:
            if only_if_empty:
                cnt = pg_conn.execute("SELECT COUNT(*) FROM tenders").fetchone()[0]
                if cnt > 0:
                    return {}

            src_tables = {
                r[0]
                for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            pg_tables = {
                r[0]
                for r in pg_conn.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                ).fetchall()
            }

            ordered_tables = [
                ("tenders", "ON CONFLICT (portal_id, tender_id) DO NOTHING"),
                ("tender_matches", "ON CONFLICT (id) DO NOTHING"),
                ("tender_specifications", "ON CONFLICT (tender_id_ref) DO NOTHING"),
                ("cron_runs", "ON CONFLICT (id) DO NOTHING"),
                ("portal_scrape_audit", "ON CONFLICT (id) DO NOTHING"),
                ("kb_keywords", "ON CONFLICT (keyword_lower) DO NOTHING"),
                ("kb_authorities", "ON CONFLICT (authority_group, state_or_ut, entity_name) DO NOTHING"),
                ("kb_tender_types", "ON CONFLICT (keyword) DO NOTHING"),
                ("kb_category_mappings", "ON CONFLICT (business_category) DO NOTHING"),
                ("kb_boolean_queries", "ON CONFLICT (name) DO NOTHING"),
            ]

            for tbl, conflict_clause in ordered_tables:
                if tbl not in src_tables or tbl not in pg_tables:
                    continue
                rows = src.execute(f"SELECT * FROM {tbl}").fetchall()
                if not rows:
                    migrated[tbl] = 0
                    continue
                cols = list(rows[0].keys())
                col_list = ", ".join(cols)
                placeholders = ", ".join("?" for _ in cols)
                sql = f"INSERT INTO {tbl} ({col_list}) VALUES ({placeholders}) {conflict_clause}"
                batch = [tuple(r[c] for c in cols) for r in rows]
                cur = pg_conn.cursor()
                for i in range(0, len(batch), 250):
                    cur.executemany(sql, batch[i:i + 250])
                migrated[tbl] = len(batch)

            # Advance SERIAL sequences so subsequent inserts never collide on id
            for tbl in _SERIAL_TABLES:
                if tbl in pg_tables:
                    pg_conn.execute(
                        f"SELECT setval(pg_get_serial_sequence('{tbl}', 'id'), COALESCE((SELECT MAX(id) FROM {tbl}), 1), (SELECT COUNT(*) > 0 FROM {tbl}))"
                    )
    finally:
        src.close()

    return migrated
