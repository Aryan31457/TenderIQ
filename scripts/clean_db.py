import sqlite3
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import DATABASE_PATH

db_path = Path(DATABASE_PATH)
conn = sqlite3.connect(db_path)
cursor = conn.cursor()

# Remove dummy benchmark tenders
cursor.execute("DELETE FROM tenders WHERE tender_id IN ('2026_MoHFW_987654_1', '2026_PHD_1359999_1')")
cursor.execute("DELETE FROM tender_matches WHERE tender_id_ref NOT IN (SELECT id FROM tenders)")
cursor.execute("DELETE FROM tender_specifications WHERE tender_id_ref NOT IN (SELECT id FROM tenders)")
conn.commit()

cursor.execute("SELECT COUNT(*) FROM tenders")
total = cursor.fetchone()[0]
cursor.execute("SELECT COUNT(*) FROM tenders WHERE is_matched = 1")
matched = cursor.fetchone()[0]

print(f"Dummy tenders purged successfully.")
print(f"Remaining total real tenders in DB: {total}")
print(f"Remaining matched tenders in DB: {matched}")
conn.close()
