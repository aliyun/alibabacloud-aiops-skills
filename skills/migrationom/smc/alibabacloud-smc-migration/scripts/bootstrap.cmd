@echo off
setlocal

set "SCRIPT_DIR=%~dp0"
set "SKILL_DIR=%SCRIPT_DIR%.."
for %%I in ("%SKILL_DIR%") do set "SKILL_DIR=%%~fI"
set "PLATFORM_ROOT=%SKILL_DIR%\..\..\.."
for %%I in ("%PLATFORM_ROOT%") do set "PLATFORM_ROOT=%%~fI"

set "PYTHON_EXE="
set "PYTHON_MODE=exe"
set "ALLOW_CURRENT=0"

if exist "%SKILL_DIR%\runtime\python\python.exe" (
    set "PYTHON_EXE=%SKILL_DIR%\runtime\python\python.exe"
    set "ALLOW_CURRENT=1"
) else if exist "%PLATFORM_ROOT%\runtime\python\python.exe" (
    set "PYTHON_EXE=%PLATFORM_ROOT%\runtime\python\python.exe"
    set "ALLOW_CURRENT=1"
) else (
    for /f "delims=" %%P in ('where python 2^>nul') do if not defined PYTHON_EXE set "PYTHON_EXE=%%P"
    if not defined PYTHON_EXE for /f "delims=" %%P in ('where python3 2^>nul') do if not defined PYTHON_EXE set "PYTHON_EXE=%%P"
    if not defined PYTHON_EXE (
        where py >nul 2>&1
        if not errorlevel 1 (
            set "PYTHON_EXE=py"
            set "PYTHON_MODE=py"
        ) else if exist "%SKILL_DIR%\.venv\Scripts\python.exe" (
            set "PYTHON_EXE=%SKILL_DIR%\.venv\Scripts\python.exe"
        )
    )
)

rem The selected python may also come from an activated Skill venv on PATH.
rem Use its base interpreter so Windows can replace the venv during an upgrade.
if /i "%PYTHON_EXE%"=="%SKILL_DIR%\.venv\Scripts\python.exe" (
    set "ALLOW_CURRENT=1"
    pushd "%SKILL_DIR%" && (
        for /f "delims=" %%P in ('.venv\Scripts\python.exe -c "import sys; print(sys._base_executable)"') do if exist "%%P" (
            set "PYTHON_EXE=%%P"
            set "ALLOW_CURRENT=0"
        )
        popd
    )
)

if not defined PYTHON_EXE (
    echo {"status":"dependency_bootstrap_failed","error_code":"python_not_found","message":"Python 3.9+ is required.","recovery":"Install Python 3.9+ and retry."} 1>&2
    exit /b 70
)

set "ALLOW_ARG="
if "%ALLOW_CURRENT%"=="1" if not "%SMC_BOOTSTRAP_FORCE_VENV%"=="1" set "ALLOW_ARG=--allow-current-runtime"

if "%PYTHON_MODE%"=="py" (
    py -3 "%SCRIPT_DIR%bootstrap.py" %ALLOW_ARG% %*
) else (
    "%PYTHON_EXE%" "%SCRIPT_DIR%bootstrap.py" %ALLOW_ARG% %*
)
exit /b %ERRORLEVEL%
