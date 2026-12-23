@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
chcp 65001 >nul
where py >nul 2>nul || (echo Python is not installed. & pause & exit /b 1)
echo [1/3] packages
py -m pip install -q -r requirements.txt pyinstaller || (echo FAILED: pip & pause & exit /b 1)
echo [2/3] test (about 30 seconds)
py -m unittest > test_result.txt 2>&1 || (echo FAILED: see test_result.txt & pause & exit /b 1)
echo [3/3] Checkout.exe (1-2 minutes)
py -m PyInstaller --noconfirm --log-level WARN --onefile --windowed --icon checkout.ico --version-file version.txt --name Checkout app.py || (echo FAILED: build & pause & exit /b 1)
copy /y dist\Checkout.exe ..\Checkout.exe >nul || (echo FAILED: close Checkout first & pause & exit /b 1)
echo.
echo DONE. Checkout.exe is in the folder above.
start "" ..
pause
