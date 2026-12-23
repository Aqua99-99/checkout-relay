@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
py check_ai.py > check_result.txt 2>&1 <nul
type check_result.txt
pause
