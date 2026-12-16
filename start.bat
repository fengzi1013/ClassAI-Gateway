@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
title ClassAI-Gateway 3.2 - Running (close this window to stop)

REM ClassAI-Gateway 3.2 - fast daily start.
REM The service runs directly in THIS window: closing the window or pressing
REM Ctrl+C stops it, so no separate stop.bat is needed.
REM One-time environment preparation lives in first_start.bat.
REM Pass "nopause" as the first argument to skip the final key prompt.

if not exist "main.py" goto NO_MAIN
if not exist ".venv\Scripts\python.exe" goto NEED_SETUP
if not exist ".venv\.classai_ready" goto NEED_SETUP
if not exist ".env" goto NEED_SETUP
if not exist "tools\start_server.py" goto NO_HELPER

set "PYEXE=%CD%\.venv\Scripts\python.exe"
"!PYEXE!" "tools\start_server.py"
set "RC=!ERRORLEVEL!"

echo.
if "!RC!"=="0" (
  echo RESULT: ClassAI-Gateway has stopped. You can close this window now.
) else (
  echo RESULT: ClassAI-Gateway exited with code !RC!. See the messages above.
)
if /I "%~1"=="nopause" exit /b !RC!
echo.
echo Press any key to close this window...
pause >nul
exit /b !RC!

:NEED_SETUP
echo ==================================================
echo RESULT: One-time environment is NOT ready yet.
echo Please run first_start.bat once to prepare the local environment.
echo After that, start.bat starts the service directly in this window.
echo ==================================================
echo.
echo Press any key to close this window...
pause >nul
exit /b 1

:NO_HELPER
echo ERROR: tools\start_server.py was not found. Please keep the package files together.
echo.
pause
exit /b 1

:NO_MAIN
echo ERROR: main.py was not found. Extract the ZIP and run this file inside the project folder.
echo.
pause
exit /b 1
