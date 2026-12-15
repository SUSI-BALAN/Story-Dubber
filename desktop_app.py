"""Launch the local Story Dubber API inside a native desktop window."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
FRONTEND_INDEX = FRONTEND_DIR / "dist" / "index.html"
HOST = "127.0.0.1"
PORT = 8000
BASE_URL = f"http://{HOST}:{PORT}"


def _ensure_frontend_build() -> None:
    if FRONTEND_INDEX.is_file():
        return

    npm = "npm.cmd" if os.name == "nt" else "npm"
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    subprocess.run(
        [npm, "run", "build"],
        cwd=FRONTEND_DIR,
        check=True,
        capture_output=True,
        text=True,
        creationflags=creationflags,
    )
    if not FRONTEND_INDEX.is_file():
        raise RuntimeError("Frontend build completed without producing frontend/dist/index.html")


def _wait_for_server(thread: threading.Thread, timeout: float = 60.0) -> None:
    health_url = f"{BASE_URL}/api/health"
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None

    while time.monotonic() < deadline:
        if not thread.is_alive():
            raise RuntimeError("The local FastAPI server stopped before becoming ready")

        try:
            with urllib.request.urlopen(health_url, timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError) as exc:
            last_error = exc
        time.sleep(0.25)

    raise TimeoutError(f"FastAPI did not become ready at {health_url}: {last_error}")


def _is_server_running(timeout: float = 1.5) -> bool:
    """Return True if a Story Dubber API instance is already listening."""
    health_url = f"{BASE_URL}/api/health"
    try:
        with urllib.request.urlopen(health_url, timeout=timeout) as response:
            return response.status == 200
    except (OSError, urllib.error.URLError):
        return False


def main() -> None:
    if _is_server_running():
        print(f"Story Dubber is already running at {BASE_URL}. Exiting.")
        return

    _ensure_frontend_build()
    os.environ["STORY_DUBBER_DESKTOP"] = "1"

    import uvicorn
    import webview

    # Import after setting desktop mode so FastAPI registers the static UI route.
    backend_dir = str(PROJECT_ROOT / "backend")
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)
    from main import app

    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=HOST,
            port=PORT,
            log_level="warning",
            access_log=False,
        )
    )
    server_thread = threading.Thread(
        target=server.run,
        name="story-dubber-api",
        daemon=True,
    )
    server_thread.start()

    try:
        _wait_for_server(server_thread)
        webview.create_window(
            "Story-Dubber — Tamil Manhwa & Book Studio",
            BASE_URL,
            width=1360,
            height=860,
            min_size=(1024, 700),
        )
        webview.start()
    finally:
        server.should_exit = True
        server_thread.join(timeout=10)


if __name__ == "__main__":
    main()
