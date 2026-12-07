import sys
import sqlite3
import json
from pathlib import Path
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
from core.matcher import ConsIntKeywordMatcher
from core.database import ConsIntDatabase

matcher = ConsIntKeywordMatcher()
db = ConsIntDatabase()

print("Re-evaluating all tenders in database with Enhanced Precision Matcher...")

with db.get_connection() as conn:
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tenders")
    tenders = [dict(r) for r in cursor.fetchall()]

print(f"Total tenders to re-evaluate: {len(tenders)}")

retained_matches = 0
pruned_false_positives = 0

for t in tenders:
    # Convert DB row to tender dict format expected by matcher
    t_eval_dict = {
        "Title": t.get("title", ""),
        "Organisation Chain": t.get("organisation_chain", ""),
        "work_item_details": {"Title": t.get("title", "")}
    }
    
    # Also fetch specs if available
    specs = db.get_tender_specs(t["id"])
    if specs:
        t_eval_dict["work_item_details"] = specs.get("work_items", {})
        t_eval_dict["covers"] = specs.get("covers", [])
        t_eval_dict["nit_documents"] = specs.get("nit_documents", [])

    evaluation = matcher.evaluate_tender(t_eval_dict)
    
    was_matched = t.get("is_matched", 0)
    is_now_matched = 1 if evaluation["is_matched"] else 0
    
    if was_matched and not is_now_matched:
        pruned_false_positives += 1
        print(f"  [X] PRUNED FALSE POSITIVE #{t['id']}: {t.get('title')[:60]}")
    elif is_now_matched:
        retained_matches += 1
        print(f"  [+] HIGH CONFIDENCE MATCH #{t['id']}: {t.get('title')[:60]} (Score: {evaluation['relevance_score']}, Keywords: {evaluation['summary_tags']})")

    # Update database
    is_low_sim = 1 if evaluation.get("is_low_similarity") else 0
    low_sim_score = evaluation.get("low_similarity_score", 0.0)
    low_sim_kw = ", ".join(evaluation.get("low_similarity_tags", []))

    with db.get_connection() as conn:
        c = conn.cursor()
        c.execute("""
        UPDATE tenders SET 
            is_matched = ?, 
            is_low_similarity = ?,
            low_similarity_score = ?,
            low_similarity_keywords = ?,
            relevance_score = ?, 
            highest_tier = ?, 
            products_json = ? 
        WHERE id = ?
        """, (
            is_now_matched,
            is_low_sim,
            low_sim_score,
            low_sim_kw,
            evaluation["relevance_score"],
            evaluation["highest_tier"],
            json.dumps(evaluation["products"]),
            t["id"]
        ))
        # Update matches table
        c.execute("DELETE FROM tender_matches WHERE tender_id_ref = ?", (t["id"],))
        if is_now_matched:
            for m in evaluation["matched_records"]:
                c.execute("""
                INSERT INTO tender_matches (
                    tender_id_ref, product, tier, keyword, match_type, matched_field,
                    similarity_score, matched_segment, weight
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    t["id"],
                    m["product"],
                    m["tier"],
                    m["keyword"],
                    m["match_type"],
                    m["matched_field"],
                    m.get("similarity_score", 100.0),
                    m.get("matched_segment", ""),
                    m.get("contribution", 0.0)
                ))
        conn.commit()

print(f"\nDone! Pruned {pruned_false_positives} false positives. Retained {retained_matches} verified matches.")
