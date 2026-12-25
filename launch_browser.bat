@echo off
setlocal
set "ROOT=%~dp0"
set "HEALTH_URL=http://127.0.0.1:8000/api/health"

if not exist "%ROOT%backend\.venv\Scripts\uvicorn.exe" (
  echo Backend virtual environment or dependencies not found in backend\.venv.
  echo Create it with: py -m venv backend\.venv
  echo Then install backend dependencies with: backend\.venv\Scripts\python -m pip install -r backend\requirements.txt
  exit /b 1
)
"%ROOT%backend\.venv\Scripts\python.exe" -B "%ROOT%backend\launcher_preflight.py"
if errorlevel 1 exit /b 1

REM Reuse an already running backend so repeated launches stay light on RAM.
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri '%HEALTH_URL%' -TimeoutSec 1; if ($r.StatusCode -eq 200) { exit 0 } } catch {}; exit 1"
if not errorlevel 1 (
  start "" "http://127.0.0.1:8000"
  endlocal
  exit /b 0
)

if exist "%ROOT%frontend\dist\index.html" goto :static_ui

if not exist "%ROOT%frontend\node_modules\.bin\vite.cmd" (
  echo Frontend build not found and frontend dependencies are missing.
  echo Run: cd frontend ^&^& npm install ^&^& npm run build
  exit /b 1
)

echo Starting backend and Vite dev server (no pywebview)...
start "Tamil Story Dubber API" /D "%ROOT%" cmd /k "call backend\.venv\Scripts\activate.bat && uvicorn backend.main:app --host 127.0.0.1 --port 8000"
start "Tamil Story Dubber Frontend" /D "%ROOT%frontend" cmd /k "npm run dev -- --port 5173 --strictPort"

echo Waiting for the backend and frontend to respond...
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$urls = @('%HEALTH_URL%', 'http://127.0.0.1:5173'); $deadline = (Get-Date).AddMinutes(2); do { $ready = $true; foreach ($url in $urls) { try { Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 2 | Out-Null } catch { $ready = $false } }; if ($ready) { exit 0 }; Start-Sleep -Seconds 2 } while ((Get-Date) -lt $deadline); Write-Error 'Timed out waiting for backend and frontend. Check the server windows for errors.'; exit 1"
if errorlevel 1 exit /b 1
start "" "http://localhost:5173"
echo Tamil Story Dubber opened in your default browser at http://localhost:5173
endlocal
exit /b 0

:static_ui
echo Starting backend with the prebuilt static UI (no Vite, no pywebview)...
start "Tamil Story Dubber API" /D "%ROOT%" cmd /k "call backend\.venv\Scripts\activate.bat && uvicorn backend.main:app --host 127.0.0.1 --port 8000"

echo Waiting for the backend to respond...
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$deadline = (Get-Date).AddMinutes(2); do { try { Invoke-WebRequest -UseBasicParsing -Uri '%HEALTH_URL%' -TimeoutSec 2 | Out-Null; exit 0 } catch {}; Start-Sleep -Seconds 1 } while ((Get-Date) -lt $deadline); Write-Error 'Timed out waiting for the backend. Check the server window for errors.'; exit 1"
if errorlevel 1 exit /b 1
start "" "http://127.0.0.1:8000"
echo Tamil Story Dubber opened in your default browser at http://127.0.0.1:8000
endlocal
exit /b 0
