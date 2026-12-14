@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
echo 正在准备映词。需要 Python 3.12 x64 和网络。
echo 将从 PyPI 安装项目依赖，从 Argos 下载约 71 MB 英中翻译模型。
set "PY=python"
python -c "import sys,tkinter,struct; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8" >nul 2>&1 || set "PY=py -3.12"
%PY% -c "import tkinter,struct; assert struct.calcsize('P')==8" || goto nopy
%PY% -m venv .venv || goto failed
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --only-binary=:all: --timeout 90 -r requirements.txt || goto failed
".venv\Scripts\python.exe" model_file.py || goto failed
echo 安装完成，可以双击「启动翻译.cmd」。
pause
exit /b 0

:nopy
echo 请先安装 64 位 Python 3.12，勾选 Python Launcher 和 Tcl/Tk。
:failed
echo 安装未完成，请根据上方提示检查网络或 Python 环境，再运行一次。
pause
exit /b 1
