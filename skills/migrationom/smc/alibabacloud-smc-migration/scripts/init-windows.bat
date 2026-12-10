@echo off
REM Compatibility entry point for the Windows dependency installer.

setlocal
set "SCRIPT_DIR=%~dp0"

call "%SCRIPT_DIR%setup.cmd" %*
set "SETUP_EXIT_CODE=%ERRORLEVEL%"

echo.
pause
exit /b %SETUP_EXIT_CODE%
