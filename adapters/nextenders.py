import re
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from typing import List, Dict, Any, Optional, Callable
from adapters.base import BaseAdapter
from core.browser import launch_chromium_browser
from config import HEADLESS

class NextendersAdapter(BaseAdapter):
    """
    Adapter for Pattern 2 state platforms (Andhra Pradesh, Telangana, Bihar, Gujarat, Chhattisgarh).
    Uses Playwright JS rendering to extract public tender notices from dynamic state portals.
    """
    def scrape(
        self,
        limit: Optional[int] = None,
        max_pages: Optional[int] = None,
        extract_deep: bool = False,
        download_docs: bool = False,
        log_callback: Optional[Callable[[str], None]] = None,
        **kwargs
    ) -> List[Dict[str, Any]]:
        target_limit = limit if (limit is not None and limit > 0) else 500
        u_lower = self.active_url.lower()
        self.log(f"Extracting notices from state portal: {self.active_url}", log_callback)

        tenders: List[Dict[str, Any]] = []
        seen_ids = set()

        with sync_playwright() as p:
            browser = launch_chromium_browser(p, headless=HEADLESS)
            context = browser.new_context(ignore_https_errors=True)
            context.set_default_timeout(25000)
            page = context.new_page()

            try:
                page.goto(self.active_url, timeout=45000, wait_until="domcontentloaded")
                page.wait_for_timeout(3500)

                # 1. Bihar eProc 2.0 (EPSV2Web/openarea/tenderListingPage.action)
                if "bihar" in u_lower:
                    if page.locator("table tr").count() < 5:
                        try:
                            page.locator("a:has-text('Tenders'), li:has-text('Tenders')").first.click()
                            page.wait_for_timeout(3500)
                        except Exception:
                            pass
                    rows = page.evaluate("""() => Array.from(document.querySelectorAll('table tr')).map(r => Array.from(r.querySelectorAll('td')).map(d => d.innerText.replace(/\\s+/g, ' ').trim()))""")
                    for idx, cols in enumerate(rows, 1):
                        if len(cols) >= 5 and cols[0].isdigit():
                            tid = cols[1]
                            if not tid or tid in seen_ids:
                                continue
                            seen_ids.add(tid)
                            tenders.append({
                                "source_portal": self.portal_name,
                                "portal_id": self.portal_id,
                                "source_pattern": self.pattern,
                                "S.No": str(len(tenders) + 1),
                                "Tender ID": tid,
                                "Ref No": cols[3] if len(cols) > 3 else tid,
                                "Title": cols[2][:300],
                                "Organisation Chain": cols[4] if len(cols) > 4 else "Govt of Bihar",
                                "Tender Value (INR)": "Refer Notice",
                                "Published Date": "",
                                "Closing Date": cols[5] if len(cols) > 5 else "",
                                "Opening Date": "",
                                "Link": page.url or self.active_url,
                            })
                            if len(tenders) >= target_limit:
                                break

                # 2. Andhra Pradesh & Telangana (login.html with a[onclick*="viewtender"])
                elif "apeprocurement" in u_lower or "telangana" in u_lower:
                    anchors = page.evaluate("""() => Array.from(document.querySelectorAll('a[onclick*="viewtender"]')).map(a => ({text: a.innerText.replace(/\\s+/g, ' ').trim(), onclick: a.getAttribute('onclick') || ''}))""")
                    grouped: Dict[str, List[str]] = {}
                    order: List[str] = []
                    for item in anchors:
                        m = re.search(r"viewtender\(([^)]+)\)", item["onclick"])
                        if not m:
                            continue
                        vid = m.group(1).strip()
                        if vid not in grouped:
                            grouped[vid] = []
                            order.append(vid)
                        if item["text"]:
                            grouped[vid].append(item["text"])

                    for vid in order:
                        parts = grouped[vid]
                        tid = parts[0] if len(parts) >= 1 else vid
                        ref_no = parts[1] if len(parts) >= 2 else tid
                        title = parts[2] if len(parts) >= 3 else (parts[1] if len(parts) >= 2 else f"Tender {vid}")
                        if tid in seen_ids:
                            continue
                        seen_ids.add(tid)
                        tenders.append({
                            "source_portal": self.portal_name,
                            "portal_id": self.portal_id,
                            "source_pattern": self.pattern,
                            "S.No": str(len(tenders) + 1),
                            "Tender ID": tid,
                            "Ref No": ref_no,
                            "Title": title[:300],
                            "Organisation Chain": self.portal_name,
                            "Tender Value (INR)": "Refer Notice",
                            "Published Date": "",
                            "Closing Date": "",
                            "Opening Date": "",
                            "Link": page.url or self.active_url,
                        })
                        if len(tenders) >= target_limit:
                            break

                # 3. Chhattisgarh CHEPS (viewNotice items on landing page)
                elif "cgstate" in u_lower:
                    notices = page.evaluate("""() => Array.from(document.querySelectorAll('a[href*="viewNotice"], a[onclick*="viewNotice"]')).map(a => ({text: a.innerText.replace(/\\s+/g, ' ').trim(), href: a.getAttribute('href') || ''}))""")
                    for item in notices:
                        txt = item["text"]
                        if not txt or len(txt) < 6:
                            continue
                        m = re.search(r"viewNotice\(['\"]?(\d+)", item["href"])
                        nid = m.group(1) if m else str(len(tenders) + 1)
                        if nid in seen_ids:
                            continue
                        seen_ids.add(nid)
                        tenders.append({
                            "source_portal": self.portal_name,
                            "portal_id": self.portal_id,
                            "source_pattern": self.pattern,
                            "S.No": str(len(tenders) + 1),
                            "Tender ID": f"CG_{nid}",
                            "Ref No": f"CG_{nid}",
                            "Title": txt[:300],
                            "Organisation Chain": "Chhattisgarh Infotech Promotion Society (CHiPS)",
                            "Tender Value (INR)": "Refer Notice",
                            "Published Date": "",
                            "Closing Date": "",
                            "Opening Date": "",
                            "Link": page.url or self.active_url,
                        })
                        if len(tenders) >= target_limit:
                            break

                # 4. Generic fallback table scan
                if not tenders:
                    soup = BeautifulSoup(page.content(), "html.parser")
                    for idx, tr in enumerate(soup.find_all("tr"), 1):
                        tds = tr.find_all("td")
                        if len(tds) >= 4 and any(c in tr.get_text().lower() for c in ["nit", "tender", "bid", "work"]):
                            t_title = tds[1].get_text(strip=True) if len(tds) > 1 else tr.get_text(strip=True)
                            t_id = tds[0].get_text(strip=True)
                            if len(t_id) > 2 and t_id not in seen_ids:
                                seen_ids.add(t_id)
                                tenders.append({
                                    "source_portal": self.portal_name,
                                    "portal_id": self.portal_id,
                                    "source_pattern": self.pattern,
                                    "S.No": str(len(tenders) + 1),
                                    "Tender ID": t_id,
                                    "Ref No": t_id,
                                    "Title": t_title[:150],
                                    "Organisation Chain": self.portal_name,
                                    "Tender Value (INR)": "Refer Notice",
                                    "Published Date": tds[2].get_text(strip=True) if len(tds) > 2 else "",
                                    "Closing Date": tds[3].get_text(strip=True) if len(tds) > 3 else "",
                                    "Opening Date": "",
                                    "Link": page.url or self.active_url,
                                })
                                if len(tenders) >= target_limit:
                                    break
            except Exception as e:
                self.log(f"Portal note: {e}", log_callback)
                raise e
            finally:
                browser.close()

        if not tenders:
            raise ValueError("No active public notices extracted from state portal")

        self.log(f"Completed extraction ({len(tenders)} records).", log_callback)
        return tenders
