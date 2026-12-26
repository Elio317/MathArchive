@echo off
chcp 65001 >nul
cd /d "%~dp0" || exit /b 2
if not exist "runtime\Python\python.exe" goto source
"runtime\Python\python.exe" -E -s -B -X utf8 local_update.py clear
goto finish
:source
python -B -X utf8 local_update.py clear
:finish
pause
