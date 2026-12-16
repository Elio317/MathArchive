@echo off
chcp 65001 >nul
cd /d "%~dp0"
py -3 -X utf8 "app\launcher.py" start
if errorlevel 1 (
  echo.
  echo 启动失败：请先安装 Python 3.11+（python.org）并勾选 Add to PATH。
  echo 详情请查看：app\runtime\startup.log
  pause
)
