@echo off
chcp 65001 >nul
REM Compatibility installer. bootstrap.py owns dependency installation.

setlocal
set "SCRIPT_DIR=%~dp0"

echo.
echo SMC Migration Skill - Dependency Installer
set "SMC_BOOTSTRAP_FORCE_VENV=1"
call "%SCRIPT_DIR%bootstrap.cmd" ensure
if errorlevel 1 exit /b %ERRORLEVEL%
set "SMC_BOOTSTRAP_FORCE_VENV="

call "%SCRIPT_DIR%smc.cmd" diagnose_runtime "{}" >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Launcher runtime diagnosis failed
    exit /b 1
)

echo.
echo =========================================
echo [SUCCESS] Installation complete!
echo.
echo Next step: configure the SMC Activation Token, then run:
echo   scripts\smc.cmd detect_credentials "{}"
echo =========================================
