@echo off
setlocal

set "SCRIPT_DIR=%~dp0"
call "%SCRIPT_DIR%bootstrap.cmd" run smc %*
exit /b %ERRORLEVEL%
