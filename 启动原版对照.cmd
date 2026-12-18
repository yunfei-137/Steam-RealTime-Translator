@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
".venv\Scripts\python.exe" control30.py
if errorlevel 1 (
  echo 原版准备失败。请检查 Git、本地版本历史和模型文件。
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" ".local\v30-control\main.py"
