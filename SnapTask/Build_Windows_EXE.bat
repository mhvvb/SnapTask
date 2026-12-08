@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run Start_SnapTask.bat once before building.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install "pyinstaller>=6,<7"
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --onedir --name SnapTask --icon "assets\snaptask.ico" --manifest "assets\windows_app.manifest" --add-data "assets;assets" app.py
if errorlevel 1 goto failed
echo Build complete: dist\SnapTask\SnapTask.exe
echo Keep the entire dist\SnapTask folder together.
echo Before deleting or moving the original folder, disable autostart in Settings.
pause
exit /b 0
:failed
echo Build failed. See the error above.
pause
exit /b 1
