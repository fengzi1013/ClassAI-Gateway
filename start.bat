@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title ClassAI-Gateway 3.1

echo ==================================================
echo ClassAI-Gateway 3.1 - PORTABLE AUTO SETUP AND START
echo ==================================================
echo Project: %CD%
echo.

if not exist "main.py" goto NO_MAIN

REM A copied Python virtual environment is NOT portable. Test it first.
set "PYEXE="
if exist ".venv\Scripts\python.exe" (
  set "PYEXE=%CD%\.venv\Scripts\python.exe"
  "%PYEXE%" -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
  if errorlevel 1 (
    echo [1/6] Existing virtual environment is invalid on this computer. Rebuilding...
    rmdir /s /q ".venv" >nul 2>nul
    set "PYEXE="
  ) else (
    echo [1/6] Reusing valid local virtual environment...
    goto CHECK_VERSION
  )
)

if not defined PYEXE set "PYEXE="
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
echo [2/6] Checking Python version...
"%PYEXE%" -c "import sys; print(sys.version); raise SystemExit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 goto VERSION_FAIL

echo [3/6] Installing or checking dependencies...
echo Using Aliyun PyPI mirror for faster downloads in mainland China.
"%PYEXE%" -m pip install --disable-pip-version-check --prefer-binary --timeout 25 --retries 2 -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com -r requirements.txt
if not errorlevel 1 goto PIP_OK
echo Aliyun mirror installation failed. Retrying with official PyPI...
"%PYEXE%" -m pip install --disable-pip-version-check --prefer-binary --timeout 25 --retries 2 -i https://pypi.org/simple -r requirements.txt
if errorlevel 1 goto PIP_FAIL
:PIP_OK

echo [4/6] Checking application imports...
"%PYEXE%" -c "import fastapi,uvicorn,httpx,dotenv,multipart,pypdf,docx,pptx,openpyxl; import main; print('Application import OK')"
if errorlevel 1 goto IMPORT_FAIL

if not exist ".env" (
  echo [5/6] Creating a private local configuration file...
  if not exist ".env.example" goto ENV_FAIL
  copy /Y ".env.example" ".env" >nul
  echo Please enter YOUR API Key and administrator password in the local .env file.
  echo This file is excluded from the distributed ZIP. Never send it to students or upload it publicly.
  start /wait notepad.exe "%CD%\.env"
  echo Save the file, close Notepad, then press any key here.
  pause >nul
)

echo [6/6] Starting server...
echo Local student page: http://127.0.0.1:8000/
echo Local admin page:   http://127.0.0.1:8000/admin
echo Keep this window open. Press Ctrl+C to stop.
echo.
"%PYEXE%" -c "import main,uvicorn; uvicorn.run(main.app,host=main.HOST,port=main.PORT,log_level='info')"
set "RC=%ERRORLEVEL%"
echo.
echo Server stopped with exit code %RC%.
pause
exit /b %RC%

:NO_MAIN
echo ERROR: main.py was not found. Extract the ZIP and run this file inside the project folder.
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
:IMPORT_FAIL
echo ERROR: Application import check failed. Review the error above.
goto FAIL
:ENV_FAIL
echo ERROR: .env.example is missing.
:FAIL
echo.
echo Startup did not complete. Take a screenshot of this window.
pause
exit /b 1
