@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
chcp 65001 >nul
where py >nul 2>nul || (echo Python is not installed. Install it from python.org first. & pause & exit /b 1)
echo [1/5] packages
py -m pip install -q -r requirements.txt pyinstaller || (echo FAILED: pip & pause & exit /b 1)
echo [2/5] test
py -m unittest > test_result.txt 2>&1 || (echo FAILED: see test_result.txt & pause & exit /b 1)
echo [3/5] Checkout
py -m PyInstaller --noconfirm --log-level WARN --onefile --windowed --icon checkout.ico --version-file version.txt --name Checkout app.py || (echo FAILED: build & pause & exit /b 1)
echo [4/5] tools
py -m PyInstaller --noconfirm --log-level WARN --onefile --console --icon checkout.ico --name ScanOnly scan_only.py
py -m PyInstaller --noconfirm --log-level WARN --onefile --console --icon checkout.ico --name CheckAI check_ai.py
echo [5/5] upload folder
py make_upload.py || (echo FAILED: upload & pause & exit /b 1)
echo.
echo DONE. The new files are in the "upload" folder.
start "" upload
pause
