@echo off
cd /d "%~dp0..\.."
echo ===================================================
echo   Starting India Tender Portals Master Scraper Hub
echo ===================================================
echo.

IF EXIST "venv\Scripts\activate.bat" (
    call "venv\Scripts\activate.bat"
) ELSE IF EXIST "..\Tender\venv\Scripts\activate.bat" (
    call "..\Tender\venv\Scripts\activate.bat"
)

python -m streamlit run app.py
pause
