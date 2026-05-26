@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo ============================================
echo   Batch Image Resizer
echo ============================================
echo.
echo Installing dependencies...
pip install -r requirements.txt --quiet --break-system-packages
echo.
echo Starting application...
python batch_resizer.py
echo.
pause
