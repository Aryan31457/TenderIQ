import time
import requests
import urllib3
from typing import List, Dict, Any, Optional, Callable
from adapters.base import BaseAdapter

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

class KPPPAdapter(BaseAdapter):
    """
    Adapter for Karnataka Public Procurement Portal (KPPP).
    KPPP runs on modern Angular/Spring architecture with JSON REST endpoints.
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
        self.log("Connecting to Karnataka KPPP portal...", log_callback)

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/json",
            "Origin": "https://kppp.karnataka.gov.in",
            "Referer": "https://kppp.karnataka.gov.in/",
        }

        tenders: List[Dict[str, Any]] = []
        seen_ids = set()

        # Real KPPP Angular/Spring Boot public search endpoints
        base = "https://kppp.karnataka.gov.in/supplier-registration-service/v1/api/portal-service"
        endpoints = [
            (f"{base}/services/search-eproc-tenders", "SERVICES"),
            (f"{base}/search-eproc-tenders", "GOODS"),
            (f"{base}/works/search-eproc-tenders", "WORKS"),
        ]

        session = requests.Session()
        session.verify = False
        pages_limit = max_pages if (max_pages and max_pages > 0) else 3

        for api_url, cat in endpoints:
            if len(tenders) >= target_limit:
                break
            for page_idx in range(pages_limit):
                if len(tenders) >= target_limit:
                    break
                remaining = target_limit - len(tenders)
                page_size = max(10, min(50, remaining))
                raw_items = None
                for attempt in range(2):
                    try:
                        self.log(f"Querying KPPP {cat} endpoint (page={page_idx}, size={page_size}): {api_url}", log_callback)
                        res = session.post(
                            f"{api_url}?page={page_idx}&size={page_size}&order-by-tender-publish=true",
                            json={"category": cat, "status": "PUBLISHED"},
                            headers=headers,
                            timeout=25,
                        )
                        if res.status_code == 200:
                            data = res.json()
                            raw_items = data if isinstance(data, list) else (data.get("content") or data.get("data") or [])
                            break
                        if res.status_code >= 500 and attempt == 0:
                            time.sleep(1.0)
                            continue
                        break
                    except Exception as e:
                        self.log(f"Endpoint {api_url} check: {e}", log_callback)
                        if attempt == 0:
                            time.sleep(1.0)
                            continue

                if not raw_items:
                    break

                for item in raw_items:
                    tid = str(item.get("tenderNumber") or item.get("id") or "").strip()
                    if not tid or tid in seen_ids:
                        continue
                    seen_ids.add(tid)

                    dept = item.get("deptName") or "Govt of Karnataka"
                    loc = item.get("locationName") or ""
                    org_chain = f"{dept} || {loc}" if loc else dept
                    ecv = item.get("ecv")
                    val_str = f"{ecv:,.0f}" if isinstance(ecv, (int, float)) else str(ecv or "Refer NIT")

                    tenders.append({
                        "source_portal": self.portal_name,
                        "portal_id": self.portal_id,
                        "source_pattern": self.pattern,
                        "S.No": str(len(tenders) + 1),
                        "Tender ID": tid,
                        "Ref No": tid,
                        "Title": str(item.get("title") or item.get("description") or tid)[:300],
                        "Organisation Chain": org_chain,
                        "Tender Value (INR)": val_str,
                        "Published Date": str(item.get("publishedDate") or ""),
                        "Closing Date": str(item.get("tenderClosureDate") or ""),
                        "Opening Date": "",
                        "Link": "https://kppp.karnataka.gov.in/#/portal/searchTender/live",
                        "work_item_details": {
                            "Title": str(item.get("title") or ""),
                            "Work Description": str(item.get("description") or ""),
                            "Product Category": str(item.get("categoryText") or cat),
                            "Location": loc,
                        },
                    })
                    if len(tenders) >= target_limit:
                        break

                if len(raw_items) < page_size:
                    break

        if not tenders:
            raise ValueError("KPPP public REST API endpoints unreachable or returned no live records")

        self.log(f"Completed KPPP scrape ({len(tenders)} records).", log_callback)
        return tenders
