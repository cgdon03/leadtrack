@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" python -m venv .venv
".venv\Scripts\python.exe" -m pip install --quiet -r requirements-dev.txt
".venv\Scripts\python.exe" -m pytest -q
pause
