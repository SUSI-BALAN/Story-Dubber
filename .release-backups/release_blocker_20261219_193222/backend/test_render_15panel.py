"""Conservative 15-panel real FFmpeg render using local disposable fixtures."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import video_maker
import tts_engine
from test_e2e_small import ROOT, _ResourceSampler, _decode


def main_test(panel_count: int = 15) -> None:
    if panel_count not in (15, 30, 60):
        raise ValueError("panel_count must be one of 15, 30, or 60")
    ffmpeg = video_maker._find_ffmpeg()
    assert ffmpeg, "FFmpeg unavailable"
    with _ResourceSampler(), tempfile.TemporaryDirectory(prefix="story-dubber-render-15-", dir=ROOT / "output") as temp:
        workspace = Path(temp)
        panels_dir = workspace / "panels"
        panels_dir.mkdir()
        font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 52)
        blocks = []
        for index in range(1, panel_count + 1):
            image = Image.new("RGB", (540, 960), (20 + index * 5, 35 + index * 3, 55 + index * 4))
            ImageDraw.Draw(image).text((180, 440), f"PANEL {index:02d}", font=font, fill="white")
            image_path = panels_dir / f"panel_{index:04d}.png"
            image.save(image_path)
            blocks.append(
                {
                    "id": index,
                    "panel_index": index,
                    "image_path": str(image_path),
                    "original_text": f"Test dialogue {index}.",
                    "tamil_text": "சோதனை உரை",
                    "speaker": "Narrator",
                    "center_x": 0.5,
                    "center_y": 0.5,
                }
            )

        audio_path = workspace / "fixture_voice.mp3"
        subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=0.65", "-q:a", "6", str(audio_path)],
            check=True,
            capture_output=True,
            timeout=30,
        )
        duration = tts_engine._get_audio_duration(audio_path)
        audio = [
            {"id": block["id"], "audio_path": str(audio_path), "duration": duration, "text": block["tamil_text"]}
            for block in blocks
        ]
        rendered = video_maker.render_video(
            blocks,
            audio,
            mode="manhwa",
            aspect_ratio="9:16",
            output_name="fifteen-panel-safe-render",
            fps=24,
            output_dir=str(workspace / "videos"),
            audio_output_dir=str(workspace / "audio"),
            workspace_dir=str(workspace),
            editor_mode="auto",
            draft=True,
        )
        video_path = Path(rendered["video_path"])
        audio_out = Path(rendered["audio_path"])
        assert video_path.is_file() and video_path.stat().st_size > 20_000
        assert audio_out.is_file() and audio_out.stat().st_size > 500
        assert Path(rendered["srt_path"]).is_file() and Path(rendered["vtt_path"]).is_file()
        _decode(ffmpeg, video_path, video=True)
        _decode(ffmpeg, audio_out)
        print(f"PASS real {panel_count}-panel sequential render: MP4={video_path.stat().st_size:,} bytes, MP3={audio_out.stat().st_size:,} bytes")


if __name__ == "__main__":
    main_test(int(sys.argv[1]) if len(sys.argv) > 1 else 15)
