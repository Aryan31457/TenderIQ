import gc
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.background_sync import BackgroundSyncManager
from core.database import ConsIntDatabase, parse_closing_date
from core.db_backend import translate_sql_for_postgres
from core.matcher import ConsIntKeywordMatcher
from core.registry import PortalRegistry, normalize_portal_url
from adapters.gepnic import GePNICAdapter, _is_maintenance_html


class CoreSmokeTests(unittest.TestCase):
    def test_registry_loads_bundled_portals(self):
        registry = PortalRegistry()
        portals = registry.get_all()
        self.assertGreaterEqual(len(portals), 50)
        self.assertIn("NIC_GePNIC", registry.list_patterns())

    def test_matcher_positive_and_negative(self):
        matcher = ConsIntKeywordMatcher()
        self.assertGreater(len(matcher.rules), 100)

        pos = matcher.evaluate_tender(
            {
                "Title": "Implementation of HMIS and ABDM Integration for Hospital",
                "Organisation Chain": "Ministry of Health",
            }
        )
        self.assertTrue(pos["is_matched"])

        neg = matcher.evaluate_tender(
            {
                "Title": "Construction of concrete road and culvert drain",
                "Organisation Chain": "Public Works Department",
            }
        )
        self.assertFalse(neg["is_matched"])

    def test_parse_closing_date_variants(self):
        self.assertIsNotNone(parse_closing_date("2026-12-03T13:00:00Z"))
        self.assertIsNotNone(parse_closing_date("05-Dec-2026 05:00 PM"))
        self.assertIsNotNone(parse_closing_date("04-01-2027 16:30:00"))
        self.assertIsNotNone(parse_closing_date("05.12.2026"))
        self.assertIsNotNone(parse_closing_date("Dec 15 2026 3:00:00:000PM"))
        self.assertIsNotNone(parse_closing_date("Monday, December 7, 2026 2:00:00 PM"))
        self.assertIsNotNone(parse_closing_date("10 Dec 2026"))
        self.assertIsNotNone(parse_closing_date("2026-12-10T11:30:00.000+05:30"))
        self.assertIsNotNone(parse_closing_date(datetime(2026, 12, 10, 18, 45, 17, 123456)))
        self.assertIsNone(parse_closing_date(""))
        self.assertIsNone(parse_closing_date("Refer NIT"))
        self.assertIsNone(parse_closing_date("Electrical Wing"))

        # Verify chronological ordering across mixed published_date formats
        samples = [
            {"id": 1, "published_date": "Electrical Wing", "first_seen_at": "2026-11-26 10:00:00"},
            {"id": 2, "published_date": "27-Nov-2026 11:00 AM", "first_seen_at": "2026-11-27 06:00:00"},
            {"id": 3, "published_date": "03-12-2026", "first_seen_at": "2026-12-04 09:55:27"},
            {"id": 4, "published_date": "2026-12-10T08:17:57Z", "first_seen_at": "2026-12-10 09:00:00"},
            {"id": 5, "published_date": "", "first_seen_at": "2026-12-11 10:00:00"},
        ]
        ordered = sorted(
            samples,
            key=lambda x: (
                parse_closing_date(x.get("published_date"))
                or parse_closing_date(x.get("first_seen_at"))
                or datetime.min,
                1 if parse_closing_date(x.get("published_date")) is not None else 0,
                int(x.get("id") or 0),
            ),
            reverse=True,
        )
        self.assertEqual([x["id"] for x in ordered], [5, 4, 3, 2, 1])

    def test_database_fresh_init_and_expired_cleanup(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            db = ConsIntDatabase(db_path=Path(td) / "nested" / "smoke.db")
            past = (datetime.now() - timedelta(days=5)).strftime("%d-%b-%Y %I:%M %p")
            future = (datetime.now() + timedelta(days=10)).strftime("%d-%b-%Y %I:%M %p")

            exp_id = db.upsert_tender(
                {
                    "portal_id": "p1",
                    "source_portal": "Portal 1",
                    "Tender ID": "T_EXPIRED",
                    "Title": "Expired Tender",
                    "Closing Date": past,
                }
            )
            tgt_exp_id = db.upsert_tender(
                {
                    "portal_id": "p1",
                    "source_portal": "Portal 1",
                    "Tender ID": "T_TARGET_EXPIRED",
                    "Title": "Expired Target Tender",
                    "Closing Date": past,
                }
            )
            db.set_target_status(tgt_exp_id, True)
            db.upsert_tender(
                {
                    "portal_id": "p1",
                    "source_portal": "Portal 1",
                    "Tender ID": "T_ACTIVE",
                    "Title": "Active Tender",
                    "Closing Date": future,
                }
            )

            summary = db.get_expired_summary()
            self.assertEqual(summary["expired_non_target"], 1)
            self.assertEqual(summary["expired_targets"], 1)

            deleted = db.delete_expired_tenders(include_targets=False)
            self.assertEqual(deleted, 1)
            remaining_ids = {t["id"] for t in db.get_all_tenders(limit=10)}
            self.assertNotIn(exp_id, remaining_ids)
            self.assertIn(tgt_exp_id, remaining_ids)

            with db.get_connection() as conn:
                cnt = conn.execute("SELECT COUNT(*) FROM portal_scrape_audit").fetchone()[0]
                self.assertEqual(cnt, 0)
            conn.close()
            del db
            gc.collect()

    def test_pid_liveness_check(self):
        mgr = BackgroundSyncManager()
        self.assertTrue(mgr._is_pid_alive(os.getpid()))
        self.assertFalse(mgr._is_pid_alive(999999))

    def test_postgres_sql_translation(self):
        ddl = "CREATE TABLE t (id INTEGER PRIMARY KEY AUTOINCREMENT, flag BOOLEAN DEFAULT 0)"
        pg_ddl = translate_sql_for_postgres(ddl)
        self.assertIn("SERIAL PRIMARY KEY", pg_ddl)
        self.assertIn("SMALLINT DEFAULT 0", pg_ddl)

        q = """
        SELECT t.*,
               GROUP_CONCAT(DISTINCT tm.keyword || ' (' || ROUND(tm.similarity_score, 0) || '% via ' || tm.matched_field || ')') AS kws
        FROM tenders t WHERE t.id = ? AND t.title != '?'
        """
        pg_q = translate_sql_for_postgres(q)
        self.assertIn("STRING_AGG(DISTINCT (", pg_q)
        self.assertIn("ROUND(CAST(tm.similarity_score AS NUMERIC), 0)", pg_q)
        self.assertIn("t.id = %s", pg_q)
        self.assertIn("t.title != '?'", pg_q)
        self.assertIn("'% via '", pg_q)

        pg_q_psycopg = translate_sql_for_postgres(q + " AND (10 % 3) = ?", escape_percent_mode="all")
        self.assertIn("'%% via '", pg_q_psycopg)
        self.assertIn("(10 %% 3) = %s", pg_q_psycopg)

        pg_q_pg8000 = translate_sql_for_postgres(q + " AND (10 % 3) = ?", escape_percent_mode="outside")
        self.assertIn("'% via '", pg_q_pg8000)
        self.assertIn("(10 %% 3) = %s", pg_q_pg8000)

        ins = "INSERT OR IGNORE INTO kb_keywords (keyword) VALUES (?)"
        pg_ins = translate_sql_for_postgres(ins)
        self.assertTrue(pg_ins.startswith("INSERT INTO kb_keywords"))
        self.assertIn("ON CONFLICT DO NOTHING", pg_ins)

    def test_portal_url_aliases_and_nggepnic_helpers(self):
        self.assertEqual(normalize_portal_url("https://www.nprocure.com/"), "https://tender.nprocure.com")
        self.assertEqual(normalize_portal_url("https://eprocure.andaman.gov.in"), "https://eprocure.andamannicobar.gov.in")
        self.assertEqual(normalize_portal_url("https://etender.ongc.co.in"), "https://tenders.ongc.co.in")
        self.assertEqual(normalize_portal_url("https://etenders.gov.in"), "https://etenders.gov.in")

        self.assertTrue(_is_maintenance_html("<html><body>Due to an emergency situation, the portal is currently under maintenance.</body></html>"))
        self.assertFalse(_is_maintenance_html("<html><body>Active Tenders</body></html>"))

        adapter = GePNICAdapter({"id": "p_test", "name": "Test GePNIC", "url": "https://etenders.gov.in", "active_url": "https://etenders.gov.in/eprocure/app", "pattern": "NIC_GePNIC"})
        mapped = adapter._map_nggepnic_dto([{
            "id": "abc",
            "tenderId": "2026_CPPP_123",
            "tenderRefNo": "REF/123",
            "tenderTitle": "Hospital Software",
            "orgChain": "Ministry of Health",
            "tenderValue": "10,00,000",
            "publishDate": "10-Dec-2026",
            "closingDate": "20-Dec-2026",
            "openingDate": "21-Dec-2026",
        }], "https://etenders.gov.in")
        self.assertEqual(len(mapped), 1)
        self.assertEqual(mapped[0]["Tender ID"], "2026_CPPP_123")
        self.assertEqual(mapped[0]["Link"], "https://etenders.gov.in/#/ActiveTenders")


if __name__ == "__main__":
    unittest.main()
