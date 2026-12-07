@echo off
cd /d "%~dp0..\.."
echo ===================================================
echo   Starting Consint Opportunities Marketplace
echo ===================================================
echo.

IF EXIST "venv\Scripts\activate.bat" (
    call "venv\Scripts\activate.bat"
) ELSE IF EXIST "..\Tender\venv\Scripts\activate.bat" (
    call "..\Tender\venv\Scripts\activate.bat"
)

python -m streamlit run consint_app.py
pause
