"""Network-free tests for Task 08B security boundaries."""

import json
import multiprocessing
import os
import socket
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import main
import project_manager
import translator
import tts_engine
import video_maker
from extractors import safe_proxy
from extractors import manhwa_scraper


def _cache_writer(path, key):
    translator._save_translation_cache(path, {key: "தமிழ் உரை"})


def _tts_writer(folder, key):
    tts_engine._save_tts_cache(folder, {key: {"fingerprint": key}})
    tts_engine.flush_tts_cache(folder)


def _project_writer(folder, field, value):
    project_manager.save_project({"id": "shared", field: value}, folder)


@video_maker._synchronized_export
def _fake_export(output_dir, label):
    name = video_maker._available_export_name("story", output_dir, output_dir)
    time.sleep(0.1)
    Path(output_dir, name + ".mp4").write_text(label, encoding="utf-8")


def _export_writer(folder, label):
    _fake_export(folder, label)


class SessionTests(unittest.TestCase):
    def client(self):
        return TestClient(main.app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50001))

    def test_session_cookie_header_and_origin(self):
        with self.client() as client, tempfile.TemporaryDirectory() as folder:
            self.assertEqual(client.get("/api/health").status_code, 200)
            self.assertEqual(client.get("/api/projects").status_code, 401)
            self.assertEqual(client.get("/api/session", headers={"Origin": "https://evil.example"}).status_code, 403)
            self.assertEqual(client.get("/api/session", headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)
            self.assertEqual(client.get("/api/session", headers={"Sec-Fetch-Site": "same-site"}).status_code, 403)
            token = client.get("/api/session").json()["csrf_token"]
            self.assertTrue(token)
            self.assertEqual(client.get("/api/projects").status_code, 200)
            self.assertEqual(client.get("/api/projects", headers={"Sec-Fetch-Site": "same-site"}).status_code, 401)
            payload = {"id": "auth-test", "title": "தமிழ்", "workspace_dir": folder}
            self.assertEqual(client.post("/api/projects/save", json=payload).status_code, 401)
            self.assertEqual(client.post("/api/projects/save", json=payload, headers={"X-Story-Dubber-CSRF": "wrong"}).status_code, 401)
            self.assertEqual(client.post("/api/projects/save", json=payload, headers={"X-Story-Dubber-CSRF": token, "Origin": "https://evil.example"}).status_code, 401)
            good = client.post("/api/projects/save", json=payload, headers={"X-Story-Dubber-CSRF": token, "Origin": "http://127.0.0.1:8000"})
            self.assertEqual(good.status_code, 200, good.text)
            self.assertEqual(client.get("/api/projects", headers={"Cookie": "story_dubber_session=invalid"}).status_code, 401)

    def test_host_and_remote_client(self):
        with self.client() as client:
            self.assertEqual(client.get("/api/session", headers={"Host": "attacker.example"}).status_code, 403)
        remote = TestClient(main.app, base_url="http://127.0.0.1:8000", client=("192.168.1.10", 30000))
        self.assertEqual(remote.get("/api/health").status_code, 403)


class ProxyTests(unittest.TestCase):
    def test_connect_uses_checked_numeric_ip(self):
        public = [(None, None, None, None, ("93.184.215.14", 443))]
        fake_socket = object()
        with patch.object(safe_proxy.socket, "getaddrinfo", return_value=public) as resolve, patch.object(safe_proxy.socket, "create_connection", return_value=fake_socket) as connect:
            self.assertIs(safe_proxy.connect_public("reader.example", 443), fake_socket)
        self.assertEqual(resolve.call_count, 1)
        connect.assert_called_once_with(("93.184.215.14", 443), timeout=20.0)

    def test_mixed_public_private_answer_fails_closed(self):
        mixed = [(None, None, None, None, ("93.184.215.14", 443)), (None, None, None, None, ("127.0.0.1", 443))]
        with patch.object(safe_proxy.socket, "getaddrinfo", return_value=mixed), patch.object(safe_proxy.socket, "create_connection") as connect:
            with self.assertRaises(ValueError):
                safe_proxy.connect_public("reader.example", 443)
        connect.assert_not_called()

    def test_guarded_proxy_rejects_loopback_connect(self):
        with safe_proxy.guarded_proxy() as proxy:
            port = int(proxy.rsplit(":", 1)[1])
            with socket.create_connection(("127.0.0.1", port), timeout=3) as client:
                client.sendall(b"CONNECT 127.0.0.1:80 HTTP/1.1\r\nHost: 127.0.0.1:80\r\n\r\n")
                self.assertIn(b"403", client.recv(256))

    def test_browser_scraper_requires_guarded_proxy(self):
        with self.assertRaisesRegex(RuntimeError, "Guarded proxy"):
            manhwa_scraper._scrape_with_playwright("https://reader.example/chapter/1", tempfile.gettempdir())


class ConcurrentWritesTests(unittest.TestCase):
    def run_processes(self, target, arguments):
        ctx = multiprocessing.get_context("spawn")
        jobs = [ctx.Process(target=target, args=args) for args in arguments]
        for job in jobs:
            job.start()
        for job in jobs:
            job.join(45)
            if job.is_alive():
                job.terminate()
                job.join(5)
            self.assertEqual(job.exitcode, 0)

    def test_translation_and_tts_writers(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = str(Path(folder, "translation_cache.json"))
            self.run_processes(_cache_writer, [(cache, "one"), (cache, "two")])
            self.assertEqual(set(json.loads(Path(cache).read_text(encoding="utf-8"))), {"one", "two"})
            self.run_processes(_tts_writer, [(folder, "one"), (folder, "two")])
            self.assertEqual(set(tts_engine._load_tts_cache(folder)), {"one", "two"})

    def test_project_writers_merge_and_legacy_reload(self):
        with tempfile.TemporaryDirectory() as folder:
            self.run_processes(_project_writer, [(folder, "title", "Tamil book"), (folder, "source", "book.pdf")])
            project = project_manager.load_project("shared", folder)
            self.assertEqual(project["title"], "Tamil book")
            self.assertEqual(project["source"], "book.pdf")
            self.assertFalse(list(Path(folder).rglob("*.tmp")))

    def test_interrupted_manifest_replace_keeps_previous_project(self):
        with tempfile.TemporaryDirectory() as folder:
            project_manager.save_project({"id": "legacy.project", "title": "Earlier"}, folder)
            with patch.object(project_manager.os, "replace", side_effect=OSError("simulated interruption")):
                with self.assertRaises(RuntimeError):
                    project_manager.save_project({"id": "legacy.project", "title": "Later"}, folder)
            self.assertEqual(project_manager.load_project("legacy.project", folder)["title"], "Earlier")
            self.assertFalse(list(Path(folder).rglob("*.tmp")))

    def test_interrupted_cache_replacement_preserves_entries(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = str(Path(folder, "translation_cache.json"))
            translator._save_translation_cache(cache, {"old": "முதல்"})
            with patch.object(translator.os, "replace", side_effect=OSError("simulated interruption")):
                translator._save_translation_cache(cache, {"new": "புதியது"})
            self.assertEqual(set(translator._load_translation_cache(cache)), {"old"})
            self.assertFalse(Path(cache + ".tmp").exists())

            tts_engine._save_tts_cache(folder, {"voice": {"fingerprint": "fixture"}})
            with patch.object(tts_engine.os, "replace", side_effect=OSError("simulated interruption")):
                tts_engine.flush_tts_cache(folder)
            self.assertIn("voice", tts_engine._load_tts_cache(folder))

    def test_concurrent_exports_get_distinct_names(self):
        with tempfile.TemporaryDirectory() as folder:
            self.run_processes(_export_writer, [(folder, "first"), (folder, "second")])
            self.assertEqual({path.read_text(encoding="utf-8") for path in Path(folder).glob("*.mp4")}, {"first", "second"})


if __name__ == "__main__":
    unittest.main()
