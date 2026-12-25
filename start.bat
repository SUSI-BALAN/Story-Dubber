@echo off
setlocal
set "ROOT=%~dp0"

if not exist "%ROOT%backend\.venv\Scripts\activate.bat" (
  echo Backend virtual environment not found: backend\.venv
  echo Create it with: py -m venv backend\.venv
  echo Then install backend dependencies with: backend\.venv\Scripts\python -m pip install -r backend\requirements.txt
  exit /b 1
)
if not exist "%ROOT%backend\.venv\Scripts\uvicorn.exe" (
  echo Backend dependencies are not installed in backend\.venv.
  echo Run: backend\.venv\Scripts\python -m pip install -r backend\requirements.txt
  exit /b 1
)
"%ROOT%backend\.venv\Scripts\python.exe" -B "%ROOT%backend\launcher_preflight.py"
if errorlevel 1 exit /b 1
if not exist "%ROOT%frontend\node_modules\.bin\vite.cmd" (
  echo Frontend dependencies not found. Run: cd frontend ^&^& npm install
  exit /b 1
)

start "Tamil Story Dubber API" /D "%ROOT%" cmd /k "call backend\.venv\Scripts\activate.bat && uvicorn backend.main:app --reload --port 8000"
start "Tamil Story Dubber Frontend" /D "%ROOT%frontend" cmd /k "npm run dev -- --port 5173 --strictPort"

echo Waiting for the backend and frontend to respond...
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$urls = @('http://127.0.0.1:8000/api/health', 'http://127.0.0.1:5173'); $deadline = (Get-Date).AddMinutes(2); do { $ready = $true; foreach ($url in $urls) { try { Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 2 | Out-Null } catch { $ready = $false } }; if ($ready) { Start-Process 'http://localhost:5173'; exit 0 }; Start-Sleep -Seconds 2 } while ((Get-Date) -lt $deadline); Write-Error 'Timed out waiting for both servers. Check the server windows for errors.'; exit 1"
if errorlevel 1 exit /b 1
echo Tamil Story Dubber is ready at http://localhost:5173
endlocal
