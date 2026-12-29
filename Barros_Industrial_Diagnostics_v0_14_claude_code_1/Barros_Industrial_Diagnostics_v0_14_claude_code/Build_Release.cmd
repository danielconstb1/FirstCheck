@echo off
cd /d "%~dp0"
py -3 -X utf8 release.py %*
pause
