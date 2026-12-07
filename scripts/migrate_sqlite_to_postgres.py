import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import DATABASE_PATH, DATABASE_URL
from core.database import ConsIntDatabase
from core.db_migrate import migrate_sqlite_to_postgres
from core.keyword_kb import KeywordKnowledgeBase


def main():
    if not DATABASE_URL:
        print("ERROR: DATABASE_URL is not set in .env or environment.")
        print("Add DATABASE_URL=postgresql://... to Master_Scraper/.env and re-run.")
        sys.exit(1)

    print(f"Initializing PostgreSQL schema on DATABASE_URL...")
    ConsIntDatabase(database_url=DATABASE_URL)
    KeywordKnowledgeBase(database_url=DATABASE_URL)

    print(f"Migrating data from {DATABASE_PATH} -> PostgreSQL...")
    counts = migrate_sqlite_to_postgres(DATABASE_PATH, DATABASE_URL, only_if_empty=False)
    for tbl, cnt in counts.items():
        print(f"  - {tbl}: {cnt} rows synced")
    print("Migration complete! Local and Streamlit Cloud now share the same PostgreSQL database.")


if __name__ == "__main__":
    main()
