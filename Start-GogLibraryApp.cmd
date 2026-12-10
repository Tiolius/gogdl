@echo off
where pythonw.exe >nul 2>&1
if not errorlevel 1 (
    start "" pythonw.exe "%~dp0goglibraryapp_window.py"
    exit /b
)
where pyw.exe >nul 2>&1
if not errorlevel 1 (
    start "" pyw.exe -3 "%~dp0goglibraryapp_window.py"
    exit /b
)
echo Python 3.11 or newer and Microsoft Edge WebView2 are required.
pause
