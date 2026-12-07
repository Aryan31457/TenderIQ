import os
import re
import sys
import time
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Dict, Any, List

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from master_scraper import MasterScraper
from adapters.gem import GeMAdapter
from core.matcher import ConsIntKeywordMatcher
from core.database import ConsIntDatabase

CUTOFF_DATE = (datetime.now() - timedelta(days=9)).replace(hour=0, minute=0, second=0, microsecond=0)

GEM_SEARCH_QUERIES = [
    "",  # Latest bids overall
    "HMIS",
    "hospital",
    "healthcare",
    "medical",
    "fraud",
    "insurance",
    "claim",
    "TPA",
    "software",
    "system integrator",
    "managed service",
    "analytics",
    "artificial intelligence",
    "digitization",
    "digitisation",
    "empanelment",
    "monitoring agency",
    "audit agency",
    "document management",
    "ABDM",
    "PMJAY",
]

def parse_any_date(val: str) -> Optional[datetime]:
    if not val:
        return None
    s = re.sub(r"\s+", " ", str(val)).strip()
    # ISO format from GeM: 2026-11-28T15:00:00Z
    iso_m = re.match(r"^(\d{4}-\d{2}-\d{2})", s)
    if iso_m:
        try:
            return datetime.strptime(iso_m.group(1), "%Y-%m-%d")
        except ValueError:
            pass
    # Common Indian portal formats
    for fmt in ("%d-%m-%Y", "%d-%b-%Y", "%d-%B-%Y", "%d/%m/%Y", "%d.%m.%Y"):
        m = re.search(r"(\d{1,2}[-/.](?:[A-Za-z]{3,9}|\d{1,2})[-/.]\d{4})", s)
        if m:
            token = m.group(1).replace("/", "-").replace(".", "-")
            try:
                return datetime.strptime(token, fmt)
            except ValueError:
                pass
    return None

def within_last_10_days(tender: Dict[str, Any]) -> bool:
    pub_raw = str(tender.get("Published Date", "") or "").strip()
    if not pub_raw:
        # Portals like ISRO do not list a published date on the notice board; keep active listings
        return True
    dt = parse_any_date(pub_raw)
    if not dt:
        return True
    return dt >= CUTOFF_DATE

def run_10_day_extraction():
    start_time = datetime.now()
    print("=" * 75)
    print("  CONSINT FULL 53-PORTAL 10-DAY EXTRACTION (WITH UMBRELLA KEYWORDS)")
    print(f"  Window: {CUTOFF_DATE.strftime('%Y-%m-%d')} to {start_time.strftime('%Y-%m-%d')} (10 days incl. today)")
    print("=" * 75)

    ms = MasterScraper()
    matcher = ConsIntKeywordMatcher()
    db = ConsIntDatabase()
    print(f"Loaded {len(matcher.rules)} keyword rules from {matcher.csv_path}")

    # Clean up old broken BSNL placeholder rows whose IDs were S.No before table fix
    with db.get_connection() as conn:
        conn.execute("DELETE FROM tenders WHERE portal_id='central_psu_bsnl' AND title='CORPORATE OFFICE'")
        conn.commit()

    portals = ms.registry.get_all()
    all_extracted: List[Dict[str, Any]] = []
    matched_tenders: List[Dict[str, Any]] = []
    portal_summary: List[Dict[str, Any]] = []

    seen_keys = set()
    total_high = 0
    total_low = 0

    for idx, p in enumerate(portals, 1):
        pid = p["id"]
        pname = p["name"]
        pattern = p["pattern"]
        print(f"\n[{idx}/{len(portals)}] {pname} ({pid}) [{pattern}]")
        t0 = time.time()

        try:
            if pattern == "GeM_Marketplace":
                gem_adapter = GeMAdapter(p)
                raw_tenders: List[Dict[str, Any]] = []
                gem_seen = set()
                for q in GEM_SEARCH_QUERIES:
                    lim = 300 if q == "" else 30
                    pgs = 30 if q == "" else 3
                    try:
                        chunk = gem_adapter.scrape(limit=lim, max_pages=pgs, search_bid=q)
                        for item in chunk:
                            tid = item.get("Tender ID")
                            if tid and tid not in gem_seen:
                                gem_seen.add(tid)
                                raw_tenders.append(item)
                    except Exception as qe:
                        print(f"    GeM query '{q}' note: {qe}")
                tenders = [t for t in raw_tenders if within_last_10_days(t)]
                print(f"    GeM raw={len(raw_tenders)}, within 10-day window={len(tenders)}")

            elif pattern == "NIC_GePNIC":
                raw_tenders = ms.scrape_portal(
                    pid, limit=300, max_pages=15, extract_deep=False, suppress_irrelevant=False
                )
                tenders = [t for t in raw_tenders if within_last_10_days(t)]
                print(f"    GePNIC raw={len(raw_tenders)}, within 10-day window={len(tenders)}")

            else:
                raw_tenders = ms.scrape_portal(
                    pid, limit=500, max_pages=10, extract_deep=False, suppress_irrelevant=False
                )
                tenders = [t for t in raw_tenders if within_last_10_days(t)]
                print(f"    {pattern} raw={len(raw_tenders)}, within 10-day window={len(tenders)}")

            p_high = 0
            p_low = 0
            for t in tenders:
                tid = t.get("Tender ID") or t.get("Ref No") or t.get("Title")
                key = (pid, tid)
                if key in seen_keys:
                    continue
                seen_keys.add(key)

                ev = matcher.evaluate_tender(t)
                db.upsert_tender(t, ev)
                all_extracted.append(t)

                if ev["is_matched"]:
                    p_high += 1
                    total_high += 1
                    matched_tenders.append({**t, "_match": ev})
                    print(f"    [HIGH MATCH] [{tid}] {t.get('Title', '')[:70]} (Score: {ev['relevance_score']}, Tags: {ev['summary_tags']})")
                elif ev.get("is_low_similarity"):
                    p_low += 1
                    total_low += 1

            dur = round(time.time() - t0, 1)
            portal_summary.append({
                "portal_id": pid,
                "portal_name": pname,
                "pattern": pattern,
                "status": "PASS",
                "tenders_10d": len(tenders),
                "high_matches": p_high,
                "low_sim_leads": p_low,
                "seconds": dur,
            })
            print(f"    --> Saved {len(tenders)} tenders in {dur}s (High={p_high}, LowSim={p_low})")

        except Exception as e:
            dur = round(time.time() - t0, 1)
            err = str(e).strip().splitlines()[0][:140]
            portal_summary.append({
                "portal_id": pid,
                "portal_name": pname,
                "pattern": pattern,
                "status": "FAIL",
                "error": err,
                "tenders_10d": 0,
                "seconds": dur,
            })
            print(f"    --> Unavailable/Error ({dur}s): {err}")

    # Export 10-day dataset and any high matches
    if all_extracted:
        paths = ms.export_results(all_extracted, prefix="last10days_tenders")
        print("\nExported 10-day dataset:")
        for fmt, pth in paths.items():
            print(f"  {fmt.upper()}: {pth}")

    if matched_tenders:
        clean_matches = [{k: v for k, v in m.items() if k != "_match"} for m in matched_tenders]
        mpaths = ms.export_results(clean_matches, prefix="z_last10days_matches")
        print("\nExported 10-day high matches:")
        for fmt, pth in mpaths.items():
            print(f"  {fmt.upper()}: {pth}")

    # Log run summary to cron_runs
    errs = [f"{s['portal_id']}: {s.get('error', '')}" for s in portal_summary if s["status"] == "FAIL"]
    with db.get_connection() as conn:
        conn.execute(
            """
            INSERT INTO cron_runs (
                portals_scanned, total_tenders_fetched, new_tenders_inserted, new_matches_found, errors_json
            ) VALUES (?, ?, ?, ?, ?);
            """,
            (
                sum(1 for s in portal_summary if s["status"] == "PASS"),
                len(all_extracted),
                len(all_extracted),
                total_high,
                json.dumps(errs),
            ),
        )
        conn.commit()

    total_dur = round((datetime.now() - start_time).total_seconds(), 1)
    print("\n" + "=" * 75)
    print("  10-DAY EXTRACTION COMPLETE")
    print("=" * 75)
    print(f"  Portals Succeeded:     {sum(1 for s in portal_summary if s['status']=='PASS')}/{len(portals)}")
    print(f"  Total 10-Day Tenders:  {len(all_extracted)}")
    print(f"  High-Confidence Match: {total_high}")
    print(f"  Low-Similarity Leads:  {total_low}")
    print(f"  Duration:              {total_dur}s")
    print("=" * 75)

if __name__ == "__main__":
    run_10_day_extraction()
