@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
chcp 65001 >nul
where py >nul 2>nul || (echo Python is not installed. & pause & exit /b 1)
echo [1/3] packages
py -m pip install -q -r requirements.txt pillow || (echo FAILED: pip & pause & exit /b 1)
echo [2/3] test (about 1 minute)
py -m unittest > test_result.txt 2>&1 && (echo test OK) || (echo test FAILED - see test_result.txt)
echo [3/3] taking pictures with fake data. Do not touch the mouse for 10 seconds.
py ci_screens.py screens > screens_result.txt 2>&1 && (echo DONE. Pictures are in the screens folder.) || (echo FAILED: see screens_result.txt)
pause
