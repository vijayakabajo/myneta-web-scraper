@echo off
rem Opens the MyNeta crawler. If it is already running, this only opens its page.
rem To stop the crawler, close this window or press Ctrl+C; progress is kept.
title MyNeta crawler - keep this window open
cd /d "%~dp0"
".venv\Scripts\python.exe" -m myneta ui
if errorlevel 1 pause
