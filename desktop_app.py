"""Launch the local Story Dubber API inside a native desktop window."""

from __future__ import annotations

import os
import json
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
FRONTEND_INDEX = FRONTEND_DIR / "dist" / "index.html"
HOST = "127.0.0.1"
PORT = 8000
BASE_URL = f"http://{HOST}:{PORT}"

LOCK_FILE = PROJECT_ROOT / "output" / "desktop.lock"


def _is_pid_alive(pid: int) -> bool:
    """Return True if process ``pid`` is still running."""
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _acquire_lock() -> bool:
    """Take the single-instance lock. Returns True if this process holds it."""
    try:
        LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(LOCK_FILE), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        with os.fdopen(fd, "w") as handle:
            handle.write(str(os.getpid()))
        return True
    except FileExistsError:
        pass
    except OSError:
        return False
    # Stale lock? Check if the PID inside is still alive.
    try:
        pid = int(LOCK_FILE.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        pid = None
    if pid is not None and _is_pid_alive(pid):
        return False
    # Stale lock: remove the dead entry and retry creation.
    try:
        os.remove(str(LOCK_FILE))
    except OSError:
        return False
    try:
        fd = os.open(str(LOCK_FILE), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        with os.fdopen(fd, "w") as handle:
            handle.write(str(os.getpid()))
        return True
    except FileExistsError:
        return False
    except OSError:
        return False


def _release_lock() -> None:
    """Remove the single-instance lock file if this process owns it."""
    try:
        pid = int(LOCK_FILE.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return
    if pid != os.getpid():
        return
    try:
        LOCK_FILE.unlink()
    except OSError:
        pass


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
    """Reuse only a local API that supports the browser session handshake."""
    health_url = f"{BASE_URL}/api/session"
    try:
        with urllib.request.urlopen(health_url, timeout=timeout) as response:
            return response.status == 200 and bool(json.load(response).get("csrf_token"))
    except (OSError, ValueError, urllib.error.URLError):
        return False


def main() -> None:
    if not _acquire_lock():
        print(
            "Another instance of Tamil Story Dubber is already running.",
            file=sys.stderr,
        )
        return
    server = None
    server_thread = None
    try:
        server_already_running = _is_server_running()
        _ensure_frontend_build()
        os.environ["STORY_DUBBER_DESKTOP"] = "1"

        import uvicorn
        import webview

        # Import after setting desktop mode so FastAPI registers the static UI route.
        backend_dir = str(PROJECT_ROOT / "backend")
        if backend_dir not in sys.path:
            sys.path.insert(0, backend_dir)
        from main import app

        if not server_already_running:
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

        if server_thread is not None:
            _wait_for_server(server_thread)
        try:
            webview.settings["ALLOW_DOWNLOADS"] = True
        except (AttributeError, KeyError, TypeError):
            pass
        webview.create_window(
            "Story-Dubber — Tamil Manhwa & Book Studio",
            BASE_URL,
            width=1360,
            height=860,
            min_size=(1024, 700),
        )
        webview.start()
    finally:
        if server is not None and server_thread is not None:
            server.should_exit = True
            server_thread.join(timeout=10)
        _release_lock()


def _report_startup_error(exc: BaseException) -> None:
    log_path = (
        PROJECT_ROOT
        / "output"
        / f"desktop-launch-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}-{uuid.uuid4().hex[:8]}.log"
    )
    details = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("x", encoding="utf-8") as handle:
            handle.write(details)
    except OSError:
        pass

    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(
            None,
            f"The desktop window could not start. Details were written to:\n{log_path}\n\n{exc}",
            "Tamil Story Dubber",
            0x10,
        )
    except (AttributeError, OSError):
        print(details, file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except BaseException as exc:
        _report_startup_error(exc)
