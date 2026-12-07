import os
import time
import urllib.parse
from typing import List, Dict, Any, Optional, Callable
from playwright.sync_api import sync_playwright

from adapters.base import BaseAdapter
from core.browser import launch_chromium_browser
from core.captcha import solve_captcha_with_ai
from core.parser import parse_tenders_from_html, parse_tender_detail_page
from core.doc_downloader import download_tender_documents
from core.transient_reader import peek_and_discard_nit_document
from core.matcher import ConsIntKeywordMatcher
from config import (
    HEADLESS,
    DOWNLOADS_DIR,
    SUPPRESS_IRRELEVANT_ON_LISTING,
    PEEK_TRANSIENT_DOCS,
    PERMANENT_DOC_DOWNLOAD,
    SCRAPER_TIMEOUT_MS,
    MAX_CAPTCHA_RETRIES,
)

class GePNICAdapter(BaseAdapter):
    """
    Master Adapter for all 39 NIC GePNIC tender portals.
    Features:
      - Stage 1: High-level in-browser table filtering to suppress irrelevant civil works
      - Stage 2: Deep in-browser specification saturation (12 nested blocks extracted from DOM)
      - Stage 3: Source context enrichment and similarity scoring
      - Stage 4: Transient in-memory document peeking with immediate deletion (zero disk footprint)
      - Dual-engine AI VLM CAPTCHA solving with automatic retries
    """
    def scrape(
        self,
        limit: Optional[int] = None,
        max_pages: Optional[int] = None,
        extract_deep: bool = True,
        download_docs: bool = False,
        suppress_irrelevant: Optional[bool] = None,
        log_callback: Optional[Callable[[str], None]] = None
    ) -> List[Dict[str, Any]]:
        target_limit = limit if (limit is not None and limit > 0) else None
        target_pages = max_pages or 0
        tenders_list: List[Dict[str, Any]] = []

        url = self.active_url
        self.log(f"Initiating GePNIC extraction from: {url}", log_callback)

        matcher = ConsIntKeywordMatcher()
        should_suppress = SUPPRESS_IRRELEVANT_ON_LISTING if suppress_irrelevant is None else suppress_irrelevant
        suppressed_count = 0

        with sync_playwright() as p:
            browser = launch_chromium_browser(p, headless=HEADLESS)
            context = browser.new_context(accept_downloads=True, ignore_https_errors=True)
            context.set_default_timeout(30000)
            page = context.new_page()

            try:
                resp = page.goto(url, timeout=max(SCRAPER_TIMEOUT_MS, 45000), wait_until="domcontentloaded")
                self.log(f"Portal loaded: {page.url}", log_callback)

                if resp and resp.status >= 500:
                    raise ValueError(f"HTTP {resp.status} Server Error on portal")
                if resp and resp.status == 404:
                    raise ValueError(f"HTTP 404 Not Found ({page.url})")
                if resp and resp.status == 403:
                    raise ValueError(f"HTTP 403 Forbidden ({page.url})")

                # Accurate check for portal maintenance or announcement redirects
                title_lower = (page.title() or "").lower()
                if "announcement.html" in page.url.lower() or "portal maintenance" in title_lower or "under maintenance" in title_lower:
                    raise ValueError("Portal is currently under maintenance / Announcement mode")

                # If active tenders table is already rendered without CAPTCHA, skip CAPTCHA loop
                initial_tenders = parse_tenders_from_html(page.content(), base_url=page.url or url)
                captcha_passed = len(initial_tenders) > 0

                if not captcha_passed:
                    # Ensure text search fields are left completely blank (TenderId, TenderTitle)
                    for tf in ["input#TenderId", "input[name='TenderId']", "input#TenderTitle", "input[name='TenderTitle']"]:
                        try:
                            loc = page.locator(tf)
                            if loc.count() > 0:
                                loc.first.fill("")
                        except Exception:
                            pass

                    # Select 'Published Date' radio option (size=0, id='published') to sort by published date
                    try:
                        pub_radio = page.locator("input#published, input[id='published'], input[value='0'][name='size'], input[name='size'][id*='publish' i]")
                        if pub_radio.count() > 0:
                            pub_radio.first.click()
                            self.log("Selected 'Published Date' sort radio button (id=published, value=0).", log_callback)
                    except Exception as e:
                        self.log(f"Published Date selector notice: {e}", log_callback)

                # CAPTCHA solving loop
                captcha_input_selector = (
                    "input#captchaText, input[name='captchaText'], input[name*='Captcha' i], input[id*='captcha' i]"
                )
                max_retries = max(int(MAX_CAPTCHA_RETRIES or 5), 6)

                for attempt in range(max_retries):
                    if captcha_passed:
                        break
                    try:
                        self.log(f"Solving CAPTCHA (Attempt {attempt + 1}/{max_retries})...", log_callback)
                        try:
                            page.wait_for_selector(
                                "img#captchaImage, img[id*='captcha' i], img[src*='captcha']",
                                timeout=7000,
                            )
                        except Exception:
                            if page.locator("img#captchaImage, img[src*='captcha']").count() == 0:
                                raise ValueError("No CAPTCHA image element found on portal search page")

                        solved_code = solve_captcha_with_ai(page, log_callback=log_callback)
                        if not solved_code:
                            raise ValueError("Received empty code from CAPTCHA solver.")

                        page.fill(captcha_input_selector, solved_code)
                        self.log(f"Filled CAPTCHA: '{solved_code}'. Submitting...", log_callback)
                        time.sleep(0.5)

                        page.click("input#Submit, input[value='Search'], button:has-text('Search')")

                        try:
                            page.wait_for_load_state("domcontentloaded", timeout=8000)
                        except Exception:
                            pass
                        page.wait_for_timeout(2000)

                        html_check = page.content()
                        test_tenders = parse_tenders_from_html(html_check, base_url=page.url or url)
                        if len(test_tenders) > 0:
                            self.log(f"CAPTCHA accepted! Active tenders table loaded ({len(test_tenders)} initial rows).", log_callback)
                            captcha_passed = True
                            break
                        else:
                            self.log(f"Attempt {attempt + 1}: CAPTCHA rejected or table not loaded.", log_callback)
                            if attempt < max_retries - 1:
                                refreshed = False
                                try:
                                    ref_btn = page.locator("button#captcha, a#captcha, input#captcha[type='button'], a[title*='Refresh' i]").first
                                    if ref_btn.count() > 0 and ref_btn.is_visible():
                                        ref_btn.click()
                                        page.wait_for_timeout(1200)
                                        refreshed = True
                                except Exception:
                                    pass
                                if not refreshed:
                                    page.goto(url, timeout=max(SCRAPER_TIMEOUT_MS, 30000))
                    except Exception as e:
                        self.log(f"CAPTCHA attempt error: {e}", log_callback)
                        if "No CAPTCHA image element found" in str(e) or "maintenance" in str(e).lower():
                            raise e
                        if attempt < max_retries - 1:
                            try:
                                page.goto(url, timeout=max(SCRAPER_TIMEOUT_MS, 30000))
                            except Exception:
                                pass

                if not captcha_passed:
                    self.log("Failed to pass CAPTCHA after maximum attempts.", log_callback)
                    raise ValueError("Failed to pass CAPTCHA after maximum attempts")

                # Multi-page pagination loop
                current_page = 1
                seen_ids = set()
                html = page.content()

                while True:
                    if "announcement.html" in (page.url or "").lower():
                        self.log("Portal entered maintenance mode during pagination. Stopping.", log_callback)
                        break

                    self.log(f"Scanning tenders on Page {current_page}...", log_callback)
                    page_tenders = parse_tenders_from_html(html, base_url=page.url or url)
                    new_on_page = 0

                    for t in page_tenders:
                        tid = t.get("Tender ID") or t.get("Ref No") or t.get("Title")
                        if not tid or tid in seen_ids:
                            continue
                        seen_ids.add(tid)
                        new_on_page += 1

                        # Stage 1: High-Level Table Suppression
                        t_title = t.get("Title", "")
                        t_org = t.get("Organisation Chain", "")
                        if should_suppress and not matcher.is_potential_candidate(t_title, t_org):
                            suppressed_count += 1
                            continue

                        # Candidate retained for deep saturation
                        t["source_portal"] = self.portal_name
                        t["portal_id"] = self.portal_id
                        t["source_pattern"] = self.pattern
                        tenders_list.append(t)

                        if target_limit and len(tenders_list) >= target_limit:
                            self.log(f"Reached desired limit of {target_limit} candidates.", log_callback)
                            break

                    self.log(f"Page {current_page} scan: {len(tenders_list)} candidates retained ({suppressed_count} irrelevant suppressed).", log_callback)

                    if new_on_page == 0:
                        self.log(f"Page {current_page}: No new rows detected. Ending pagination cleanly.", log_callback)
                        break

                    if target_limit and len(tenders_list) >= target_limit:
                        break

                    if target_pages > 0 and current_page >= target_pages:
                        self.log(f"Reached page limit of {target_pages}.", log_callback)
                        break

                    # Check for Next button
                    next_selector = "a#loadNext, a[id*='loadNext']"
                    next_btn = page.locator(next_selector)
                    if next_btn.count() > 0 and next_btn.first.is_visible():
                        self.log(f"Navigating to Page {current_page + 1}...", log_callback)
                        prev_sig = (
                            page_tenders[0].get("S.No"),
                            page_tenders[0].get("Tender ID") or page_tenders[0].get("Title"),
                        ) if page_tenders else None
                        try:
                            page.evaluate("() => { const el = document.querySelector('a#loadNext, a[id*=\"loadNext\"]'); if (el) el.click(); }")
                            advanced = False
                            for _ in range(10):
                                page.wait_for_timeout(800)
                                html = page.content()
                                check_tenders = parse_tenders_from_html(html, base_url=page.url or url)
                                if check_tenders:
                                    new_sig = (
                                        check_tenders[0].get("S.No"),
                                        check_tenders[0].get("Tender ID") or check_tenders[0].get("Title"),
                                    )
                                    if new_sig != prev_sig:
                                        advanced = True
                                        break
                                if page.locator("input#captchaText").count() > 0 and not check_tenders:
                                    self.log("Portal session expired during pagination. Stopping with collected tenders.", log_callback)
                                    break
                            if not advanced:
                                self.log(f"Pagination did not advance past Page {current_page}. Stopping.", log_callback)
                                break
                            current_page += 1
                        except Exception as e:
                            self.log(f"Pagination click ended: {e}", log_callback)
                            break
                    else:
                        self.log("No further pages available.", log_callback)
                        break

                # Stage 2: Deep In-Browser Specification Saturation
                if extract_deep and tenders_list:
                    self.log(f"Stage 2: Saturating in-browser specifications for {len(tenders_list)} candidates...", log_callback)
                    detail_page = context.new_page()

                    for idx, t in enumerate(tenders_list, 1):
                        link = t.get("Link")
                        tid = t.get("Tender ID") or t.get("Ref No") or f"tender_{idx}"
                        if link and link.startswith("http"):
                            try:
                                self.log(f"[{idx}/{len(tenders_list)}] Saturating in-browser dossier for: {tid}...", log_callback)
                                detail_page.goto(link, timeout=30000)
                                detail_page.wait_for_timeout(1500)

                                # Extract all 12 nested specification blocks visible in browser DOM
                                specs = parse_tender_detail_page(detail_page.content(), base_url=detail_page.url)
                                t.update(specs)

                                # Stage 4: Optional Transient Document Peeking (In-memory only, immediate deletion)
                                transient_text = ""
                                if PEEK_TRANSIENT_DOCS:
                                    nit_loc = detail_page.locator("a#docDownoad, a:has-text('.pdf')").first
                                    if nit_loc.count() > 0:
                                        transient_text = peek_and_discard_nit_document(
                                            page=detail_page,
                                            doc_locator=nit_loc,
                                            solve_captcha_func=solve_captcha_with_ai,
                                            log_callback=log_callback
                                        )
                                        if transient_text:
                                            t["transient_doc_peeked"] = True

                                # Permanent document download ONLY if explicitly enabled
                                if download_docs or PERMANENT_DOC_DOWNLOAD:
                                    self.log(f"Permanent download enabled: downloading docs for {tid}...", log_callback)
                                    doc_res = download_tender_documents(
                                        detail_page=detail_page,
                                        tender_id=tid,
                                        parsed_details=specs,
                                        base_dir=str(DOWNLOADS_DIR),
                                        log_callback=log_callback
                                    )
                                    t["downloads"] = doc_res

                                self.log(f"Successfully saturated text dossier for {tid}.", log_callback)

                            except Exception as e:
                                self.log(f"Could not process dossier for {tid}: {e}", log_callback)

                    try:
                        detail_page.close()
                    except Exception:
                        pass

            finally:
                browser.close()

        self.log(f"Scrape completed. Candidates saturated: {len(tenders_list)} | Irrelevant tenders suppressed: {suppressed_count}", log_callback)
        return tenders_list
