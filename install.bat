@echo off
cd /d "%~dp0"
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
pause
