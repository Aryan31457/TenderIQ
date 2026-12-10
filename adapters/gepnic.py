import os
import ssl
import time
import urllib.parse
from typing import List, Dict, Any, Optional, Callable
import requests
from requests.adapters import HTTPAdapter
import urllib3
from playwright.sync_api import sync_playwright

from adapters.base import BaseAdapter
from core.browser import launch_chromium_browser
from core.captcha import solve_captcha_with_ai
from core.parser import parse_tenders_from_html, parse_tender_detail_page
from core.doc_downloader import download_tender_documents
from core.registry import normalize_portal_url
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

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


class _LegacyTLSAdapter(HTTPAdapter):
    """Allows older government TLS servers that reject strict default OpenSSL SECLEVEL."""
    def init_poolmanager(self, *args, **kwargs):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        try:
            ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
        except Exception:
            pass
        kwargs["ssl_context"] = ctx
        return super().init_poolmanager(*args, **kwargs)


def _is_maintenance_html(html_text: str, page_url: str = "", title: str = "") -> bool:
    u_low = (page_url or "").lower()
    t_low = (title or "").lower()
    body_low = (html_text or "")[:8000].lower()
    if "announcement.html" in u_low or "portal maintenance" in t_low or "under maintenance" in t_low:
        return True
    if "currently under maintenance" in body_low or "system malfunctioning process" in body_low:
        return True
    if "emergency situation" in body_low and "maintenance" in body_low:
        return True
    return False


class GePNICAdapter(BaseAdapter):
    """
    Master Adapter for all NIC GePNIC tender portals (both Next-Gen SPA & Legacy Tapestry).
    Features:
      - Fast public JSON ingestion for Next-Gen GePNIC (nggepnic_home_service)
      - Full paginated #/ActiveTenders and legacy Tapestry extraction with AI CAPTCHA solving
      - Stage 1: High-level table filtering to suppress irrelevant civil works
      - Stage 2: Deep in-browser specification saturation (12 nested blocks extracted from DOM)
      - Stage 4: Transient in-memory document peeking with immediate deletion
    """

    def _origin_from_url(self, url: str) -> str:
        norm = normalize_portal_url(url)
        parsed = urllib.parse.urlparse(norm)
        return f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else norm.rstrip("/")

    def _fetch_nggepnic_homepage_tenders(
        self,
        origin: str,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> tuple[Optional[List[Dict[str, Any]]], bool]:
        """
        Queries Next-Gen GePNIC's public homepage active-tenders API.
        Returns (tenders_list_or_None, is_nggepnic_portal).
        """
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/json",
            "Origin": origin,
            "Referer": f"{origin}/",
        }
        sess = requests.Session()
        sess.verify = False
        sess.mount("https://", _LegacyTLSAdapter())

        api_url = f"{origin}/nggepnic_home_service/home/get-home-page-active-tenders"
        last_err: Optional[Exception] = None
        for attempt in range(2):
            try:
                res = sess.post(api_url, json={"portalUrl": f"{origin}/"}, headers=headers, timeout=18)
                if res.status_code == 200:
                    if _is_maintenance_html(res.text, res.url):
                        raise ValueError("Portal is currently under maintenance / Announcement mode")
                    try:
                        data = res.json()
                    except Exception:
                        # Server returned non-JSON (e.g. HTML notice/legacy page) with 200 status
                        return None, False
                    raw_items = (data.get("latestTenders") or {}).get("latestTendersList") or []
                    mapped: List[Dict[str, Any]] = []
                    for idx, item in enumerate(raw_items, 1):
                        ref_no = str(item.get("referenceNo") or "").strip()
                        title = str(item.get("tenderTitle") or "").strip()
                        raw_id = str(item.get("id") or "").strip()
                        tid = raw_id or ref_no or f"GEPNIC_{idx}"
                        mapped.append({
                            "source_portal": self.portal_name,
                            "portal_id": self.portal_id,
                            "source_pattern": self.pattern,
                            "S.No": str(idx),
                            "Published Date": str(item.get("publishDate") or ""),
                            "Closing Date": str(item.get("closingDate") or ""),
                            "Opening Date": str(item.get("BidOpeningDate") or item.get("openingDate") or ""),
                            "Title": title or tid,
                            "Ref No": ref_no or tid,
                            "Tender ID": tid,
                            "Organisation Chain": self.portal_name,
                            "Tender Value (INR)": str(item.get("tenderValue") or "Refer Notice"),
                            "Link": f"{origin}/#/ActiveTenders",
                        })
                    return mapped, True
                if res.status_code in (403, 404, 500, 503):
                    # Check root page before concluding status, since some legacy portals return 404 on nggepnic path
                    if res.status_code == 404:
                        return None, False
                    root_check = sess.get(f"{origin}/", headers={"User-Agent": headers["User-Agent"]}, timeout=15, allow_redirects=True)
                    if root_check.status_code == 403:
                        raise ValueError(f"HTTP 403 Forbidden ({origin})")
                    if root_check.status_code >= 500:
                        raise ValueError(f"HTTP {root_check.status_code} Server Error on portal")
                    if _is_maintenance_html(root_check.text, root_check.url):
                        raise ValueError("Portal is currently under maintenance / Announcement mode")
                    is_ng = "nggepnic" in root_check.text.lower() or 'content="gepnic"' in root_check.text.lower()
                    return None, is_ng
            except ValueError:
                raise
            except Exception as e:
                last_err = e
                if attempt == 0:
                    time.sleep(1.0)
                    continue

        # Fallback probe on root to determine portal status cleanly
        try:
            root_check = sess.get(f"{origin}/", headers={"User-Agent": headers["User-Agent"]}, timeout=15, allow_redirects=True)
            if root_check.status_code == 403:
                raise ValueError(f"HTTP 403 Forbidden ({origin})")
            if root_check.status_code >= 500:
                raise ValueError(f"HTTP {root_check.status_code} Server Error on portal")
            if _is_maintenance_html(root_check.text, root_check.url):
                raise ValueError("Portal is currently under maintenance / Announcement mode")
            is_ng = "nggepnic" in root_check.text.lower() or 'content="gepnic"' in root_check.text.lower()
            return None, is_ng
        except ValueError:
            raise
        except Exception:
            if last_err:
                self.log(f"Homepage API check notice: {last_err}", log_callback)
            return None, False

    def _map_nggepnic_dto(self, dto_list: List[Dict[str, Any]], origin: str) -> List[Dict[str, Any]]:
        mapped: List[Dict[str, Any]] = []
        for idx, item in enumerate(dto_list, 1):
            tid = str(item.get("tenderId") or item.get("tenderRefNo") or item.get("id") or f"GEPNIC_{idx}").strip()
            ref_no = str(item.get("tenderRefNo") or tid).strip()
            title = str(item.get("tenderTitle") or tid).strip()
            mapped.append({
                "source_portal": self.portal_name,
                "portal_id": self.portal_id,
                "source_pattern": self.pattern,
                "S.No": str(idx),
                "Published Date": str(item.get("publishDate") or ""),
                "Closing Date": str(item.get("closingDate") or ""),
                "Opening Date": str(item.get("openingDate") or ""),
                "Title": title,
                "Ref No": ref_no,
                "Tender ID": tid,
                "Organisation Chain": str(item.get("orgChain") or self.portal_name).strip(),
                "Tender Value (INR)": str(item.get("tenderValue") or "Refer Notice"),
                "Link": f"{origin}/#/ActiveTenders",
            })
        return mapped

    def _apply_candidate_filter(
        self,
        raw_tenders: List[Dict[str, Any]],
        matcher: ConsIntKeywordMatcher,
        should_suppress: bool,
        target_limit: Optional[int],
        seen_ids: set,
        out_list: List[Dict[str, Any]],
    ) -> tuple[int, int]:
        added = 0
        suppressed = 0
        for t in raw_tenders:
            tid = t.get("Tender ID") or t.get("Ref No") or t.get("Title")
            if not tid or tid in seen_ids:
                continue
            seen_ids.add(tid)
            added += 1
            t_title = t.get("Title", "")
            t_org = t.get("Organisation Chain", "")
            if should_suppress and not matcher.is_potential_candidate(t_title, t_org):
                suppressed += 1
                continue
            t["source_portal"] = self.portal_name
            t["portal_id"] = self.portal_id
            t["source_pattern"] = self.pattern
            out_list.append(t)
            if target_limit and len(out_list) >= target_limit:
                break
        return added, suppressed

    def _goto_with_retry(self, page, url: str, timeout_ms: int):
        last_err = None
        for attempt in range(2):
            try:
                return page.goto(url, timeout=timeout_ms, wait_until="domcontentloaded")
            except Exception as e:
                last_err = e
                err_low = str(e).lower()
                if attempt == 0 and any(k in err_low for k in ("timeout", "err_connection_reset", "err_connection_closed")):
                    time.sleep(1.2)
                    continue
                raise
        if last_err:
            raise last_err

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

        url = normalize_portal_url(self.active_url)
        if url != self.active_url and self.active_url:
            # Preserve GePNIC path when host was normalized
            origin = self._origin_from_url(self.active_url)
            url = f"{origin}/nicgep/app?page=FrontEndLatestActiveTenders&service=page"
        else:
            origin = self._origin_from_url(url)

        self.log(f"Initiating GePNIC extraction from: {origin}", log_callback)

        matcher = ConsIntKeywordMatcher()
        should_suppress = SUPPRESS_IRRELEVANT_ON_LISTING if suppress_irrelevant is None else suppress_irrelevant
        suppressed_count = 0

        # Fast-path: Next-Gen GePNIC public homepage active-tenders JSON API (no CAPTCHA needed)
        ng_homepage_items, is_nggepnic = self._fetch_nggepnic_homepage_tenders(origin, log_callback=log_callback)
        if ng_homepage_items is not None:
            self.log(f"Next-Gen GePNIC API returned {len(ng_homepage_items)} live active tenders.", log_callback)
            need_more_pages = (target_limit is None or target_limit > len(ng_homepage_items)) and (target_pages == 0 or target_pages > 1)
            if not need_more_pages and not extract_deep:
                seen_ids: set = set()
                _, sup = self._apply_candidate_filter(
                    ng_homepage_items, matcher, should_suppress, target_limit, seen_ids, tenders_list
                )
                suppressed_count += sup
                self.log(
                    f"Scrape completed via Next-Gen GePNIC API. Candidates retained: {len(tenders_list)} | Suppressed: {suppressed_count}",
                    log_callback,
                )
                return tenders_list

        with sync_playwright() as p:
            browser = launch_chromium_browser(p, headless=HEADLESS)
            context = browser.new_context(accept_downloads=True, ignore_https_errors=True)
            context.set_default_timeout(30000)
            page = context.new_page()

            try:
                # Choose entry URL: Next-Gen GePNIC SPA (#/ActiveTenders) vs Legacy Tapestry root
                target_entry = f"{origin}/#/ActiveTenders" if is_nggepnic else url
                resp = self._goto_with_retry(page, target_entry, max(SCRAPER_TIMEOUT_MS, 45000))
                page.wait_for_timeout(1500)
                self.log(f"Portal loaded: {page.url}", log_callback)

                if resp and resp.status >= 500:
                    raise ValueError(f"HTTP {resp.status} Server Error on portal")
                if resp and resp.status == 404:
                    raise ValueError(f"HTTP 404 Not Found ({page.url})")
                if resp and resp.status == 403:
                    raise ValueError(f"HTTP 403 Forbidden ({page.url})")

                html_init = page.content()
                title_lower = (page.title() or "").lower()
                if _is_maintenance_html(html_init, page.url, title_lower):
                    raise ValueError("Portal is currently under maintenance / Announcement mode")

                # If legacy Tapestry deep-link expired immediately ("Your session in the client area has expired"),
                # warm up the session at the app root and click into Active Tenders.
                if not is_nggepnic and "session in the client area has expired" in html_init.lower():
                    app_root = f"{origin}/eprocure/app" if "etenders.gov.in" in origin else f"{origin}/nicgep/app"
                    self.log(f"Tapestry session expired on direct link; warming session at {app_root}...", log_callback)
                    resp = self._goto_with_retry(page, app_root, max(SCRAPER_TIMEOUT_MS, 45000))
                    page.wait_for_timeout(1500)
                    html_root = page.content()
                    if "nggepnic" in html_root.lower() or 'content="gepnic"' in html_root.lower():
                        is_nggepnic = True
                        self._goto_with_retry(page, f"{origin}/#/ActiveTenders", max(SCRAPER_TIMEOUT_MS, 45000))
                        page.wait_for_timeout(2000)
                    else:
                        try:
                            active_link = page.locator(
                                "a[href*='FrontEndLatestActiveTenders'], a:has-text('Active Tenders'), a:has-text('Latest Active Tenders')"
                            ).first
                            if active_link.count() > 0 and active_link.is_visible():
                                active_link.click()
                                page.wait_for_timeout(2000)
                        except Exception:
                            pass

                # Dismiss Next-Gen GePNIC guided tour overlay if shown
                if is_nggepnic:
                    try:
                        skip_btn = page.locator("button:has-text('SKIP')").first
                        if skip_btn.count() > 0 and skip_btn.is_visible():
                            skip_btn.click()
                            page.wait_for_timeout(400)
                    except Exception:
                        pass

                captured_dto: List[Dict[str, Any]] = []

                def on_ng_response(res):
                    if "active-tender-list" in res.url and res.status == 200:
                        try:
                            payload = res.json()
                            dtos = payload.get("tenderDetailListDto") or []
                            if dtos:
                                captured_dto.extend(dtos)
                        except Exception:
                            pass

                if is_nggepnic:
                    page.on("response", on_ng_response)

                # If active tenders table is already rendered without CAPTCHA, skip CAPTCHA loop
                initial_tenders = parse_tenders_from_html(page.content(), base_url=page.url or url)
                captcha_passed = len(initial_tenders) > 0

                if not captcha_passed:
                    for tf in [
                        "input#txt_tenderId", "input#txt_tenderTitle",
                        "input#TenderId", "input[name='TenderId']",
                        "input#TenderTitle", "input[name='TenderTitle']",
                    ]:
                        try:
                            loc = page.locator(tf)
                            if loc.count() > 0 and loc.first.is_visible():
                                loc.first.fill("")
                        except Exception:
                            pass

                    # Legacy 'Published Date' radio option
                    try:
                        pub_radio = page.locator("input#published, input[id='published'], input[value='0'][name='size'], input[name='size'][id*='publish' i]")
                        if pub_radio.count() > 0 and pub_radio.first.is_visible():
                            pub_radio.first.click()
                            self.log("Selected 'Published Date' sort radio button.", log_callback)
                    except Exception:
                        pass

                captcha_input_selector = (
                    "input#captcha, input#captchaText, input[name='captchaText'], input[name*='Captcha' i], input[id*='captcha' i]"
                )
                captcha_img_selector = "img[alt='Captcha image'], img#captchaImage, img[id*='captcha' i], img[src*='captcha']"
                search_btn_selector = "button#btn_Search, input#Submit, input[value='Search'], button:has-text('Search')"
                max_retries = max(int(MAX_CAPTCHA_RETRIES or 5), 6)

                for attempt in range(max_retries):
                    if captcha_passed:
                        break
                    try:
                        self.log(f"Solving CAPTCHA (Attempt {attempt + 1}/{max_retries})...", log_callback)
                        try:
                            page.wait_for_selector(captcha_img_selector, timeout=8000)
                        except Exception:
                            if page.locator(captcha_img_selector).count() == 0:
                                raise ValueError("No CAPTCHA image element found on portal search page")

                        solved_code = solve_captcha_with_ai(
                            page,
                            captcha_img_selector=captcha_img_selector,
                            log_callback=log_callback,
                        )
                        if not solved_code:
                            raise ValueError("Received empty code from CAPTCHA solver.")

                        page.locator(captcha_input_selector).first.fill(solved_code)
                        self.log(f"Filled CAPTCHA: '{solved_code}'. Submitting...", log_callback)
                        time.sleep(0.5)

                        captured_dto.clear()
                        page.locator(search_btn_selector).first.click()

                        try:
                            page.wait_for_load_state("domcontentloaded", timeout=8000)
                        except Exception:
                            pass
                        page.wait_for_timeout(2500)

                        if captured_dto:
                            self.log(f"CAPTCHA accepted! Next-Gen GePNIC loaded {len(captured_dto)} rows.", log_callback)
                            captcha_passed = True
                            break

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
                                    ref_btn = page.locator(
                                        "img[src*='refresh'], button#captcha, a#captcha, input#captcha[type='button'], a[title*='Refresh' i]"
                                    ).first
                                    if ref_btn.count() > 0 and ref_btn.is_visible():
                                        ref_btn.click()
                                        page.wait_for_timeout(1200)
                                        refreshed = True
                                except Exception:
                                    pass
                                if not refreshed:
                                    self._goto_with_retry(page, target_entry, max(SCRAPER_TIMEOUT_MS, 30000))
                    except Exception as e:
                        self.log(f"CAPTCHA attempt error: {e}", log_callback)
                        if "No CAPTCHA image element found" in str(e) or "maintenance" in str(e).lower():
                            raise e
                        if attempt < max_retries - 1:
                            try:
                                self._goto_with_retry(page, target_entry, max(SCRAPER_TIMEOUT_MS, 30000))
                            except Exception:
                                pass

                if not captcha_passed:
                    if ng_homepage_items:
                        self.log("Falling back to Next-Gen GePNIC homepage active tenders API results.", log_callback)
                        seen_ids = set()
                        _, sup = self._apply_candidate_filter(
                            ng_homepage_items, matcher, should_suppress, target_limit, seen_ids, tenders_list
                        )
                        suppressed_count += sup
                        return tenders_list
                    self.log("Failed to pass CAPTCHA after maximum attempts.", log_callback)
                    raise ValueError("Failed to pass CAPTCHA after maximum attempts")

                # Multi-page pagination loop
                current_page = 1
                seen_ids = set()
                html = page.content()

                while True:
                    if _is_maintenance_html("", page.url, ""):
                        self.log("Portal entered maintenance mode during pagination. Stopping.", log_callback)
                        break

                    self.log(f"Scanning tenders on Page {current_page}...", log_callback)
                    if captured_dto:
                        page_tenders = self._map_nggepnic_dto(captured_dto, origin)
                    else:
                        page_tenders = parse_tenders_from_html(html, base_url=page.url or url)

                    new_on_page, sup = self._apply_candidate_filter(
                        page_tenders, matcher, should_suppress, target_limit, seen_ids, tenders_list
                    )
                    suppressed_count += sup
                    self.log(f"Page {current_page} scan: {len(tenders_list)} candidates retained ({suppressed_count} irrelevant suppressed).", log_callback)

                    if new_on_page == 0:
                        self.log(f"Page {current_page}: No new rows detected. Ending pagination cleanly.", log_callback)
                        break

                    if target_limit and len(tenders_list) >= target_limit:
                        break

                    if target_pages > 0 and current_page >= target_pages:
                        self.log(f"Reached page limit of {target_pages}.", log_callback)
                        break

                    # Check for Next button (Legacy loadNext OR Next-Gen Vuetify pagination)
                    next_selector = "a#loadNext, a[id*='loadNext'], button[aria-label='Next page']:not([disabled]), li.v-pagination__next button:not([disabled])"
                    next_btn = page.locator(next_selector)
                    if next_btn.count() > 0 and next_btn.first.is_visible():
                        self.log(f"Navigating to Page {current_page + 1}...", log_callback)
                        prev_sig = (
                            page_tenders[0].get("S.No"),
                            page_tenders[0].get("Tender ID") or page_tenders[0].get("Title"),
                        ) if page_tenders else None
                        try:
                            captured_dto.clear()
                            next_btn.first.click()
                            advanced = False
                            for _ in range(10):
                                page.wait_for_timeout(800)
                                if captured_dto:
                                    advanced = True
                                    break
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
                                if page.locator("input#captchaText, input#captcha").count() > 0 and not check_tenders:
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
                        if link and link.startswith("http") and "#/ActiveTenders" not in link:
                            try:
                                self.log(f"[{idx}/{len(tenders_list)}] Saturating in-browser dossier for: {tid}...", log_callback)
                                detail_page.goto(link, timeout=30000)
                                detail_page.wait_for_timeout(1500)

                                specs = parse_tender_detail_page(detail_page.content(), base_url=detail_page.url)
                                t.update(specs)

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

            except Exception as e:
                if ng_homepage_items and not tenders_list:
                    err_low = str(e).lower()
                    if "403" not in err_low and "maintenance" not in err_low and "http 5" not in err_low:
                        self.log(f"Browser scrape failed ({e}); returning Next-Gen GePNIC homepage API tenders.", log_callback)
                        seen_ids = set()
                        _, sup = self._apply_candidate_filter(
                            ng_homepage_items, matcher, should_suppress, target_limit, seen_ids, tenders_list
                        )
                        suppressed_count += sup
                        return tenders_list
                raise
            finally:
                browser.close()

        self.log(f"Scrape completed. Candidates saturated: {len(tenders_list)} | Irrelevant tenders suppressed: {suppressed_count}", log_callback)
        return tenders_list
