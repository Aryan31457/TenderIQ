from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional, Callable

class BaseAdapter(ABC):
    """
    Abstract Base Class for all portal adapters.
    Each adapter handles portal-specific navigation, authentication/CAPTCHA,
    table scraping, and detail extraction.
    """
    def __init__(self, portal_info: Dict[str, Any]):
        self.portal_info = portal_info
        self.portal_id = portal_info.get("id", "")
        self.portal_name = portal_info.get("name", "")
        self.base_url = portal_info.get("url", "")
        self.active_url = portal_info.get("active_url", "")
        self.pattern = portal_info.get("pattern", "")

    @abstractmethod
    def scrape(
        self,
        limit: Optional[int] = None,
        max_pages: Optional[int] = None,
        extract_deep: bool = False,
        download_docs: bool = False,
        suppress_irrelevant: Optional[bool] = None,
        log_callback: Optional[Callable[[str], None]] = None,
        **kwargs
    ) -> List[Dict[str, Any]]:
        """
        Executes the scraping pipeline for this portal.
        Returns a list of standardized tender records.
        """
        pass

    def log(self, msg: str, log_callback: Optional[Callable[[str], None]] = None):
        formatted = f"[{self.portal_name}] {msg}"
        if log_callback:
            log_callback(formatted)
        print(formatted)
