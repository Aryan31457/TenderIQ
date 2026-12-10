import sys
import os
import json
import time
from pathlib import Path
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from master_scraper import MasterScraper
from core.matcher import ConsIntKeywordMatcher
from core.database import ConsIntDatabase
from core.registry import PortalRegistry
from config import EXPORTS_DIR

def run_comprehensive_audit(limit_per_portal: int = 5, resume: bool = True, retry_failed: bool = False):
    """
    Executes real live scraping across tender portals from India_Tender_Portals.xlsx.
    Records Pass/Fail status, error logs, real tenders fetched, and keyword matches.
    """
    start_time = datetime.now()
    ms = MasterScraper()
    matcher = ConsIntKeywordMatcher()
    db = ConsIntDatabase()
    registry = ms.registry
    portals = registry.get_all()

    already_audited = set()
    if resume:
        with db.get_connection() as conn:
            cursor = conn.cursor()
            if retry_failed:
                # Only skip portals whose LATEST audit status is PASS
                cursor.execute("""
                SELECT portal_name, status FROM portal_scrape_audit ORDER BY id DESC
                """)
                latest_map = {}
                for row in cursor.fetchall():
                    if row[0] not in latest_map:
                        latest_map[row[0]] = row[1]
                already_audited = {pname for pname, st in latest_map.items() if st == "PASS"}
            else:
                cursor.execute("SELECT portal_name FROM portal_scrape_audit")
                already_audited = {r[0] for r in cursor.fetchall()}

    print(f"\n========================================================")
    print(f"  STARTING REAL DATA SCRAPING AUDIT ACROSS {len(portals)} PORTALS")
    print(f"  Time: {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
    if resume and already_audited:
        print(f"  Resuming: {len(already_audited)} portals already audited in database")
    print(f"========================================================\n")

    audit_records = []
    total_real_tenders = 0
    total_matches = 0

    # Ensure portal_scrape_audit table exists in database
    with db.get_connection() as conn:
        conn.cursor().execute("""
        CREATE TABLE IF NOT EXISTS portal_scrape_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            portal_id TEXT NOT NULL,
            portal_name TEXT NOT NULL,
            url TEXT NOT NULL,
            pattern TEXT NOT NULL,
            status TEXT NOT NULL, -- PASS or FAIL
            error_message TEXT,
            tenders_extracted INTEGER DEFAULT 0,
            matches_found INTEGER DEFAULT 0,
            execution_seconds REAL DEFAULT 0.0,
            audited_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """)
        conn.commit()

    for idx, p in enumerate(portals, 1):
        p_id = p["id"]
        p_name = p["name"]
        p_url = p["url"]
        pattern = p["pattern"]

        if resume and p_name in already_audited:
            print(f"[{idx}/{len(portals)}] Skipping (already audited): {p_name}")
            continue

        print(f"\n[{idx}/{len(portals)}] Probing Portal: {p_name} ({p_id})")
        print(f"     URL: {p_url} | Pattern: {pattern}")

        p_start = time.time()
        record = {
            "index": idx,
            "portal_id": p_id,
            "portal_name": p_name,
            "url": p_url,
            "active_url": p["active_url"],
            "pattern": pattern,
            "status": "FAIL",
            "error_message": "",
            "tenders_extracted": 0,
            "matches_found": 0,
            "execution_seconds": 0.0
        }

        try:
            # Execute live scrape with AI CAPTCHA solving
            tenders = ms.scrape_portal(
                p_id,
                limit=limit_per_portal,
                extract_deep=False,
                download_docs=False
            )

            p_duration = round(time.time() - p_start, 1)
            record["execution_seconds"] = p_duration
            record["tenders_extracted"] = len(tenders)

            if len(tenders) > 0:
                record["status"] = "PASS"
                total_real_tenders += len(tenders)
                print(f"     >>> PASS: Extracted {len(tenders)} real tenders in {p_duration}s")

                # Match against ConsInt 346 keywords
                portal_matches = 0
                for t in tenders:
                    # Enrich tender with permanent portal search link
                    tid = t.get("Tender ID") or t.get("Ref No")
                    if pattern == "NIC_GePNIC":
                        base_root = t.get("Link", p_url).split("/nicgep/")[0].split("/eprocure/")[0].rstrip("/")
                        t["portal_search_url"] = f"{base_root}/nicgep/app?page=FrontEndAdvancedSearch&service=page"
                    elif pattern == "Karnataka_KPPP":
                        t["portal_search_url"] = "https://kppp.karnataka.gov.in"
                    elif pattern == "GeM_Marketplace":
                        t["portal_search_url"] = "https://bidplus.gem.gov.in/all-bids"
                    else:
                        t["portal_search_url"] = p_url

                    # Evaluate keyword match
                    evaluation = matcher.evaluate_tender(t)
                    if evaluation["is_matched"]:
                        portal_matches += 1
                        total_matches += 1
                        print(f"     [MATCH] '{t.get('Title')[:50]}' (Score: {evaluation['relevance_score']}, Products: {evaluation['products']})")

                    # Upsert real tender to database
                    db.upsert_tender(t, evaluation)

                record["matches_found"] = portal_matches

            else:
                record["status"] = "PASS"  # Connected and parsed, but no active records returned
                record["error_message"] = "No active tenders listed at this time"
                print(f"     >>> PASS (Zero listings): Portal responded but listed 0 active tenders in {p_duration}s")

        except Exception as e:
            p_duration = round(time.time() - p_start, 1)
            record["execution_seconds"] = p_duration
            record["status"] = "FAIL"
            err_str = str(e).strip()
            # Clean up error string
            if "Timeout" in err_str or "timeout" in err_str:
                record["error_message"] = "Connection / Navigation Timeout (Server slow or blocked)"
            elif "Failed to pass CAPTCHA" in err_str:
                record["error_message"] = "CAPTCHA resolution limit exceeded"
            elif "NameResolutionError" in err_str or "getaddrinfo failed" in err_str or "ERR_NAME_NOT_RESOLVED" in err_str:
                record["error_message"] = "DNS Name Resolution Failed (Domain inactive)"
            elif "ConnectionResetError" in err_str or "Connection reset" in err_str or "ERR_CONNECTION_RESET" in err_str or "ERR_CONNECTION_CLOSED" in err_str or "10054" in err_str:
                record["error_message"] = "Connection forcibly closed by remote host (IP / Cipher filter)"
            elif "HTTP 500" in err_str or "HTTP 503" in err_str or "HTTP 404" in err_str:
                record["error_message"] = err_str[:120]
            elif "403" in err_str or "Forbidden" in err_str:
                record["error_message"] = "HTTP 403 Forbidden (WAF / Access Control Gate)"
            else:
                record["error_message"] = err_str[:120]

            print(f"     >>> FAIL ({p_duration}s): {record['error_message']}")

        # Save record to SQLite
        with db.get_connection() as conn:
            conn.cursor().execute("""
            INSERT INTO portal_scrape_audit (
                portal_id, portal_name, url, pattern, status, error_message,
                tenders_extracted, matches_found, execution_seconds
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, (
                record["portal_id"],
                record["portal_name"],
                record["url"],
                record["pattern"],
                record["status"],
                record["error_message"],
                record["tenders_extracted"],
                record["matches_found"],
                record["execution_seconds"]
            ))
            conn.commit()

        audit_records.append(record)

    total_duration = round((datetime.now() - start_time).total_seconds(), 1)
    passed_count = sum(1 for r in audit_records if r["status"] == "PASS")
    failed_count = sum(1 for r in audit_records if r["status"] == "FAIL")

    print("\n========================================================")
    print(f"  AUDIT EXECUTION COMPLETED IN {total_duration}s")
    print(f"  Total Portals: {len(portals)} | Passed: {passed_count} | Failed: {failed_count}")
    print(f"  Total Real Tenders Extracted: {total_real_tenders}")
    print(f"  Total ConsInt Matches Found: {total_matches}")
    print("========================================================\n")

    # Export audit results to JSON
    audit_file = EXPORTS_DIR / f"portal_audit_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(audit_file, "w", encoding="utf-8") as f:
        json.dump({
            "summary": {
                "total_portals": len(portals),
                "passed_count": passed_count,
                "failed_count": failed_count,
                "pass_rate_pct": round(passed_count / len(portals) * 100, 1),
                "total_real_tenders": total_real_tenders,
                "total_matches": total_matches,
                "duration_seconds": total_duration,
                "audited_at": datetime.now().isoformat()
            },
            "portals": audit_records
        }, f, indent=2)

    print(f"Audit report saved to: {audit_file}")
    return audit_records

if __name__ == "__main__":
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    run_comprehensive_audit(limit_per_portal=limit)
