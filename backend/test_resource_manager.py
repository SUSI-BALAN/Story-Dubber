"""Focused resource admission regression checks (stdlib unittest only)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import resource_manager  # noqa: E402


class ResourceManagerAdmissionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manager = resource_manager.ResourceManager()
        self.snapshot = SimpleNamespace(ram_available_gb=8.0, vram_free_gb=3.0, disk_free_gb=10.0)

    def test_ram_rejection_returns_reason_and_does_not_reserve_slot(self) -> None:
        self.snapshot.ram_available_gb = 1.0
        with patch.object(self.manager, "snapshot", return_value=self.snapshot):
            allowed, reason = self.manager.acquire("ocr", "ram-limited", required_ram_gb=1.0)

        self.assertFalse(allowed)
        self.assertIn("available RAM", reason)
        self.assertIsNone(self.manager.active_job("ocr"))

    def test_admission_preserves_configured_four_gib_ram_reserve(self) -> None:
        self.snapshot.ram_available_gb = 3.9
        with patch.object(self.manager, "snapshot", return_value=self.snapshot):
            allowed, reason = self.manager.acquire("ocr", "below-reserve")

        self.assertFalse(allowed)
        self.assertIn("4.0 GB reserve", reason)
        self.assertIsNone(self.manager.active_job("ocr"))

    def test_vram_rejection_returns_reason_and_does_not_reserve_slot(self) -> None:
        self.snapshot.vram_free_gb = 0.5
        with (
            patch.object(self.manager, "snapshot", return_value=self.snapshot),
            patch.object(resource_manager.model_manager, "cuda_available", return_value=True),
        ):
            allowed, reason = self.manager.acquire("ocr", "vram-limited", required_vram_gb=1.0)

        self.assertFalse(allowed)
        self.assertIn("free VRAM", reason)
        self.assertIsNone(self.manager.active_job("ocr"))

    def test_render_rejection_when_disk_reserve_is_low(self) -> None:
        self.snapshot.disk_free_gb = 1.0
        with patch.object(self.manager, "snapshot", return_value=self.snapshot):
            allowed, reason = self.manager.acquire("render", "disk-limited")

        self.assertFalse(allowed)
        self.assertIn("disk space", reason)
        self.assertIsNone(self.manager.active_job("render"))

    def test_heavy_jobs_are_exclusive_except_render_child_tts(self) -> None:
        with patch.object(self.manager, "snapshot", return_value=self.snapshot):
            self.assertEqual(self.manager.acquire("ocr", "ocr-one"), (True, "ok"))
            allowed, reason = self.manager.acquire("translation", "translate-one")
            self.assertFalse(allowed)
            self.assertIn("ocr job is already active", reason)
            self.manager.release("ocr", "ocr-one")

            self.assertEqual(self.manager.acquire("render", "render-one"), (True, "ok"))
            self.assertEqual(
                self.manager.acquire("tts", "render-tts", parent_job_id="render-one"),
                (True, "ok"),
            )
            allowed, reason = self.manager.acquire("ocr", "ocr-two")
            self.assertFalse(allowed)
            self.assertIn("render job is already active", reason)
            self.manager.release("tts", "render-tts")
            self.manager.release("render", "render-one")
            self.assertEqual(self.manager.acquire("translation", "translate-two"), (True, "ok"))

    def test_acquire_reject_duplicate_and_release_slot(self) -> None:
        with patch.object(self.manager, "snapshot", return_value=self.snapshot):
            self.assertEqual(self.manager.acquire("render", "first", key="chapter"), (True, "ok"))
            allowed, reason = self.manager.acquire("render", "second", key="chapter")
            self.assertFalse(allowed)
            self.assertIn("already running", reason)
            self.manager.release("render", "first", key="chapter")
            self.assertTrue(self.manager.all_jobs_free())
            self.assertEqual(self.manager.acquire("render", "third", key="chapter"), (True, "ok"))

    def test_disk_monitor_failure_returns_critical_snapshot(self) -> None:
        healthy_ram = {"free_gb": 8, "total_gb": 16, "used_gb": 8, "percent": 50}
        healthy_vram = {"free_gb": 3, "total_gb": 4, "used_gb": 1}
        with (
            patch.object(resource_manager.model_manager, "ram_info", return_value=healthy_ram),
            patch.object(resource_manager.model_manager, "vram_info", return_value=healthy_vram),
            patch.object(resource_manager.psutil, "cpu_percent", return_value=5.0),
            patch.object(resource_manager.shutil, "disk_usage", side_effect=OSError("unavailable")),
        ):
            snapshot = self.manager.snapshot(force=True)

        self.assertEqual(snapshot.disk_free_gb, 0)
        self.assertEqual(snapshot.disk_level, resource_manager.ResourceLevel.CRITICAL)

    def test_cpu_monitor_failure_does_not_raise(self) -> None:
        healthy_ram = {"free_gb": 8, "total_gb": 16, "used_gb": 8, "percent": 50}
        healthy_vram = {"free_gb": 3, "total_gb": 4, "used_gb": 1}
        with (
            patch.object(resource_manager.model_manager, "ram_info", return_value=healthy_ram),
            patch.object(resource_manager.model_manager, "vram_info", return_value=healthy_vram),
            patch.object(resource_manager.psutil, "cpu_percent", side_effect=RuntimeError("unavailable")),
        ):
            snapshot = self.manager.snapshot(force=True)

        self.assertEqual(snapshot.cpu_percent, 100)
        self.assertTrue(any("CPU usage high" in warning for warning in snapshot.warnings))


if __name__ == "__main__":
    unittest.main()
