@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"
if errorlevel 1 goto startup_failed

set "PORTAL_URL=http://127.0.0.1:8000/"
set "STARTUP_ATTEMPTS=0"
set "PORTAL_SERVER_STARTED=0"
title LineageFlow

echo ==================================================
echo        LineageFlow
echo ==================================================
echo Portal URL: %PORTAL_URL%
echo Status: Checking Python and the portal endpoint...
echo.

python --version >nul 2>&1
if errorlevel 1 goto python_missing

python -c "import socket,sys; s=socket.socket(); s.settimeout(1); sys.exit(0 if s.connect_ex(('127.0.0.1',8000))==0 else 1)" >nul 2>&1
if not errorlevel 1 goto port_in_use

echo Status: Starting Waitress server...
start "LineageFlow - Waitress" python app.py
set "PORTAL_SERVER_STARTED=1"

:wait_for_portal
python -c "import sys,urllib.request; opener=urllib.request.build_opener(urllib.request.ProxyHandler({})); response=opener.open('%PORTAL_URL%',timeout=2); sys.exit(0 if response.status==200 else 1)" >nul 2>&1
if not errorlevel 1 goto portal_ready
set /a STARTUP_ATTEMPTS+=1
if %STARTUP_ATTEMPTS% GEQ 60 goto startup_timeout
timeout /t 1 /nobreak >nul
goto wait_for_portal

:portal_ready
echo Status: Portal is responding.
echo Portal URL: %PORTAL_URL%
echo Status: Opening the default browser...
start "" "%PORTAL_URL%"
if errorlevel 1 echo Status: Automatic browser launch failed. Open the URL above manually.
echo.
if "%PORTAL_SERVER_STARTED%"=="1" echo Waitress is running in its own CMD window. Close that window or press Ctrl+C there to stop the portal.
if "%PORTAL_SERVER_STARTED%"=="0" echo A portal was already responding, so another Waitress process was not started.
pause
exit /b 0

:port_in_use
echo Status: Port 8000 is already in use. The new portal was not started.
echo Stop the existing portal with Ctrl+C in its server window.
echo To identify the listening process, run: netstat -ano ^| findstr :8000
echo Then run start.bat again. No process was terminated automatically.
pause
exit /b 1

:python_missing
echo Status: Failed - Python was not found on PATH.
echo Install or activate the project's Python environment, then run start.bat again.
pause
exit /b 1

:startup_timeout
echo Status: Failed - the portal did not respond within 60 seconds.
echo Portal URL: %PORTAL_URL%
echo Check the Waitress startup output and storage settings, then try again.
pause
exit /b 1

:startup_failed
echo Status: Failed - could not change to the project folder.
pause
exit /b 1
