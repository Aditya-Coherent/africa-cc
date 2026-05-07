@echo off
cd /d "%~dp0"
echo Installing dependencies...
python -m pip install msal requests pywin32 --quiet --disable-pip-version-check
echo Starting CoherentConnect Desktop...
python app.py
pause
