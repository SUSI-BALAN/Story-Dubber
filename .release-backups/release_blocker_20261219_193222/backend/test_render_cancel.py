"""Render cancellation smoke test with a real FFmpeg child and temp inputs."""

from __future__ import annotations

import concurrent.futures
import time
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

import main
import video_maker
from test_e2e_small import ROOT


def main_test() -> None:
    ffmpeg = video_maker._find_ffmpeg()
    assert ffmpeg
    with tempfile.TemporaryDirectory(prefix="story-dubber-render-cancel-", dir=ROOT / "output") as temp:
        workspace = Path(temp)
        panels = workspace / "panels"
        panels.mkdir()
        audio_path = workspace / "fixture.mp3"
        import subprocess

        subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=330:duration=1.0", "-q:a", "6", str(audio_path)],
            check=True,
            capture_output=True,
            timeout=30,
        )
        duration = main.tts_engine._get_audio_duration(audio_path)
        blocks = []
        audio = []
        for index in range(1, 16):
            image_path = panels / f"panel_{index:04d}.png"
            Image.new("RGB", (720, 1280), (index * 10, 40, 90)).save(image_path)
            blocks.append(
                {"id": index, "panel_index": index, "image_path": str(image_path), "tamil_text": "சோதனை", "original_text": "Test", "speaker": "Narrator"}
            )
            audio.append({"id": index, "audio_path": str(audio_path), "duration": duration, "text": "சோதனை"})

        client = TestClient(main.app)
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(
                video_maker.render_video,
                blocks,
                audio,
                mode="manhwa",
                aspect_ratio="9:16",
                output_name="cancelled-render",
                output_dir=str(workspace / "videos"),
                audio_output_dir=str(workspace / "audio"),
                workspace_dir=str(workspace),
                draft=True,
            )
            deadline = time.monotonic() + 15
            cancelled = False
            while time.monotonic() < deadline and not future.done():
                if video_maker.get_render_status().get("active"):
                    response = client.post("/api/render-cancel")
                    assert response.status_code == 200, response.text
                    cancelled = response.json().get("cancel_requested") is True
                    break
                time.sleep(0.02)
            assert cancelled, "Render did not reach an active state for cancellation"
            try:
                future.result(timeout=30)
            except video_maker.RenderCancelled:
                pass
            else:
                raise AssertionError("Renderer completed instead of honoring cancellation")
        status = video_maker.get_render_status()
        assert not status.get("active")
        print("PASS render cancellation: API request stopped the active FFmpeg render and released renderer state")
        client.close()


if __name__ == "__main__":
    main_test()
