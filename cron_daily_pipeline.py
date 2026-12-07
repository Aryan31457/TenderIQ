import os
import sys
import json
import logging
from datetime import datetime
from pathlib import Path

# Add Master_Scraper root to path
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from master_scraper import MasterScraper
from core.matcher import ConsIntKeywordMatcher
from core.database import ConsIntDatabase
from config import EXPORTS_DIR, LOGS_DIR

LOGS_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOGS_DIR / "daily_cron.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("ConsIntCron")

# Priority portals to scan every day for IT & Healthcare tenders
PRIORITY_PORTAL_IDS = [
    "central_portal_cppp_etenders_central_psus_and_autonomous_bodies",
    "central_portal_government_e-marketplace_gem",
    "state_karnataka",
    "state_maharashtra",
    "state_uttar_pradesh",
    "state_tamil_nadu",
    "state_west_bengal",
    "state_rajasthan",
    "state_kerala",
    "central_organisation_isro",
    "central_psu_nhpc",
    "central_psu_bsnl"
]

def run_daily_pipeline(
    limit_per_portal: int = 15,
    auto_deep_specs_for_matches: bool = True
):
    """
    Executes the daily automated incremental tender collection and ConsInt keyword matching.
    """
    start_time = datetime.now()
    logger.info("==================================================")
    logger.info("Starting Daily ConsInt Tender Automation Pipeline")
    logger.info("==================================================")

    ms = MasterScraper()
    matcher = ConsIntKeywordMatcher()
    db = ConsIntDatabase()

    total_scanned_portals = 0
    total_tenders_fetched = 0
    new_matches_found = 0
    matched_tenders_list = []
    errors = []

    # Iterate over priority portals
    for p_id in PRIORITY_PORTAL_IDS:
        portal_info = ms.registry.get_by_id(p_id)
        if not portal_info:
            continue

        total_scanned_portals += 1
        logger.info(f"Scanning [{portal_info['name']}] ({portal_info['pattern']})...")

        try:
            tenders = ms.scrape_portal(
                p_id,
                limit=limit_per_portal,
                extract_deep=False,
                download_docs=False
            )
            total_tenders_fetched += len(tenders)
            logger.info(f"Retrieved {len(tenders)} active tenders from {portal_info['name']}.")

            for t in tenders:
                # 1. Evaluate against 346 ConsInt keywords
                evaluation = matcher.evaluate_tender(t)

                if evaluation["is_matched"]:
                    new_matches_found += 1
                    logger.info(f"🎯 MATCH FOUND: '{t.get('Title')[:60]}' (Score: {evaluation['relevance_score']}, Products: {evaluation['products']})")

                    # 2. If score is high, optionally fetch deep specifications
                    if auto_deep_specs_for_matches and portal_info["pattern"] == "NIC_GePNIC":
                        link = t.get("Link")
                        if link and link.startswith("http"):
                            try:
                                # We can deep-parse via detail parser if needed
                                from core.parser import parse_tender_detail_page
                                import requests
                                r = requests.get(link, headers={"User-Agent": "Mozilla/5.0"}, timeout=15, verify=False)
                                if r.status_code == 200:
                                    specs = parse_tender_detail_page(r.text, base_url=link)
                                    t.update(specs)
                            except Exception as ex:
                                logger.debug(f"Deep parse note: {ex}")

                    matched_tenders_list.append(t)

                # 3. Upsert to SQLite database
                db.upsert_tender(t, evaluation)

        except Exception as e:
            err_msg = f"Error scanning {portal_info['name']}: {e}"
            logger.error(err_msg)
            errors.append(err_msg)

    # Export daily matches to timestamped reports
    if matched_tenders_list:
        export_paths = ms.export_results(matched_tenders_list, prefix="daily_consint_matches")
        logger.info(f"Exported {len(matched_tenders_list)} ConsInt matches:")
        for fmt, pth in export_paths.items():
            logger.info(f" • {fmt.upper()}: {pth}")

    # Record cron audit log
    with db.get_connection() as conn:
        conn.cursor().execute("""
        INSERT INTO cron_runs (
            portals_scanned, total_tenders_fetched, new_tenders_inserted, new_matches_found, errors_json
        ) VALUES (?, ?, ?, ?, ?);
        """, (
            total_scanned_portals,
            total_tenders_fetched,
            total_tenders_fetched,
            new_matches_found,
            json.dumps(errors)
        ))
        conn.commit()

    duration = (datetime.now() - start_time).total_seconds()
    logger.info("==================================================")
    logger.info(f"Daily Pipeline Complete in {duration:.1f}s.")
    logger.info(f"Portals: {total_scanned_portals} | Fetched: {total_tenders_fetched} | Matches: {new_matches_found}")
    logger.info("==================================================")

if __name__ == "__main__":
    run_daily_pipeline(limit_per_portal=10)
