#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
VENV="$ROOT/backend/.venv"

if [[ ! -f "$VENV/bin/activate" ]]; then
  echo "Backend virtual environment not found: backend/.venv" >&2
  echo "Create it with: python3 -m venv backend/.venv" >&2
  echo "Then install dependencies with: backend/.venv/bin/python -m pip install -r backend/requirements.txt" >&2
  exit 1
fi
if [[ ! -x "$VENV/bin/uvicorn" ]]; then
  echo "Backend dependencies are not installed in backend/.venv." >&2
  echo "Run: backend/.venv/bin/python -m pip install -r backend/requirements.txt" >&2
  exit 1
fi
if [[ ! -x "$ROOT/frontend/node_modules/.bin/vite" ]]; then
  echo "Frontend dependencies not found. Run: cd frontend && npm install" >&2
  exit 1
fi
if ! command -v npm >/dev/null 2>&1; then
  echo "npm is required to start the frontend." >&2
  exit 1
fi

cd "$ROOT"
source "$VENV/bin/activate"
nohup uvicorn backend.main:app --reload --port 8000 > "$ROOT/backend.log" 2>&1 &
echo $! > "$ROOT/backend.pid"

cd "$ROOT/frontend"
nohup npm run dev -- --port 5173 --strictPort > "$ROOT/frontend.log" 2>&1 &
echo $! > "$ROOT/frontend.pid"

echo "Waiting for the backend and frontend to respond..."
deadline=$((SECONDS + 120))
while (( SECONDS < deadline )); do
  if curl --fail --silent http://127.0.0.1:8000/api/health >/dev/null \
    && curl --fail --silent http://127.0.0.1:5173/ >/dev/null; then
    if [[ "$(uname -s)" == "Darwin" ]]; then
      open http://localhost:5173
    elif command -v xdg-open >/dev/null 2>&1; then
      xdg-open http://localhost:5173 >/dev/null 2>&1 &
    else
      echo "Both servers are ready. Open http://localhost:5173 in your browser."
    fi
    echo "Tamil Story Dubber is ready at http://localhost:5173"
    exit 0
  fi
  sleep 2
done

echo "Timed out waiting for both servers. Check backend.log and frontend.log." >&2
exit 1
