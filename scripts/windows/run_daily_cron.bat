@echo off
cd /d "%~dp0..\.."
if not exist "logs" mkdir "logs"

set "LIMIT=%~1"
if "%LIMIT%"=="" set "LIMIT=10"

echo [CRON] Starting ConsInt Daily Cloud Sync (all 53 portals, limit=%LIMIT%): %date% %time% >> logs\daily_cron.log

IF EXIST "venv\Scripts\python.exe" (
    "venv\Scripts\python.exe" core\background_sync.py --worker %LIMIT% >> logs\daily_cron.log 2>&1
) ELSE IF EXIST "..\Tender\venv\Scripts\python.exe" (
    "..\Tender\venv\Scripts\python.exe" core\background_sync.py --worker %LIMIT% >> logs\daily_cron.log 2>&1
) ELSE (
    python core\background_sync.py --worker %LIMIT% >> logs\daily_cron.log 2>&1
)

echo [CRON] Completed (exit=%errorlevel%): %date% %time% >> logs\daily_cron.log
