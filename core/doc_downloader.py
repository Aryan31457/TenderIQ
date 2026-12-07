import os
import re
import time
import zipfile
from core.captcha import solve_captcha_with_ai

def sanitize_filename(name: str) -> str:
    """Sanitizes file or directory names to avoid invalid filesystem characters."""
    return re.sub(r'[\\/*?:"<>|]', "_", name).strip()

def download_tender_documents(detail_page, tender_id: str, parsed_details: dict, base_dir: str = "downloads", log_callback=None):
    """
    Downloads attached NIT and Work Item documents for a tender from its active detail page.
    Automatically handles and solves DocDownCaptcha with AI vision.

    Args:
        detail_page: Active Playwright Page object positioned on the tender detail page.
        tender_id (str): Unique Tender ID.
        parsed_details (dict): Structured dictionary from parse_tender_detail_page.
        base_dir (str): Root directory to save downloaded files.
        log_callback (callable, optional): Logger callback.

    Returns:
        dict: Summary containing download_directory, downloaded_files, and success status.
    """
    def log(msg):
        if log_callback:
            log_callback(msg)
        print(f"[DOC_DOWNLOAD] {msg}")

    safe_id = sanitize_filename(tender_id) or "tender_unknown"
    tender_dir = os.path.join(base_dir, safe_id)
    os.makedirs(tender_dir, exist_ok=True)

    result = {
        "success": True,
        "download_directory": os.path.abspath(tender_dir),
        "downloaded_files": [],
        "extracted_work_items": [],
        "errors": []
    }

    original_url = detail_page.url

    # Helper to handle DocDownCaptcha with retries
    def solve_and_submit_doc_captcha(max_attempts=3):
        for attempt in range(max_attempts):
            log(f"Solving Document Download CAPTCHA (Attempt {attempt + 1}/{max_attempts})...")
            try:
                detail_page.wait_for_selector(
                    "img#captchaImage, img[id*='captcha' i], img[src*='captcha']",
                    timeout=8000
                )
                code = solve_captcha_with_ai(detail_page, log_callback=log_callback)
                if not code:
                    raise ValueError("AI solver returned empty code.")

                captcha_input = detail_page.locator("input#captchaText, input[name='captchaText']").first
                captcha_input.fill(code)
                time.sleep(1)

                log(f"Submitting CAPTCHA code: '{code}'...")
                with detail_page.expect_download(timeout=15000) as dl_info:
                    detail_page.click("input#Submit, input[value='Submit']")
                
                download = dl_info.value
                log(f"Download triggered: {download.suggested_filename}")
                return download
            except Exception as e:
                log(f"CAPTCHA submit attempt {attempt + 1} did not trigger download: {e}")
                # Check if invalid captcha error message appeared
                content = detail_page.content()
                if "Invalid Captcha" in content:
                    log("Server indicated 'Invalid Captcha'. Refreshing code on form...")
                    try:
                        refresh_btn = detail_page.locator("button#captcha, input[value='Refresh']").first
                        if refresh_btn.count() > 0:
                            refresh_btn.click()
                            detail_page.wait_for_timeout(1000)
                    except Exception:
                        pass
                else:
                    detail_page.wait_for_timeout(1000)
        return None

    # 1. Download NIT Document
    nit_locator = detail_page.locator("a#docDownoad, a:has-text('.pdf')").first
    if nit_locator.count() > 0:
        try:
            log("Initiating NIT Document download...")
            nit_locator.click()
            detail_page.wait_for_timeout(2000)

            # Check if CAPTCHA form was presented
            if "DocDownCaptcha" in detail_page.url or detail_page.locator("input#captchaText").count() > 0:
                download = solve_and_submit_doc_captcha()
                if download:
                    doc_filename = download.suggested_filename or "NIT_Document.pdf"
                    save_path = os.path.join(tender_dir, doc_filename)
                    download.save_as(save_path)
                    result["downloaded_files"].append(save_path)
                    log(f"Successfully saved NIT document: {save_path} ({os.path.getsize(save_path)} bytes)")

                    # Update parsed_details nit_documents
                    for nit in parsed_details.get("nit_documents", []):
                        nit["local_path"] = save_path
            else:
                log("Direct download triggered without CAPTCHA.")

            # Return back to tender detail page if needed
            if detail_page.url != original_url:
                detail_page.goto(original_url, timeout=30000)
                detail_page.wait_for_timeout(1500)

        except Exception as e:
            err = f"Failed to download NIT document: {e}"
            log(err)
            result["errors"].append(err)
            try:
                detail_page.goto(original_url, timeout=30000)
                detail_page.wait_for_timeout(1000)
            except Exception:
                pass

    # 2. Download Work Items Zip packet
    zip_locator = detail_page.locator("a#DirectLink_8, a:has-text('Download as zip file')").first
    if zip_locator.count() > 0:
        try:
            log("Initiating Work Items Zip packet download...")
            zip_locator.click()
            detail_page.wait_for_timeout(2000)

            if "DocDownCaptcha" in detail_page.url or detail_page.locator("input#captchaText").count() > 0:
                download = solve_and_submit_doc_captcha()
                if download:
                    zip_filename = download.suggested_filename or f"{safe_id}_work_items.zip"
                    zip_save_path = os.path.join(tender_dir, zip_filename)
                    download.save_as(zip_save_path)
                    result["downloaded_files"].append(zip_save_path)
                    parsed_details["zip_local_path"] = zip_save_path
                    log(f"Successfully saved Work Items Zip: {zip_save_path} ({os.path.getsize(zip_save_path)} bytes)")

                    # Unzip work items into dedicated subfolder
                    work_items_dir = os.path.join(tender_dir, "work_items")
                    os.makedirs(work_items_dir, exist_ok=True)
                    if zipfile.is_zipfile(zip_save_path):
                        with zipfile.ZipFile(zip_save_path, "r") as zf:
                            zf.extractall(work_items_dir)
                            extracted = zf.namelist()
                            log(f"Extracted {len(extracted)} files from zip into {work_items_dir}: {extracted}")
                            result["extracted_work_items"] = [os.path.join(work_items_dir, f) for f in extracted]
                            parsed_details["extracted_work_items"] = result["extracted_work_items"]

            if detail_page.url != original_url:
                detail_page.goto(original_url, timeout=30000)
                detail_page.wait_for_timeout(1500)

        except Exception as e:
            err = f"Failed to download Work Items Zip: {e}"
            log(err)
            result["errors"].append(err)
            try:
                detail_page.goto(original_url, timeout=30000)
            except Exception:
                pass

    parsed_details["download_directory"] = result["download_directory"]
    parsed_details["downloaded_files"] = result["downloaded_files"]
    log(f"Completed document operations for Tender ID: {tender_id}. Total files stored: {len(result['downloaded_files'])}")
    return result
