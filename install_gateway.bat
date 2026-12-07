@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title ClassAI-Gateway 3.1 - Dependency Setup
if not exist "requirements.txt" (
 echo ERROR: requirements.txt not found.
 pause
 exit /b 1
)
REM Never reuse a copied venv without checking that it works on this PC.
if exist ".venv\Scripts\python.exe" (
 ".venv\Scripts\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
 if errorlevel 1 rmdir /s /q ".venv"
)
if not exist ".venv\Scripts\python.exe" (
 where py >nul 2>nul
 if not errorlevel 1 (
  py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
  if not errorlevel 1 (py -3 -m venv .venv) else (goto NO_PYTHON)
 ) else (
  python -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
  if errorlevel 1 goto NO_PYTHON
  python -m venv .venv
 )
 if errorlevel 1 goto FAIL
)
echo Installing dependencies from Aliyun PyPI mirror...
"%CD%\.venv\Scripts\python.exe" -m pip install --disable-pip-version-check --prefer-binary --timeout 25 --retries 2 -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com -r requirements.txt
if not errorlevel 1 goto PIP_OK
echo Aliyun mirror failed. Retrying with official PyPI...
"%CD%\.venv\Scripts\python.exe" -m pip install --disable-pip-version-check --prefer-binary --timeout 25 --retries 2 -i https://pypi.org/simple -r requirements.txt
if errorlevel 1 goto FAIL
:PIP_OK
echo Setup completed.
pause
exit /b 0
:NO_PYTHON
echo ERROR: Python 3.10 or newer is required. Install Python 3.11 or newer first.
:FAIL
echo Setup failed. Check Python and internet connection.
pause
exit /b 1
