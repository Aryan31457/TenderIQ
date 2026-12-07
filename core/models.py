import re
from typing import Dict, Any, List

def clean_text(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"&nbsp;?", " ", text)
    text = re.sub(r"[\r\n\t]+", " ", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip()

def flatten_tender(tender: Dict[str, Any]) -> Dict[str, Any]:
    """
    Flattens a tender dictionary (including nested specs like basic_details,
    covers, payment_instruments, fee_details, emd_fee_details, work_item_details,
    critical_dates, nit_documents, work_item_documents, authority, and downloads)
    into a comprehensive single-level row suitable for tabular display and Excel/CSV export.
    """
    flat = {
        "Source Portal": tender.get("source_portal", ""),
        "Source Pattern": tender.get("source_pattern", ""),
        "Portal ID": tender.get("portal_id", ""),
        "S.No": tender.get("S.No", ""),
        "Tender ID": tender.get("Tender ID", ""),
        "Ref No": tender.get("Ref No", ""),
        "Title": tender.get("Title", ""),
        "Organisation Chain": tender.get("Organisation Chain", ""),
        "Tender Value (INR)": tender.get("Tender Value (INR)", ""),
        "Published Date": tender.get("Published Date", ""),
        "Closing Date": tender.get("Closing Date", ""),
        "Opening Date": tender.get("Opening Date", ""),
        "Link": tender.get("Link", ""),
    }

    # 1. Basic details
    for k, v in tender.get("basic_details", {}).items():
        flat[f"Basic_{k}"] = v

    # 2. Payment instruments
    instruments = tender.get("payment_instruments", [])
    if instruments:
        flat["Payment_Instruments"] = "; ".join([inst.get("Instrument Type", "") for inst in instruments if isinstance(inst, dict)])

    # 3. Covers Information
    covers = tender.get("covers", [])
    if covers:
        flat["Covers_Count"] = len(covers)
        flat["Covers_Summary"] = " | ".join([
            f"Cover {c.get('Cover No')}: {c.get('Cover Type')} ({c.get('Document Type')}) - {c.get('Description')}"
            for c in covers if isinstance(c, dict)
        ])

    # 4. Fee details
    for k, v in tender.get("fee_details", {}).items():
        flat[f"Fee_{k}"] = v

    # 5. EMD details
    for k, v in tender.get("emd_fee_details", {}).items():
        flat[f"EMD_{k}"] = v

    # 6. Work item details
    for k, v in tender.get("work_item_details", {}).items():
        flat[f"Work_{k}"] = v

    # 7. Critical dates
    for k, v in tender.get("critical_dates", {}).items():
        flat[f"Date_{k}"] = v

    # 8. Tender Inviting Authority
    for k, v in tender.get("tender_inviting_authority", {}).items():
        flat[f"Authority_{k}"] = v

    # 9. NIT Documents
    nit_docs = tender.get("nit_documents", [])
    if nit_docs:
        flat["NIT_Documents_Count"] = len(nit_docs)
        flat["NIT_Document_Names"] = "; ".join([d.get("Document Name", "") for d in nit_docs if isinstance(d, dict)])

    # 10. Work Item Documents
    work_docs = tender.get("work_item_documents", [])
    if work_docs:
        flat["Work_Documents_Count"] = len(work_docs)
        flat["Work_Document_Names"] = "; ".join([d.get("Document Name", "") for d in work_docs if isinstance(d, dict)])

    # 11. Attached Downloads info
    downloads = tender.get("downloads", {})
    if downloads:
        flat["Downloads_Folder"] = downloads.get("download_directory", "")
        flat["Downloaded_Files_Count"] = len(downloads.get("downloaded_files", []))
        flat["Extracted_Work_Items_Count"] = len(downloads.get("extracted_work_items", []))

    return flat
