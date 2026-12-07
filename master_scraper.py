import os
import json
import pandas as pd
from datetime import datetime
from typing import List, Dict, Any, Optional, Callable
from pathlib import Path

from core.registry import PortalRegistry
from core.models import flatten_tender
from adapters.base import BaseAdapter
from adapters.gepnic import GePNICAdapter
from adapters.kppp import KPPPAdapter
from adapters.gem import GeMAdapter
from adapters.psu import PSUCustomAdapter
from adapters.nextenders import NextendersAdapter
from config import EXPORTS_DIR

class MasterScraper:
    """
    Central Orchestrator for scraping across all 53 Indian Government and PSU tender portals.
    Routes each portal to its pattern adapter, runs extraction, aggregates dossiers,
    and exports timestamped reports.
    """
    def __init__(self, excel_path: Optional[str] = None):
        self.registry = PortalRegistry(excel_path) if excel_path else PortalRegistry()

    def get_adapter(self, portal_info: Dict[str, Any]) -> BaseAdapter:
        """Instantiates the specialized adapter matching the portal's architectural pattern."""
        pattern = portal_info.get("pattern")
        if pattern == "NIC_GePNIC":
            return GePNICAdapter(portal_info)
        elif pattern == "Karnataka_KPPP":
            return KPPPAdapter(portal_info)
        elif pattern == "GeM_Marketplace":
            return GeMAdapter(portal_info)
        elif pattern == "Nextenders_C1_Vayamtech":
            return NextendersAdapter(portal_info)
        elif pattern == "Railways_IREPS":
            return PSUCustomAdapter(portal_info)
        else:
            return PSUCustomAdapter(portal_info)

    def scrape_portal(
        self,
        portal_id: str,
        limit: int = 10,
        max_pages: int = 0,
        extract_deep: bool = False,
        download_docs: bool = False,
        suppress_irrelevant: Optional[bool] = None,
        log_callback: Optional[Callable[[str], None]] = None
    ) -> List[Dict[str, Any]]:
        """Scrapes a single portal by its unique identifier."""
        portal_info = self.registry.get_by_id(portal_id)
        if not portal_info:
            # Try searching by name or substring
            matches = self.registry.search(portal_id)
            if matches:
                portal_info = matches[0]
            else:
                raise ValueError(f"Portal '{portal_id}' not found in registry.")

        adapter = self.get_adapter(portal_info)
        return adapter.scrape(
            limit=limit,
            max_pages=max_pages,
            extract_deep=extract_deep,
            download_docs=download_docs,
            suppress_irrelevant=suppress_irrelevant,
            log_callback=log_callback
        )

    def scrape_pattern(
        self,
        pattern_name: str,
        max_portals: int = 3,
        limit_per_portal: int = 10,
        extract_deep: bool = False,
        log_callback: Optional[Callable[[str], None]] = None
    ) -> List[Dict[str, Any]]:
        """Batch scrapes all portals belonging to a specific architectural pattern."""
        portals = self.registry.get_by_pattern(pattern_name)
        if not portals:
            raise ValueError(f"No portals found under pattern: '{pattern_name}'")

        selected = portals[:max_portals]
        all_results = []

        if log_callback:
            log_callback(f"Starting batch run for pattern '{pattern_name}' on {len(selected)} portals...")

        for idx, p in enumerate(selected, 1):
            if log_callback:
                log_callback(f"=== Portal [{idx}/{len(selected)}]: {p['name']} ({p['id']}) ===")
            try:
                results = self.scrape_portal(
                    p["id"],
                    limit=limit_per_portal,
                    extract_deep=extract_deep,
                    log_callback=log_callback
                )
                all_results.extend(results)
            except Exception as e:
                if log_callback:
                    log_callback(f"Error scraping {p['name']}: {e}")

        return all_results

    def export_results(
        self,
        results: List[Dict[str, Any]],
        prefix: str = "tenders"
    ) -> Dict[str, str]:
        """
        Exports extracted tenders into CSV, Excel, and JSON formats in the exports directory.
        """
        if not results:
            return {}

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        base_name = f"{prefix}_{timestamp}"

        csv_path = EXPORTS_DIR / f"{base_name}.csv"
        xlsx_path = EXPORTS_DIR / f"{base_name}.xlsx"
        json_path = EXPORTS_DIR / f"{base_name}.json"

        # 1. JSON export (preserves full nested specification hierarchies)
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2, ensure_ascii=False)

        # 2. Tabular flatten for CSV and Excel
        flattened = [flatten_tender(r) for r in results]
        df = pd.DataFrame(flattened)

        df.to_csv(csv_path, index=False, encoding="utf-8-sig")
        df.to_excel(xlsx_path, index=False, engine="openpyxl")

        return {
            "csv": str(csv_path),
            "xlsx": str(xlsx_path),
            "json": str(json_path)
        }

if __name__ == "__main__":
    ms = MasterScraper()
    print("MasterScraper initialized.")
    patterns = ms.registry.list_patterns()
    print("Patterns available:", patterns)
