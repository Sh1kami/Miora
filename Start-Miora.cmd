@echo off
setlocal
cd /d "%~dp0" || exit /b 1
where py.exe >nul 2>nul
if errorlevel 1 (
  echo Miora requires Python 3.11+ from python.org with the Python launcher and Tk.
  pause
  exit /b 1
)
py -3 -E -s -B -m miora.bootstrap
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" pause
exit /b %RESULT%
