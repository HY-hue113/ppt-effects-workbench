@echo off
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0verify.ps1"
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo [ERROR] Verification found failures. Read the messages above.
) else (
  echo [OK] Verification passed.
)
echo.
pause
exit /b %RC%
