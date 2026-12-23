@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
echo Fake data only. Do not touch the mouse or keyboard for about 1 minute.
py -m pip install -q pillow
py demo_video.py > video_result.txt 2>&1 && (echo DONE) || (echo FAILED)
type video_result.txt
pause
