"""FastAPI responses for jobs rejected by the global heavy-work gate."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent
ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import main  # noqa: E402
import resource_manager  # noqa: E402


class APIResourceRejectionTests(unittest.TestCase):
    @patch.object(resource_manager.model_manager, "ram_info",
                  return_value={"free_gb": 10, "total_gb": 16, "used_gb": 6, "percent": 37.5})
    def test_conflicting_work_returns_http_503_and_releases_test_slot(self, _ram_info) -> None:
        manager = resource_manager.get_resource_manager()
        acquired, reason = manager.acquire("ocr", "api-test-ocr")
        self.assertTrue(acquired, reason)
        client = TestClient(main.app)
        try:
            render = client.post("/api/render", json={"blocks": [{"id": 1}]})
            self.assertEqual(render.status_code, 503, render.text)

            translation = client.post(
                "/api/translate",
                json={"blocks": [{"id": 1, "original_text": "hello"}]},
            )
            self.assertEqual(translation.status_code, 503, translation.text)

            preview = client.post(
                "/api/preview-voice",
                json={"text": "வணக்கம்", "speaker": "Narrator"},
            )
            self.assertEqual(preview.status_code, 503, preview.text)

            with tempfile.TemporaryDirectory(prefix="api-resource-reject-", dir=ROOT / "output") as temp:
                full_voice = client.post(
                    "/api/generate-full-voice",
                    json={
                        "workspace_dir": temp,
                        "blocks": [{"id": 1, "original_text": "hello", "tamil_text": "வணக்கம்"}],
                    },
                )
                self.assertEqual(full_voice.status_code, 503, full_voice.text)
        finally:
            manager.release("ocr", "api-test-ocr")
            client.close()
        self.assertTrue(manager.all_jobs_free())


if __name__ == "__main__":
    unittest.main()
