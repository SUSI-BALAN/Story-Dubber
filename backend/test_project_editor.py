"""Isolated integration checks for project persistence, voice tracks and timelines.

Run from the repository root with ``python backend/test_project_editor.py``.
The test uses a temporary workspace and deterministic FFmpeg audio fixtures;
no translation or network TTS service is contacted.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import main  # noqa: E402
import video_maker  # noqa: E402


def _assert_container(path: Path, marker: bytes) -> None:
    assert path.is_file() and path.stat().st_size > 500, f"Missing/empty artifact: {path}"
    assert marker in path.read_bytes()[:64], f"Invalid media container: {path}"


def _decode_media(ffmpeg: str, path: Path, *, video_with_audio: bool = False) -> None:
    command = [ffmpeg, "-hide_banner", "-v", "error", "-i", str(path)]
    if video_with_audio:
        command.extend(["-map", "0:v:0", "-map", "0:a:0"])
    command.extend(["-f", "null", "-"])
    subprocess.run(command, check=True, capture_output=True, timeout=90)


@patch.object(main.resource_manager.model_manager, "ram_info",
              return_value={"free_gb": 10, "total_gb": 16, "used_gb": 6, "percent": 37.5})
def main_test(_ram_info) -> int:
    ffmpeg = video_maker._find_ffmpeg()
    assert ffmpeg, "FFmpeg is required for the project editor integration test"
    with tempfile.TemporaryDirectory(prefix="story-dubber-project-test-") as temp:
        workspace = Path(temp)
        panels = workspace / "panels"
        panels.mkdir()
        images = []
        for number, color in ((1, "#34495e"), (2, "#7f3c56")):
            image_path = panels / f"panel_{number:04d}.png"
            Image.new("RGB", (640, 360), color).save(image_path)
            images.append(str(image_path))

        audio_fixtures = {}
        for block_id, frequency in ((1, 440), (2, 660)):
            audio_path = workspace / f"line_{block_id}.mp3"
            subprocess.run(
                [ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                 f"sine=frequency={frequency}:duration=0.55", "-q:a", "5", str(audio_path)],
                check=True,
            )
            audio_fixtures[block_id] = str(audio_path)

        def fake_generate_audio(blocks, output_dir, emotion_override=None, **kwargs):
            Path(output_dir).mkdir(parents=True, exist_ok=True)
            return [{"id": block["id"], "audio_path": audio_fixtures[block["id"]],
                     "duration": 0.55, "text": block["tamil_text"],
                     "speaker": block["speaker"], "emotion": "Neutral"}
                    for block in blocks if block.get("tamil_text")]

        client = TestClient(main.app)
        blocks = [
            {"id": 1, "text": "First line", "tamil_text": "முதல் வரி", "speaker": "Narrator",
             "image_path": images[0], "panel_index": 1, "custom_duration": 0.8,
             "zoom_preset": "wide", "center_x": 0.5, "center_y": 0.5,
             "translation_failed": True, "translation_review": ["Missing or changed number or date"]},
            {"id": 2, "text": "Second line", "tamil_text": "இரண்டாம் வரி", "speaker": "Female",
             "image_path": images[1], "panel_index": 2, "custom_duration": 1.1,
             "zoom_preset": "pan_down", "center_x": 0.5, "center_y": 0.5},
        ]
        common = {"workspace_dir": str(workspace)}
        saved = client.post("/api/projects/save", json={**common, "id": "editor-check",
            "title": "Editor check", "mode": "manhwa", "editor_mode": "manual",
            "source": "fixture", "blocks": blocks})
        assert saved.status_code == 200, saved.text
        manifest_path = workspace / "projects" / "editor-check" / "project.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert [b["tamil_text"] for b in manifest["blocks"]] == ["முதல் வரி", "இரண்டாம் வரி"]
        assert [b["image_path"] for b in manifest["blocks"]] == images
        assert [(b["custom_duration"], b["zoom_preset"]) for b in manifest["blocks"]] == [(0.8, "wide"), (1.1, "pan_down")]
        loaded = client.get("/api/projects/editor-check", params=common)
        assert loaded.status_code == 200, loaded.text
        restored = loaded.json()["project"]
        for expected, actual in zip(manifest["blocks"], restored["blocks"]):
            for field in ("id", "text", "tamil_text", "image_path", "panel_index",
                          "custom_duration", "zoom_preset", "translation_failed", "translation_review"):
                assert actual.get(field) == expected.get(field), (
                    f"Reload changed {field}: {actual.get(field)!r} != {expected.get(field)!r}"
                )
        print("PASS project.json save and GET reload preserve Tamil text, panels and overrides")

        with patch.object(main.tts_engine, "generate_audio", side_effect=fake_generate_audio):
            voice = client.post("/api/generate-full-voice", json={**common,
                "project_id": "editor-check", "batch_size": 1})
        assert voice.status_code == 200, voice.text
        voice_data = voice.json()
        assert voice_data["count"] == 2 and len(voice_data["lines"]) == 2
        for line in voice_data["lines"]:
            _assert_container(Path(line["audio_path"]), b"ID3")
        full_track = Path(voice_data["full_voice_path"])
        _assert_container(full_track, b"ID3")
        measured = voice_data["full_voice_cues"]
        assert len(measured) == 2 and measured[0]["start"] == 0
        assert measured[1]["start"] > measured[0]["end"]
        assert measured[0]["pause_after"] > 0
        assert abs(measured[-1]["end"] - voice_data["total_duration"]) < 0.08
        reopened = client.get("/api/projects/editor-check", params=common).json()["project"]
        assert reopened["full_voice_cues"] == measured
        print("PASS individual line clips and merged full_voice_track.mp3")

        audio_results = [{"id": b["id"], "audio_path": audio_fixtures[b["id"]],
                          "duration": 0.55, "text": b["tamil_text"]} for b in blocks]
        for editor_mode, durations in (("auto", (0.55, 0.55)), ("manual", (0.8, 1.1))):
            cues = video_maker._subtitle_cues(blocks, audio_results, "manhwa",
                                               editor_mode=editor_mode)
            observed = tuple(round(end - start, 2) for start, end, _ in cues)
            assert observed == durations, f"{editor_mode} panel/audio timing mismatch: {observed}"
            rendered = video_maker.render_video(
                [dict(block) for block in blocks], audio_results, mode="manhwa",
                aspect_ratio="16:9", output_name=f"timeline-{editor_mode}",
                output_dir=str(workspace / "videos"), audio_output_dir=str(workspace / "audio"),
                workspace_dir=str(workspace), editor_mode=editor_mode, silent_duration=0.2,
            )
            for key, marker in (("video_path", b"ftyp"), ("audio_path", b"ID3")):
                _assert_container(Path(rendered[key]), marker)
            _decode_media(ffmpeg, Path(rendered["video_path"]), video_with_audio=True)
            _decode_media(ffmpeg, Path(rendered["audio_path"]))
            for key in ("srt_path", "vtt_path"):
                assert Path(rendered[key]).is_file() and Path(rendered[key]).stat().st_size > 0
            print(f"PASS {editor_mode} panel timing and MP4/MP3/SRT/VTT exports")

    print("ALL PROJECT EDITOR CHECKS PASSED")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main_test())
    except Exception as exc:
        print(f"PROJECT EDITOR TEST FAILURE: {exc}", file=sys.stderr)
        raise
