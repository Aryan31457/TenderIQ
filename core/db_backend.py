import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence


def is_postgres_url(url: Optional[str]) -> bool:
    if not url:
        return False
    u = str(url).strip().lower()
    return u.startswith("postgresql://") or u.startswith("postgres://")


def normalize_postgres_url(url: str) -> str:
    u = str(url).strip()
    if u.startswith("postgres://"):
        return "postgresql://" + u[len("postgres://"):]
    return u


def _replace_qmark_placeholders(sql: str, escape_percent_mode: str = "none") -> str:
    """Replaces SQLite '?' placeholders outside single-quoted string literals with '%s'.

    escape_percent_mode:
      - 'none': keep '%' untouched (raw/unparameterized queries)
      - 'outside': double '%' only outside quotes (pg8000 parameterized queries)
      - 'all': double '%' both inside and outside quotes (psycopg v3 parameterized queries)
    """
    out = []
    in_quote = False
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_quote and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_quote = not in_quote
        elif ch == "?" and not in_quote:
            out.append("%s")
        elif ch == "%" and (
            escape_percent_mode == "all" or (escape_percent_mode == "outside" and not in_quote)
        ):
            out.append("%%")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _rewrite_group_concat(sql: str) -> str:
    """Rewrites SQLite GROUP_CONCAT(...) with arbitrary nested parentheses to PostgreSQL STRING_AGG(...)."""
    pattern = re.compile(r"\bGROUP_CONCAT\s*\(", flags=re.IGNORECASE)
    pos = 0
    parts = []
    while True:
        match = pattern.search(sql, pos)
        if not match:
            parts.append(sql[pos:])
            break
        parts.append(sql[pos:match.start()])
        i = match.end()
        depth = 1
        in_quote = False
        n = len(sql)
        while i < n and depth > 0:
            ch = sql[i]
            if ch == "'":
                if in_quote and i + 1 < n and sql[i + 1] == "'":
                    i += 2
                    continue
                in_quote = not in_quote
            elif not in_quote:
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
            i += 1
        if depth != 0:
            parts.append(sql[match.start():])
            break
        inner = sql[match.end():i - 1].strip()
        if re.match(r"^DISTINCT\s+", inner, flags=re.IGNORECASE):
            expr = re.sub(r"^DISTINCT\s+", "", inner, count=1, flags=re.IGNORECASE).strip()
            parts.append(f"STRING_AGG(DISTINCT ({expr})::TEXT, ',')")
        else:
            parts.append(f"STRING_AGG(({inner})::TEXT, ',')")
        pos = i
    return "".join(parts)


def translate_sql_for_postgres(sql: str, escape_percent_mode: str = "none") -> str:
    """Translates SQLite-flavored SQL statements to valid PostgreSQL SQL."""
    s = _replace_qmark_placeholders(sql, escape_percent_mode=escape_percent_mode)
    s = re.sub(r"\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b", "SERIAL PRIMARY KEY", s, flags=re.IGNORECASE)
    s = re.sub(r"\bBOOLEAN\s+DEFAULT\s+([01])\b", r"SMALLINT DEFAULT \1", s, flags=re.IGNORECASE)
    s = re.sub(
        r"\bMAX\s*\(\s*tenders\.deep_extracted\s*,\s*excluded\.deep_extracted\s*\)",
        "GREATEST(tenders.deep_extracted, excluded.deep_extracted)",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"\bROUND\s*\(\s*tm\.similarity_score\s*,\s*0\s*\)",
        "ROUND(CAST(tm.similarity_score AS NUMERIC), 0)",
        s,
        flags=re.IGNORECASE,
    )
    s = _rewrite_group_concat(s)
    if re.match(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\b", s, flags=re.IGNORECASE):
        s = re.sub(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\b", "INSERT INTO", s, flags=re.IGNORECASE).rstrip().rstrip(";")
        s += " ON CONFLICT DO NOTHING;"
    return s


class CompatRow(dict):
    """Row mapping supporting both dict['col'] / dict(row) and tuple-style row[0]."""

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


class CompatCursor:
    """Unified cursor wrapper across sqlite3 and psycopg."""

    def __init__(self, raw_cursor, is_postgres: bool):
        self._cur = raw_cursor
        self._is_postgres = is_postgres
        self._is_psycopg = is_postgres and type(raw_cursor).__module__.startswith("psycopg")

    def execute(self, sql: str, params: Sequence[Any] = ()):
        if self._is_postgres:
            param_tuple = tuple(params) if params is not None else ()
            escape_mode = "none" if not param_tuple else ("all" if self._is_psycopg else "outside")
            pg_sql = translate_sql_for_postgres(sql, escape_percent_mode=escape_mode)
            if param_tuple:
                self._cur.execute(pg_sql, param_tuple)
            else:
                # Omit empty params so neither psycopg nor pg8000 parses literal '%'
                self._cur.execute(pg_sql)
        else:
            self._cur.execute(sql, tuple(params) if params is not None else ())
        return self

    def executemany(self, sql: str, seq_of_params: Iterable[Sequence[Any]]):
        rows = [tuple(p) for p in seq_of_params]
        if not rows:
            return self
        if self._is_postgres:
            escape_mode = "all" if self._is_psycopg else "outside"
            pg_sql = translate_sql_for_postgres(sql, escape_percent_mode=escape_mode).strip().rstrip(";")
            m = re.match(
                r"^(INSERT\s+INTO\s+\S+\s*\([^)]+\)\s*VALUES\s*)\(([^)]+)\)(.*)$",
                pg_sql,
                flags=re.IGNORECASE | re.DOTALL,
            )
            if m:
                prefix, ph_group, suffix = m.group(1), m.group(2).strip(), m.group(3)
                row_tpl = f"({ph_group})"
                chunk_size = 100
                for i in range(0, len(rows), chunk_size):
                    chunk = rows[i:i + chunk_size]
                    bulk_sql = prefix + ", ".join(row_tpl for _ in chunk) + suffix
                    flat_params = [val for r in chunk for val in r]
                    self._cur.execute(bulk_sql, tuple(flat_params))
                return self
            self._cur.executemany(pg_sql, rows)
        else:
            self._cur.executemany(sql, rows)
        return self

    def _wrap_row(self, row):
        if row is None:
            return None
        if isinstance(row, CompatRow):
            return row
        if isinstance(row, dict):
            return CompatRow(row)
        if isinstance(row, sqlite3.Row):
            return CompatRow({k: row[k] for k in row.keys()})
        if self._cur.description:
            cols = [d[0] for d in self._cur.description]
            return CompatRow(zip(cols, row))
        return row

    def fetchone(self):
        return self._wrap_row(self._cur.fetchone())

    def fetchall(self):
        return [self._wrap_row(r) for r in self._cur.fetchall()]

    @property
    def lastrowid(self) -> Optional[int]:
        if self._is_postgres:
            return None
        return getattr(self._cur, "lastrowid", None)

    @property
    def rowcount(self) -> int:
        return getattr(self._cur, "rowcount", -1)


_PG_POOL_LOCK = threading.Lock()
_PG_POOL: dict[str, list[tuple[Any, float]]] = {}


class CompatConnection:
    """Unified connection wrapper supporting `with db.get_connection() as conn:` on SQLite & PostgreSQL."""

    def __init__(self, raw_conn, is_postgres: bool, pool_key: Optional[str] = None):
        self._conn = raw_conn
        self.is_postgres = is_postgres
        self._pool_key = pool_key
        self._broken = False

    def cursor(self) -> CompatCursor:
        return CompatCursor(self._conn.cursor(), self.is_postgres)

    def execute(self, sql: str, params: Sequence[Any] = ()) -> CompatCursor:
        cur = self.cursor()
        try:
            cur.execute(sql, params)
        except Exception:
            self._broken = True
            raise
        return cur

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        if self._pool_key and not self._broken:
            with _PG_POOL_LOCK:
                bucket = _PG_POOL.setdefault(self._pool_key, [])
                if len(bucket) < 4:
                    bucket.append((self._conn, time.monotonic()))
                    return
        try:
            self._conn.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            if exc_type is None:
                self._conn.commit()
            else:
                self._broken = True
                self._conn.rollback()
        except Exception:
            self._broken = True
        finally:
            self.close()


def _acquire_postgres_conn(database_url: str):
    pg_url = normalize_postgres_url(database_url)
    with _PG_POOL_LOCK:
        bucket = _PG_POOL.get(pg_url)
        while bucket:
            raw_conn, last_used = bucket.pop()
            if (time.monotonic() - last_used) < 60.0:
                return raw_conn, pg_url
            try:
                cur = raw_conn.cursor()
                cur.execute("SELECT 1")
                raw_conn.commit()
                return raw_conn, pg_url
            except Exception:
                try:
                    raw_conn.close()
                except Exception:
                    pass
    return _connect_postgres(pg_url), pg_url


def _connect_postgres(pg_url: str):
    """Connects to PostgreSQL using psycopg if loadable, else pure-Python pg8000."""
    try:
        import psycopg  # noqa: WPS433

        return psycopg.connect(pg_url, connect_timeout=15)
    except ImportError:
        import ssl
        from urllib.parse import parse_qs, unquote, urlparse
        import pg8000.dbapi

        parsed = urlparse(pg_url)
        qs = parse_qs(parsed.query)
        sslmode = qs.get("sslmode", ["require"])[0].lower()
        ssl_ctx = None if sslmode == "disable" else ssl.create_default_context()
        return pg8000.dbapi.connect(
            user=unquote(parsed.username or ""),
            password=unquote(parsed.password or ""),
            host=parsed.hostname,
            port=parsed.port or 5432,
            database=(parsed.path or "/").lstrip("/") or "postgres",
            ssl_context=ssl_ctx,
            timeout=15,
        )


def open_db_connection(
    db_path: Optional[Path] = None,
    database_url: Optional[str] = None,
    wal_initialized: bool = False,
):
    """Opens a CompatConnection to PostgreSQL if database_url is set, else SQLite."""
    if is_postgres_url(database_url):
        conn, pg_url = _acquire_postgres_conn(database_url)
        return CompatConnection(conn, is_postgres=True, pool_key=pg_url), wal_initialized

    if db_path is None:
        raise ValueError("db_path is required when DATABASE_URL is not configured.")
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000;")
    if not wal_initialized:
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
        except Exception:
            pass
        wal_initialized = True
    return CompatConnection(conn, is_postgres=False), wal_initialized
