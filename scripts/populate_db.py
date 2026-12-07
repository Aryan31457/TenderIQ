import glob
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import EXPORTS_DIR
from core.database import ConsIntDatabase
from core.matcher import ConsIntKeywordMatcher

db = ConsIntDatabase()
matcher = ConsIntKeywordMatcher()

export_files = glob.glob(str(EXPORTS_DIR / "*.json"))
print(f"Found {len(export_files)} existing export runs to ingest...")

total_ingested = 0
total_matches = 0

for ef in export_files:
    try:
        with open(ef, "r", encoding="utf-8") as f:
            tenders = json.load(f)
        for t in tenders:
            eval_res = matcher.evaluate_tender(t)
            row_id = db.upsert_tender(t, eval_res)
            total_ingested += 1
            if eval_res["is_matched"]:
                total_matches += 1
                print(f"Matched: {t.get('Title')[:50]} (Score: {eval_res['relevance_score']})")
    except Exception as e:
        print(f"Error reading {ef}: {e}")

print(f"\nIngestion complete! Total ingested: {total_ingested}, Matches: {total_matches}")
stats = db.get_kpi_stats()
print("Updated KPI Stats:", stats)
