import os
import shutil
import tempfile
from pathlib import Path
from typing import Optional, Callable
try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

def read_transient_pdf_text(pdf_path: str, max_pages: int = 5) -> str:
    """
    Extracts text from a local PDF using pypdf up to max_pages.
    """
    if PdfReader is None:
        return ""
    extracted_text = []
    try:
        reader = PdfReader(pdf_path)
        num_pages = min(len(reader.pages), max_pages)
        for page_idx in range(num_pages):
            page = reader.pages[page_idx]
            text = page.extract_text()
            if text:
                extracted_text.append(text)
    except Exception as e:
        pass
    return "\n".join(extracted_text)

def peek_and_discard_nit_document(
    page,
    doc_locator,
    solve_captcha_func: Optional[Callable] = None,
    log_callback: Optional[Callable[[str], None]] = None,
    max_pages: int = 4
) -> str:
    """
    Temporarily downloads a Notice Inviting Tender (NIT) document into a scratch
    tempfile directory, extracts its text using pypdf, and immediately cleans up
    the temporary file.
    Leaves ZERO permanent footprint on disk.
    """
    def log(msg):
        if log_callback:
            log_callback(msg)
        print(f"[TRANSIENT_READER] {msg}")

    temp_dir = tempfile.mkdtemp(prefix="transient_tender_")
    text_content = ""

    try:
        log("Temporarily downloading NIT document to peek text in-browser...")
        target_path = os.path.join(temp_dir, "temp_nit.pdf")

        try:
            with page.expect_download(timeout=12000) as download_info:
                doc_locator.click()
            download = download_info.value
            download.save_as(target_path)
        except Exception:
            # Handle possible DocDownCaptcha
            if "captcha" in page.content().lower() and solve_captcha_func:
                log("Solving transient document CAPTCHA...")
                if solve_captcha_func(page):
                    with page.expect_download(timeout=12000) as download_info:
                        doc_locator.click()
                    download = download_info.value
                    download.save_as(target_path)

        if os.path.exists(target_path) and os.path.getsize(target_path) > 0:
            file_size_kb = os.path.getsize(target_path) / 1024
            log(f"Reading temporary PDF ({file_size_kb:.1f} KB)...")
            text_content = read_transient_pdf_text(target_path, max_pages=max_pages)
            log(f"Extracted {len(text_content)} characters of text from temporary NIT document.")

    except Exception as e:
        log(f"Transient peek note: {e}")
    finally:
        # Immediately delete temporary folder and contents
        if os.path.exists(temp_dir):
            try:
                shutil.rmtree(temp_dir)
                log("Temporary document deleted immediately. Zero disk footprint preserved.")
            except Exception:
                pass

    return text_content
