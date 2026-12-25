"""Small, network-free regressions for the local API security boundaries."""

import asyncio
import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient

import main
import project_manager
import video_maker
from extractors import manhwa_scraper


class UploadSafetyTests(unittest.TestCase):
    def test_duplicate_and_windows_path_are_isolated(self):
        with tempfile.TemporaryDirectory() as folder:
            existing = Path(folder, "page.pdf")
            existing.write_bytes(b"original")
            upload = UploadFile(filename=r"..\page.pdf", file=io.BytesIO(b"new"))
            saved = asyncio.run(main._save_upload(upload, folder))
            self.assertEqual(existing.read_bytes(), b"original")
            self.assertEqual(Path(saved).name, "page_1.pdf")
            self.assertEqual(Path(saved).read_bytes(), b"new")

    def test_oversize_upload_removes_only_new_file(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(main, "MAX_UPLOAD_BYTES", 3):
            upload = UploadFile(filename="page.pdf", file=io.BytesIO(b"long"))
            with self.assertRaises(HTTPException) as raised:
                asyncio.run(main._save_upload(upload, folder))
            self.assertEqual(raised.exception.status_code, 413)
            self.assertEqual(os.listdir(folder), [])

    def test_zip_traversal_duplicates_and_bomb_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder, "panels.zip")
            with zipfile.ZipFile(archive, "w") as handle:
                handle.writestr("../page.png", b"first")
                handle.writestr(r"sub\page.png", b"second")
            output = Path(folder, "images")
            paths = main._extract_zip(str(archive), str(output))
            self.assertEqual([Path(path).name for path in paths], ["page.png", "page_1.png"])
            self.assertFalse(Path(folder, "page.png").exists())
            with patch.object(main, "MAX_ZIP_EXPANDED_BYTES", 2):
                with self.assertRaises(HTTPException) as raised:
                    main._extract_zip(str(archive), str(output))
            self.assertEqual(raised.exception.status_code, 413)
            self.assertEqual(len(list(output.iterdir())), 2)


class NetworkAndManifestTests(unittest.TestCase):
    def test_cors_does_not_admit_external_web_origin(self):
        client = TestClient(main.app)
        local = client.options("/api/health", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"})
        remote = client.options("/api/health", headers={"Origin": "https://attacker.example", "Access-Control-Request-Method": "POST"})
        self.assertNotIn("access-control-allow-origin", local.headers)
        self.assertNotIn("access-control-allow-origin", remote.headers)
        self.assertTrue(main.local_session.local_client("127.0.0.1"))
        self.assertTrue(main.local_session.local_client("::1"))
        self.assertFalse(main.local_session.local_client("192.168.1.10"))
        self.assertFalse(main.local_session.local_client("attacker.example"))

    def test_workspace_boundary_resolves_symlinks(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder, "workspace")
            root.mkdir()
            outside = Path(folder, "private.txt")
            outside.write_text("private", encoding="utf-8")
            link = root / "linked.txt"
            try:
                link.symlink_to(outside)
            except OSError:
                self.skipTest("Symlink creation is unavailable on this system")
            self.assertFalse(main._is_within(str(link), str(root)))

    def test_private_chapter_url_and_redirect_are_rejected(self):
        for url in ("http://127.0.0.1/chapter/1", "http://[::1]/chapter/1", "http://localhost/chapter/1"):
            with self.assertRaises(ValueError):
                manhwa_scraper._validate_public_url(url)

        class Redirect:
            status_code = 302
            headers = {"Location": "http://127.0.0.1/private"}
            def close(self):
                pass

        class Session:
            def get(self, *args, **kwargs):
                return Redirect()

        with patch.object(manhwa_scraper.socket, "getaddrinfo", return_value=[(None, None, None, None, ("93.184.215.14", 80))]):
            with self.assertRaises(ValueError):
                manhwa_scraper._request_with_retry(Session(), "https://example.org/chapter/1", headers={}, max_retries=0)

    def test_project_id_traversal_rejected_and_manifest_survives_reload(self):
        with tempfile.TemporaryDirectory() as folder:
            for project_id in ("../other", r"..\other", "a/b", ".."):
                with self.assertRaises(ValueError):
                    project_manager.project_dir(project_id, folder)
            saved = project_manager.save_project({"id": "safe-project", "title": "தமிழ்"}, folder)
            loaded = project_manager.load_project("safe-project", folder)
            self.assertEqual(loaded["title"], saved["title"])
            self.assertFalse(list(Path(folder).rglob("*.tmp")))
            outside = Path(folder, "outside")
            outside.mkdir()
            link = Path(project_manager.projects_root(folder), "linked-project")
            try:
                link.symlink_to(outside, target_is_directory=True)
            except OSError:
                pass
            else:
                with self.assertRaises(ValueError):
                    project_manager.project_dir("linked-project", folder)

    def test_export_name_keeps_prior_media(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "story.mp4").write_bytes(b"previous successful export")
            self.assertEqual(video_maker._available_export_name("story", folder, folder), "story_1")
            self.assertEqual(Path(folder, "story.mp4").read_bytes(), b"previous successful export")

    def test_failed_full_voice_concat_preserves_previous_track(self):
        with tempfile.TemporaryDirectory() as folder:
            prior = Path(folder, "full_voice_track.mp3")
            prior.write_bytes(b"approved previous track")
            source = Path(folder, "clip.mp3")
            source.write_bytes(b"fixture")
            with patch.object(video_maker, "_find_ffmpeg", return_value="ffmpeg"), patch.object(video_maker, "_run_ffmpeg", side_effect=RuntimeError("decode failed")):
                with self.assertRaises(RuntimeError):
                    main._concat_audio([str(source)], str(prior))
            self.assertEqual(prior.read_bytes(), b"approved previous track")
            self.assertFalse(Path(str(prior) + ".new.mp3").exists())


if __name__ == "__main__":
    unittest.main()
