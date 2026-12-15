@echo off
setlocal
set "NODE=%DSH_DESKTOP_NODE_EXECUTABLE%"
if not defined NODE set "NODE=%USERPROFILE%\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe"
if not exist "%NODE%" set "NODE=node"
set ELECTRON_RUN_AS_NODE=1
"%NODE%" "%~dp0healthcheck.mjs" %*
exit /b %ERRORLEVEL%
