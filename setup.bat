@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
where py >nul 2>nul
if not errorlevel 1 (
  py -3 -m venv .venv
) else (
  where python >nul 2>nul
  if errorlevel 1 goto nopy
  python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" goto fail
:install
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --no-cache-dir -r requirements.txt
if errorlevel 1 goto fail
echo Dependencies installed. Now run run.bat
pause
exit /b 0
:nopy
echo Python 3 was not found on PATH. Install Python 3.12 first: https://www.python.org/downloads/
pause
exit /b 1
:fail
echo Setup failed. Check the network and the Python installation, then retry.
pause
exit /b 1