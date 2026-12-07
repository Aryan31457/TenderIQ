@echo off
cd /d "%~dp0"
echo [CRON] Starting ConsInt Daily Tender Ingestion: %date% %time% >> daily_cron.log

IF EXIST "..\Tender\venv\Scripts\activate.bat" (
    call "..\Tender\venv\Scripts\activate.bat"
) ELSE IF EXIST "venv\Scripts\activate.bat" (
    call "venv\Scripts\activate.bat"
)

python cron_daily_pipeline.py >> daily_cron.log 2>&1
echo [CRON] Completed: %date% %time% >> daily_cron.log
