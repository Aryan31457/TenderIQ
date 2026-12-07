import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from master_scraper import MasterScraper
from core.matcher import ConsIntKeywordMatcher
from core.database import ConsIntDatabase

def test_single_portal_published():
    ms = MasterScraper()
    matcher = ConsIntKeywordMatcher()
    db = ConsIntDatabase()

    portal_id = "central_portal_cppp_etenders_central_psus_and_autonomous_bodies"
    print(f"Testing active tenders fetch by Published Date on portal: {portal_id}")

    tenders = ms.scrape_portal(
        portal_id=portal_id,
        limit=5,
        extract_deep=False,
        suppress_irrelevant=False
    )

    print(f"\nExtracted {len(tenders)} active tenders!")
    for idx, t in enumerate(tenders, 1):
        print(f"\n[{idx}] Tender ID: {t.get('Tender ID')}")
        print(f"    Title: {t.get('Title')[:80]}")
        print(f"    Published Date: {t.get('Published Date')}")
        print(f"    Closing Date: {t.get('Closing Date')}")
        print(f"    Link: {t.get('Link')}")

        eval_res = matcher.evaluate_tender(t)
        print(f"    Matched: {eval_res['is_matched']} | Score: {eval_res['relevance_score']}")
        if eval_res["is_matched"]:
            for m in eval_res["matched_records"]:
                print(f"      -> {m['keyword']} ({m['similarity_score']}%) in {m['matched_field']}")

        db.upsert_tender(t, eval_res)

if __name__ == "__main__":
    test_single_portal_published()
