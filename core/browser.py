import os
import shutil
import subprocess
import sys
import threading

_INSTALL_LOCK = threading.Lock()


def _chromium_args() -> list[str]:
    if os.name == "nt":
        return []
    return ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"]


def _find_system_chromium() -> str | None:
    for candidate in ("chromium", "chromium-browser", "google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def launch_chromium_browser(playwright, headless: bool = True):
    """
    Launches headless Chromium cleanly across Windows, Docker, and Streamlit Community Cloud.
    Falls back to system Chromium (from packages.txt) or installs Playwright's browser on demand.
    """
    args = _chromium_args()
    try:
        return playwright.chromium.launch(headless=headless, args=args)
    except Exception as launch_err:
        err_msg = str(launch_err)
        if "Executable doesn't exist" not in err_msg and "browserType.launch" not in err_msg:
            raise

        # 1. Try system Chromium binary (installed via packages.txt on Streamlit Cloud)
        sys_chrome = _find_system_chromium()
        if sys_chrome:
            try:
                return playwright.chromium.launch(executable_path=sys_chrome, headless=headless, args=args)
            except Exception:
                pass

        # 2. Install Playwright Chromium once into user cache
        with _INSTALL_LOCK:
            subprocess.run(
                [sys.executable, "-m", "playwright", "install", "chromium"],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return playwright.chromium.launch(headless=headless, args=args)
