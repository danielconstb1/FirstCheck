@echo off
cd /d "%~dp0"
echo Building FirstCheck Web/iPhone data packages...
python app_export.py --web-zip "..\..\firstcheck-web-data.zip"
python app_export.py --web-zip "..\..\firstcheck-web-full.zip" --include-pdfs
pause
