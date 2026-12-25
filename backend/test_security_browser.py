"""Optional local Edge acceptance for frontend session bootstrap."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path


EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
BACKEND = Path(__file__).resolve().parent
ROOT = BACKEND.parent


@unittest.skipUnless(EDGE.is_file() and (ROOT / "frontend" / "dist" / "index.html").is_file(), "Built frontend or Edge is unavailable")
class BrowserSessionTests(unittest.TestCase):
    def test_built_frontend_uses_local_session(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("Playwright is unavailable")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        server = subprocess.Popen(
            [sys.executable, "-B", "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=BACKEND, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(80):
                try:
                    with urllib.request.urlopen(base + "/api/health", timeout=0.5) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.1)
            else:
                self.fail("Local test server did not start")
            with tempfile.TemporaryDirectory() as folder, sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=str(EDGE), headless=True)
                try:
                    page = browser.new_page()
                    page.goto(base, wait_until="domcontentloaded")
                    page.locator("#root button").first.wait_for(timeout=15000)
                    result = page.evaluate("""async ({folder}) => {
                      const read = await fetch('/api/projects');
                      const save = await fetch('/api/projects/save', {
                        method: 'POST', headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({id:'browser-session-test', title:'Tamil', workspace_dir:folder})
                      });
                      return {read: read.status, save: save.status};
                    }""", {"folder": folder})
                    self.assertEqual(result, {"read": 200, "save": 200})
                    cookies = page.context.cookies()
                    session = next(c for c in cookies if c["name"] == "story_dubber_session")
                    self.assertTrue(session["httpOnly"])
                    self.assertEqual(session["sameSite"], "Strict")
                finally:
                    browser.close()
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
