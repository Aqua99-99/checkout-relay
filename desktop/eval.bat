@echo off
chcp 65001 >nul
cd /d "%~dp0"
py eval_ai.py
pause
