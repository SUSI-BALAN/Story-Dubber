"""Measure and decode the generated Task 09 media without ffprobe."""
import json
import re
import subprocess
from pathlib import Path

import tts_engine
import video_maker

root = Path(__file__).resolve().parents[1] / "output" / "task09_live"
ffmpeg = video_maker._find_ffmpeg()
results = []
for stem in ("task09-book-fixed", "task09-panels"):
    matches = sorted((root / "videos").glob(f"{stem}*.mp4"), key=lambda path: path.stat().st_mtime)
    video = matches[-1] if matches else root / "videos" / f"{stem}.mp4"
    actual_stem = video.stem
    audio = root / "audio" / f"{actual_stem}.mp3"
    if not video.exists() or not audio.exists():
        continue
    probe = subprocess.run([ffmpeg, "-hide_banner", "-i", str(video)], capture_output=True, text=True)
    match = re.search(r"Duration: (\d+):(\d+):([\d.]+)", probe.stderr)
    video_duration = sum(float(value) * factor for value, factor in zip(match.groups(), (3600, 60, 1))) if match else None
    decoded = subprocess.run([ffmpeg, "-v", "error", "-i", str(video), "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"], capture_output=True, timeout=90)
    srt = (root / "videos" / f"{actual_stem}.srt").read_text(encoding="utf-8")
    vtt = (root / "videos" / f"{actual_stem}.vtt").read_text(encoding="utf-8")
    results.append({"stem": actual_stem, "mp4_seconds": video_duration, "mp3_seconds": tts_engine._get_audio_duration(audio),
                    "decode_exit": decoded.returncode, "srt_cues": re.findall(r"\d\d:\d\d:\d\d,\d\d\d --> \d\d:\d\d:\d\d,\d\d\d", srt),
                    "vtt_cues": re.findall(r"\d\d:\d\d:\d\d\.\d\d\d --> \d\d:\d\d:\d\d\.\d\d\d", vtt)})
print(json.dumps(results))
