#!/usr/bin/env python3
"""Phase 5 — Fresh-render validation.

Creates new source images and audio, bypasses segment cache,
renders 5, 15, and 60 panels, validates with ffprobe.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

BACKEND = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend")
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

import video_maker
import tts_engine
import resource_manager

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

results: dict = {}


def _make_fresh_assets(workspace: str, panel_count: int) -> tuple:
    """Create fresh panel images and audio clips in the workspace."""
    panels_dir = os.path.join(workspace, "fresh_panels")
    audio_dir = os.path.join(workspace, "fresh_audio")
    os.makedirs(panels_dir, exist_ok=True)
    os.makedirs(audio_dir, exist_ok=True)

    ffmpeg = video_maker._find_ffmpeg()
    assert ffmpeg, "FFmpeg unavailable"

    blocks = []
    audio_results = []

    for i in range(1, panel_count + 1):
        # Fresh panel image
        img_path = os.path.join(panels_dir, f"fresh_panel_{i:04d}.png")
        subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
             "-f", "lavfi", "-i",
             f"color=c=0x{i*10%256:02x}{i*20%256:02x}{i*30%256:02x}:size=540x960",
             "-frames:v", "1", img_path],
            check=True, capture_output=True, timeout=30,
        )

        # Fresh audio clip (sine wave, varying duration)
        audio_path = os.path.join(audio_dir, f"fresh_line_{i:04d}.mp3")
        duration = 0.5 + (i * 0.1)  # 0.6s to varying
        subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
             "-f", "lavfi", "-i", f"sine=frequency={440 + i*10}:duration={duration}",
             "-q:a", "6", audio_path],
            check=True, capture_output=True, timeout=30,
        )

        dur = tts_engine._get_audio_duration(audio_path)
        blocks.append({
            "id": i,
            "panel_index": i,
            "image_path": img_path,
            "original_text": f"Fresh dialogue {i}.",
            "tamil_text": "புதிய உரை",
            "speaker": "Narrator" if i % 2 == 1 else "Female",
            "center_x": 0.5,
            "center_y": 0.5,
        })
        audio_results.append({
            "id": i,
            "audio_path": audio_path,
            "duration": dur,
            "text": "புதிய உரை",
        })

    return blocks, audio_results


def _validate_with_ffprobe(video_path: str, audio_path: str) -> dict:
    """Validate video/audio streams with ffprobe."""
    ffprobe = video_maker._find_ffprobe()
    if not ffprobe:
        raise RuntimeError("FFprobe unavailable through application media-tool discovery")

    def probe(path):
        cmd = [ffprobe, "-v", "error", "-print_format", "json",
               "-show_streams", "-show_format", path]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            return {"ok": False, "stderr": r.stderr.strip()}
        return {"ok": True, "data": json.loads(r.stdout)}

    v = probe(video_path)
    a = probe(audio_path)

    report = {
        "video_probe_ok": v.get("ok", False),
        "audio_probe_ok": a.get("ok", False),
        "video_errors": v.get("stderr", ""),
        "audio_errors": a.get("stderr", ""),
    }

    if v.get("ok") and a.get("ok"):
        vd = v["data"]
        ad = a["data"]
        vs = [s for s in vd.get("streams", []) if s.get("codec_type") == "video"]
        as_ = [s for s in ad.get("streams", []) if s.get("codec_type") == "audio"]
        report["video_stream_count"] = len(vs)
        report["audio_stream_count"] = len(as_)
        report["has_valid_video_stream"] = len(vs) > 0
        report["has_valid_audio_stream"] = len(as_) > 0
        if vs:
            report["video_codec"] = vs[0].get("codec_name")
            report["video_width"] = vs[0].get("width")
            report["video_height"] = vs[0].get("height")
            report["video_duration"] = float(vs[0].get("duration", 0)) if vs[0].get("duration") else None
        if as_:
            report["audio_codec"] = as_[0].get("codec_name")
            report["audio_duration"] = float(as_[0].get("duration", 0)) if as_[0].get("duration") else None
        embedded_audio = [s for s in vd.get("streams", []) if s.get("codec_type") == "audio"]
        report["embedded_audio_stream_count"] = len(embedded_audio)
        if embedded_audio:
            report["embedded_audio_codec"] = embedded_audio[0].get("codec_name")
            report["embedded_audio_duration"] = (
                float(embedded_audio[0].get("duration", 0))
                if embedded_audio[0].get("duration") else None
            )
        fmt = vd.get("format", {})
        report["format_duration"] = float(fmt.get("duration", 0)) if fmt.get("duration") else None
        report["format_size"] = int(fmt.get("size", 0)) if fmt.get("size") else None

    report["playable"] = (
        report.get("video_probe_ok")
        and report.get("has_valid_video_stream")
        and report.get("audio_probe_ok")
        and report.get("has_valid_audio_stream")
        and report.get("embedded_audio_stream_count", 0) > 0
    )
    return report


def _tool_info(path: str | None) -> dict:
    """Record the resolved tool path/version and fail on an invalid executable."""
    if not path or not os.path.isfile(path):
        return {"available": False, "path": path}
    completed = subprocess.run(
        [path, "-version"], capture_output=True, text=True, timeout=15
    )
    first_line = completed.stdout.splitlines()[0] if completed.stdout else ""
    return {
        "available": completed.returncode == 0,
        "path": path,
        "version": first_line,
        "returncode": completed.returncode,
    }


def run_panel_count(panel_count: int) -> dict:
    """Run a fresh render for the given panel count and validate."""
    workspace = tempfile.mkdtemp(prefix=f"phase5-{panel_count}-")
    try:
        blocks, audio_results = _make_fresh_assets(workspace, panel_count)

        # Bypass segment cache: use a fresh workspace with no cache
        segments_dir = os.path.join(workspace, "videos", "segments")
        cache_dir = os.path.join(workspace, "videos", "segment_cache")
        os.makedirs(segments_dir, exist_ok=True)
        os.makedirs(cache_dir, exist_ok=True)
        # Remove any .tmp.mp4 cache files
        for f in Path(cache_dir).glob("*.tmp.mp4"):
            f.unlink()

        result = video_maker.render_video(
            blocks,
            audio_results,
            mode="manhwa",
            aspect_ratio="9:16",
            cover_image=None,
            output_name=f"fresh_{panel_count}_panel",
            fps=24,
            zoom=0.06,
            font_size="medium",
            font_color=None,
            bgm_mood="none",
            bgm_volume=12.0,
            output_dir=os.path.join(workspace, "videos"),
            audio_output_dir=os.path.join(workspace, "audio"),
            workspace_dir=workspace,
            include_silent_panels=True,
            editor_mode="auto",
            silent_duration=None,
            draft=False,
            style_preset="default",
        )

        video_path = result["video_path"]
        audio_path = result["audio_path"]
        srt_path = result.get("srt_path")
        vtt_path = result.get("vtt_path")

        probe = _validate_with_ffprobe(video_path, audio_path)

        report = {
            "panel_count": panel_count,
            "render_ok": True,
            "video_exists": os.path.isfile(video_path),
            "audio_exists": os.path.isfile(audio_path),
            "srt_exists": bool(srt_path and os.path.isfile(srt_path)),
            "vtt_exists": bool(vtt_path and os.path.isfile(vtt_path)),
            "video_size_bytes": os.path.getsize(video_path) if os.path.isfile(video_path) else 0,
            "audio_size_bytes": os.path.getsize(audio_path) if os.path.isfile(audio_path) else 0,
            "completed_panels": panel_count,
        }
        report.update(probe)

        # Verify all panels present by checking segment count in probe duration
        # Total audio duration should equal sum of all clip durations
        expected_duration = sum(ar["duration"] for ar in audio_results)
        report["expected_duration"] = round(expected_duration, 3)
        report["format_duration"] = round(report.get("format_duration", 0), 3)
        report["source_duration_delta"] = round(
            abs(report["format_duration"] - expected_duration), 3
        )
        embedded_duration = report.get("embedded_audio_duration") or 0
        video_duration = report.get("video_duration") or 0
        report["duration_match"] = (
            abs(report["format_duration"] - embedded_duration) <= 0.5
            and abs(video_duration - embedded_duration) <= 0.5
        )

        ffmpeg = video_maker._find_ffmpeg()
        if not ffmpeg:
            raise RuntimeError("FFmpeg unavailable for full output decode")
        decode = subprocess.run(
            [ffmpeg, "-v", "error", "-i", video_path, "-f", "null", "-"],
            capture_output=True, text=True, timeout=180,
        )
        report["full_decode_ok"] = decode.returncode == 0
        report["decode_errors"] = decode.stderr.strip()

        codecs_ok = report.get("video_codec") == "h264" and (
            report.get("embedded_audio_codec") in ("aac", "mp3")
        )
        resolution_ok = (
            report.get("video_width") == 1080
            and report.get("video_height") == 1920
        )
        report["codec_check"] = codecs_ok
        report["resolution_check"] = resolution_ok
        report["av_sync_seconds"] = abs(
            (report.get("video_duration") or 0)
            - (report.get("embedded_audio_duration") or 0)
        )
        report["av_sync_ok"] = report["av_sync_seconds"] <= 0.5
        report["playable"] = bool(
            report.get("playable") and report["full_decode_ok"]
            and codecs_ok and resolution_ok and report["av_sync_ok"]
            and report.get("duration_match")
        )

        return report
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


if __name__ == "__main__":
    results["tested_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    results["media_tools"] = {
        "ffmpeg": _tool_info(video_maker._find_ffmpeg()),
        "ffprobe": _tool_info(video_maker._find_ffprobe()),
    }
    all_reports = {}
    resource_samples = []
    stop_sampling = threading.Event()

    def sample_resources():
        while not stop_sampling.is_set():
            try:
                snapshot = resource_manager.get_resource_manager().snapshot(force=True)
                resource_samples.append({
                    "timestamp": snapshot.timestamp,
                    "ram_used_gb": snapshot.ram_used_gb,
                    "ram_available_gb": snapshot.ram_available_gb,
                    "vram_used_gb": snapshot.vram_used_gb,
                    "vram_free_gb": snapshot.vram_free_gb,
                    "cpu_percent": snapshot.cpu_percent,
                })
            except Exception as exc:  # noqa: BLE001
                resource_samples.append({"sample_error": str(exc)})
            stop_sampling.wait(1.0)

    baseline = resource_manager.get_resource_manager().snapshot(force=True)
    if baseline.ram_available_gb < 5.0 or baseline.vram_free_gb < 0.75:
        raise SystemExit(
            "Resource preflight stopped the render suite: "
            f"RAM free={baseline.ram_available_gb:.2f} GiB, "
            f"VRAM free={baseline.vram_free_gb:.2f} GiB"
        )

    sampler = threading.Thread(target=sample_resources, name="phase5-resource-sampler", daemon=True)
    sampler.start()
    try:
        for count in (5, 15, 60):
            print(f"Rendering {count} panels...", flush=True)
            try:
                report = run_panel_count(count)
                all_reports[count] = report
                status = "PASS" if report.get("playable") and report.get("render_ok") else "FAIL"
                print(f"  {status}: {count} panels, "
                      f"video={report.get('video_exists')}, audio={report.get('audio_exists')}, "
                      f"streams V={report.get('video_stream_count')} A={report.get('audio_stream_count')}, "
                      f"playable={report.get('playable')}, duration_match={report.get('duration_match')}", flush=True)
            except Exception as exc:  # noqa: BLE001
                print(f"  FAIL: {count} panels — {exc}", flush=True)
                all_reports[count] = {"panel_count": count, "render_ok": False, "error": str(exc)}
    finally:
        stop_sampling.set()
        sampler.join(timeout=5)

    valid_samples = [sample for sample in resource_samples if "sample_error" not in sample]
    results["resources"] = {
        "baseline": {
            "ram_used_gb": baseline.ram_used_gb,
            "ram_available_gb": baseline.ram_available_gb,
            "vram_used_gb": baseline.vram_used_gb,
            "vram_free_gb": baseline.vram_free_gb,
            "cpu_percent": baseline.cpu_percent,
        },
        "sample_count": len(valid_samples),
        "peak_ram_used_gb": max((s["ram_used_gb"] for s in valid_samples), default=None),
        "minimum_ram_available_gb": min((s["ram_available_gb"] for s in valid_samples), default=None),
        "peak_vram_used_gb": max((s["vram_used_gb"] for s in valid_samples), default=None),
        "minimum_vram_free_gb": min((s["vram_free_gb"] for s in valid_samples), default=None),
        "peak_cpu_percent": max((s["cpu_percent"] for s in valid_samples), default=None),
    }

    results["panel_reports"] = all_reports
    results["all_passed"] = len(all_reports) == 3 and all(
        "error" not in r
        and r.get("playable")
        and r.get("render_ok")
        and r.get("has_valid_video_stream")
        and r.get("has_valid_audio_stream")
        and r.get("duration_match")
        and r.get("codec_check")
        and r.get("resolution_check")
        and r.get("av_sync_ok")
        and r.get("full_decode_ok")
        for r in all_reports.values()
    )

    print(f"\nPhase 5 results: {'ALL PASS' if results['all_passed'] else 'SOME FAILED'}")
    for count in (5, 15, 60):
        r = all_reports.get(count, {})
        passed = bool(
            "error" not in r
            and r.get("render_ok")
            and r.get("playable")
            and r.get("codec_check")
            and r.get("resolution_check")
            and r.get("duration_match")
            and r.get("av_sync_ok")
            and r.get("full_decode_ok")
        )
        if not passed:
            if "error" in r:
                print(f"  {count} panels: FAIL — {r['error']}")
            else:
                print(
                    f"  {count} panels: FAIL (playable={r.get('playable')}, "
                    f"duration_match={r.get('duration_match')}, "
                    f"A/V sync={r.get('av_sync_seconds')}, "
                    f"decode={r.get('full_decode_ok')})"
                )
        else:
            print(f"  {count} panels: PASS (validated streams and full decode)")

    out = os.path.join(PROJECT_ROOT, "phase5_test_results.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"Results written to {out}")
    sys.exit(0 if results["all_passed"] else 1)
