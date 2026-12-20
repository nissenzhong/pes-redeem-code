@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
set "PYW=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%PY%" goto noenv
if not "%~1"=="" goto cli
if not exist "%PYW%" goto noenv
set "PYTHONUTF8=1"
start "" "%PYW%" "%~dp0pes_redeem_gui.py"
exit /b 0
:cli
if "%~1"=="" set "PYTHONUTF8=1"
"%PY%" "%~dp0pes_redeem.py" "%*"
exit /b %ERRORLEVEL%
:noenv
echo 缺少运行环境 .venv，请先双击 setup.bat 安装，再运行 run.bat。
pause
exit /b 1
