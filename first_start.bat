@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
title ClassAI-Gateway 3.2 - First Time Setup

echo ==================================================
echo ClassAI-Gateway 3.2 - FIRST TIME SETUP
echo ==================================================
echo Project: %CD%
echo.
echo This script ONLY handles one-time setup:
echo   1. Create/repair the local Python virtual environment (.venv)
echo   2. Install Python dependencies from requirements.txt
echo   3. Create the private .env configuration if missing
echo   4. Initialize/migrate the local database and verify imports
echo After setup succeeds, use start.bat to run the service in its own window.
echo.

if not exist "main.py" goto NO_MAIN
if not exist "requirements.txt" goto NO_REQ

set "STAMP=.venv\.classai_ready"
set "FORCE=0"
if /I "%~1"=="force" set "FORCE=1"
if /I "%~1"=="--force" set "FORCE=1"
if /I "%~1"=="reinstall" set "FORCE=1"

REM ---- 1. Locate or create a valid virtual environment ----
set "PYEXE="
if exist ".venv\Scripts\python.exe" (
  set "CAND=%CD%\.venv\Scripts\python.exe"
  "!CAND!" -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
  if errorlevel 1 (
    echo [1/6] Existing virtual environment is invalid on this computer. Rebuilding...
    rmdir /s /q ".venv" >nul 2>nul
  ) else (
    echo [1/6] Reusing valid local virtual environment...
    set "PYEXE=!CAND!"
  )
)
if defined PYEXE goto CHECK_VERSION

where py >nul 2>nul
if not errorlevel 1 (
  py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
  if not errorlevel 1 (
    echo [1/6] Creating a new virtual environment with Python Launcher...
    py -3 -m venv .venv
    if errorlevel 1 goto VENV_FAIL
    set "PYEXE=%CD%\.venv\Scripts\python.exe"
    goto CHECK_VERSION
  )
)
where python >nul 2>nul
if not errorlevel 1 (
  python -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
  if not errorlevel 1 (
    echo [1/6] Creating a new virtual environment with Python from PATH...
    python -m venv .venv
    if errorlevel 1 goto VENV_FAIL
    set "PYEXE=%CD%\.venv\Scripts\python.exe"
    goto CHECK_VERSION
  )
)
goto NO_PYTHON

:CHECK_VERSION
if not exist "!PYEXE!" goto VENV_FAIL
echo [2/6] Checking Python version...
"!PYEXE!" -c "import sys; print(sys.version); raise SystemExit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 goto VERSION_FAIL

REM ---- 2. Install dependencies only once (skip when requirements hash matches stamp) ----
if "!FORCE!"=="1" goto PIP_INSTALL
if not exist "!STAMP!" goto PIP_INSTALL
"!PYEXE!" -c "import hashlib,pathlib,sys; req=hashlib.sha256(pathlib.Path('requirements.txt').read_bytes()).hexdigest()[:16]; stamp=pathlib.Path('.venv/.classai_ready'); sys.exit(0 if stamp.is_file() and stamp.read_text(encoding='utf-8').strip()==req else 1)"
if errorlevel 1 goto PIP_INSTALL
echo [3/6] Dependencies already installed for current requirements. Skipping pip install...
goto ENV_SETUP

:PIP_INSTALL
echo [3/6] Installing dependencies ^(first time or requirements changed^)...
echo Using Aliyun PyPI mirror for faster downloads in mainland China.
"!PYEXE!" -m pip install --disable-pip-version-check --prefer-binary --timeout 25 --retries 2 -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com -r requirements.txt
if not errorlevel 1 goto ENV_SETUP
echo Aliyun mirror installation failed. Retrying with official PyPI...
"!PYEXE!" -m pip install --disable-pip-version-check --prefer-binary --timeout 25 --retries 2 -i https://pypi.org/simple -r requirements.txt
if errorlevel 1 goto PIP_FAIL

:ENV_SETUP
REM ---- 3. Private configuration file (never overwrite an existing .env) ----
if exist ".env" goto ENV_EXISTS
echo [4/6] Creating a private local configuration file...
if not exist ".env.example" goto ENV_FAIL
copy /Y ".env.example" ".env" >nul
echo Please enter YOUR API Key and administrator password in the local .env file.
echo This file is excluded from the distributed ZIP. Never send it to students or upload it publicly.
start /wait notepad.exe "%CD%\.env"
echo Save the file, close Notepad, then press any key here.
pause >nul
goto DIRS_SETUP

:ENV_EXISTS
echo [4/6] Existing .env kept unchanged.

:DIRS_SETUP
echo [5/6] Preparing local data directories and database schema...
if not exist "data" mkdir "data"
if not exist "data\logs" mkdir "data\logs"
echo [6/6] Checking application imports and running database migration...
"!PYEXE!" -c "import fastapi,uvicorn,httpx,dotenv,multipart,pypdf,docx,pptx,openpyxl; import main; print('Application import OK')"
if errorlevel 1 goto IMPORT_FAIL
"!PYEXE!" -c "import hashlib,pathlib; req=hashlib.sha256(pathlib.Path('requirements.txt').read_bytes()).hexdigest()[:16]; pathlib.Path('.venv/.classai_ready').write_text(req, encoding='utf-8')"
echo.
echo ==================================================
echo First-time setup completed successfully.
echo.
echo Daily start: double-click start.bat
echo   - runs the service in the START.BAT window (logs shown there)
echo   - closing that window, or pressing Ctrl+C, stops the service
echo   - never reinstalls dependencies or redeploys when run repeatedly
echo Student page: http://127.0.0.1:8000/
echo Admin page:   http://127.0.0.1:8000/admin
echo ==================================================
echo.
choice /C YN /M "Start the service now with start.bat"
if errorlevel 2 goto DONE
call "%~dp0start.bat" nopause
:DONE
echo.
pause
exit /b 0

:NO_MAIN
echo ERROR: main.py was not found. Extract the ZIP and run this file inside the project folder.
goto FAIL
:NO_REQ
echo ERROR: requirements.txt was not found.
goto FAIL
:NO_PYTHON
echo ERROR: Python 3.10 or newer was not found. Install Python 3.11 or newer and enable the Python Launcher or Add Python to PATH.
goto FAIL
:VENV_FAIL
echo ERROR: Could not create a fresh virtual environment. Check Python installation and folder permissions.
goto FAIL
:VERSION_FAIL
echo ERROR: Python 3.10 or newer is required.
goto FAIL
:PIP_FAIL
echo ERROR: Dependency installation failed from both Aliyun and official PyPI. Check internet access, proxy and firewall settings.
goto FAIL
:ENV_FAIL
echo ERROR: .env.example is missing.
goto FAIL
:IMPORT_FAIL
echo ERROR: Application import check failed. Review the error above.
:FAIL
echo.
echo First-time setup did not complete. Take a screenshot of this window.
pause
exit /b 1
