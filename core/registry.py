import os
import re
import json
import pandas as pd
from pathlib import Path
from typing import List, Dict, Optional

try:
    from config import EXCEL_PATH
except ImportError:
    _bundled = Path(__file__).resolve().parent.parent / "master" / "India_Tender_Portals.xlsx"
    EXCEL_PATH = str(_bundled if _bundled.exists() else Path(__file__).resolve().parents[2] / "Master" / "India_Tender_Portals.xlsx")

# Known GePNIC hostnames
GEPNIC_HOSTS = [
    'etenders.gov.in', 'defproc.gov.in', 'coalindiatenders.nic.in', 'iocletenders.nic.in',
    'eprocurentpc.nic.in', 'eprocurebhel.co.in', 'eprocurebel.co.in', 'arunachaltenders.gov.in',
    'assamtenders.gov.in', 'eprocure.goa.gov.in', 'etenders.hry.nic.in', 'hptenders.gov.in',
    'jharkhandtenders.gov.in', 'etenders.kerala.gov.in', 'mptenders.gov.in', 'mahatenders.gov.in',
    'meghalayatenders.gov.in', 'mizoramtenders.gov.in', 'nagalandtenders.gov.in', 'tendersodisha.gov.in',
    'eproc.punjab.gov.in', 'eproc.rajasthan.gov.in', 'sikkimtender.gov.in', 'tntenders.gov.in',
    'tripuratenders.gov.in', 'etender.up.nic.in', 'uktenders.gov.in', 'wbtenders.gov.in',
    'etenders.chd.nic.in', 'ddtenders.gov.in', 'govtprocurement.delhi.gov.in', 'jktenders.gov.in',
    'tenders.ladakh.gov.in', 'tendersutl.gov.in', 'pudutenders.gov.in', 'manipurtenders.gov.in',
    'eprocure.andaman.gov.in', 'eprocure.andamannicobar.gov.in'
]

# Moved/retired domains mapped to their active official URLs
PORTAL_URL_ALIASES = {
    "eprocure.andaman.gov.in": "https://eprocure.andamannicobar.gov.in",
    "www.nprocure.com": "https://tender.nprocure.com",
    "nprocure.com": "https://tender.nprocure.com",
    "etender.ongc.co.in": "https://tenders.ongc.co.in",
}

def normalize_portal_url(url: str) -> str:
    """Rewrites known retired/broken portal domains to their active official hosts."""
    u = (url or "").strip()
    u_lower = u.lower()
    for old_host, new_origin in PORTAL_URL_ALIASES.items():
        if f"://{old_host}" in u_lower:
            return new_origin
    return u

class PortalRegistry:
    """
    Loads, catalogs, and provides lookup for all tender portals from the master Excel sheet.
    """
    def __init__(self, excel_path: str = EXCEL_PATH):
        self.excel_path = excel_path
        self._portals: List[Dict] = []
        self._portals_by_id: Dict[str, Dict] = {}
        self.load_portals()

    def _slugify(self, text: str) -> str:
        text = re.sub(r"[^\w\s-]", "", text).strip().lower()
        return re.sub(r"[-\s]+", "_", text)

    def _detect_pattern(self, url: str, name: str, remarks: str) -> str:
        u_lower = url.lower()
        for gh in GEPNIC_HOSTS:
            if gh in u_lower:
                return "NIC_GePNIC"
        if "kppp.karnataka" in u_lower:
            return "Karnataka_KPPP"
        if "gem.gov.in" in u_lower:
            return "GeM_Marketplace"
        if "ireps.gov.in" in u_lower:
            return "Railways_IREPS"
        if any(x in u_lower for x in ["apeprocurement", "telangana", "eproc2.bihar", "nprocure", "cgstate"]):
            return "Nextenders_C1_Vayamtech"
        return "PSU_Custom"

    def _get_active_tenders_url(self, base_url: str, pattern: str) -> str:
        clean_base = normalize_portal_url(base_url).rstrip("/")
        if pattern == "NIC_GePNIC":
            if "/nicgep/app" in clean_base or "/eprocure/app" in clean_base:
                if "page=" in clean_base:
                    return clean_base
                return f"{clean_base}?page=FrontEndLatestActiveTenders&service=page"
            if "etenders.gov.in" in clean_base:
                return f"{clean_base}/eprocure/app?page=FrontEndLatestActiveTenders&service=page"
            return f"{clean_base}/nicgep/app?page=FrontEndLatestActiveTenders&service=page"
        elif pattern == "Karnataka_KPPP":
            return "https://kppp.karnataka.gov.in/#/portal/searchTender/live"
        elif pattern == "GeM_Marketplace":
            return "https://bidplus.gem.gov.in/all-bids"
        elif pattern == "Railways_IREPS":
            if "/eps/" in clean_base:
                return clean_base
            return f"{clean_base}/eps/viewSearchActiveTenders.do"
        elif "apeprocurement" in clean_base:
            return "https://tender.apeprocurement.gov.in/login.html"
        elif "telangana" in clean_base:
            return "https://tender.telangana.gov.in/login.html"
        elif "eproc2.bihar" in clean_base:
            return "https://eproc2.bihar.gov.in/EPSV2Web/openarea/tenderListingPage.action"
        elif "nprocure" in clean_base:
            return "https://tender.nprocure.com"
        elif "cgstate" in clean_base:
            return "https://eproc.cgstate.gov.in/CHEPS/security/getSignInAction.do"
        elif "sailtenders" in clean_base:
            return "https://sailtenders.co.in/Home/AdvancedSearch"
        elif "mstcecommerce" in clean_base:
            return "https://www.mstcecommerce.com/eprochome/running_events.jsp"
        elif "ongc" in clean_base:
            return "https://tenders.ongc.co.in/"
        elif "nhpc" in clean_base:
            if "welcome/tender" in clean_base:
                return clean_base
            return f"{clean_base}/welcome/tender"
        elif "isro" in clean_base:
            if "home.html" in clean_base:
                return clean_base
            return f"{clean_base}/home.html"
        elif "gail" in clean_base:
            return "https://gailtenders.in/tender_report.asp"
        return clean_base

    def get_search_page_url(self, base_url: str, pattern: str = "") -> str:
        """Returns the permanent, non-expiring public search page endpoint for any portal."""
        clean_base = normalize_portal_url(base_url).rstrip("/")
        if not pattern:
            pattern = self._detect_pattern(clean_base, "", "")

        if pattern == "NIC_GePNIC":
            if "/nicgep/" in clean_base:
                root = clean_base.split("/nicgep/")[0]
            elif "/eprocure/" in clean_base:
                root = clean_base.split("/eprocure/")[0]
            else:
                root = clean_base
            if "etenders.gov.in" in root:
                return f"{root}/eprocure/app?page=FrontEndAdvancedSearch&service=page"
            return f"{root}/nicgep/app?page=FrontEndAdvancedSearch&service=page"
        elif pattern == "Karnataka_KPPP":
            return "https://kppp.karnataka.gov.in/#/portal/searchTender/live"
        elif pattern == "GeM_Marketplace":
            return "https://bidplus.gem.gov.in/all-bids"
        elif pattern == "Railways_IREPS":
            return "https://www.ireps.gov.in/eps/viewSearchActiveTenders.do"
        elif "nprocure" in clean_base.lower():
            return "https://tender.nprocure.com/"
        elif "isro" in clean_base.lower():
            return "https://eproc.isro.gov.in/home.html"
        elif "bsnl" in clean_base.lower():
            return "https://tender.bsnl.co.in/bsnltenders/bsnltender/tender_live_view_main.jsp"
        elif "powergrid" in clean_base.lower():
            return "https://etender.powergrid.in"
        elif "ongc" in clean_base.lower():
            return "https://tenders.ongc.co.in/"
        elif "nhpc" in clean_base.lower():
            return "https://www.nhpcindia.com/welcome/tender"
        elif "gail" in clean_base.lower():
            return "https://gailtenders.in/general_url.asp?val=4&inb=1"
        return clean_base

    def load_portals(self):
        """Reads Excel file across sheets and catalogs all portals."""
        if not os.path.exists(self.excel_path):
            raise FileNotFoundError(f"Excel file not found at: {self.excel_path}")

        xls = pd.ExcelFile(self.excel_path)
        seen_urls = set()
        self._portals = []
        self._portals_by_id = {}

        for sheet in xls.sheet_names:
            df = pd.read_excel(xls, sheet_name=sheet)
            cols = [str(c).strip() for c in df.columns]

            url_col = next((c for c in cols if c.lower() == "url"), None) or next((c for c in cols if any(k in c.lower() for k in ["website", "link", "portal link"])), None)
            name_col = next((c for c in cols if any(k in c.lower() for k in ["name", "organisation", "organization", "state", "entity", "psu"])), None)
            type_col = next((c for c in cols if "type" in c.lower() or "category" in c.lower()), None)
            remarks_col = next((c for c in cols if "remark" in c.lower() or "note" in c.lower()), None)

            if not url_col:
                # Handle headerless sheets (like 'other')
                df_nh = pd.read_excel(xls, sheet_name=sheet, header=None)
                url_idx = None
                for col_idx in df_nh.columns:
                    sample = df_nh[col_idx].dropna().astype(str)
                    if sample.str.startswith("http").any():
                        url_idx = col_idx
                        break

                if url_idx is not None:
                    for _, row in df_nh.iterrows():
                        u = str(row[url_idx]).strip()
                        if not u or not u.startswith("http"):
                            continue
                        name = str(row[url_idx - 1]).strip() if url_idx > 0 and pd.notna(row[url_idx - 1]) else sheet
                        p_type = str(row[url_idx + 1]).strip() if len(row) > url_idx + 1 and pd.notna(row[url_idx + 1]) else sheet
                        remarks = str(row[url_idx + 2]).strip() if len(row) > url_idx + 2 and pd.notna(row[url_idx + 2]) else ""
                        self._add_entry(name, u, p_type, remarks, sheet, seen_urls)
                continue

            for _, row in df.iterrows():
                u = str(row[url_col]).strip()
                if not u or u.lower() in ["nan", "none", "-"] or not u.startswith("http"):
                    continue

                name = str(row[name_col]).strip() if name_col and pd.notna(row[name_col]) else "Unknown Entity"
                p_type = str(row[type_col]).strip() if type_col and pd.notna(row[type_col]) else sheet
                remarks = str(row[remarks_col]).strip() if remarks_col and pd.notna(row[remarks_col]) else ""

                if "http" in u:
                    self._add_entry(name, u, p_type, remarks, sheet, seen_urls)

    def _add_entry(self, name: str, url: str, p_type: str, remarks: str, sheet: str, seen_urls: set):
        url = normalize_portal_url(url)
        clean_url = url.rstrip("/")
        if clean_url in seen_urls:
            return
        seen_urls.add(clean_url)

        pattern = self._detect_pattern(url, name, remarks)
        active_url = self._get_active_tenders_url(url, pattern)
        search_url = self.get_search_page_url(url, pattern)

        # Generate unique slug ID
        base_slug = f"{self._slugify(p_type)}_{self._slugify(name)}"
        portal_id = base_slug
        counter = 2
        while portal_id in self._portals_by_id:
            portal_id = f"{base_slug}_{counter}"
            counter += 1

        entry = {
            "id": portal_id,
            "name": name,
            "url": url,
            "active_url": active_url,
            "search_url": search_url,
            "type": p_type,
            "pattern": pattern,
            "remarks": remarks,
            "source_sheet": sheet
        }

        self._portals.append(entry)
        self._portals_by_id[portal_id] = entry

    def get_all(self) -> List[Dict]:
        return self._portals

    def get_by_id(self, portal_id: str) -> Optional[Dict]:
        return self._portals_by_id.get(portal_id)

    def get_by_pattern(self, pattern: str) -> List[Dict]:
        return [p for p in self._portals if p["pattern"] == pattern]

    def list_patterns(self) -> Dict[str, int]:
        counts = {}
        for p in self._portals:
            counts[p["pattern"]] = counts.get(p["pattern"], 0) + 1
        return counts

    def search(self, query: str) -> List[Dict]:
        q = query.lower().strip()
        tokens = [t for t in re.split(r"[_\s-]+", q) if t]
        matches = []
        for p in self._portals:
            target = f"{p['name']} {p['id']} {p['url']} {p['remarks']} {p['type']}".lower()
            if all(t in target for t in tokens):
                matches.append(p)
        return matches
