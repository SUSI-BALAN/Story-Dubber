"""Controlled panel_0009 failure and HTTP recovery without external downloads."""
import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

import main
from extractors import manhwa_scraper as scraper


class MissingPanelTests(unittest.TestCase):
    def test_renumber_does_not_overwrite_a_later_source(self):
        with tempfile.TemporaryDirectory(dir=str(Path(main.OUTPUT_DIR))) as folder:
            paths = []
            for name, color in (("panel_0001.png", "red"),
                                ("split_tmp_0001.png", "green"),
                                ("panel_0002.png", "blue")):
                path = Path(folder) / name
                Image.new("RGB", (400, 400), color).save(path)
                paths.append(str(path))
            result = scraper._renumber_panels(paths)
            self.assertEqual([Path(path).name for path in result],
                             [f"panel_{index:04d}.png" for index in (1, 2, 3)])
            self.assertEqual([Image.open(path).getpixel((0, 0)) for path in result],
                             [(255, 0, 0), (0, 128, 0), (0, 0, 255)])

    def test_cache_rejects_corrupt_image(self):
        with tempfile.TemporaryDirectory(dir=str(Path(main.OUTPUT_DIR))) as folder:
            path = Path(folder) / "panel_0001.png"
            path.write_bytes(b"not a png")
            cache = scraper._cache_path(folder, "https://example.org/chapter-1")
            scraper._write_cached_blocks(cache, "https://example.org/chapter-1", "en",
                                         [str(path)], [{"id": 1, "image_path": str(path)}])
            self.assertIsNone(scraper._load_cached_blocks(cache, "en"))

    def test_truncated_download_does_not_replace_valid_panel(self):
        with tempfile.TemporaryDirectory(dir=str(Path(main.OUTPUT_DIR))) as folder:
            target = Path(folder) / "panel_0009.png"
            Image.new("RGB", (400, 400), "red").save(target)
            before = hashlib.sha256(target.read_bytes()).hexdigest()
            partial = Path(folder) / "incomplete.part"
            partial.write_bytes(target.read_bytes()[:100])
            self.assertIsNone(scraper._save_panel_file(
                str(partial), folder, 9, "image/png", "https://example.org/9.png"))
            self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(), before)

    def test_fresh_chapter_does_not_replace_legacy_project_panel(self):
        chapter = "https://example.org/story/chapter-2"
        with tempfile.TemporaryDirectory(dir=str(Path(main.OUTPUT_DIR))) as folder:
            old = Path(folder) / "scraped" / "panel_0001.png"
            old.parent.mkdir()
            Image.new("RGB", (400, 400), "red").save(old)
            original = hashlib.sha256(old.read_bytes()).hexdigest()
            image = io.BytesIO()
            Image.new("RGB", (400, 400), "blue").save(image, format="PNG")
            class Page:
                text = "fixture"
            with (patch.object(scraper, "_fetch_static", return_value=Page()),
                  patch.object(scraper, "_collect_static_panel_urls",
                               return_value=["https://example.org/new-panel.png"]),
                  patch.object(scraper, "_validate_public_url", return_value=None),
                  patch.object(scraper, "_download_panel_stream_once",
                               side_effect=lambda _s, _u, _c, target, index:
                               scraper._save_panel_bytes(target, index, image.getvalue(), "image/png", _u)),
                  patch.object(scraper, "extract_text_from_images", return_value=[])):
                result = scraper.scrape_and_extract(chapter, workspace_dir=folder, return_meta=True)
            self.assertEqual(hashlib.sha256(old.read_bytes()).hexdigest(), original)
            self.assertEqual(len(result["blocks"]), 1)
            self.assertIn("chapter_", result["blocks"][0]["image_path"])
            self.assertTrue(scraper._valid_panel_file(result["blocks"][0]["image_path"]))
            with TestClient(main.app, base_url="http://127.0.0.1:8000",
                            client=("127.0.0.1", 50001)) as client:
                client.get("/api/session")
                listed = client.get("/api/panels", params={"workspace_dir": folder})
                self.assertEqual(listed.status_code, 200, listed.text)
                self.assertEqual(len(listed.json()["panels"]), 2)

    def test_api_reports_nine_and_recovers_without_replacing_valid_panels(self):
        chapter = "https://example.org/story/chapter-1"
        urls = [f"https://example.org/images/{i}.png" for i in range(1, 11)]
        with tempfile.TemporaryDirectory(dir=str(Path(main.OUTPUT_DIR))) as folder:
            panel_dir = Path(folder) / "scraped"
            panel_dir.mkdir()
            image = Image.new("RGB", (400, 400), "#fafafa")
            data = io.BytesIO()
            image.save(data, format="PNG")
            payload = data.getvalue()
            paths = []
            for index in range(1, 11):
                path = panel_dir / f"panel_{index:04d}.png"
                if index != 9:
                    path.write_bytes(payload)
                paths.append(str(path))
            before = {i: hashlib.sha256(Path(paths[i-1]).read_bytes()).hexdigest()
                      for i in range(1, 11) if i != 9}
            cache = scraper._cache_path(folder, chapter)
            scraper._write_cached_blocks(cache, chapter, "en", paths,
                                         [{"id": i, "image_path": path, "panel_index": i,
                                           "original_text": "", "silent": True}
                                          for i, path in enumerate(paths, 1)], source_urls=urls)
            attempts = []
            recovering = [False]

            def download(_session, _url, _chapter, target, index):
                attempts.append(index)
                if not recovering[0] or attempts.count(9) == 1:
                    return None  # incomplete response
                return scraper._save_panel_bytes(target, index, payload, "image/png", _url)

            class Page:
                text = "fixture"

            with (patch.object(scraper, "_fetch_static", return_value=Page()),
                  patch.object(scraper, "_collect_static_panel_urls", return_value=urls),
                  patch.object(scraper, "_validate_public_url", return_value=None),
                  patch.object(scraper, "_download_panel_stream_once", side_effect=download),
                  patch.object(scraper, "_retry_delay", return_value=0),
                  patch.object(scraper, "extract_text_from_images", return_value=[]),
                  patch.object(main, "release_ocr_resources")):
                with TestClient(main.app, base_url="http://127.0.0.1:8000",
                                client=("127.0.0.1", 50001)) as client:
                    token = client.get("/api/session").json()["csrf_token"]
                    def request():
                        return client.post("/api/extract/manhwa",
                                           data={"chapter_url": chapter, "workspace_dir": folder},
                                           headers={"X-Story-Dubber-CSRF": token})
                    failed = request()
                    self.assertEqual(failed.status_code, 400, failed.text)
                    self.assertIn("panel_0009", failed.json()["detail"])
                    self.assertEqual(set(attempts), {9})
                    attempts.clear()
                    recovering[0] = True
                    recovered = request()
                    self.assertEqual(recovered.status_code, 200, recovered.text)
                    self.assertEqual([block["panel_index"] for block in recovered.json()["blocks"]],
                                     list(range(1, 11)))
            self.assertTrue(scraper._valid_panel_file(paths[8]))
            self.assertEqual(before, {i: hashlib.sha256(Path(paths[i-1]).read_bytes()).hexdigest()
                                      for i in before})
            self.assertEqual(set(attempts), {9})


if __name__ == "__main__":
    unittest.main()
