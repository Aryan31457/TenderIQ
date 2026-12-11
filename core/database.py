import sqlite3
import json
import re
import sys
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from config import DATABASE_PATH, DATABASE_URL
from core.db_backend import is_postgres_url, open_db_connection

DEFAULT_DB_PATH = DATABASE_PATH

_CLOSING_DATE_FORMATS = (
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%dT%H:%M:%S",
    "%d-%b-%Y %I:%M %p",
    "%d-%b-%Y %H:%M:%S",
    "%d-%b-%Y %H:%M",
    "%d-%b-%Y",
    "%d %b %Y %I:%M %p",
    "%d %b %Y %H:%M:%S",
    "%d %b %Y %H:%M",
    "%d %b %Y",
    "%d-%B-%Y %H:%M",
    "%d-%B-%Y",
    "%d %B %Y %H:%M",
    "%d %B %Y",
    "%d-%m-%Y %I:%M %p",
    "%d-%m-%Y %H:%M:%S",
    "%d-%m-%Y %H:%M",
    "%d-%m-%Y",
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y",
    "%d.%m.%Y",
    "%A, %B %d, %Y %I:%M:%S %p",
    "%A, %B %d, %Y",
    "%b %d %Y %I:%M:%S %p",
    "%b %d %Y",
)


def parse_closing_date(date_str: Optional[Any]) -> Optional[datetime]:
    """Parses diverse portal date/timestamp formats into a naive datetime, or returns None."""
    if not date_str:
        return None
    if isinstance(date_str, datetime):
        return date_str.replace(tzinfo=None)
    clean = re.sub(r"\s+", " ", str(date_str).strip())
    clean = re.sub(r"\s+\d+\.\d+.*$", "", clean).strip()
    # Normalize SQL Server style milliseconds like '3:00:00:000PM' -> '3:00:00 PM'
    clean = re.sub(r":\d{3}(?=[AP]M\b)", " ", clean, flags=re.IGNORECASE).strip()
    clean = re.sub(r"\s+", " ", clean)
    if not clean:
        return None

    for fmt in _CLOSING_DATE_FORMATS:
        try:
            return datetime.strptime(clean, fmt)
        except ValueError:
            pass

    try:
        iso_dt = datetime.fromisoformat(clean.replace("Z", "+00:00"))
        return iso_dt.replace(tzinfo=None)
    except ValueError:
        pass

    head_parts = clean.split("T")[0].split()
    part = head_parts[0] if head_parts else ""
    if part:
        for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d", "%d-%B-%Y", "%d/%m/%Y", "%d.%m.%Y"):
            try:
                return datetime.strptime(part, fmt)
            except ValueError:
                pass
    return None

def _safe_json_loads(raw: Optional[str], default: Any):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


class ConsIntDatabase:
    """
    Dual-backend persistence layer (PostgreSQL via DATABASE_URL, or SQLite fallback)
    for ConsInt Tender Intelligence Platform.
    """
    def __init__(self, db_path: Optional[Path] = None, database_url: Optional[str] = None):
        if database_url is not None:
            self.database_url = database_url.strip()
        elif db_path is not None:
            # Explicit db_path forces SQLite on that file (for isolated tests / migrations)
            self.database_url = ""
        else:
            self.database_url = DATABASE_URL
        self.is_postgres = is_postgres_url(self.database_url)
        self.db_path = Path(db_path or DEFAULT_DB_PATH)
        if not self.is_postgres:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._wal_initialized = False
        needs_seed = self.init_db()
        if needs_seed and self.is_postgres and db_path is None and DEFAULT_DB_PATH.exists():
            try:
                from core.db_migrate import migrate_sqlite_to_postgres
                migrate_sqlite_to_postgres(DEFAULT_DB_PATH, self.database_url, only_if_empty=True)
            except Exception:
                pass

    def get_connection(self):
        conn, self._wal_initialized = open_db_connection(
            db_path=self.db_path,
            database_url=self.database_url,
            wal_initialized=self._wal_initialized,
        )
        return conn

    def init_db(self) -> bool:
        """Initializes tables and indices. Returns True if PostgreSQL tenders table is empty."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            if conn.is_postgres:
                try:
                    reg = cursor.execute(
                        "SELECT to_regclass('public.tenders') IS NOT NULL AS t_ok, "
                        "to_regclass('public.portal_scrape_audit') IS NOT NULL AS a_ok, "
                        "(SELECT data_type FROM information_schema.columns WHERE table_name='tenders' AND column_name='relevance_score' LIMIT 1) AS rel_type"
                    ).fetchone()
                    if reg and reg["t_ok"] and reg["a_ok"] and reg["rel_type"] == "double precision":
                        has_rows = cursor.execute("SELECT EXISTS(SELECT 1 FROM tenders)").fetchone()[0]
                        return not bool(has_rows)
                except Exception:
                    pass

            # Master tenders table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS tenders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                portal_id TEXT NOT NULL,
                portal_name TEXT NOT NULL,
                tender_id TEXT NOT NULL,
                ref_no TEXT,
                title TEXT NOT NULL,
                organisation_chain TEXT,
                tender_value TEXT,
                published_date TEXT,
                closing_date TEXT,
                opening_date TEXT,
                link TEXT,
                is_matched BOOLEAN DEFAULT 0,
                is_low_similarity BOOLEAN DEFAULT 0,
                low_similarity_score REAL DEFAULT 0.0,
                low_similarity_keywords TEXT DEFAULT '',
                relevance_score DOUBLE PRECISION DEFAULT 0,
                highest_tier INTEGER,
                products_json TEXT,
                deep_extracted BOOLEAN DEFAULT 0,
                is_target BOOLEAN DEFAULT 0,
                target_notes TEXT DEFAULT '',
                target_stage TEXT DEFAULT '⭐ Target Lead',
                tender_fee TEXT DEFAULT '',
                status TEXT DEFAULT 'ACTIVE',
                first_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(portal_id, tender_id)
            );
            """)

            # Column migrations for existing SQLite tables
            if not conn.is_postgres:
                for col_sql in [
                    "ALTER TABLE tenders ADD COLUMN is_low_similarity BOOLEAN DEFAULT 0;",
                    "ALTER TABLE tenders ADD COLUMN low_similarity_score REAL DEFAULT 0.0;",
                    "ALTER TABLE tenders ADD COLUMN low_similarity_keywords TEXT DEFAULT '';",
                    "ALTER TABLE tenders ADD COLUMN is_target BOOLEAN DEFAULT 0;",
                    "ALTER TABLE tenders ADD COLUMN target_notes TEXT DEFAULT '';",
                    "ALTER TABLE tenders ADD COLUMN target_stage TEXT DEFAULT '⭐ Target Lead';",
                    "ALTER TABLE tenders ADD COLUMN tender_fee TEXT DEFAULT '';"
                ]:
                    try:
                        cursor.execute(col_sql)
                    except Exception:
                        pass

            # Keyword matches table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS tender_matches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tender_id_ref INTEGER NOT NULL,
                product TEXT NOT NULL,
                tier INTEGER NOT NULL,
                keyword TEXT NOT NULL,
                match_type TEXT NOT NULL,
                matched_field TEXT NOT NULL,
                similarity_score REAL DEFAULT 100.0,
                matched_segment TEXT,
                weight REAL DEFAULT 0.0,
                FOREIGN KEY(tender_id_ref) REFERENCES tenders(id) ON DELETE CASCADE
            );
            """)

            # Deep specifications table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS tender_specifications (
                tender_id_ref INTEGER PRIMARY KEY,
                basic_details_json TEXT,
                covers_json TEXT,
                fee_details_json TEXT,
                emd_details_json TEXT,
                work_items_json TEXT,
                critical_dates_json TEXT,
                authority_json TEXT,
                nit_documents_json TEXT,
                work_documents_json TEXT,
                downloads_json TEXT,
                FOREIGN KEY(tender_id_ref) REFERENCES tenders(id) ON DELETE CASCADE
            );
            """)

            # Cron audit runs table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS cron_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                portals_scanned INTEGER DEFAULT 0,
                total_tenders_fetched INTEGER DEFAULT 0,
                new_tenders_inserted INTEGER DEFAULT 0,
                new_matches_found INTEGER DEFAULT 0,
                errors_json TEXT
            );
            """)

            # Portal scrape audit table (ensures fresh DBs never crash Portals & Health)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS portal_scrape_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                portal_id TEXT NOT NULL,
                portal_name TEXT NOT NULL,
                url TEXT NOT NULL,
                pattern TEXT NOT NULL,
                status TEXT NOT NULL,
                error_message TEXT,
                tenders_extracted INTEGER DEFAULT 0,
                matches_found INTEGER DEFAULT 0,
                execution_seconds REAL DEFAULT 0.0,
                audited_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """)

            # Create performance indices
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_tenders_matched ON tenders(is_matched);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_tenders_score ON tenders(relevance_score DESC);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_tenders_closing ON tenders(closing_date);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_matches_prod ON tender_matches(product);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_matches_tier ON tender_matches(tier);")

            # Schema migration helper for existing databases
            if conn.is_postgres:
                for alter_pg in (
                    "ALTER TABLE tenders ALTER COLUMN relevance_score TYPE DOUBLE PRECISION",
                    "ALTER TABLE tender_matches ALTER COLUMN weight TYPE DOUBLE PRECISION",
                ):
                    try:
                        cursor.execute("SAVEPOINT sp_alter_col")
                        cursor.execute(alter_pg)
                        cursor.execute("RELEASE SAVEPOINT sp_alter_col")
                    except Exception:
                        cursor.execute("ROLLBACK TO SAVEPOINT sp_alter_col")
            else:
                try:
                    cursor.execute("ALTER TABLE tender_matches ADD COLUMN similarity_score REAL DEFAULT 100.0;")
                except Exception:
                    pass
                try:
                    cursor.execute("ALTER TABLE tender_matches ADD COLUMN matched_segment TEXT DEFAULT '';")
                except Exception:
                    pass

            conn.commit()
            if conn.is_postgres:
                has_rows = cursor.execute("SELECT EXISTS(SELECT 1 FROM tenders)").fetchone()[0]
                return not bool(has_rows)
            return False

    def upsert_tender(self, tender: Dict[str, Any], evaluation: Optional[Dict[str, Any]] = None) -> int:
        """
        Inserts or updates a tender and its keyword match evaluation.
        Returns the database row id.
        """
        portal_id = tender.get("portal_id", "")
        tender_id = tender.get("Tender ID") or tender.get("Ref No") or tender.get("Title")
        if not tender_id:
            return -1

        is_matched = 1 if (evaluation and evaluation.get("is_matched")) else 0
        is_low_sim = 1 if (evaluation and evaluation.get("is_low_similarity")) else 0
        low_sim_score = evaluation.get("low_similarity_score", 0.0) if evaluation else 0.0
        low_sim_kw = ", ".join(evaluation.get("low_similarity_tags", [])) if evaluation else ""

        score = evaluation.get("relevance_score", 0) if evaluation else 0
        highest_tier = evaluation.get("highest_tier") if evaluation else None
        products_json = json.dumps(evaluation.get("products", [])) if evaluation else "[]"
        deep_extracted = 1 if tender.get("basic_details") or tender.get("covers") else 0

        with self.get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute("""
            INSERT INTO tenders (
                portal_id, portal_name, tender_id, ref_no, title,
                organisation_chain, tender_value, published_date,
                closing_date, opening_date, link, is_matched,
                is_low_similarity, low_similarity_score, low_similarity_keywords,
                relevance_score, highest_tier, products_json, deep_extracted, last_seen_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(portal_id, tender_id) DO UPDATE SET
                ref_no = COALESCE(NULLIF(excluded.ref_no, ''), tenders.ref_no),
                title = COALESCE(NULLIF(excluded.title, ''), tenders.title),
                organisation_chain = COALESCE(NULLIF(excluded.organisation_chain, ''), tenders.organisation_chain),
                published_date = COALESCE(NULLIF(excluded.published_date, ''), tenders.published_date),
                closing_date = COALESCE(NULLIF(excluded.closing_date, ''), tenders.closing_date),
                opening_date = COALESCE(NULLIF(excluded.opening_date, ''), tenders.opening_date),
                link = COALESCE(NULLIF(excluded.link, ''), tenders.link),
                is_matched = excluded.is_matched,
                is_low_similarity = excluded.is_low_similarity,
                low_similarity_score = excluded.low_similarity_score,
                low_similarity_keywords = excluded.low_similarity_keywords,
                relevance_score = excluded.relevance_score,
                highest_tier = excluded.highest_tier,
                products_json = excluded.products_json,
                deep_extracted = MAX(tenders.deep_extracted, excluded.deep_extracted),
                last_seen_at = CURRENT_TIMESTAMP;
            """, (
                portal_id,
                tender.get("source_portal", ""),
                tender_id,
                tender.get("Ref No", ""),
                tender.get("Title", ""),
                tender.get("Organisation Chain", ""),
                str(tender.get("Tender Value (INR)", "")),
                tender.get("Published Date", ""),
                tender.get("Closing Date", ""),
                tender.get("Opening Date", ""),
                tender.get("Link", ""),
                is_matched,
                is_low_sim,
                low_sim_score,
                low_sim_kw,
                score,
                highest_tier,
                products_json,
                deep_extracted
            ))

            row_id = cursor.lastrowid
            if not row_id:
                # If updated, fetch existing row id
                cursor.execute("SELECT id FROM tenders WHERE portal_id = ? AND tender_id = ?", (portal_id, tender_id))
                r = cursor.fetchone()
                row_id = r["id"] if r else -1

            # Insert matches if any
            if evaluation and evaluation.get("matched_records") and row_id > 0:
                cursor.execute("DELETE FROM tender_matches WHERE tender_id_ref = ?", (row_id,))
                for m in evaluation["matched_records"]:
                    cursor.execute("""
                    INSERT INTO tender_matches (
                        tender_id_ref, product, tier, keyword, match_type, matched_field,
                        similarity_score, matched_segment, weight
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        row_id,
                        m["product"],
                        m["tier"],
                        m["keyword"],
                        m["match_type"],
                        m["matched_field"],
                        m.get("similarity_score", 100.0),
                        m.get("matched_segment", ""),
                        m.get("contribution", m.get("weight", 0.0))
                    ))

            # Store deep specs if present
            if deep_extracted and row_id > 0:
                cursor.execute("""
                INSERT INTO tender_specifications (
                    tender_id_ref, basic_details_json, covers_json, fee_details_json,
                    emd_details_json, work_items_json, critical_dates_json, authority_json,
                    nit_documents_json, work_documents_json, downloads_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(tender_id_ref) DO UPDATE SET
                    basic_details_json = excluded.basic_details_json,
                    covers_json = excluded.covers_json,
                    fee_details_json = excluded.fee_details_json,
                    emd_details_json = excluded.emd_details_json,
                    work_items_json = excluded.work_items_json,
                    critical_dates_json = excluded.critical_dates_json,
                    authority_json = excluded.authority_json,
                    nit_documents_json = excluded.nit_documents_json,
                    work_documents_json = excluded.work_documents_json,
                    downloads_json = excluded.downloads_json;
                """, (
                    row_id,
                    json.dumps(tender.get("basic_details", {})),
                    json.dumps(tender.get("covers", [])),
                    json.dumps(tender.get("fee_details", {})),
                    json.dumps(tender.get("emd_fee_details", {})),
                    json.dumps(tender.get("work_item_details", {})),
                    json.dumps(tender.get("critical_dates", {})),
                    json.dumps(tender.get("tender_inviting_authority", {})),
                    json.dumps(tender.get("nit_documents", [])),
                    json.dumps(tender.get("work_item_documents", [])),
                    json.dumps(tender.get("downloads", {}))
                ))

            conn.commit()
            return row_id

    def get_all_tenders(
        self,
        search_query: Optional[str] = None,
        only_matched: bool = False,
        limit: int = 200
    ) -> List[Dict[str, Any]]:
        """Queries all real tenders stored in the database, ordered by published date or recency."""
        query = """
        SELECT t.*, 
               GROUP_CONCAT(DISTINCT tm.keyword || ' (' || ROUND(tm.similarity_score, 0) || '% via ' || tm.matched_field || ')') as matched_keywords_with_sim,
               GROUP_CONCAT(DISTINCT tm.keyword) as matched_keywords,
               GROUP_CONCAT(DISTINCT tm.product) as matched_products
        FROM tenders t
        LEFT JOIN tender_matches tm ON t.id = tm.tender_id_ref
        WHERE 1=1
        """
        params = []
        if only_matched:
            query += " AND t.is_matched = 1"

        if search_query:
            query += " AND (t.title LIKE ? OR t.organisation_chain LIKE ? OR t.tender_id LIKE ? OR tm.keyword LIKE ?)"
            wildcard = f"%{search_query}%"
            params.extend([wildcard, wildcard, wildcard, wildcard])

        query += " GROUP BY t.id ORDER BY t.last_seen_at DESC, t.id DESC LIMIT ?"
        params.append(limit)

        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            rows = cursor.fetchall()
            results = []
            for r in rows:
                item = dict(r)
                item["products"] = _safe_json_loads(item.get("products_json"), [])
                item["keywords_list"] = item["matched_keywords"].split(",") if item.get("matched_keywords") else []
                results.append(item)
            return results

    def get_matched_tenders(
        self,
        product: Optional[str] = None,
        max_tier: Optional[int] = None,
        min_score: Optional[int] = None,
        search_query: Optional[str] = None,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        """Queries matched tenders with keyword tags, similarity scores, and filters."""
        query = """
        SELECT t.*, 
               GROUP_CONCAT(DISTINCT tm.keyword || ' (' || ROUND(tm.similarity_score, 0) || '% via ' || tm.matched_field || ')') as matched_keywords_with_sim,
               GROUP_CONCAT(DISTINCT tm.keyword) as matched_keywords,
               GROUP_CONCAT(DISTINCT tm.product) as matched_products
        FROM tenders t
        JOIN tender_matches tm ON t.id = tm.tender_id_ref
        WHERE t.is_matched = 1
        """
        params = []

        if product and product != "All Products":
            query += " AND tm.product = ?"
            params.append(product)

        if max_tier and max_tier in (1, 2, 3):
            query += " AND t.highest_tier <= ?"
            params.append(max_tier)

        if min_score:
            query += " AND t.relevance_score >= ?"
            params.append(min_score)

        if search_query:
            query += " AND (t.title LIKE ? OR t.organisation_chain LIKE ? OR tm.keyword LIKE ?)"
            wildcard = f"%{search_query}%"
            params.extend([wildcard, wildcard, wildcard])

        query += " GROUP BY t.id ORDER BY t.relevance_score DESC, t.id DESC LIMIT ?"
        params.append(limit)

        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            rows = cursor.fetchall()

            results = []
            for r in rows:
                item = dict(r)
                item["products"] = _safe_json_loads(item.get("products_json"), [])
                item["keywords_list"] = item["matched_keywords"].split(",") if item.get("matched_keywords") else []
                results.append(item)
            return results

    def get_tender_specs(self, tender_db_id: int) -> Optional[Dict[str, Any]]:
        """Fetches full deep specification payload for a tender."""
        return self.get_tender_specs_batch([tender_db_id]).get(tender_db_id)

    def get_tender_specs_batch(self, tender_db_ids: List[int]) -> Dict[int, Dict[str, Any]]:
        """Fetches deep specification payloads for multiple tender DB IDs in a single query."""
        ids = [int(i) for i in tender_db_ids if i is not None]
        if not ids:
            return {}
        placeholders = ",".join("?" for _ in ids)
        out: Dict[int, Dict[str, Any]] = {}
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                f"SELECT * FROM tender_specifications WHERE tender_id_ref IN ({placeholders})",
                ids,
            )
            for r in cursor.fetchall():
                out[r["tender_id_ref"]] = {
                    "basic_details": _safe_json_loads(r["basic_details_json"], {}),
                    "covers": _safe_json_loads(r["covers_json"], []),
                    "fee_details": _safe_json_loads(r["fee_details_json"], {}),
                    "emd_details": _safe_json_loads(r["emd_details_json"], {}),
                    "work_items": _safe_json_loads(r["work_items_json"], {}),
                    "critical_dates": _safe_json_loads(r["critical_dates_json"], {}),
                    "authority": _safe_json_loads(r["authority_json"], {}),
                    "nit_documents": _safe_json_loads(r["nit_documents_json"], []),
                    "work_documents": _safe_json_loads(r["work_documents_json"], []),
                    "downloads": _safe_json_loads(r["downloads_json"], {}),
                }
        return out

    def upsert_tender_specs(self, tender_db_id: int, specs: Dict[str, Any]):
        """Upserts full deep specification payload for a tender into SQLite."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO tender_specifications (
                tender_id_ref, basic_details_json, covers_json, fee_details_json,
                emd_details_json, work_items_json, critical_dates_json, authority_json,
                nit_documents_json, work_documents_json, downloads_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(tender_id_ref) DO UPDATE SET
                basic_details_json = excluded.basic_details_json,
                covers_json = excluded.covers_json,
                fee_details_json = excluded.fee_details_json,
                emd_details_json = excluded.emd_details_json,
                work_items_json = excluded.work_items_json,
                critical_dates_json = excluded.critical_dates_json,
                authority_json = excluded.authority_json,
                nit_documents_json = excluded.nit_documents_json,
                work_documents_json = excluded.work_documents_json,
                downloads_json = excluded.downloads_json;
            """, (
                tender_db_id,
                json.dumps(specs.get("basic_details", {})),
                json.dumps(specs.get("covers", [])),
                json.dumps(specs.get("fee_details", {})),
                json.dumps(specs.get("emd_fee_details", specs.get("emd_details", {}))),
                json.dumps(specs.get("work_item_details", specs.get("work_items", {}))),
                json.dumps(specs.get("critical_dates", {})),
                json.dumps(specs.get("tender_inviting_authority", specs.get("authority", {}))),
                json.dumps(specs.get("nit_documents", [])),
                json.dumps(specs.get("work_item_documents", specs.get("work_documents", []))),
                json.dumps(specs.get("downloads", {}))
            ))
            fee_obj = specs.get("fee_details") or {}
            fee_val = fee_obj.get("Tender Fee in ₹") or fee_obj.get("tender_fee") or fee_obj.get("Fee") or ""
            if fee_val:
                cursor.execute("UPDATE tenders SET deep_extracted = 1, tender_fee = ? WHERE id = ?", (str(fee_val), tender_db_id))
            else:
                cursor.execute("UPDATE tenders SET deep_extracted = 1 WHERE id = ?", (tender_db_id,))
            conn.commit()

    def get_kpi_stats(self) -> Dict[str, Any]:
        """Calculates executive KPI statistics for the ConsInt Platform."""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute("""
            SELECT
                COUNT(*) AS total_tenders,
                COALESCE(SUM(CASE WHEN is_matched = 1 THEN 1 ELSE 0 END), 0) AS matched_tenders,
                COALESCE(SUM(CASE WHEN highest_tier = 1 AND is_matched = 1 THEN 1 ELSE 0 END), 0) AS tier1_count,
                COALESCE(SUM(CASE WHEN is_low_similarity = 1 AND is_matched = 0 THEN 1 ELSE 0 END), 0) AS low_sim_count,
                COALESCE(SUM(CASE WHEN is_target = 1 THEN 1 ELSE 0 END), 0) AS target_count
            FROM tenders;
            """)
            agg = cursor.fetchone()
            total_tenders = int(agg["total_tenders"] or 0)
            matched_tenders = int(agg["matched_tenders"] or 0)
            tier1_count = int(agg["tier1_count"] or 0)
            low_sim_count = int(agg["low_sim_count"] or 0)
            target_count = int(agg["target_count"] or 0)

            # Product breakdown
            cursor.execute("""
            SELECT tm.product, COUNT(DISTINCT tm.tender_id_ref) as count
            FROM tender_matches tm
            GROUP BY tm.product;
            """)
            prod_counts = {r["product"]: r["count"] for r in cursor.fetchall()}

            return {
                "total_tenders": total_tenders,
                "matched_tenders": matched_tenders,
                "low_sim_count": low_sim_count,
                "tier1_count": tier1_count,
                "target_count": target_count,
                "ciphr_count": prod_counts.get("CIPHR", 0),
                "consintiq_count": prod_counts.get("ConsintIQ", 0),
                "consintrisk_count": prod_counts.get("ConsintRisk", 0),
                "crosscutting_count": prod_counts.get("Cross-cutting", 0),
            }

    def set_target_status(self, tender_db_id: int, is_target: bool, notes: str = "", stage: str = "⭐ Target Lead") -> bool:
        """Sets or toggles the target/wishlist status of a tender, with optional notes and stage."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE tenders 
                SET is_target = ?, target_notes = ?, target_stage = ? 
                WHERE id = ?
            """, (1 if is_target else 0, notes, stage, tender_db_id))
            conn.commit()
            return True

    def get_target_tenders(
        self,
        search_query: Optional[str] = None,
        limit: int = 200
    ) -> List[Dict[str, Any]]:
        """Queries all tenders marked as target / wishlist."""
        query = """
        SELECT t.*, 
               GROUP_CONCAT(DISTINCT tm.keyword || ' (' || ROUND(tm.similarity_score, 0) || '% via ' || tm.matched_field || ')') as matched_keywords_with_sim,
               GROUP_CONCAT(DISTINCT tm.keyword) as matched_keywords,
               GROUP_CONCAT(DISTINCT tm.product) as matched_products
        FROM tenders t
        LEFT JOIN tender_matches tm ON t.id = tm.tender_id_ref
        WHERE t.is_target = 1
        """
        params = []
        if search_query:
            query += " AND (t.title LIKE ? OR t.organisation_chain LIKE ? OR t.tender_id LIKE ? OR tm.keyword LIKE ? OR t.target_notes LIKE ?)"
            wildcard = f"%{search_query}%"
            params.extend([wildcard, wildcard, wildcard, wildcard, wildcard])

        query += " GROUP BY t.id ORDER BY t.relevance_score DESC, t.id DESC LIMIT ?"
        params.append(limit)

        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            rows = cursor.fetchall()
            results = []
            for r in rows:
                item = dict(r)
                item["products"] = _safe_json_loads(item.get("products_json"), [])
                item["keywords_list"] = item["matched_keywords"].split(",") if item.get("matched_keywords") else []
                results.append(item)
            return results

    def get_low_similarity_tenders(
        self,
        search_query: Optional[str] = None,
        min_score: Optional[float] = None,
        limit: int = 200
    ) -> List[Dict[str, Any]]:
        """Queries tenders that have low or moderate similarity (exploratory leads)."""
        query = """
        SELECT t.*
        FROM tenders t
        WHERE t.is_low_similarity = 1 AND t.is_matched = 0
        """
        params = []
        if min_score:
            query += " AND t.low_similarity_score >= ?"
            params.append(min_score)

        if search_query:
            query += " AND (t.title LIKE ? OR t.organisation_chain LIKE ? OR t.tender_id LIKE ? OR t.low_similarity_keywords LIKE ?)"
            wildcard = f"%{search_query}%"
            params.extend([wildcard, wildcard, wildcard, wildcard])

        query += " ORDER BY t.low_similarity_score DESC, t.id DESC LIMIT ?"
        params.append(limit)

        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            rows = cursor.fetchall()
            results = []
            for r in rows:
                item = dict(r)
                item["products"] = _safe_json_loads(item.get("products_json"), [])
                item["keywords_list"] = [k.strip() for k in item["low_similarity_keywords"].split(",") if k.strip()] if item.get("low_similarity_keywords") else []
                results.append(item)
            return results

    def get_match_evidence(self, tender_db_id: int) -> List[Dict[str, Any]]:
        """Returns structured evidence records showing exactly how, where, and why each keyword matched."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT keyword, product, tier, similarity_score, matched_field, matched_segment, match_type, weight
            FROM tender_matches
            WHERE tender_id_ref = ?
            ORDER BY tier ASC, similarity_score DESC;
            """, (tender_db_id,))
            return [dict(r) for r in cursor.fetchall()]

    def get_expired_summary(self) -> Dict[str, int]:
        """Counts tenders whose closing_date is strictly before today."""
        today = datetime.now().date()
        expired_non_target = 0
        expired_targets = 0
        with self.get_connection() as conn:
            rows = conn.execute("SELECT closing_date, is_target FROM tenders").fetchall()
            for r in rows:
                dt = parse_closing_date(r["closing_date"])
                if dt and dt.date() < today:
                    if r["is_target"]:
                        expired_targets += 1
                    else:
                        expired_non_target += 1
        return {
            "expired_non_target": expired_non_target,
            "expired_targets": expired_targets,
            "expired_total": expired_non_target + expired_targets,
        }

    def delete_expired_tenders(self, include_targets: bool = False) -> int:
        """Deletes tenders whose closing_date is before today and returns the deleted count."""
        today = datetime.now().date()
        with self.get_connection() as conn:
            rows = conn.execute("SELECT id, closing_date, is_target FROM tenders").fetchall()
            expired_ids = [
                int(r["id"])
                for r in rows
                if (dt := parse_closing_date(r["closing_date"])) is not None
                and dt.date() < today
                and (include_targets or not r["is_target"])
            ]
            if not expired_ids:
                return 0

            cursor = conn.cursor()
            for i in range(0, len(expired_ids), 500):
                chunk = expired_ids[i:i + 500]
                placeholders = ",".join("?" for _ in chunk)
                cursor.execute(f"DELETE FROM tender_matches WHERE tender_id_ref IN ({placeholders})", chunk)
                cursor.execute(f"DELETE FROM tender_specifications WHERE tender_id_ref IN ({placeholders})", chunk)
                cursor.execute(f"DELETE FROM tenders WHERE id IN ({placeholders})", chunk)
            conn.commit()
            return len(expired_ids)

if __name__ == "__main__":
    db = ConsIntDatabase()
    print("ConsInt database initialized at:", db.db_path)
    stats = db.get_kpi_stats()
    print("Initial KPI Stats:", stats)
