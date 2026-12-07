import re
import urllib.parse
from bs4 import BeautifulSoup
from typing import List, Dict, Any, Optional

def clean_text(text: str) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).replace("\xa0", " ").strip()

def parse_tenders_from_html(html_content: str, base_url: str = "") -> List[Dict[str, Any]]:
    """
    Generic GePNIC HTML table parser.
    Extracts S.No, Published Date, Closing Date, Opening Date,
    Title, Ref No, Tender ID, Organisation Chain, Tender Value, and Link.
    Works identically across all 39 GePNIC portals.
    """
    soup = BeautifulSoup(html_content, "html.parser")
    tenders_data = []

    for row in soup.find_all("tr"):
        cols = row.find_all("td", recursive=False)
        if len(cols) != 7:
            cols = row.find_all("td")
            if len(cols) != 7:
                continue

        s_no = cols[0].get_text(strip=True)
        if re.match(r"^\d+\.?$", s_no):
            published_date = cols[1].get_text(strip=True)
            closing_date = cols[2].get_text(strip=True)
            opening_date = cols[3].get_text(strip=True)

            title_col = cols[4]
            link_tag = title_col.find("a")
            title = link_tag.get_text(strip=True) if link_tag else ""
            tender_url = link_tag["href"] if link_tag and link_tag.has_attr("href") else ""
            if tender_url and not tender_url.startswith("http") and base_url:
                tender_url = urllib.parse.urljoin(base_url, tender_url)

            raw_col5 = title_col.get_text(" ", strip=True)
            brackets = re.findall(r"\[(.*?)\]", raw_col5)
            ref_no = brackets[-2] if len(brackets) >= 2 else ""
            tender_id = brackets[-1] if len(brackets) >= 1 else ""

            if not title:
                cleaned_title = re.sub(r"\[.*?\]", "", raw_col5).strip()
                title = cleaned_title if cleaned_title else raw_col5

            org_chain = cols[5].get_text(strip=True).replace("\n", " ")
            tender_value = cols[6].get_text(strip=True).replace("\n", " ")

            tenders_data.append({
                "S.No": s_no.rstrip("."),
                "Published Date": published_date,
                "Closing Date": closing_date,
                "Opening Date": opening_date,
                "Title": title,
                "Ref No": ref_no,
                "Tender ID": tender_id,
                "Organisation Chain": org_chain,
                "Tender Value (INR)": tender_value,
                "Link": tender_url
            })

    return tenders_data

def parse_tender_detail_page(html_content: str, base_url: str = "") -> Dict[str, Any]:
    """
    Comprehensive parser for official eProcurement tender detail HTML.
    Extracts each possible nested information block:
      - 1. Basic Details
      - 2. Covers Information (nested list of Cover No, Cover Type, Document Type, Description)
      - 3. Payment Instruments (Demand Draft, Bankers Cheque, NEFT/RTGS, etc.)
      - 4. Tender Fee Details (Tender Fee ₹, Payable To, Payable At, Exemption Allowed)
      - 5. EMD Fee Details (EMD Amount ₹, EMD Fee Type, EMD Percentage, Payable To, Payable At, Exemption)
      - 6. Work Item Details (Title, Description, Pre-Qualification, Remarks, Tender Value ₹,
           Product Category, Subcategory, Contract Type, Bid Validity, Period of Work,
           Location, Pincode, Pre-Bid Meeting Place & Date, Bid Opening Place)
      - 7. Critical Dates (Published Date, Bid Opening Date, Doc Download Start/End, Clarification Start/End, Bid Submission Start/End)
      - 8. NIT Documents (nested list with names, sizes, descriptions, links)
      - 9. Work Item Documents (nested list with types, names, sizes, descriptions, BOQ link)
      - 10. Zip Packet Download Link
      - 11. Tender Inviting Authority (Name, Address)
      - 12. Corrigenda / Amendments
    """
    soup = BeautifulSoup(html_content, "html.parser")

    data = {
        "basic_details": {},
        "payment_instruments": [],
        "covers": [],
        "fee_details": {},
        "emd_fee_details": {},
        "work_item_details": {},
        "critical_dates": {},
        "nit_documents": [],
        "work_item_documents": [],
        "zip_download_url": None,
        "tender_inviting_authority": {},
        "corrigenda": []
    }

    def extract_key_values(table):
        kv = {}
        for row in table.find_all("tr"):
            cols = row.find_all(["td", "th"], recursive=False)
            i = 0
            while i < len(cols) - 1:
                k = clean_text(cols[i].get_text())
                v = clean_text(cols[i + 1].get_text())
                if k and v and k != v and not k.startswith("---") and len(k) < 80:
                    kv[k] = v
                    i += 2
                else:
                    i += 1
        return kv

    # Inspect tables with class tablebg or general tables
    candidate_tables = soup.find_all("table", class_="tablebg") or soup.find_all("table")

    for tbl in candidate_tables:
        tbl_text = clean_text(tbl.get_text())
        if not tbl_text:
            continue

        # 1. Basic Details
        if "Tender Reference Number" in tbl_text and "Tender Type" in tbl_text:
            data["basic_details"] = extract_key_values(tbl)
            continue

        # 2. Covers Information
        if "Cover No" in tbl_text and "Document Type" in tbl_text:
            cover_tbl = tbl.find("table", id="packetTableView") or tbl.find("table", class_="list_table") or tbl
            cur_cover_no = ""
            cur_cover_type = ""
            for r in cover_tbl.find_all("tr"):
                cells = [clean_text(td.get_text()) for td in r.find_all(["td", "th"])]
                if not cells or "Cover No" in cells[0]:
                    continue
                if len(cells) == 4:
                    c_no, c_type, c_desc, c_doc = cells
                    if c_no: cur_cover_no = c_no
                    if c_type: cur_cover_type = c_type
                    data["covers"].append({
                        "Cover No": cur_cover_no,
                        "Cover Type": cur_cover_type,
                        "Description": c_desc,
                        "Document Type": c_doc
                    })
            continue

        # 3. Tender Fee Details
        if "Tender Fee in" in tbl_text and "Fee Payable To" in tbl_text:
            data["fee_details"] = extract_key_values(tbl)
            continue

        # 4. EMD Fee Details
        if "EMD Amount in" in tbl_text or ("EMD Fee Type" in tbl_text and "EMD Payable" in tbl_text):
            data["emd_fee_details"] = extract_key_values(tbl)
            continue

        # 5. Work Item Details
        if "Work Description" in tbl_text and ("Product Category" in tbl_text or "Contract Type" in tbl_text or "Bid Validity" in tbl_text):
            data["work_item_details"] = extract_key_values(tbl)
            continue

        # 6. Critical Dates
        if "Bid Opening Date" in tbl_text and ("Bid Submission Start Date" in tbl_text or "Document Download" in tbl_text):
            data["critical_dates"] = extract_key_values(tbl)
            continue

        # 7. Tender Inviting Authority
        if any(term in tbl_text for term in ["Regional Director", "Officer Inviting Tender", "Inviting Authority"]) or (
            "Name" in tbl_text and "Address" in tbl_text and len(tbl.find_all("tr")) <= 5
        ):
            auth = extract_key_values(tbl)
            if any(k in auth for k in ["Name", "Address", "Officer Inviting Tender"]):
                data["tender_inviting_authority"] = auth
                continue

    # 8. Payment Instruments (offline payment)
    for tbl in soup.find_all("table"):
        t_text = clean_text(tbl.get_text())
        if "Payment Instruments" in t_text and "Instrument Type" in t_text:
            for r in tbl.find_all("tr"):
                cols = [clean_text(td.get_text()) for td in r.find_all(["td", "th"])]
                if len(cols) >= 2 and re.match(r"^\d+$", cols[0]):
                    data["payment_instruments"].append({
                        "S.No": cols[0],
                        "Instrument Type": cols[1]
                    })

    # 9. NIT Documents
    nit_tbl = soup.find("table", id="table")
    if nit_tbl:
        for r in nit_tbl.find_all("tr"):
            cols = r.find_all("td")
            if len(cols) >= 4 and re.match(r"^\d+$", clean_text(cols[0].get_text())):
                s_no = clean_text(cols[0].get_text())
                name_col = cols[1]
                name_link = name_col.find("a", id=re.compile(r"docDownoad", re.I)) or name_col.find("a")
                doc_name = clean_text(name_link.get_text() if name_link else name_col.get_text())
                href = name_link.get("href") if name_link and name_link.has_attr("href") else ""
                if href and not href.startswith("http") and base_url:
                    href = urllib.parse.urljoin(base_url, href)
                desc = clean_text(cols[2].get_text())
                size = clean_text(cols[3].get_text())
                data["nit_documents"].append({
                    "S.No": s_no,
                    "Document Name": doc_name,
                    "Description": desc,
                    "Size": size,
                    "URL": href
                })

    # 10. Work Item Documents & BOQ
    work_tbl = soup.find("table", id="workItemDocumenttable")
    if work_tbl:
        for r in work_tbl.find_all("tr"):
            cols = r.find_all("td")
            if len(cols) >= 5 and re.match(r"^\d+$", clean_text(cols[0].get_text())):
                s_no = clean_text(cols[0].get_text())
                doc_type = clean_text(cols[1].get_text())
                name_col = cols[2]
                doc_name = clean_text(name_col.get_text())
                doc_name = re.sub(r"Digital Signature.*", "", doc_name).strip()
                desc = clean_text(cols[3].get_text())
                size = clean_text(cols[4].get_text())
                data["work_item_documents"].append({
                    "S.No": s_no,
                    "Document Type": doc_type,
                    "Document Name": doc_name,
                    "Description": desc,
                    "Size": size
                })

    # 11. Zip Packet Download Link
    zip_link = soup.find("a", string=re.compile(r"Download as zip file", re.I)) or soup.find("a", id="DirectLink_1")
    if zip_link and zip_link.has_attr("href"):
        href = zip_link["href"]
        if href and not href.startswith("http") and base_url:
            href = urllib.parse.urljoin(base_url, href)
        data["zip_download_url"] = href

    # 12. Corrigenda / Amendments
    corr_tbl = soup.find("table", id="corrigendumtable") or soup.find("table", class_="corrigendum")
    if corr_tbl:
        for r in corr_tbl.find_all("tr"):
            cols = [clean_text(td.get_text()) for td in r.find_all(["td", "th"])]
            if len(cols) >= 3 and cols[0] and not cols[0].lower().startswith("corrigendum title"):
                data["corrigenda"].append({
                    "Corrigendum Title": cols[0],
                    "Published Date": cols[1] if len(cols) > 1 else "",
                    "Description": cols[2] if len(cols) > 2 else ""
                })

    return data
