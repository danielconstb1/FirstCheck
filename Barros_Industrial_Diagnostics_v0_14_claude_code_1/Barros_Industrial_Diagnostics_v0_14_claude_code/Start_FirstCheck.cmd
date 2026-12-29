@echo off
cd /d "%~dp0"
py -3 diagnostics.py
if errorlevel 1 pause
