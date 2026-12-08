@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (
    py -3 launch.py
    goto finish
)
where python >nul 2>nul
if not errorlevel 1 (
    python launch.py
    goto finish
)
echo Python was not found.
echo Please install Python 3.11 or newer from https://www.python.org/downloads/windows/
echo Then run this file again. Select "Add Python to PATH" during installation.
pause
exit /b 1
:finish
if errorlevel 1 pause
