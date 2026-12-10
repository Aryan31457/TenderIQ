import json
import re
import requests
import urllib3
from typing import List, Dict, Any, Optional, Callable
from playwright.sync_api import sync_playwright
from adapters.base import BaseAdapter
from core.browser import launch_chromium_browser
from config import HEADLESS

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

class GeMAdapter(BaseAdapter):
    """
    Adapter for Government e-Marketplace (GeM) bids.
    Pulls published bids from GeM BidPlus via Playwright XHR capture on /all-bids-data
    with CSRF-authenticated requests fallback.
    """
    def _parse_bid_docs(self, bids: List[Dict[str, Any]], seen_bids: set, tenders: List[Dict[str, Any]], target_limit: int, landing_url: str):
        for b in bids:
            bid_no = b.get("b_bid_number", [""])[0] if isinstance(b.get("b_bid_number"), list) else str(b.get("b_bid_number", ""))
            if not bid_no or bid_no in seen_bids:
                continue
            seen_bids.add(bid_no)

            cat_name = b.get("b_category_name", [""])[0] if isinstance(b.get("b_category_name"), list) else str(b.get("b_category_name", ""))
            dept = b.get("ba_official_details_deptName")
            if isinstance(dept, list):
                dept = dept[0] if dept else ""
            ministry = b.get("ba_official_details_minName")
            if isinstance(ministry, list):
                ministry = ministry[0] if ministry else ""
            org_parts = [p for p in [ministry, dept] if p]
            org_chain = " - ".join(org_parts) if org_parts else "Government e-Marketplace Buyer"

            start_date = b.get("final_start_date_sort", [""])
            if isinstance(start_date, list):
                start_date = start_date[0] if start_date else ""
            end_date = b.get("final_end_date_sort", [""])
            if isinstance(end_date, list):
                end_date = end_date[0] if end_date else ""

            tenders.append({
                "source_portal": self.portal_name,
                "portal_id": self.portal_id,
                "source_pattern": self.pattern,
                "S.No": str(len(tenders) + 1),
                "Tender ID": bid_no,
                "Ref No": bid_no,
                "Title": cat_name or f"GeM Bid: {bid_no}",
                "Organisation Chain": org_chain,
                "Tender Value (INR)": "Refer Bid Document",
                "Published Date": str(start_date),
                "Closing Date": str(end_date),
                "Opening Date": "",
                "Link": f"https://bidplus.gem.gov.in/showbidDocument/{b.get('id')}" if b.get("id") else landing_url,
            })
            if target_limit and len(tenders) >= target_limit:
                break

    def scrape(
        self,
        limit: Optional[int] = None,
        max_pages: Optional[int] = None,
        extract_deep: bool = False,
        download_docs: bool = False,
        log_callback: Optional[Callable[[str], None]] = None,
        search_bid: str = "",
        **kwargs
    ) -> List[Dict[str, Any]]:
        target_limit = limit if (limit is not None and limit > 0) else 0
        target_pages = max_pages if (max_pages is not None and max_pages > 0) else (max(1, (target_limit + 9) // 10) if target_limit else 50)
        self.log("Querying GeM (Government e-Marketplace) bids via BidPlus...", log_callback)

        tenders: List[Dict[str, Any]] = []
        seen_bids = set()
        landing_url = "https://bidplus.gem.gov.in/all-bids"

        # Primary strategy: Playwright intercepts live /all-bids-data XHR JSON
        try:
            with sync_playwright() as p:
                browser = launch_chromium_browser(p, headless=HEADLESS)
                context = browser.new_context(ignore_https_errors=True)
                context.set_default_timeout(25000)
                page = context.new_page()
                captured_docs: List[Dict[str, Any]] = []

                def on_response(res):
                    if "all-bids-data" in res.url and res.status == 200:
                        try:
                            data = res.json()
                            docs = data.get("response", {}).get("response", {}).get("docs", [])
                            if docs:
                                captured_docs.extend(docs)
                        except Exception:
                            pass

                def wait_for_bids(timeout_ms: int = 18000):
                    waited = 0
                    while waited < timeout_ms and not captured_docs:
                        page.wait_for_timeout(300)
                        waited += 300

                page.on("response", on_response)
                page.goto(landing_url, timeout=35000, wait_until="domcontentloaded")
                wait_for_bids(18000)

                if not captured_docs:
                    # Retry load once in case initial XHR stalled behind F5 ASM cookie setup
                    page.goto(landing_url, timeout=35000, wait_until="domcontentloaded")
                    wait_for_bids(18000)

                if search_bid:
                    try:
                        search_box = page.locator("input#searchBid")
                        if search_box.count() > 0:
                            captured_docs.clear()
                            search_box.fill(search_bid)
                            page.locator("button#searchBidRA, button:has-text('Search')").first.click()
                            wait_for_bids(12000)
                    except Exception:
                        pass

                self._parse_bid_docs(captured_docs, seen_bids, tenders, target_limit, landing_url)

                # Paginate if more records needed
                for page_idx in range(2, target_pages + 1):
                    if target_limit and len(tenders) >= target_limit:
                        break
                    prev_count = len(tenders)
                    captured_docs.clear()
                    next_btn = page.locator("a.page-link.next, li.next:not(.disabled) a, a:has-text('Next')").first
                    if next_btn.count() == 0:
                        break
                    try:
                        if not next_btn.is_visible() or next_btn.is_disabled():
                            break
                    except Exception:
                        pass
                    next_btn.click(timeout=10000)
                    wait_for_bids(15000)
                    if not captured_docs:
                        break
                    self._parse_bid_docs(captured_docs, seen_bids, tenders, target_limit, landing_url)
                    if len(tenders) == prev_count:
                        break

                browser.close()
        except Exception as e:
            self.log(f"GeM Playwright note: {e}", log_callback)

        if not tenders:
            raise ValueError("GeM BidPlus returned 0 live bids")

        self.log(f"Extracted {len(tenders)} bids from GeM.", log_callback)
        return tenders
