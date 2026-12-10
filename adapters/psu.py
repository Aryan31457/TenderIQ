import time
import requests
import urllib3
import urllib.parse
import re
from bs4 import BeautifulSoup
from typing import List, Dict, Any, Optional, Callable
from adapters.base import BaseAdapter

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

class PSUCustomAdapter(BaseAdapter):
    """
    Adapter for specialized Central PSU portals (ISRO, BSNL, NHPC, GAIL, ONGC, etc.).
    Uses targeted HTML table parsing tailored for each PSU's public notices.
    """
    def _get_with_retry(self, url: str, headers: Dict[str, str], timeout: int = 20) -> requests.Response:
        last_err: Optional[Exception] = None
        for attempt in range(2):
            try:
                return requests.get(url, headers=headers, timeout=timeout, verify=False)
            except Exception as e:
                last_err = e
                if attempt == 0:
                    time.sleep(1.0)
                    continue
        raise last_err  # type: ignore[misc]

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
        target_url = "https://tenders.ongc.co.in/" if "ongc" in self.base_url.lower() else self.active_url
        self.log(f"Extracting notices from PSU portal: {target_url}", log_callback)

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
        }

        tenders: List[Dict[str, Any]] = []

        try:
            r = self._get_with_retry(target_url, headers=headers, timeout=20)
            soup = BeautifulSoup(r.text, "html.parser")

            # Strategy for ISRO
            if "isro" in self.base_url.lower():
                links = soup.find_all("a", href=re.compile(r"viewDocumentPT\?tenderId=([A-Za-z0-9]+)"))
                for idx, a in enumerate(links, 1):
                    m = re.search(r"tenderId=([A-Za-z0-9]+)", a["href"])
                    tid = m.group(1) if m else f"ISRO_{idx}"
                    tr = a.find_parent("tr")
                    row_text = tr.get_text(" ", strip=True) if tr else a.get_text(strip=True)
                    dates_found = re.findall(r"\d{1,2}-[A-Za-z]+-\d{4}(?:\s+\d{1,2}:\d{2})?", row_text)
                    closing_dt = dates_found[0] if len(dates_found) >= 1 else ""
                    opening_dt = dates_found[1] if len(dates_found) >= 2 else ""

                    tenders.append({
                        "source_portal": self.portal_name,
                        "portal_id": self.portal_id,
                        "source_pattern": self.pattern,
                        "S.No": str(idx),
                        "Tender ID": tid,
                        "Ref No": tid,
                        "Title": row_text[:250],
                        "Organisation Chain": "ISRO / DOS",
                        "Tender Value (INR)": "Refer NIT",
                        "Published Date": "",
                        "Closing Date": closing_dt,
                        "Opening Date": opening_dt,
                        "Link": f"https://eproc.isro.gov.in{a['href']}" if a["href"].startswith("/") else a["href"]
                    })
                    if len(tenders) >= target_limit:
                        break

            # Strategy for NHPC
            elif "nhpc" in self.base_url.lower():
                items = soup.find_all("a", href=re.compile(r"tender_detail/\d+"))
                for idx, a in enumerate(items, 1):
                    card = a.find_parent("div", class_="row")
                    if not card:
                        p_div = a.find_parent("div")
                        card = p_div.parent if p_div else None

                    title = ""
                    nit_no = ""
                    pub_date = ""
                    location = "NHPC Limited"
                    if card:
                        for p_tag in card.find_all("p"):
                            txt = re.sub(r"\s+", " ", p_tag.get_text(" ", strip=True))
                            if txt.lower().startswith("tender title"):
                                title = re.sub(r"^tender title\s*:\s*", "", txt, flags=re.I).strip()
                            elif txt.lower().startswith("nit no"):
                                nit_val = re.sub(r"^nit no\.?\s*:\s*", "", txt, flags=re.I).strip()
                                d_match = re.search(r"Dated\s*:\s*(\d{2}-\d{2}-\d{4})", nit_val, re.I)
                                if d_match:
                                    pub_date = d_match.group(1)
                                nit_no = re.sub(r"\s*Dated\s*:.*$", "", nit_val, flags=re.I).strip()
                            elif txt.lower().startswith("location"):
                                loc_val = re.sub(r"^location\s*:\s*", "", txt, flags=re.I).strip()
                                if loc_val:
                                    location = f"NHPC Limited - {loc_val}"

                    if not title:
                        aria = a.get("aria-label", "")
                        if aria:
                            title = re.sub(r"^View more details about tender\s*", "", aria, flags=re.I).strip()

                    tid = a["href"].rstrip("/").split("/")[-1]
                    tenders.append({
                        "source_portal": self.portal_name,
                        "portal_id": self.portal_id,
                        "source_pattern": self.pattern,
                        "S.No": str(idx),
                        "Tender ID": tid,
                        "Ref No": nit_no or tid,
                        "Title": (title or f"NHPC Tender {idx}")[:300],
                        "Organisation Chain": location,
                        "Tender Value (INR)": "Refer Notice",
                        "Published Date": pub_date,
                        "Closing Date": "",
                        "Opening Date": "",
                        "Link": a["href"] if a["href"].startswith("http") else f"https://www.nhpcindia.com{a['href']}"
                    })
                    if len(tenders) >= target_limit:
                        break

            # Strategy for BSNL
            elif "bsnl" in self.base_url.lower():
                tables = soup.find_all("table")
                count = 0
                for tbl in tables:
                    for row in tbl.find_all("tr"):
                        tds = row.find_all("td")
                        if len(tds) >= 10 and tds[0].get_text(strip=True).isdigit():
                            def _clean_cell(td):
                                return re.sub(r"\s+", " ", td.get_text(" ", strip=True).replace("\x00", "")).strip()

                            circle = _clean_cell(tds[1])
                            unit = _clean_cell(tds[2])
                            pub_dt = _clean_cell(tds[5])
                            close_dt = _clean_cell(tds[6])
                            open_dt = _clean_cell(tds[7])
                            ref_no = _clean_cell(tds[8])
                            details = _clean_cell(tds[9])
                            if not details:
                                continue
                            count += 1
                            tenders.append({
                                "source_portal": self.portal_name,
                                "portal_id": self.portal_id,
                                "source_pattern": self.pattern,
                                "S.No": str(count),
                                "Tender ID": ref_no or _clean_cell(tds[0]),
                                "Ref No": ref_no,
                                "Title": details[:300],
                                "Organisation Chain": f"BSNL - {circle} ({unit})" if circle else "Bharat Sanchar Nigam Limited (BSNL)",
                                "Tender Value (INR)": "Refer Notice",
                                "Published Date": pub_dt,
                                "Closing Date": close_dt,
                                "Opening Date": open_dt,
                                "Link": self.active_url
                            })
                            if len(tenders) >= target_limit:
                                break
                    if len(tenders) >= target_limit:
                        break

            # Strategy for SAIL (ASP.NET MVC JSON endpoint /Home/GetTendDet)
            elif "sail" in self.base_url.lower():
                sess = requests.Session()
                sess.verify = False
                sess.get("https://sailtenders.co.in/Home/AdvancedSearch", headers=headers, timeout=15)
                r_sail = sess.post(
                    "https://sailtenders.co.in/Home/GetTendDet",
                    json={
                        "fromDt": "",
                        "toDt": "",
                        "tenderNo": "",
                        "tenderDetails": "",
                        "tenderType": "all",
                        "tenderCategory": "0",
                        "tenderItemCategory": "0",
                        "deptId": "25",
                        "ifrom": 1,
                        "ito": max(20, target_limit),
                        "DocType": "T",
                    },
                    headers={
                        "User-Agent": headers["User-Agent"],
                        "Content-Type": "application/json",
                        "Referer": "https://sailtenders.co.in/Home/AdvancedSearch",
                    },
                    timeout=20,
                )
                if r_sail.status_code == 200:
                    sail_json = r_sail.json()
                    items = sail_json[0].get("Data", []) if isinstance(sail_json, list) and sail_json else []
                    for idx, item in enumerate(items, 1):
                        pid = str(item.get("procurementId") or item.get("ProcurementID") or idx)
                        tno = str(item.get("TenderNo") or item.get("tenderNo") or pid).strip()
                        title = str(item.get("NameOfProject") or item.get("NameOfWork") or tno).strip()
                        unit = str(item.get("Circle_Division") or item.get("DeptName") or "Steel Authority of India Ltd (SAIL)").strip()
                        tenders.append({
                            "source_portal": self.portal_name,
                            "portal_id": self.portal_id,
                            "source_pattern": self.pattern,
                            "S.No": str(idx),
                            "Tender ID": pid,
                            "Ref No": tno,
                            "Title": title[:300],
                            "Organisation Chain": f"SAIL - {unit}",
                            "Tender Value (INR)": str(item.get("EstimatedCost") or "Refer NIT"),
                            "Published Date": str(item.get("TenderOpeningDate") or ""),
                            "Closing Date": str(item.get("BidSubmissionClosingDate") or item.get("TenderClosingDate") or ""),
                            "Opening Date": str(item.get("TenderOpeningDate") or ""),
                            "Link": "https://sailtenders.co.in/Home/AdvancedSearch",
                        })
                        if len(tenders) >= target_limit:
                            break

            # Strategy for GAIL (requires session cookie on / then POST /tender_report.asp)
            elif "gail" in self.base_url.lower():
                sess = requests.Session()
                sess.verify = False
                sess.get("https://gailtenders.in/", headers=headers, timeout=15)
                r_gail = sess.post(
                    "https://gailtenders.in/tender_report.asp",
                    data={"val": "4"},
                    headers={"User-Agent": headers["User-Agent"], "Referer": "https://gailtenders.in/"},
                    timeout=20,
                )
                g_soup = BeautifulSoup(r_gail.text, "html.parser")
                count = 0
                for tr in g_soup.find_all("tr"):
                    tds = tr.find_all("td")
                    if len(tds) >= 4:
                        c0 = re.sub(r"\s+", " ", tds[0].get_text(" ", strip=True))
                        if re.match(r"^\d+\.?$", c0):
                            close_dt = re.sub(r"\s+", " ", tds[1].get_text(" ", strip=True))
                            subj = re.sub(r"\s+", " ", tds[2].get_text(" ", strip=True))
                            ref_no = re.sub(r"\s+", " ", tds[3].get_text(" ", strip=True))
                            if not subj or subj.lower() == "tender subject":
                                continue
                            count += 1
                            a_tag = tr.find("a", href=True)
                            href = a_tag["href"] if a_tag else "https://gailtenders.in/tender_report.asp"
                            if href.startswith("javascript"):
                                href = "https://gailtenders.in/"
                            elif not href.startswith("http"):
                                href = urllib.parse.urljoin("https://gailtenders.in/", href)
                            tenders.append({
                                "source_portal": self.portal_name,
                                "portal_id": self.portal_id,
                                "source_pattern": self.pattern,
                                "S.No": str(count),
                                "Tender ID": ref_no or f"GAIL_{count}",
                                "Ref No": ref_no or f"GAIL_{count}",
                                "Title": subj[:300],
                                "Organisation Chain": "GAIL (India) Limited",
                                "Tender Value (INR)": "Refer Notice",
                                "Published Date": "",
                                "Closing Date": close_dt,
                                "Opening Date": "",
                                "Link": href,
                            })
                            if len(tenders) >= target_limit:
                                break

            # Strategy for ONGC (tenders.ongc.co.in public NIT cards & tabs)
            elif "ongc" in self.base_url.lower():
                seen_ongc = set()
                for box in soup.select("div.contentBox, #data1 a, #data2 a, #data5 a"):
                    a_tag = box if box.name == "a" else box.find("a")
                    if not a_tag:
                        continue
                    raw_txt = re.sub(r"\s+", " ", a_tag.get_text(" ", strip=True))
                    if not raw_txt or raw_txt.upper() == "VIEW MORE" or len(raw_txt) < 6:
                        continue
                    href = a_tag.get("href", "")
                    m_id = re.search(r"viewLatDetails\((\d+)", href)
                    m_ref = re.search(r"\(([A-Z0-9/\-_]{5,})\)\s*$", raw_txt)
                    tid = m_ref.group(1) if m_ref else (f"ONGC_{m_id.group(1)}" if m_id else f"ONGC_{len(tenders) + 1}")
                    if tid in seen_ongc:
                        continue
                    seen_ongc.add(tid)
                    meta_txt = ""
                    if box.name != "a":
                        ps = box.find_all("p")
                        if len(ps) > 1:
                            meta_txt = re.sub(r"\s+", " ", ps[1].get_text(" ", strip=True))
                    bracket_vals = re.findall(r"\[([^\]]+)\]", meta_txt)
                    loc = bracket_vals[0] if len(bracket_vals) >= 1 else ""
                    pub_dt = bracket_vals[1] if len(bracket_vals) >= 2 else ""
                    link = (
                        href
                        if href.startswith("http")
                        else (urllib.parse.urljoin(target_url, href) if href.startswith("/") else target_url)
                    )
                    tenders.append({
                        "source_portal": self.portal_name,
                        "portal_id": self.portal_id,
                        "source_pattern": self.pattern,
                        "S.No": str(len(tenders) + 1),
                        "Tender ID": tid,
                        "Ref No": tid,
                        "Title": raw_txt[:300],
                        "Organisation Chain": f"ONGC - {loc}" if loc else "Oil and Natural Gas Corporation (ONGC)",
                        "Tender Value (INR)": "Refer NIT",
                        "Published Date": pub_dt,
                        "Closing Date": "",
                        "Opening Date": "",
                        "Link": link,
                    })
                    if len(tenders) >= target_limit:
                        break

            # Strategy for MSTC (eprochome/running_events.jsp & forth_events.jsp)
            elif "mstc" in self.base_url.lower():
                for m_url in [
                    "https://www.mstcecommerce.com/eprochome/running_events.jsp",
                    "https://www.mstcecommerce.com/eprochome/forth_events.jsp",
                ]:
                    r_m = requests.get(m_url, headers=headers, timeout=15, verify=False)
                    m_soup = BeautifulSoup(r_m.text, "html.parser")
                    for tr in m_soup.find_all("tr"):
                        tds = tr.find_all("td")
                        if len(tds) >= 6 and tds[0].get_text(strip=True).isdigit():
                            buyer = re.sub(r"\s+", " ", tds[1].get_text(" ", strip=True))
                            ev_no = re.sub(r"\s+", " ", tds[2].get_text(" ", strip=True))
                            ev_type = re.sub(r"\s+", " ", tds[3].get_text(" ", strip=True))
                            start_dt = re.sub(r"\s+", " ", tds[4].get_text(" ", strip=True))
                            close_dt = re.sub(r"\s+", " ", tds[5].get_text(" ", strip=True))
                            a_tag = tds[2].find("a", href=True)
                            href = urllib.parse.urljoin(m_url, a_tag["href"]) if a_tag else m_url
                            tenders.append({
                                "source_portal": self.portal_name,
                                "portal_id": self.portal_id,
                                "source_pattern": self.pattern,
                                "S.No": str(len(tenders) + 1),
                                "Tender ID": ev_no,
                                "Ref No": ev_no,
                                "Title": f"{buyer} - {ev_type} ({ev_no})"[:300],
                                "Organisation Chain": f"MSTC - {buyer}",
                                "Tender Value (INR)": "Refer Event",
                                "Published Date": start_dt,
                                "Closing Date": close_dt,
                                "Opening Date": "",
                                "Link": href,
                            })
                            if len(tenders) >= target_limit:
                                break
                    if len(tenders) >= target_limit:
                        break

            # Generic fallback: look for any table with tender links
            if not tenders:
                for idx, a in enumerate(soup.find_all("a", href=re.compile(r"tender|bid|nit", re.I)), 1):
                    txt = a.get_text(strip=True)
                    if txt and len(txt) > 5:
                        tenders.append({
                            "source_portal": self.portal_name,
                            "portal_id": self.portal_id,
                            "source_pattern": self.pattern,
                            "S.No": str(idx),
                            "Tender ID": f"NOTICE_{idx}",
                            "Ref No": f"REF_{idx}",
                            "Title": txt[:120],
                            "Organisation Chain": self.portal_name,
                            "Tender Value (INR)": "Refer Notice",
                            "Published Date": "",
                            "Closing Date": "",
                            "Opening Date": "",
                            "Link": a["href"] if a["href"].startswith("http") else urllib.parse.urljoin(self.base_url, a["href"])
                        })
                        if len(tenders) >= target_limit:
                            break

        except Exception as e:
            self.log(f"Extraction note: {e}", log_callback)
            raise e

        if not tenders:
            raise ValueError("No active public notices or tables identified on portal page")

        self.log(f"Completed PSU scrape ({len(tenders)} records extracted).", log_callback)
        return tenders
