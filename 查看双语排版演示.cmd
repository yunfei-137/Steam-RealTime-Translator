@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
if not exist ".venv\Scripts\pythonw.exe" goto missing
if not exist "models\translate-en_zh-1_9.argosmodel" goto missing
".venv\Scripts\python.exe" -c "import tkinter,PIL,winrt.runtime,importlib.util as u; assert u.find_spec('ctranslate2') and u.find_spec('sentencepiece')" || goto missing
if /i "%~1"=="--check" goto check
start "" ".venv\Scripts\pythonw.exe" "demo_v23.py"
exit /b 0

:check
".venv\Scripts\python.exe" "demo_v23.py" --check
exit /b %ERRORLEVEL%

:missing
echo 需要先安装依赖。请双击同目录的安装脚本，完成后再启动。
pause
exit /b 1
