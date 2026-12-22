"""Five-panel real-function smoke test; uses a disposable output workspace.

Requires the backend dependencies, cached EasyOCR English models, internet for
online translation/Edge TTS, and the bundled imageio-ffmpeg binary. Run with:
    backend/.venv/Scripts/python.exe backend/test_e2e_small.py
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import main  # noqa: E402
import video_maker  # noqa: E402


SOURCE_LINES = (
    "HELLO THERE",
    "I WILL HELP YOU",
    "WE MUST HURRY",
    "ARE YOU READY",
    "THANK YOU FRIEND",
)


class _ResourceSampler:
    """Sample real system resource snapshots throughout the small E2E run."""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.started = 0.0
        self.samples: list[dict[str, float]] = []

    def __enter__(self):
        self.started = time.monotonic()

        def sample() -> None:
            manager = main.resource_manager.get_resource_manager()
            while not self._stop.is_set():
                try:
                    snapshot = manager.snapshot(force=True)
                    self.samples.append(
                        {
                            "ram_used_gb": snapshot.ram_used_gb,
                            "ram_available_gb": snapshot.ram_available_gb,
                            "vram_used_gb": snapshot.vram_used_gb,
                            "cpu_percent": snapshot.cpu_percent,
                        }
                    )
                except Exception as exc:  # report sensor errors without masking the test
                    print(f"RESOURCE SAMPLE ERROR: {exc}")
                self._stop.wait(1.0)

        self._thread = threading.Thread(target=sample, name="e2e-resource-sampler", daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        elapsed = time.monotonic() - self.started
        if self.samples:
            print(
                "RESOURCE PEAKS "
                + json.dumps(
                    {
                        "sample_count": len(self.samples),
                        "duration_seconds": round(elapsed, 1),
                        "system_ram_used_gb": max(s["ram_used_gb"] for s in self.samples),
                        "system_ram_available_gb_min": min(s["ram_available_gb"] for s in self.samples),
                        "gpu_vram_used_gb": max(s["vram_used_gb"] for s in self.samples),
                        "cpu_percent_max_sample": max(s["cpu_percent"] for s in self.samples),
                    },
                    sort_keys=True,
                )
            )
        else:
            print(f"RESOURCE PEAKS NOT RECORDED; duration_seconds={elapsed:.1f}")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_panels(folder: Path) -> list[Path]:
    font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 58)
    paths = []
    for index, line in enumerate(SOURCE_LINES, start=1):
        image = Image.new("RGB", (960, 540), "white")
        draw = ImageDraw.Draw(image)
        bounds = draw.textbbox((0, 0), line, font=font)
        x = (image.width - (bounds[2] - bounds[0])) // 2
        draw.rounded_rectangle((70, 170, 890, 350), radius=45, outline="#222222", width=5, fill="#ffffff")
        draw.text((x, 225), line, font=font, fill="#111111")
        path = folder / f"source_{index:02d}.png"
        image.save(path, format="PNG")
        paths.append(path)
    return paths


def _decode(ffmpeg: str, path: Path, *, video: bool = False) -> None:
    command = [ffmpeg, "-hide_banner", "-v", "error", "-i", str(path)]
    if video:
        command.extend(["-map", "0:v:0", "-map", "0:a:0"])
    command.extend(["-f", "null", "-"])
    subprocess.run(command, check=True, capture_output=True, timeout=120)


def main_test() -> None:
    with _ResourceSampler(), tempfile.TemporaryDirectory(prefix="story-dubber-e2e-5panel-", dir=ROOT / "output") as temp:
        workspace = Path(temp)
        source_dir = workspace / "source-originals"
        source_dir.mkdir()
        sources = _make_panels(source_dir)
        before_hashes = {path.name: _sha256(path) for path in sources}
        client = TestClient(main.app)

        upload_files = [
            ("files", (path.name, path.read_bytes(), "image/png"))
            for path in sources
        ]
        extracted_response = client.post(
            "/api/extract/manhwa",
            data={"source_language": "en", "workspace_dir": str(workspace)},
            files=upload_files,
        )
        assert extracted_response.status_code == 200, extracted_response.text
        extracted = extracted_response.json()["blocks"]
        assert extracted and {block.get("panel_index") for block in extracted} == {1, 2, 3, 4, 5}
        assert all(block.get("image_path") for block in extracted)
        assert all(block.get("original_text", "").strip() for block in extracted)
        print(f"PASS real extraction/OCR: {len(extracted)} ordered dialogue block(s) across five panels")

        translated_response = client.post(
            "/api/translate",
            json={"blocks": extracted, "engine": "online", "workspace_dir": str(workspace)},
        )
        assert translated_response.status_code == 200, translated_response.text
        blocks = translated_response.json()["blocks"]
        assert len(blocks) == len(extracted)
        assert all(any("\u0b80" <= char <= "\u0bff" for char in block.get("tamil_text", "")) for block in blocks)
        print("PASS real online translation: all lines contain Tamil Unicode")

        profiles = (
            {"id": "e2e-male", "name": "Test Hero", "role": "Male", "default_emotion": "Neutral", "engine": "edge-tts"},
            {"id": "e2e-female", "name": "Test Friend", "role": "Female", "default_emotion": "Neutral", "engine": "edge-tts"},
        )
        for profile in profiles:
            response = client.post(
                "/api/characters",
                json={"workspace_dir": str(workspace), "character": profile},
            )
            assert response.status_code == 200, response.text
        for index, block in enumerate(blocks):
            profile = profiles[index % 2]
            block["character_id"] = profile["id"]
            block["speaker"] = profile["role"]
            block["panel_index"] = index + 1
        print("PASS character profiles saved and assigned by panel")

        preview_dir = workspace / "previews"
        original_audio_dir = main.tts_engine.AUDIO_DIR
        try:
            main.tts_engine.AUDIO_DIR = str(preview_dir)
            for profile, block in zip(profiles, (blocks[0], blocks[1])):
                response = client.post(
                    "/api/preview-voice",
                    json={"text": block["tamil_text"], "speaker": profile["role"], "engine": "edge-tts"},
                )
                assert response.status_code == 200, response.text
                preview = response.json()
                assert preview["duration"] > 0
                download = client.get(preview["audio_url"])
                assert download.status_code == 200 and (
                    download.content[:1] == b"\xff" or download.content.startswith(b"ID3")
                )
            print("PASS real individual Male/Female voice previews")
        finally:
            main.tts_engine.AUDIO_DIR = original_audio_dir

        voice_response = client.post(
            "/api/generate-full-voice",
            json={"workspace_dir": str(workspace), "title": "Five panel smoke", "mode": "manhwa", "blocks": blocks, "batch_size": 5},
        )
        assert voice_response.status_code == 200, voice_response.text
        voice = voice_response.json()
        assert voice["count"] == len(blocks) and voice["total_duration"] > 0
        full_track = Path(voice["full_voice_path"])
        assert full_track.is_file() and (full_track.read_bytes().startswith(b"ID3") or full_track.read_bytes()[:1] == b"\xff")
        blocks = voice["blocks"]
        print(f"PASS real per-line TTS and full track: {voice['count']} clips, {voice['total_duration']:.2f}s")

        render_response = client.post(
            "/api/render",
            json={
                "workspace_dir": str(workspace),
                "blocks": blocks,
                "mode": "manhwa",
                "aspect_ratio": "16:9",
                "output_name": "five-panel-smoke",
                "editor_mode": "manual",
                "subtitle_size": "small",
                "draft": True,
            },
        )
        assert render_response.status_code == 200, render_response.text
        rendered = render_response.json()
        ffmpeg = video_maker._find_ffmpeg()
        assert ffmpeg, "Bundled/system FFmpeg unavailable"
        video_path = Path(rendered["video_path"])
        audio_path = Path(rendered["audio_path"])
        assert video_path.is_file() and b"ftyp" in video_path.read_bytes()[:64]
        assert audio_path.is_file() and audio_path.stat().st_size > 500
        _decode(ffmpeg, video_path, video=True)
        _decode(ffmpeg, audio_path)
        assert Path(rendered["srt_path"]).is_file() and Path(rendered["vtt_path"]).is_file()
        assert "-->" in Path(rendered["srt_path"]).read_text(encoding="utf-8")
        print("PASS five-panel MP4/MP3/SRT/VTT export; FFmpeg decoded video and audio streams")

        saved_response = client.post(
            "/api/projects/save",
            json={
                "workspace_dir": str(workspace),
                "id": voice["project_id"],
                "title": "Five panel smoke",
                "mode": "manhwa",
                "editor_mode": "manual",
                "source": "disposable five-panel fixture",
                "blocks": blocks,
                "outputs": {
                    "mp4_url": rendered["video_url"],
                    "mp3_url": rendered["audio_url"],
                    "srt_url": rendered["srt_url"],
                    "vtt_url": rendered["vtt_url"],
                    "full_voice_url": voice["full_voice_url"],
                },
            },
        )
        assert saved_response.status_code == 200, saved_response.text
        project_id = saved_response.json()["project"]["id"]
        client.close()
        reopened_client = TestClient(main.app)
        reopened_response = reopened_client.get(
            f"/api/projects/{project_id}", params={"workspace_dir": str(workspace)}
        )
        assert reopened_response.status_code == 200, reopened_response.text
        reopened = reopened_response.json()["project"]
        assert len(reopened["blocks"]) == len(blocks)
        assert all(block.get("tamil_text") and block.get("character_id") for block in reopened["blocks"])
        assert reopened["outputs"].get("mp4_url")
        restart_check = subprocess.run(
            [
                sys.executable,
                "-c",
                "import json,sys; sys.path.insert(0,sys.argv[1]); "
                "import project_manager; p=project_manager.load_project(sys.argv[2],sys.argv[3]); "
                "assert p and p.get('blocks') and p.get('outputs',{}).get('mp4_url'); "
                "print(json.dumps({'id':p['id'],'blocks':len(p['blocks']),'mp4':bool(p['outputs']['mp4_url'])}))",
                str(BACKEND),
                project_id,
                str(workspace),
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        print(f"PASS fresh Python process reopened saved project: {restart_check.stdout.strip()}")
        assert all(_sha256(path) == before_hashes[path.name] for path in sources)
        print("PASS project save/reopen and original fixture hashes unchanged")
        print(json.dumps({"project_id": project_id, "workspace": str(workspace), "video_bytes": video_path.stat().st_size, "audio_bytes": audio_path.stat().st_size}, ensure_ascii=False))


if __name__ == "__main__":
    main_test()
