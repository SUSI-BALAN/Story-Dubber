#!/usr/bin/env python3
"""Phase 1 — Native desktop testing for Tamil Story Dubber.

Tests desktop startup/shutdown, project CRUD, image/ZIP/CBZ import,
and application error handling via the FastAPI backend.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BACKEND = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend")
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

import desktop_app
import project_manager
import resource_manager

PYTHON = os.path.join(BACKEND, ".venv", "Scripts", "python.exe")
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

results: dict = {}


def test_desktop_lock():
    """Test single-instance lock acquisition, duplicate rejection, release, and stale lock reclamation."""
    lock = desktop_app.LOCK_FILE
    if lock.exists():
        lock.unlink()

    # Normal acquire
    assert desktop_app._acquire_lock() is True, "First lock acquisition failed"
    # Duplicate should be rejected
    assert desktop_app._acquire_lock() is False, "Duplicate lock should be rejected"
    # Release
    desktop_app._release_lock()
    assert not lock.exists(), "Lock file should be removed after release"

    # Re-acquire after release
    assert desktop_app._acquire_lock() is True, "Re-acquire after release failed"
    desktop_app._release_lock()

    # Stale lock (dead PID) should be reclaimed
    lock.write_text("999999999")
    assert desktop_app._acquire_lock() is True, "Stale lock should be reclaimed"
    desktop_app._release_lock()
    assert not lock.exists(), "Lock file should be removed after stale release"

    # Corrupt lock file should be reclaimed
    lock.write_text("not-a-pid")
    assert desktop_app._acquire_lock() is True, "Corrupt lock should be reclaimed"
    desktop_app._release_lock()
    assert not lock.exists(), "Lock file should be removed after corrupt release"

    results["desktop_lock"] = "PASS"


def test_server_startup_shutdown():
    """Test that the FastAPI server starts and responds to health."""
    backend_dir = str(Path(PROJECT_ROOT) / "backend")
    sys.path.insert(0, backend_dir)
    import uvicorn
    from main import app

    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=8099, log_level="error", access_log=False)
    )
    import threading

    thread = threading.Thread(target=server.run, name="phase1-test-api", daemon=True)
    thread.start()

    deadline = time.monotonic() + 30
    import urllib.request, urllib.error
    health_url = "http://127.0.0.1:8099/api/health"
    ready = False
    while time.monotonic() < deadline:
        if not thread.is_alive():
            break
        try:
            with urllib.request.urlopen(health_url, timeout=1) as resp:
                if resp.status == 200:
                    ready = True
                    break
        except (OSError, urllib.error.URLError):
            time.sleep(0.25)

    assert ready, "Server did not become ready"
    server.should_exit = True
    thread.join(timeout=10)
    results["server_startup_shutdown"] = "PASS"


def test_project_crud():
    """Test project create, open, save, delete, list via project_manager."""
    tmp = Path(tempfile.mkdtemp(prefix="phase1-project-"))
    try:
        pid = "phase1-test-project"
        data = {
            "id": pid,
            "title": "Phase 1 Test",
            "mode": "manhwa",
            "editor_mode": "auto",
            "source": "test",
            "blocks": [
                {"id": 1, "panel_index": 1, "image_path": str(tmp / "p1.png"),
                 "tamil_text": "à®ªà¯‹à®°à¯", "speaker": "Narrator",
                 "center_x": 0.5, "center_y": 0.5},
            ],
            "outputs": {},
        }
        saved = project_manager.save_project(data, str(tmp))
        assert saved["id"] == pid
        assert saved["title"] == "Phase 1 Test"
        assert len(saved["blocks"]) == 1
        results["project_create"] = "PASS"

        projects = project_manager.list_projects(str(tmp))
        assert len(projects) == 1
        assert projects[0]["id"] == pid
        results["project_list"] = "PASS"

        loaded = project_manager.load_project(pid, str(tmp))
        assert loaded is not None
        assert loaded["title"] == "Phase 1 Test"
        assert len(loaded["blocks"]) == 1
        results["project_open"] = "PASS"

        reloaded = project_manager.load_project(pid, str(tmp))
        assert len(reloaded["blocks"]) == 1
        results["project_reopen"] = "PASS"

        data2 = dict(data)
        data2["title"] = "Updated Phase 1"
        saved2 = project_manager.save_project(data2, str(tmp))
        assert saved2["title"] == "Updated Phase 1"
        results["project_save_update"] = "PASS"

        removed = project_manager.delete_project(pid, str(tmp))
        assert removed is True
        assert project_manager.load_project(pid, str(tmp)) is None
        results["project_delete"] = "PASS"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_image_import():
    """Test that panel images can be collected from scraped dir."""
    scraped = os.path.join(PROJECT_ROOT, "output", "scraped")
    images = []
    for name in sorted(os.listdir(scraped)):
        if name.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")):
            images.append(os.path.join(scraped, name))
    assert len(images) >= 218, f"Expected at least 218 panel images, found {len(images)}"
    from PIL import Image
    Image.open(images[0]).verify()
    Image.open(images[-1]).verify()
    results["image_import"] = f"PASS ({len(images)} panel images)"


def test_zip_cbz_import():
    """Test ZIP/CBZ import helper."""
    import zipfile
    from backend.main import _extract_zip, _collect_uploaded_images

    tmp = Path(tempfile.mkdtemp(prefix="phase1-zip-"))
    try:
        zip_path = tmp / "test.cbz"
        with zipfile.ZipFile(zip_path, "w") as z:
            for i in range(3):
                img = tmp / f"panel_{i+1:04d}.png"
                from PIL import Image, ImageDraw
                im = Image.new("RGB", (100, 100), (i * 50, 100, 150))
                ImageDraw.Draw(im).text((10, 10), f"P{i+1}")
                im.save(img)
                z.write(img, f"panel_{i+1:04d}.png")

        dest = tmp / "extracted"
        extracted = _extract_zip(str(zip_path), str(dest))
        assert len(extracted) == 3
        results["zip_import"] = "PASS"

        cbz_list = _collect_uploaded_images([str(zip_path)], str(tmp))
        assert len(cbz_list) == 3
        results["cbz_import"] = "PASS"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_error_handling():
    """Test API-level error handling for invalid inputs."""
    rm = resource_manager.get_resource_manager()
    allowed, reason = rm.acquire("render", "test-job-too-large", required_ram_gb=999.0)
    assert allowed is False
    assert "RAM" in reason or "ram" in reason.lower()
    results["resource_rejection"] = "PASS"

    allowed, reason = rm.acquire(
        "render", "test-job-1", key="chapter-1", required_ram_gb=0.0
    )
    assert allowed is True, reason
    allowed2, reason2 = rm.acquire("render", "test-job-2", key="chapter-1")
    assert allowed2 is False
    assert "Duplicate" in reason2
    rm.release("render", "test-job-1")
    results["duplicate_rejection"] = "PASS"

    assert project_manager._safe_project_id("../escape") == "escape"
    results["path_traversal_rejection"] = "PASS"

    results["error_handling"] = "PASS"


if __name__ == "__main__":
    tests = [
        ("desktop_lock", test_desktop_lock),
        ("server_startup_shutdown", test_server_startup_shutdown),
        ("project_crud", test_project_crud),
        ("image_import", test_image_import),
        ("zip_cbz_import", test_zip_cbz_import),
        ("error_handling", test_error_handling),
    ]
    passed = 0
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS: {name}")
            passed += 1
        except Exception as exc:  # noqa: BLE001
            print(f"FAIL: {name} — {exc}")
            failed += 1
    print(f"\nPhase 1 results: {passed} passed, {failed} failed")
    results["summary"] = {"passed": passed, "failed": failed, "total": len(tests)}

    out = os.path.join(PROJECT_ROOT, "phase1_test_results.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"Results written to {out}")
    sys.exit(1 if failed else 0)
