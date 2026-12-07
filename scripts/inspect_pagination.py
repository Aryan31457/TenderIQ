import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from playwright.sync_api import sync_playwright
from core.captcha import solve_captcha_with_ai
from core.parser import parse_tenders_from_html

with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    page = b.new_page()
    page.goto('https://etenders.gov.in/eprocure/app?page=FrontEndLatestActiveTenders&service=page', timeout=20000)
    page.click("input#published")
    code = solve_captcha_with_ai(page)
    page.fill("input#captchaText", code)
    page.click("input#Submit")
    page.wait_for_timeout(3000)
    
    # Test robust pagination through pages 1, 2, 3, 4, 5
    for page_num in range(1, 6):
        print(f"\n--- Checking Page {page_num} ---")
        tenders = parse_tenders_from_html(page.content())
        print(f"Page {page_num} tenders: {len(tenders)}")
        if tenders:
            print(f"First tender on Page {page_num}: ID={tenders[0].get('Tender ID')} | Published={tenders[0].get('Published Date')}")
            print(f"Last tender on Page {page_num}: ID={tenders[-1].get('Tender ID')} | Published={tenders[-1].get('Published Date')}")

        # Click Next
        next_btn = page.locator("a#loadNext")
        if next_btn.count() > 0 and next_btn.first.is_visible():
            print(f"Clicking Next > to load Page {page_num + 1}...")
            # Use page.evaluate to click without Playwright navigation hang
            page.evaluate("document.querySelector('a#loadNext').click()")
            page.wait_for_timeout(3000)
        else:
            print("No Next button found.")
            break

    b.close()
