@echo off
setlocal
cd /d "%~dp0"

if not exist "backend\.venv\Scripts\python.exe" (
  echo Python virtual environment not found at backend\.venv.
  echo Create it with: py -m venv backend\.venv
  exit /b 1
)

"backend\.venv\Scripts\python.exe" -B "backend\launcher_preflight.py" --desktop
if errorlevel 1 (
  echo Desktop startup stopped. Review the messages above and INSTALLATION_GUIDE.md.
  exit /b 1
)
"backend\.venv\Scripts\python.exe" -B "desktop_app.py"
endlocal
