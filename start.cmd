@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
set "resultCode=%errorlevel%"
if not "%resultCode%"=="0" (
    echo.
    echo Startup stopped. See the message above.
    pause
)
exit /b %resultCode%
