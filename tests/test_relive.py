import sys
from pathlib import Path
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
from playwright.sync_api import sync_playwright
from core.captcha import solve_captcha_with_ai
from core.parser import parse_tender_detail_page

def test_relive(portal_url: str, tender_id: str):
    search_url = f"{portal_url.rstrip('/')}/nicgep/app?page=FrontEndAdvancedSearch&service=page"
    print(f"Connecting to: {search_url} for Tender ID: {tender_id}")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(accept_downloads=True, ignore_https_errors=True)
        page = context.new_page()

        page.goto(search_url, timeout=25000)
        print("Page loaded:", page.url)

        # CAPTCHA retry loop
        max_attempts = 3
        captcha_passed = False

        for attempt in range(max_attempts):
            print(f"Solving CAPTCHA (Attempt {attempt+1}/{max_attempts})...")
            # Select Tender Type
            try:
                page.select_option("select#TenderType, select[name='TenderType']", label="Open Tender")
            except Exception:
                pass

            # Fill Tender ID
            page.fill("input#tenderId, input[name='tenderId']", tender_id)

            solved_code = solve_captcha_with_ai(page)
            print("AI solved CAPTCHA:", solved_code)
            page.fill("input#captchaText, input[name='captchaText']", solved_code)

            page.click("input#submit, input[value='Search']")
            page.wait_for_timeout(2500)

            if page.locator("a[id*='DirectLink']").count() > 0:
                captcha_passed = True
                break
            elif "No Records Found" in page.content():
                print("Tender ID not found under Open Tender, trying Limited Tender...")
                try:
                    page.select_option("select#TenderType, select[name='TenderType']", label="Limited Tender")
                except Exception:
                    pass
            else:
                print("CAPTCHA failed or page reloaded. Retrying...")

        # Locate result link
        link_elem = page.locator("a[id*='DirectLink']").first
        if link_elem.count() == 0:
            print("No DirectLink found in results table.")
            # Print page text clues
            body_txt = page.locator("body").inner_text()
            for line in body_txt.splitlines():
                if any(k in line.lower() for k in ["captcha", "invalid", "records", "result", "match", "found", "tender"]):
                    print("  Page Text:", line.strip())
            browser.close()
            return None

        # Capture link and navigate
        target_href = link_elem.get_attribute("href")
        print("Fresh DirectLink captured:", target_href)

        # Click to go to detail page
        link_elem.click()
        page.wait_for_timeout(2000)
        print("Page after click:", page.url)

        # Look for the tender link in the search results table
        detail_link = page.locator("a[id*='DirectLink']").first
        if detail_link.count() > 0:
            print("Found detail link in results table:", detail_link.get_attribute("href"))
            detail_link.click()
            page.wait_for_timeout(2000)
            fresh_url = page.url
            print("True Fresh Active Tender URL:", fresh_url)
        else:
            fresh_url = page.url

        # Parse detailed specs
        specs = parse_tender_detail_page(page.content(), base_url=fresh_url)
        print("Extracted Basic Details:", specs.get("basic_details"))
        print("Extracted Critical Dates:", specs.get("critical_dates"))
        print("Extracted NIT Documents:", len(specs.get("nit_documents", [])))

        browser.close()
        return {
            "fresh_url": fresh_url,
            "specs": specs
        }

if __name__ == "__main__":
    res = test_relive("https://eprocurebhel.co.in", "2026_BHEL_67328_1")
    print("Result success:", res is not None)
