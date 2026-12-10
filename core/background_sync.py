import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from config import EXPORTS_DIR, LOGS_DIR
from core.database import ConsIntDatabase
from core.matcher import ConsIntKeywordMatcher
from master_scraper import MasterScraper

WORKER_LOG_PATH = LOGS_DIR / "background_sync_worker.log"
SYNC_STATUS_PATH = LOGS_DIR / "sync_status.json"
AUTO_SYNC_COOLDOWN_SECONDS = int(os.getenv("AUTO_SYNC_COOLDOWN_SECONDS", "1800"))
AUTO_SYNC_LIMIT_PER_PORTAL = int(os.getenv("AUTO_SYNC_LIMIT_PER_PORTAL", "10"))
AUTO_SYNC_MAX_PAGES = int(os.getenv("AUTO_SYNC_MAX_PAGES", "3"))
_DEFAULT_WORKERS = "4" if os.name == "nt" else "1"
AUTO_SYNC_WORKERS = int(os.getenv("AUTO_SYNC_WORKERS", _DEFAULT_WORKERS))


def _read_status_file() -> Dict[str, Any]:
    if SYNC_STATUS_PATH.exists():
        try:
            with open(SYNC_STATUS_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    return {}


def _write_status_file(data: Dict[str, Any]):
    try:
        SYNC_STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = SYNC_STATUS_PATH.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp, SYNC_STATUS_PATH)
    except Exception:
        pass


class BackgroundSyncManager:
    """
    Process-wide non-blocking background sync orchestrator for all 53 Indian tender portals.
    Automatically triggers once on app startup (and when cooldown expires on rerun),
    fetches newly published tenders across all portals, deduplicates/upserts into SQLite,
    updates portal health audit, and saves a consolidated latest JSON for Master Hub.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._db_lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._thread: Optional[threading.Thread] = None
        self._startup_triggered = False
        self._status: Dict[str, Any] = {
            "running": False,
            "pid": os.getpid(),
            "current_portal": "",
            "completed": 0,
            "total": 0,
            "fetched": 0,
            "new_tenders": 0,
            "new_matches": 0,
            "passed_portals": 0,
            "failed_portals": 0,
            "started_at": "",
            "finished_at": "",
            "last_epoch": 0.0,
            "last_message": "Idle",
        }
        # Restore last finished timestamps if present on disk
        disk = _read_status_file()
        if disk and not self._is_other_pid_actively_syncing(disk):
            self._status["finished_at"] = disk.get("finished_at", "")
            self._status["last_epoch"] = float(disk.get("last_epoch", 0.0) or 0.0)
            self._status["new_tenders"] = int(disk.get("new_tenders", 0) or 0)
            self._status["new_matches"] = int(disk.get("new_matches", 0) or 0)
            self._status["fetched"] = int(disk.get("fetched", 0) or 0)
            self._status["last_message"] = disk.get("last_message", "Idle")

    def _is_pid_alive(self, pid: Any) -> bool:
        try:
            pid_int = int(pid)
            if pid_int <= 0:
                return False
            if os.name == "nt":
                import ctypes
                from ctypes import wintypes

                PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
                STILL_ACTIVE = 259
                kernel32 = ctypes.windll.kernel32
                handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid_int)
                if not handle:
                    return False
                try:
                    exit_code = wintypes.DWORD()
                    if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                        return exit_code.value == STILL_ACTIVE
                    return False
                finally:
                    kernel32.CloseHandle(handle)
            os.kill(pid_int, 0)
            return True
        except Exception:
            return False

    def _is_other_pid_actively_syncing(self, disk: Dict[str, Any]) -> bool:
        if not disk.get("running"):
            return False
        other_pid = disk.get("pid")
        if not other_pid:
            return False
        # Check heartbeat recency (stale if > 180s without update)
        heartbeat = float(disk.get("heartbeat_epoch", 0.0) or 0.0)
        if time.time() - heartbeat > 180:
            return False
        return self._is_pid_alive(other_pid)

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            local_proc_running = self._proc is not None and self._proc.poll() is None
        disk = _read_status_file()
        if disk:
            if disk.get("running"):
                if local_proc_running or self._is_other_pid_actively_syncing(disk):
                    return dict(disk)
                # Stale/dead worker process: clear running flag so UI never remains stuck
                disk["running"] = False
                disk["current_portal"] = ""
                if not disk.get("finished_at"):
                    disk["last_message"] = "Previous sync did not finish cleanly (check logs/background_sync_worker.log)."
                _write_status_file(disk)
                return dict(disk)
            return dict(disk)
        with self._lock:
            return dict(self._status)

    def _save_status(self):
        self._status["heartbeat_epoch"] = time.time()
        _write_status_file(dict(self._status))

    def maybe_auto_sync_on_start(self, limit_per_portal: int = AUTO_SYNC_LIMIT_PER_PORTAL) -> bool:
        """
        Triggers a non-blocking background sync in an isolated subprocess when cooldown has elapsed.
        """
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return False
            disk = _read_status_file()
            if self._is_other_pid_actively_syncing(disk):
                return False
            now = time.time()
            last_ep = float(disk.get("last_epoch", 0.0) or self._status.get("last_epoch", 0.0) or 0.0)
            self._startup_triggered = True
            if last_ep and (now - last_ep) < AUTO_SYNC_COOLDOWN_SECONDS:
                return False
            return self._start_thread_locked(limit_per_portal=limit_per_portal)

    def trigger_sync(self, force: bool = True, limit_per_portal: int = AUTO_SYNC_LIMIT_PER_PORTAL) -> bool:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return False
            disk = _read_status_file()
            if not force and self._is_other_pid_actively_syncing(disk):
                return False
            if self._is_other_pid_actively_syncing(disk):
                return False
            self._startup_triggered = True
            return self._start_thread_locked(limit_per_portal=limit_per_portal)

    def stop_sync(self) -> bool:
        """Stops an active background sync worker and resets status cleanly."""
        with self._lock:
            stopped = False
            disk = _read_status_file()
            pids = set()
            if self._proc is not None and self._proc.poll() is None:
                pids.add(self._proc.pid)
            if disk.get("running") and disk.get("pid"):
                try:
                    pids.add(int(disk["pid"]))
                except Exception:
                    pass

            for pid in pids:
                try:
                    if os.name == "nt":
                        subprocess.run(
                            ["taskkill", "/T", "/F", "/PID", str(pid)],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                    else:
                        os.kill(pid, 15)
                    stopped = True
                except Exception:
                    pass
            self._proc = None
            if disk:
                disk["running"] = False
                disk["current_portal"] = ""
                disk["last_message"] = "Sync stopped manually."
                _write_status_file(disk)
            self._status.update({"running": False, "current_portal": "", "last_message": "Sync stopped manually."})
            return stopped

    def _start_thread_locked(self, limit_per_portal: int) -> bool:
        creation_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        WORKER_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        try:
            # Cap worker log file at 5 MB so ephemeral cloud disks stay bounded
            if WORKER_LOG_PATH.exists() and WORKER_LOG_PATH.stat().st_size > 5 * 1024 * 1024:
                WORKER_LOG_PATH.write_text("", encoding="utf-8")
            with open(WORKER_LOG_PATH, "a", encoding="utf-8") as log_f:
                log_f.write(f"\n=== Worker start {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ===\n")
                log_f.flush()
                self._proc = subprocess.Popen(
                    [sys.executable, "-u", str(Path(__file__).resolve()), "--worker", str(limit_per_portal)],
                    cwd=str(BASE_DIR),
                    stdout=log_f,
                    stderr=log_f,
                    creationflags=creation_flags,
                )
        except Exception as e:
            self._proc = None
            self._status.update({
                "running": False,
                "current_portal": "",
                "last_message": f"Could not start sync worker: {str(e)[:120]}",
            })
            self._save_status()
            return False
        self._status.update({
            "running": True,
            "pid": self._proc.pid,
            "current_portal": "Initializing...",
            "completed": 0,
            "total": 53,
            "fetched": 0,
            "new_tenders": 0,
            "new_matches": 0,
            "passed_portals": 0,
            "failed_portals": 0,
            "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "last_message": "Starting isolated background sync across all portals...",
        })
        self._save_status()
        return True

    def _run_sync_worker(self, limit_per_portal: int):
        collected_latest: List[Dict[str, Any]] = []
        fatal_error = ""

        try:
            with self._lock:
                self._status["last_message"] = "Loading portal registry & keyword matcher..."
                self._save_status()

            ms = MasterScraper()
            matcher = ConsIntKeywordMatcher()
            db = ConsIntDatabase()
            all_portals = ms.registry.get_all()
            # Prioritize portals that passed on the most recent audit so fresh tenders land first
            latest_status: Dict[str, str] = {}
            try:
                with db.get_connection() as conn:
                    for r in conn.execute("SELECT portal_name, status FROM portal_scrape_audit ORDER BY id DESC").fetchall():
                        if r["portal_name"] not in latest_status:
                            latest_status[r["portal_name"]] = r["status"]
            except Exception:
                pass

            ordered_portals = sorted(
                all_portals,
                key=lambda p: (0 if latest_status.get(p["name"]) == "PASS" else 1, p["name"]),
            )
            total_portals = len(ordered_portals)

            with self._lock:
                self._status["total"] = total_portals
                self._save_status()

            # Track existing (portal_id, tender_id) to accurately count newly published tenders
            existing_keys = set()
            try:
                with db.get_connection() as conn:
                    for r in conn.execute("SELECT portal_id, tender_id FROM tenders").fetchall():
                        existing_keys.add((r["portal_id"], r["tender_id"]))
            except Exception:
                pass

            def _process_portal(portal: Dict[str, Any]):
                p_id = portal["id"]
                p_name = portal["name"]
                p_url = portal["url"]
                pattern = portal["pattern"]

                with self._lock:
                    self._status["current_portal"] = p_name
                    self._status["last_message"] = (
                        f"Scanning [{self._status['completed']}/{total_portals}] {p_name}..."
                    )
                    self._save_status()

                p_start = time.time()
                audit_status = "PASS"
                audit_err = ""
                portal_matches = 0
                tenders: List[Dict[str, Any]] = []
                new_tenders_cnt = 0
                new_matches_cnt = 0

                try:
                    tenders = ms.scrape_portal(
                        p_id,
                        limit=limit_per_portal,
                        max_pages=AUTO_SYNC_MAX_PAGES,
                        extract_deep=False,
                        download_docs=False,
                    )
                    if not tenders:
                        audit_err = "No active tenders listed at this time"

                    evaluated = []
                    for t in tenders:
                        tid = t.get("Tender ID") or t.get("Ref No") or t.get("Title")
                        if not tid:
                            continue
                        evaluation = matcher.evaluate_tender(t)
                        evaluated.append((tid, t, evaluation))

                    with self._db_lock:
                        for tid, t, evaluation in evaluated:
                            is_new = (p_id, tid) not in existing_keys
                            if is_new:
                                existing_keys.add((p_id, tid))
                                new_tenders_cnt += 1
                                if evaluation.get("is_matched"):
                                    new_matches_cnt += 1
                            if evaluation.get("is_matched"):
                                portal_matches += 1
                            db.upsert_tender(t, evaluation)
                            collected_latest.append(t)

                except Exception as e:
                    audit_status = "FAIL"
                    err_str = str(e).strip()
                    if "Timeout" in err_str or "timeout" in err_str:
                        audit_err = "Connection / Navigation Timeout (Server slow or blocked)"
                    elif "Failed to pass CAPTCHA" in err_str:
                        audit_err = "CAPTCHA resolution limit exceeded"
                    elif "ERR_NAME_NOT_RESOLVED" in err_str or "NameResolutionError" in err_str or "getaddrinfo failed" in err_str:
                        audit_err = "DNS Name Resolution Failed (Domain inactive)"
                    elif "ConnectionResetError" in err_str or "Connection reset" in err_str or "ERR_CONNECTION_RESET" in err_str or "ERR_CONNECTION_CLOSED" in err_str or "10054" in err_str:
                        audit_err = "Connection forcibly closed by remote host (IP / Cipher filter)"
                    elif "403" in err_str or "Forbidden" in err_str:
                        audit_err = "HTTP 403 Forbidden (WAF / Access Control Gate)"
                    else:
                        audit_err = err_str[:120]

                duration = round(time.time() - p_start, 1)
                with self._db_lock:
                    try:
                        with db.get_connection() as conn:
                            conn.cursor().execute("""
                            INSERT INTO portal_scrape_audit (
                                portal_id, portal_name, url, pattern, status, error_message,
                                tenders_extracted, matches_found, execution_seconds
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                            """, (p_id, p_name, p_url, pattern, audit_status, audit_err, len(tenders), portal_matches, duration))
                            conn.commit()
                    except Exception:
                        pass

                with self._lock:
                    self._status["completed"] += 1
                    self._status["fetched"] += len(tenders)
                    self._status["new_tenders"] += new_tenders_cnt
                    self._status["new_matches"] += new_matches_cnt
                    if audit_status == "PASS":
                        self._status["passed_portals"] += 1
                    else:
                        self._status["failed_portals"] += 1
                    self._status["current_portal"] = p_name
                    self._status["last_message"] = (
                        f"Synced [{self._status['completed']}/{total_portals}] ({p_name})"
                    )
                    self._save_status()

            workers = max(1, min(AUTO_SYNC_WORKERS, total_portals or 1))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(_process_portal, portal) for portal in ordered_portals]
                for fut in as_completed(futures):
                    try:
                        fut.result()
                    except Exception:
                        pass

            # Persist latest synced snapshot for Master Tenders Hub (app.py)
            if collected_latest:
                try:
                    latest_json = EXPORTS_DIR / "auto_sync_latest.json"
                    with open(latest_json, "w", encoding="utf-8") as f:
                        json.dump(collected_latest, f, indent=2, ensure_ascii=False)
                except Exception:
                    pass
        except Exception as e:
            fatal_error = str(e).strip()[:160]
            print(f"[BackgroundSync] Fatal error: {e}", file=sys.stderr, flush=True)
        finally:
            finished_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with self._lock:
                msg = (
                    f"Sync failed: {fatal_error}"
                    if fatal_error
                    else (
                        f"Synced {self._status['passed_portals']}/{self._status['total']} portals "
                        f"({self._status['fetched']} fetched, +{self._status['new_tenders']} new, "
                        f"+{self._status['new_matches']} matches)"
                    )
                )
                self._status.update({
                    "running": False,
                    "current_portal": "",
                    "finished_at": finished_str,
                    "last_epoch": time.time(),
                    "last_message": msg,
                })
                self._save_status()


_SYNC_MANAGER: Optional[BackgroundSyncManager] = None
_SYNC_SINGLETON_LOCK = threading.Lock()


def get_sync_manager() -> BackgroundSyncManager:
    global _SYNC_MANAGER
    with _SYNC_SINGLETON_LOCK:
        if _SYNC_MANAGER is None:
            _SYNC_MANAGER = BackgroundSyncManager()
        return _SYNC_MANAGER


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--worker":
        lim = int(sys.argv[2]) if len(sys.argv) >= 3 else AUTO_SYNC_LIMIT_PER_PORTAL
        mgr = BackgroundSyncManager()
        mgr._status.update({
            "running": True,
            "pid": os.getpid(),
            "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        mgr._run_sync_worker(limit_per_portal=lim)
