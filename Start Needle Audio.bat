@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 goto python_missing

py -3 -c "import sys; raise SystemExit(sys.version_info < (3, 9))" >nul 2>nul
if errorlevel 1 goto python_version_missing

if not exist ".venv\Scripts\python.exe" (
  echo Creating the app's private Python environment...
  py -3 -m venv ".venv"
  if errorlevel 1 goto setup_failed
)

set "PYTHON=.venv\Scripts\python.exe"
"%PYTHON%" -c "import yt_dlp" >nul 2>nul
if errorlevel 1 (
  echo Installing yt-dlp and its recommended extras...
  "%PYTHON%" -m pip install -U "yt-dlp[default]"
  if errorlevel 1 goto setup_failed
)

echo Starting Needle / Audio. Keep this window open while using the app.
"%PYTHON%" app.py
if errorlevel 1 goto app_failed
exit /b 0

:python_missing
echo Python 3.9 or newer is required. Install Python, then run this file again.
start "" "https://www.python.org/downloads/windows/"
pause
exit /b 1

:python_version_missing
echo Python 3.9 or newer was not found. Install or update Python, then run this file again.
start "" "https://www.python.org/downloads/windows/"
pause
exit /b 1

:setup_failed
echo Setup failed. Check your internet connection and try again.
pause
exit /b 1

:app_failed
echo The app stopped with an error. Read the message above before closing this window.
pause
exit /b 1