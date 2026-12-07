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
from core.parser import parse_tender_detail_page
import requests

# List of verified functional portals sorted by diversity across Central & States
ACTIVE_PORTALS_TO_SCAN = [
    ("central_portal_cppp_etenders_central_psus_and_autonomous_bodies", "CPPP Central PSUs"),
    ("central_psu_coal_india_and_subsidiaries", "Coal India Limited"),
    ("central_psu_indian_oil_iocl", "Indian Oil Corporation"),
    ("central_psu_bhel", "BHEL"),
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
    ("union_territory_jammu_kashmir", "J&K eTenders"),
    ("union_territory_puducherry", "Puducherry eTenders"),
    ("central_organisation_isro", "ISRO"),
    ("central_psu_nhpc", "NHPC"),
    ("central_psu_bsnl", "BSNL")
]

def run_active_published_ingestion(limit_per_portal: int = 30, max_pages: int = 3):
    start_time = datetime.now()
    print("=" * 70)
    print("  CONSINT REAL ACTIVE TENDERS INGESTION (PUBLISHED DATE SORT - ALL ACTIVE TENDERS)")
    print(f"  Start Time: {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  Target Portals: {len(ACTIVE_PORTALS_TO_SCAN)}")
    print(f"  Limit Per Portal: {limit_per_portal} active tenders (up to {max_pages} pages)")
    print("=" * 70)

    ms = MasterScraper()
    matcher = ConsIntKeywordMatcher()
    db = ConsIntDatabase()

    total_scanned = 0
    total_tenders_fetched = 0
    total_matches_found = 0
    matched_opportunities = []

    for idx, (p_id, p_label) in enumerate(ACTIVE_PORTALS_TO_SCAN, 1):
        print(f"\n[{idx}/{len(ACTIVE_PORTALS_TO_SCAN)}] Scanning: {p_label} ({p_id})...")
        p_start = time.time()

        try:
            # Scrape active tenders sorted by published date (no text filter, multiple pages)
            tenders = ms.scrape_portal(
                portal_id=p_id,
                limit=limit_per_portal,
                max_pages=max_pages,
                extract_deep=False,
                suppress_irrelevant=False
            )
            p_duration = round(time.time() - p_start, 1)
            total_scanned += 1
            total_tenders_fetched += len(tenders)
            print(f"    --> Fetched {len(tenders)} active tenders in {p_duration}s")

            portal_matches = 0
            for t in tenders:
                # Evaluate against 346 ConsInt keywords
                evaluation = matcher.evaluate_tender(t)

                if evaluation["is_matched"]:
                    portal_matches += 1
                    total_matches_found += 1
                    tid = t.get("Tender ID") or t.get("Ref No")
                    print(f"    🎯 MATCH FOUND: [{tid}] {t.get('Title')[:60]}... (Score: {evaluation['relevance_score']}, Tier: {evaluation['highest_tier']}, Products: {evaluation['products']})")
                    matched_opportunities.append({
                        "portal": p_label,
                        "tender_id": tid,
                        "ref_no": t.get("Ref No"),
                        "title": t.get("Title"),
                        "organisation": t.get("Organisation Chain"),
                        "published_date": t.get("Published Date"),
                        "closing_date": t.get("Closing Date"),
                        "link": t.get("Link"),
                        "score": evaluation["relevance_score"],
                        "tier": evaluation["highest_tier"],
                        "products": evaluation["products"],
                        "keywords": [m["keyword"] for m in evaluation["matched_records"]]
                    })

                # Upsert into database
                db.upsert_tender(t, evaluation)

            if portal_matches == 0:
                print(f"    (0 ConsInt matches among these {len(tenders)} active tenders; all saved to DB as active listings)")

        except Exception as e:
            p_duration = round(time.time() - p_start, 1)
            print(f"    ❌ Error scanning {p_label} after {p_duration}s: {e}")

    # Summary
    print("\n" + "=" * 70)
    print("  INGESTION & MATCHING SUMMARY")
    print("=" * 70)
    print(f"  Portals Scanned:       {total_scanned}/{len(ACTIVE_PORTALS_TO_SCAN)}")
    print(f"  Total Tenders Fetched: {total_tenders_fetched}")
    print(f"  ConsInt Matches Found: {total_matches_found}")
    print(f"  Total Duration:        {round((datetime.now() - start_time).total_seconds(), 1)}s")
    print("=" * 70)

    if matched_opportunities:
        print("\n🏆 GENUINE CONSINT MATCHES DISCOVERED:")
        for idx, mo in enumerate(matched_opportunities, 1):
            print(f"\n{idx}. [{mo['portal']}] {mo['tender_id']}")
            print(f"   Title:       {mo['title']}")
            print(f"   Organisation:{mo['organisation']}")
            print(f"   Published:   {mo['published_date']} | Closing: {mo['closing_date']}")
            print(f"   Score:       ⭐ {mo['score']} (Tier {mo['tier']})")
            print(f"   Products:    {', '.join(mo['products'])}")
            print(f"   Keywords:    {', '.join(mo['keywords'])}")
            print(f"   Link:        {mo['link']}")

    return matched_opportunities

if __name__ == "__main__":
    run_active_published_ingestion(limit_per_portal=30, max_pages=3)
