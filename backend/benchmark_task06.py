"""Reproducible Task 06 benchmarks: caching, checkpoint cost and resumability.

Synthetic fixtures only: no network, no model downloads, no GPU models and no
full-book renders. Run from the repository root or ``backend/``::

    .\\backend\\.venv\\Scripts\\python.exe -B backend/benchmark_task06.py

The script writes ``task06_benchmark_results.json`` next to itself at the
repository root and prints a summary. Numbers include background noise from
the rest of the machine; treat them as indicative, not absolute.
"""

from __future__ import annotations

import gc
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import psutil

BACKEND = Path(__file__).resolve().parent
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))

import tts_engine  # noqa: E402
import translator  # noqa: E402
import video_maker  # noqa: E402

RESULTS_PATH = ROOT / "task06_benchmark_results.json"
PROCESS = psutil.Process(os.getpid())
LINES = 120
SEED_ENTRIES = 1000
CHECKPOINT_SAVES = 200


def rss_mb() -> float:
    return round(PROCESS.memory_info().rss / (1024 ** 2), 1)


def vram_used_mb():
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3, check=False,
        )
        if out.returncode == 0 and out.stdout.strip():
            return int(out.stdout.strip().splitlines()[0])
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


class Sampler:
    """Sample process RSS (and GPU VRAM when available) during a block."""

    def __init__(self) -> None:
        self.peak_rss = rss_mb()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.wait(0.02):
            self.peak_rss = max(self.peak_rss, rss_mb())

    def __enter__(self):
        self.vram_before = vram_used_mb()
        self._thread.start()
        return self

    def __exit__(self, *_exc):
        self._stop.set()
        self._thread.join(1)
        self.vram_after = vram_used_mb()
        return False


def _result(name, **values):
    values.update(name=name, rss_before_mb=0, peak_rss_mb=0)
    return values


def benchmark_checkpoint_writes() -> dict:
    """Before: rewrite the whole cache per line. After: journal append."""
    def legacy_save(directory: str, updates: dict) -> None:
        path = os.path.join(directory, "tts_cache.json")
        try:
            with open(path, "r", encoding="utf-8") as handle:
                merged = json.load(handle)
        except (OSError, ValueError):
            merged = {}
        merged.update(updates)
        temp = f"{path}.tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(merged, handle, ensure_ascii=False, separators=(",", ":"))
        os.replace(temp, path)

    def seed(directory: str) -> None:
        base = {
            os.path.abspath(os.path.join(directory, f"line_{i:04d}.mp3")): {
                "fingerprint": f"fp{i}", "duration": 1.0,
            }
            for i in range(SEED_ENTRIES)
        }
        with open(os.path.join(directory, "tts_cache.json"), "w", encoding="utf-8") as handle:
            json.dump(base, handle, ensure_ascii=False, separators=(",", ":"))

    def updates(directory: str):
        for i in range(SEED_ENTRIES, SEED_ENTRIES + CHECKPOINT_SAVES):
            yield {
                os.path.abspath(os.path.join(directory, f"line_{i:04d}.mp3")): {
                    "fingerprint": f"fp{i}", "duration": 1.0,
                }
            }

    output = {}
    for label, save in (("legacy_full_rewrite", legacy_save), ("journal_append", tts_engine._save_tts_cache)):
        with tempfile.TemporaryDirectory() as directory:
            seed(directory)
            with Sampler() as sampler:
                start = time.perf_counter()
                for update in updates(directory):
                    save(directory, update)
                if label == "journal_append":
                    tts_engine.flush_tts_cache(directory)
                elapsed = time.perf_counter() - start
            output[label] = {
                "saves": CHECKPOINT_SAVES,
                "seed_entries": SEED_ENTRIES,
                "seconds": round(elapsed, 4),
                "ms_per_save": round(elapsed / CHECKPOINT_SAVES * 1000, 3),
                "peak_rss_mb": sampler.peak_rss,
                "vram_delta_mb": (
                    sampler.vram_after - sampler.vram_before
                    if sampler.vram_before is not None and sampler.vram_after is not None else None
                ),
                "entries_after": len(tts_engine._load_tts_cache(directory)),
            }
    output["speedup"] = round(
        output["legacy_full_rewrite"]["seconds"] / max(output["journal_append"]["seconds"], 1e-9), 1
    )
    return output


def benchmark_translation_cache() -> dict:
    """Translate N book pages twice: the warm run must make zero LLM calls."""
    provider_calls = []

    def fake_llm(text, prev_tail="", mode="book", **kwargs):
        provider_calls.append(text)
        time.sleep(0.005)
        digits = "".join(ch for ch in text if ch.isdigit())
        return f"வரி {digits}." if digits else "வரி."

    pages = [
        {"id": i, "page_number": i, "original_text": f"Line {i}."}
        for i in range(1, LINES + 1)
    ]
    blockers = [
        patch.object(translator, "_translate_single", return_value=None),
        patch.object(translator, "_translate_offline", return_value=None),
        patch.object(translator, "_translate_opus_mt_dra", return_value=None),
        patch.object(translator, "_translate_indictrans2", return_value=None),
    ]
    runs = []
    with tempfile.TemporaryDirectory() as workspace:
        for label in ("cold", "warm"):
            provider_calls.clear()
            blocks = [dict(page) for page in pages]
            with patch.object(translator, "_llm_tanglish_script", side_effect=fake_llm), \
                    blockers[0], blockers[1], blockers[2], blockers[3]:
                with Sampler() as sampler:
                    start = time.perf_counter()
                    translator.translate_story_blocks(blocks, workspace, mode="book")
                    elapsed = time.perf_counter() - start
            translated = sum(1 for block in blocks if block.get("translated"))
            runs.append({
                "run": label,
                "pages": LINES,
                "seconds": round(elapsed, 4),
                "provider_calls": len(provider_calls),
                "translated_pages": translated,
                "peak_rss_mb": sampler.peak_rss,
            })
    return {"runs": runs, "avoided_provider_calls": runs[0]["provider_calls"] - runs[1]["provider_calls"]}


def benchmark_tts_cache() -> dict:
    """Synthesize N lines twice: the warm run must reuse every cached clip."""
    with tempfile.TemporaryDirectory() as directory:
        synthesized = []

        def fake_batch(jobs, on_done=None):
            for _text, out_path, _preset, _label in jobs:
                time.sleep(0.002)
                Path(out_path).write_bytes(b"ID3bench")
                synthesized.append(out_path)
                if on_done:
                    on_done(True)
            return [True for _ in jobs]

        def blocks():
            return [
                {"id": i, "tamil_text": f"வரி {i}.", "speaker": "Female", "engine": "edge-tts"}
                for i in range(1, LINES + 1)
            ]

        runs = []
        with patch.object(tts_engine, "_synthesize_batch", side_effect=fake_batch), \
                patch.object(tts_engine, "_get_audio_duration", return_value=1.5), \
                patch.object(tts_engine, "_normalize_loudness", side_effect=lambda path: path), \
                patch.object(tts_engine, "_is_valid_audio_file", side_effect=os.path.isfile), \
                patch.object(tts_engine, "cleanup_invalid_preview_files"), \
                patch.object(tts_engine, "_offline_fallback",
                             side_effect=AssertionError("unexpected fallback")):
            for label in ("cold", "warm"):
                synthesized.clear()
                with Sampler() as sampler:
                    start = time.perf_counter()
                    tts_engine.generate_audio(blocks(), directory, acquire_resources=False)
                    elapsed = time.perf_counter() - start
                runs.append({
                    "run": label,
                    "lines": LINES,
                    "seconds": round(elapsed, 4),
                    "synthesized_lines": len(synthesized),
                    "peak_rss_mb": sampler.peak_rss,
                })
    return {"runs": runs, "avoided_synthesis": runs[0]["synthesized_lines"] - runs[1]["synthesized_lines"]}


def benchmark_segment_invalidation() -> dict:
    """One edited line must change only its own segment cache key."""
    with tempfile.TemporaryDirectory() as directory:
        image = Path(directory) / "panel.png"
        audio = Path(directory) / "line.mp3"
        image.write_bytes(b"image")
        audio.write_bytes(b"audio")
        base = dict(
            image_path=str(image), audio_path=str(audio), duration=2.5,
            zoom_preset="bubble", tamil_text="வரி ஒன்று.",
            subtitle_style={"color": "white", "size": 10},
            render_params={"fps": 24, "size": [1080, 1920]},
        )
        first = video_maker._segment_cache_key(**base)
        stable = video_maker._segment_cache_key(**base)
        variants = {}
        for field, value in (
            ("tamil_text", "வரி இரண்டு."),
            ("duration", 3.0),
            ("zoom_preset", "wide"),
            ("subtitle_style", {"color": "yellow", "size": 10}),
            ("render_params", {"fps": 30, "size": [1080, 1920]}),
        ):
            variants[field] = video_maker._segment_cache_key(**dict(base, **{field: value})) != first
        audio.write_bytes(b"changed-audio")
        variants["audio_signature"] = video_maker._segment_cache_key(**base) != first
    return {
        "unchanged_inputs_stable": stable == first,
        "each_changed_input_invalidates": all(variants.values()),
        "variants": variants,
    }


def main() -> int:
    gc.collect()
    results = {
        "environment": {
            "python": sys.version.split()[0],
            "platform": sys.platform,
            "process_rss_mb": rss_mb(),
            "vram_used_mb": vram_used_mb(),
        },
        "checkpoint_writes": benchmark_checkpoint_writes(),
        "translation_cache": benchmark_translation_cache(),
        "tts_cache": benchmark_tts_cache(),
        "segment_cache": benchmark_segment_invalidation(),
    }
    RESULTS_PATH.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))
    print(f"\nSaved {RESULTS_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
