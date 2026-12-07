@echo off
setlocal
cd /d "%~dp0"
title Consint Opportunities Marketplace

:: Identify Python environment
IF EXIST "..\Tender\venv\Scripts\python.exe" (
    set "PYTHON_EXE=..\Tender\venv\Scripts\python.exe"
    set "STREAMLIT_EXE=..\Tender\venv\Scripts\streamlit.exe"
) ELSE IF EXIST "venv\Scripts\python.exe" (
    set "PYTHON_EXE=venv\Scripts\python.exe"
    set "STREAMLIT_EXE=venv\Scripts\streamlit.exe"
) ELSE (
    set "PYTHON_EXE=python.exe"
    set "STREAMLIT_EXE=streamlit.exe"
)

:MENU
cls
echo ================================================================
echo        Consint Opportunities Marketplace - Control Center
echo ================================================================
echo.
echo   [1] Launch Streamlit Web UI (Port 8501)
echo   [2] Run Live Scraping & Audit across all 53 Portals
echo   [3] Run Daily Cron Ingestion Pipeline (Manual Trigger)
echo   [4] Run System Healthcheck & Diagnostics
echo   [5] Install / Upgrade Dependencies
echo   [6] Exit
echo.
echo ================================================================
set /p choice="Select an option [1-6]: "

if "%choice%"=="1" (
    cls
    echo Starting Streamlit Platform on http://localhost:8501 ...
    "%PYTHON_EXE%" -m streamlit run consint_app.py
    pause
    goto MENU
)

if "%choice%"=="2" (
    cls
    echo Running Comprehensive Live Audit across 53 Portals (2 tenders/portal)...
    "%PYTHON_EXE%" run_all_portals_audit.py 2
    echo.
    echo Audit completed! Press any key to return to menu...
    pause >nul
    goto MENU
)

if "%choice%"=="3" (
    cls
    echo Running Daily Cron Pipeline...
    "%PYTHON_EXE%" cron_daily_pipeline.py
    echo.
    echo Pipeline run complete! Press any key to return to menu...
    pause >nul
    goto MENU
)

if "%choice%"=="4" (
    cls
    echo Running System Diagnostics...
    "%PYTHON_EXE%" healthcheck.py
    echo.
    pause
    goto MENU
)

if "%choice%"=="5" (
    cls
    echo Installing / Updating Requirements...
    "%PYTHON_EXE%" -m pip install -r requirements.txt
    "%PYTHON_EXE%" -m playwright install chromium
    echo.
    echo Requirements setup complete!
    pause
    goto MENU
)

if "%choice%"=="6" (
    exit /b 0
)

echo Invalid choice. Please choose 1 to 6.
timeout /t 2 >nul
goto MENU
