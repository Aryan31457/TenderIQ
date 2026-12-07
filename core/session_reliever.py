import os
import time
import urllib.parse
from typing import Dict, Any, Optional
from playwright.sync_api import sync_playwright

from core.browser import launch_chromium_browser
from core.captcha import solve_captcha_with_ai
from core.parser import parse_tender_detail_page
from core.database import ConsIntDatabase
from config import HEADLESS

def relive_tender_session(
    portal_url: str,
    pattern: str,
    tender_id: str,
    ref_no: str = "",
    tender_db_id: Optional[int] = None,
    log_callback=None
) -> Dict[str, Any]:
    """
    Resurrects an expired government portal session on-demand for a specific Tender ID.
    Navigates to the portal's search engine, solves CAPTCHA with AI,
    captures a brand new 20-minute active session link, extracts all 12 deep
    specification blocks, and updates the database.
    """
    def log(msg: str):
        if log_callback:
            log_callback(msg)
        print(f"[RELIVE] {msg}")

    result = {
        "success": False,
        "fresh_url": None,
        "specs": None,
        "error": None
    }

    if not portal_url:
        result["error"] = "Portal URL is missing"
        return result

    # Non-GePNIC portals (PSU, GeM, KPPP) typically don't have short 20m Tapestry session tokens
    if pattern != "NIC_GePNIC":
        log(f"Portal pattern '{pattern}' uses permanent or API links.")
        result["success"] = True
        result["fresh_url"] = portal_url
        return result

    clean_base = portal_url.rstrip("/")
    if "/nicgep/" in clean_base:
        root_base = clean_base.split("/nicgep/")[0]
    elif "/eprocure/" in clean_base:
        root_base = clean_base.split("/eprocure/")[0]
    else:
        root_base = clean_base

    # Check search endpoints
    search_url = f"{root_base}/nicgep/app?page=FrontEndAdvancedSearch&service=page"
    if "etenders.gov.in" in root_base:
        search_url = f"{root_base}/eprocure/app?page=FrontEndAdvancedSearch&service=page"

    log(f"Attempting session resurrection on: {search_url} for Tender ID: {tender_id}")

    with sync_playwright() as p:
        browser = launch_chromium_browser(p, headless=HEADLESS)
        context = browser.new_context(accept_downloads=True, ignore_https_errors=True)
        page = context.new_page()

        try:
            page.goto(search_url, timeout=20000)
            log("Search page loaded. Preparing form parameters...")

            max_attempts = 2
            passed = False

            for attempt in range(max_attempts):
                log(f"Solving CAPTCHA & submitting search (Attempt {attempt + 1}/{max_attempts})...")

                # Select Open Tender type if dropdown is present
                try:
                    if page.locator("select#TenderType, select[name='TenderType']").count() > 0:
                        page.select_option("select#TenderType, select[name='TenderType']", index=1)
                except Exception:
                    pass

                # Fill Tender ID or Ref No
                if tender_id:
                    page.fill("input#tenderId, input[name='tenderId']", tender_id)
                elif ref_no:
                    page.fill("input#tenderRefNo, input[name='tenderRefNo']", ref_no)

                # Solve CAPTCHA
                code = solve_captcha_with_ai(page, log_callback=log)
                if not code:
                    log("CAPTCHA returned empty.")
                    # Try refreshing captcha
                    try:
                        page.click("a:has-text('Refresh'), img[src*='captcha']", timeout=2000)
                        time.sleep(1)
                    except Exception:
                        pass
                    continue

                page.fill("input#captchaText, input[name='captchaText']", code)
                page.click("input#submit, input[value='Search'], input[id*='submit' i]")
                page.wait_for_timeout(3000)

                # Check if search result table appeared
                if page.locator("a[id*='DirectLink']").count() > 0:
                    passed = True
                    log("Search results table loaded successfully with active DirectLink!")
                    break
                else:
                    log("CAPTCHA rejected or table not rendered. Refreshing image...")
                    try:
                        page.click("a:has-text('Refresh'), img[src*='captcha']", timeout=2000)
                        time.sleep(1)
                    except Exception:
                        pass

            if not passed:
                # Fallback: Check Active Tenders page
                active_url = f"{root_base}/nicgep/app?page=FrontEndLatestActiveTenders&service=page"
                log(f"Advanced search didn't match directly. Falling back to active tenders feed: {active_url}")
                page.goto(active_url, timeout=20000)
                code = solve_captcha_with_ai(page, log_callback=log)
                if code:
                    page.fill("input#captchaText, input[name='captchaText']", code)
                    page.click("input#Submit, input[value='Search']")
                    page.wait_for_timeout(3000)

            # Look for direct link
            link_locator = None
            if page.locator(f"tr:has-text('{tender_id}') a[id*='DirectLink']").count() > 0:
                link_locator = page.locator(f"tr:has-text('{tender_id}') a[id*='DirectLink']").first
            elif page.locator("a[id*='DirectLink']").count() > 0:
                link_locator = page.locator("a[id*='DirectLink']").first

            if not link_locator:
                raise ValueError("Could not locate tender row or direct link in fresh session results.")

            # Click to navigate into detail page
            link_locator.click()
            page.wait_for_timeout(2500)

            # If there's another nested link on the intermediate page, click it
            if "FrontEndAdvancedSearchResult" in page.url and page.locator("a[id*='DirectLink']").count() > 0:
                page.locator("a[id*='DirectLink']").first.click()
                page.wait_for_timeout(2000)

            fresh_url = page.url
            log(f"Successfully resurrected fresh session URL: {fresh_url}")

            # Parse the complete detailed specification payload
            specs = parse_tender_detail_page(page.content(), base_url=fresh_url)
            log(f"Extracted {len(specs.get('basic_details', {}))} basic details and {len(specs.get('nit_documents', []))} NIT docs.")

            result["success"] = True
            result["fresh_url"] = fresh_url
            result["specs"] = specs

            # Update SQLite database with fresh URL and deep specs
            if tender_db_id:
                db = ConsIntDatabase()
                with db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute("UPDATE tenders SET link = ?, deep_extracted = 1 WHERE id = ?", (fresh_url, tender_db_id))
                    conn.commit()
                # Upsert specifications
                db.upsert_tender_specs(tender_db_id, specs)
                log(f"Updated database tender #{tender_db_id} with fresh link and specifications.")

        except Exception as e:
            err_msg = str(e)
            log(f"Error during session resurrection: {err_msg}")
            result["error"] = err_msg
        finally:
            browser.close()

    return result
