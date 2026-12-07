import os
import sys
import time
import json
from pathlib import Path
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from master_scraper import MasterScraper
from core.matcher import ConsIntKeywordMatcher
from core.database import ConsIntDatabase

# Portals known to host diverse IT, Health, and PSU procurement
NOVEMBER_SCAN_PORTALS = [
    ("central_portal_cppp_etenders_central_psus_and_autonomous_bodies", "CPPP Central eTenders"),
    ("state_maharashtra", "Maharashtra eProcurement"),
    ("state_kerala", "Kerala eTenders"),
    ("state_west_bengal", "West Bengal eTenders"),
    ("state_rajasthan", "Rajasthan eProcurement"),
    ("state_odisha", "Odisha Tenders"),
    ("state_punjab", "Punjab eProcurement"),
    ("state_haryana", "Haryana eTenders"),
    ("state_jharkhand", "Jharkhand eTenders"),
    ("state_himachal_pradesh", "Himachal Pradesh Tenders"),
    ("state_goa", "Goa eProcurement"),
    ("central_psu_coal_india_and_subsidiaries", "Coal India Limited"),
    ("central_psu_indian_oil_iocl", "Indian Oil Corporation"),
    ("central_psu_bhel", "BHEL"),
    ("central_organisation_isro", "ISRO"),
    ("central_psu_nhpc", "NHPC"),
    ("central_psu_bsnl", "BSNL")
]

def run_november_ingestion(limit_per_portal: int = 50, max_pages: int = 5):
    start_time = datetime.now()
    print("=" * 75)
    print("  CONSINT INGESTION: ALL ACTIVE TENDERS PUBLISHED IN NOVEMBER 2026")
    print(f"  Start Time: {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  Target Portals: {len(NOVEMBER_SCAN_PORTALS)}")
    print(f"  Limit Per Portal: {limit_per_portal} active tenders (up to {max_pages} pages)")
    print("=" * 75)

    ms = MasterScraper()
    matcher = ConsIntKeywordMatcher()
    db = ConsIntDatabase()

    total_scanned = 0
    total_fetched = 0
    high_matches = 0
    low_sim_matches = 0

    for idx, (p_id, p_label) in enumerate(NOVEMBER_SCAN_PORTALS, 1):
        print(f"\n[{idx}/{len(NOVEMBER_SCAN_PORTALS)}] Scanning {p_label} ({p_id})...")
        p_start = time.time()

        try:
            tenders = ms.scrape_portal(
                portal_id=p_id,
                limit=limit_per_portal,
                max_pages=max_pages,
                extract_deep=False,
                suppress_irrelevant=False
            )
            p_duration = round(time.time() - p_start, 1)
            total_scanned += 1
            total_fetched += len(tenders)
            print(f"    --> Extracted {len(tenders)} active tenders in {p_duration}s")

            p_high = 0
            p_low = 0
            for t in tenders:
                evaluation = matcher.evaluate_tender(t)
                if evaluation["is_matched"]:
                    p_high += 1
                    high_matches += 1
                    print(f"    🎯 HIGH MATCH: [{t.get('Tender ID')}] {t.get('Title')[:60]} (Score: {evaluation['relevance_score']})")
                elif evaluation.get("is_low_similarity"):
                    p_low += 1
                    low_sim_matches += 1
                    print(f"    🔍 LOW SIM LEAD: [{t.get('Tender ID')}] {t.get('Title')[:60]} (Sim: {evaluation['low_similarity_score']}%)")

                db.upsert_tender(t, evaluation)

            print(f"    Summary for {p_label}: High Matches = {p_high} | Low Sim Leads = {p_low} | All saved to DB")

        except Exception as e:
            p_duration = round(time.time() - p_start, 1)
            print(f"    ❌ Error scanning {p_label} after {p_duration}s: {e}")

    print("\n" + "=" * 75)
    print("  NOVEMBER ACTIVE TENDERS INGESTION COMPLETE")
    print("=" * 75)
    print(f"  Portals Scanned:       {total_scanned}/{len(NOVEMBER_SCAN_PORTALS)}")
    print(f"  Total Tenders Ingested:{total_fetched}")
    print(f"  High Confidence Matches:{high_matches}")
    print(f"  Low Similarity Leads:  {low_sim_matches}")
    print(f"  Total Duration:        {round((datetime.now() - start_time).total_seconds(), 1)}s")
    print("=" * 75)

if __name__ == "__main__":
    run_november_ingestion(limit_per_portal=40, max_pages=4)
