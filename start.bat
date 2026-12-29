@echo off
setlocal
cd /d "%~dp0"
title LeadTrack

rem --- first run: create virtual environment and install dependencies ---
if not exist ".venv\Scripts\python.exe" (
    echo Setting up LeadTrack for the first time...
    where python >nul 2>nul
    if errorlevel 1 (
        echo.
        echo Python 3.10 or newer is required. Install it from https://www.python.org/downloads/
        echo ^(tick "Add python.exe to PATH"^), then run this file again.
        pause
        exit /b 1
    )
    python -m venv .venv || (echo Could not create virtual environment. & pause & exit /b 1)
    ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt || (echo Dependency install failed. Check your internet connection. & pause & exit /b 1)
)

if "%PORT%"=="" set PORT=5000

rem --- open the browser shortly after the server starts ---
start "" /b cmd /c "ping -n 3 127.0.0.1 >nul & start http://127.0.0.1:%PORT%"

echo.
echo LeadTrack is starting at http://127.0.0.1:%PORT%
echo Close this window (or press Ctrl+C) to stop it.
echo.
".venv\Scripts\python.exe" app.py
pause
