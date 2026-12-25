"""Desktop single-instance lifecycle regression checks (no GUI launch)."""

from __future__ import annotations

import sys
import socket
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import patch
from urllib.error import URLError
from urllib.request import urlopen
import ctypes

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import desktop_app  # noqa: E402


class DesktopLifecycleTests(unittest.TestCase):
    def test_startup_failure_releases_owned_lock(self) -> None:
        with tempfile.TemporaryDirectory(prefix="story-dubber-lock-test-") as temp:
            lock_path = Path(temp) / "desktop.lock"
            with (
                patch.object(desktop_app, "LOCK_FILE", lock_path),
                patch.object(desktop_app, "_is_server_running", return_value=False),
                patch.object(desktop_app, "_ensure_frontend_build", side_effect=RuntimeError("fixture failure")),
            ):
                with self.assertRaisesRegex(RuntimeError, "fixture failure"):
                    desktop_app.main()

            self.assertFalse(lock_path.exists())

    def test_release_does_not_remove_another_process_lock(self) -> None:
        with tempfile.TemporaryDirectory(prefix="story-dubber-lock-owner-") as temp:
            lock_path = Path(temp) / "desktop.lock"
            lock_path.write_text("1", encoding="utf-8")
            with patch.object(desktop_app, "LOCK_FILE", lock_path):
                desktop_app._release_lock()
            self.assertTrue(lock_path.is_file())
            self.assertEqual(lock_path.read_text(encoding="utf-8"), "1")

    def test_startup_error_preserves_existing_log_with_a_new_file(self) -> None:
        with tempfile.TemporaryDirectory(prefix="story-dubber-log-test-") as temp:
            root = Path(temp)
            output = root / "output"
            output.mkdir()
            original = output / "desktop-launch.log"
            original.write_text("existing evidence", encoding="utf-8")
            with (
                patch.object(desktop_app, "PROJECT_ROOT", root),
                patch.object(ctypes, "windll", create=True) as windll,
            ):
                desktop_app._report_startup_error(RuntimeError("test startup error"))

            logs = list(output.glob("desktop-launch-*.log"))
            self.assertEqual(len(logs), 1)
            self.assertIn("test startup error", logs[0].read_text(encoding="utf-8"))
            self.assertEqual(original.read_text(encoding="utf-8"), "existing evidence")

    def test_desktop_shell_starts_and_stops_its_backend_cleanly(self) -> None:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with tempfile.TemporaryDirectory(prefix="story-dubber-desktop-run-") as temp:
            lock_path = Path(temp) / "desktop.lock"
            fake_webview = ModuleType("webview")
            calls = []
            fake_webview.create_window = lambda *args, **kwargs: calls.append((args, kwargs))
            def verify_session():
                with urlopen(f"http://127.0.0.1:{port}/api/session", timeout=2) as response:
                    self.assertIn(b"csrf_token", response.read())
            fake_webview.start = verify_session
            with (
                patch.object(desktop_app, "LOCK_FILE", lock_path),
                patch.object(desktop_app, "HOST", "127.0.0.1"),
                patch.object(desktop_app, "PORT", port),
                patch.object(desktop_app, "BASE_URL", f"http://127.0.0.1:{port}"),
                patch.object(desktop_app, "_ensure_frontend_build"),
                patch.dict(sys.modules, {"webview": fake_webview}),
            ):
                desktop_app.main()

            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][0][1], f"http://127.0.0.1:{port}")
            self.assertFalse(lock_path.exists())
            with self.assertRaises(URLError):
                urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1)


if __name__ == "__main__":
    unittest.main()
