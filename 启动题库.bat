@echo off
chcp 65001 >nul
cd /d "%~dp0" || exit /b 2
python -B -X utf8 应用层/server.py --open
pause
