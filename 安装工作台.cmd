@echo off
setlocal
cd /d "%~dp0"
echo.
echo ============================================================
echo  PPT Effects Workbench - first install, three-layer library
echo ============================================================
echo.
echo This will run install.ps1 with -UseLayers.
echo DSH, Microsoft PowerPoint and Python must already be installed.
echo If you already have a single-library workbench install, use install.ps1
echo manually instead of this launcher.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" -UseLayers
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo [ERROR] Install did not finish. Read the messages above and fix prerequisites.
) else (
  echo [OK] Files and configuration installed.
  echo Next: open DSH Plugin Manager, install or enable this local bundle,
  echo restart DSH, then run the verify launcher in this folder.
)
echo.
pause
exit /b %RC%
