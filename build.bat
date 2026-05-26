@echo off
cd /d "%~dp0"

echo ============================================
echo   Batch Image Resizer - Build Script
echo ============================================
echo.

echo [1/3] Installing PyInstaller...
pip install pyinstaller --break-system-packages
if errorlevel 1 (
    echo ERROR: Failed to install PyInstaller.
    pause
    exit /b 1
)

echo.
echo [2/3] Installing project dependencies...
pip install -r requirements.txt --break-system-packages
if errorlevel 1 (
    echo ERROR: Failed to install requirements.
    pause
    exit /b 1
)

echo.
echo [3/3] Building EXE with PyInstaller...
echo NOTE: First build may take 5-10 minutes (SciPy + NumPy).
echo.

pyinstaller --onedir --windowed --name BatchImageResizer --icon "batch-image-resizer 2.ico" --hidden-import tkinterdnd2 --hidden-import scipy.ndimage --hidden-import scipy._lib --hidden-import PIL._tkinter_finder --clean batch_resizer.py

if errorlevel 1 (
    echo.
    echo ERROR: PyInstaller build failed.
    pause
    exit /b 1
)

echo.
echo ============================================
echo   Done! Output: dist\BatchImageResizer\
echo.
echo   Next: open build_setup.iss in Inno Setup
echo   and press Ctrl+F9 to compile Setup.exe
echo ============================================
pause
