@echo off
setlocal
cd /d "%~dp0"
where python.exe >nul 2>&1
if errorlevel 1 (
    py -3 goglibraryapp_updater.py
) else (
    python.exe goglibraryapp_updater.py
)
if errorlevel 1 (
    pause
    exit /b 1
)
