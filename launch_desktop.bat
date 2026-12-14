@echo off
setlocal
cd /d "%~dp0"

if not exist "backend\.venv\Scripts\pythonw.exe" (
  echo Python virtual environment not found at backend\.venv.
  echo Create it with: py -m venv backend\.venv
  exit /b 1
)

start "" "%~dp0backend\.venv\Scripts\pythonw.exe" "%~dp0desktop_app.py"
endlocal
