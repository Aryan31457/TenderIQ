import sys
from pathlib import Path

# Add Master_Scraper root to path
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

def check_health():
    try:
        from core.database import ConsIntDatabase
        from core.matcher import ConsIntKeywordMatcher
        from core.registry import PortalRegistry

        # 1. Check database connectivity
        db = ConsIntDatabase()
        stats = db.get_kpi_stats()
        db_backend = "PostgreSQL" if db.is_postgres else "SQLite"

        # 2. Check matcher taxonomy loaded
        matcher = ConsIntKeywordMatcher()
        rule_count = len(matcher.rules)
        if rule_count < 100:
            print(f"Healthcheck FAIL: Only {rule_count} rules loaded in matcher.")
            sys.exit(1)

        # 3. Check portal registry catalog loaded
        registry = PortalRegistry()
        portal_count = len(registry.get_all())
        if portal_count < 30:
            print(f"Healthcheck FAIL: Only {portal_count} portals cataloged.")
            sys.exit(1)

        # 4. Check AI Vision Provider configuration
        from config import AI_PROVIDER, GEMINI_API_KEY, VLM_KEY, VLM_BASE
        ai_ok = bool(GEMINI_API_KEY or VLM_KEY)
        ai_status = f"AI Provider: {AI_PROVIDER} (Gemini={'configured' if GEMINI_API_KEY else 'none'}, vLLM={'configured' if VLM_KEY else 'none'})"

        print(f"Healthcheck PASS: {db_backend} DB ok ({stats['total_tenders']} tenders), Matcher ok ({rule_count} rules), Registry ok ({portal_count} portals), {ai_status}.")
        sys.exit(0)
    except Exception as e:
        print(f"Healthcheck FAIL with exception: {e}")
        sys.exit(1)

if __name__ == "__main__":
    check_health()
