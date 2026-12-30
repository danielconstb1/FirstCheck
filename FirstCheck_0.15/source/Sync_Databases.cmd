@echo off
cd /d "%~dp0"
python sync_databases.py %*
pause
