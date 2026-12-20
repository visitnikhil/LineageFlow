@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"
python -m unittest discover -s tests -v || exit /b 1
python check_live.py
pause
