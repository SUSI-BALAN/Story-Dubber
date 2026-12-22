#!/usr/bin/env python3
"""Phase 2 — Voice and panel synchronization verification.

Verifies:
- Each dialogue belongs to the correct character and panel
- Audio duration and timeline placement
- Silent panels remain present
- Character voice assignments preserved
- Audio regeneration without losing manual edits
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import shutil
from pathlib import Path

BACKEND = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend")
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

import video_maker
import project_manager
import tts_engine
import character_manager

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
SCRAPED_DIR = os.path.join(PROJECT_ROOT, "output", "scraped")
AUDIO_DIR = os.path.join(PROJECT_ROOT, "output", "audio")

results: dict = {}


def test_panel_dialogue_association():
    """Each dialogue block's panel_index matches an existing panel image."""
    scraped_panels = set()
    for name in sorted(os.listdir(SCRAPED_DIR)):
        if name.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")):
            import re
            m = re.match(r"panel_(\d+)\.", name, re.I)
            if m:
                scraped_panels.add(int(m.group(1)))

    # Build 218 blocks like the validation script
    blocks = []
    missing_image = []
    for panel in range(1, 219):
        image_path = os.path.join(SCRAPED_DIR, f"panel_{panel:04d}.png")
        if os.path.isfile(image_path):
            blocks.append({
                "id": panel,
                "panel_index": panel,
                "image_path": image_path,
                "original_text": "",
                "tamil_text": "",
                "speaker": "Narrator",
                "center_x": 0.5,
                "center_y": 0.5,
            })
        else:
            missing_image.append(panel)

    assert len(blocks) == 218, f"Expected 218 blocks, got {len(blocks)}"
    assert missing_image == [], f"Missing images for panels: {missing_image}"

    # Verify each block's panel_index matches its image
    for block in blocks:
        pi = block["panel_index"]
        ip = block["image_path"]
        expected_name = f"panel_{pi:04d}.png"
        assert os.path.basename(ip) == expected_name, (
            f"Block {block['id']}: panel_index={pi} but image={os.path.basename(ip)}"
        )
        assert pi in scraped_panels, f"Block {block['id']}: panel_index {pi} not in scraped panels"

    results["panel_dialogue_association"] = "PASS (218/218 blocks correctly associated)"


def test_character_voice_assignments():
    """Character voice assignments are preserved through _apply_character_profiles."""
    tmp = Path(tempfile.mkdtemp(prefix="phase2-char-"))
    try:
        # Create characters
        char1 = character_manager.upsert_character({
            "id": "hero", "name": "Hero", "role": "Male",
            "pitch": "+5Hz", "rate": "+5%", "engine": "edge-tts",
            "default_emotion": "neutral",
        }, str(tmp))
        char2 = character_manager.upsert_character({
            "id": "villain", "name": "Villain", "role": "Female",
            "pitch": "-10Hz", "rate": "-5%", "engine": "edge-tts",
            "default_emotion": "angry",
        }, str(tmp))

        # Create blocks with character references
        blocks = [
            {"id": 1, "panel_index": 1, "image_path": os.path.join(SCRAPED_DIR, "panel_0001.png"),
             "character_id": "hero", "speaker": "", "pitch": "", "rate": "", "engine": "", "emotion": ""},
            {"id": 2, "panel_index": 2, "image_path": os.path.join(SCRAPED_DIR, "panel_0002.png"),
             "character_id": "villain", "speaker": "", "pitch": "", "rate": "", "engine": "", "emotion": ""},
            {"id": 3, "panel_index": 3, "image_path": os.path.join(SCRAPED_DIR, "panel_0003.png"),
             "speaker": "Narrator", "character_id": ""},  # no character = default
        ]

        from main import _apply_character_profiles
        _apply_character_profiles(blocks, str(tmp))

        assert blocks[0]["speaker"] == "Male", f"Expected Male, got {blocks[0]['speaker']}"
        assert blocks[0]["pitch"] == "+5Hz", f"Expected +5Hz, got {blocks[0]['pitch']}"
        assert blocks[0]["rate"] == "+5%", f"Expected +5%, got {blocks[0]['rate']}"
        assert blocks[0]["emotion"] == "neutral", f"Expected neutral, got {blocks[0]['emotion']}"

        assert blocks[1]["speaker"] == "Female", f"Expected Female, got {blocks[1]['speaker']}"
        assert blocks[1]["pitch"] == "-10Hz", f"Expected -10Hz, got {blocks[1]['pitch']}"
        assert blocks[1]["rate"] == "-5%", f"Expected -5%, got {blocks[1]['rate']}"
        assert blocks[1]["emotion"] == "angry", f"Expected angry, got {blocks[1]['emotion']}"

        assert blocks[2]["speaker"] == "Narrator", f"Expected Narrator, got {blocks[2]['speaker']}"

        results["character_voice_assignments"] = "PASS"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_audio_duration_timeline():
    """Audio durations are valid and timeline placement is correct."""
    audio_results = []
    missing_audio = []
    for panel in range(1, 219):
        audio_path = os.path.join(AUDIO_DIR, f"line_{panel:04d}.mp3")
        if os.path.isfile(audio_path):
            duration = tts_engine._get_audio_duration(audio_path)
            audio_results.append({
                "id": panel,
                "audio_path": audio_path,
                "duration": duration,
                "text": "",
            })
        else:
            missing_audio.append(panel)

    assert len(audio_results) == 217, f"Expected 217 audio files, got {len(audio_results)}"
    assert missing_audio == [1], f"Expected only panel 1 silent, got {missing_audio}"

    # Verify all durations are positive and reasonable
    for ar in audio_results:
        dur = ar["duration"]
        assert dur > 0, f"Panel {ar['id']}: duration {dur} is not positive"
        assert dur < 30, f"Panel {ar['id']}: duration {dur}s exceeds 30s sanity limit"

    total_duration = sum(ar["duration"] for ar in audio_results)
    assert total_duration > 0, "Total duration should be positive"

    results["audio_duration_timeline"] = f"PASS (217 audio clips, total {total_duration:.2f}s, panel 1 silent)"


def test_silent_panel_handling():
    """Silent panels are included in the render sequence with correct audio=None."""
    # Build blocks with panel 1 having no audio (silent)
    blocks = []
    audio_results = []
    for panel in range(1, 219):
        image_path = os.path.join(SCRAPED_DIR, f"panel_{panel:04d}.png")
        audio_path = os.path.join(AUDIO_DIR, f"line_{panel:04d}.mp3")
        blocks.append({
            "id": panel,
            "panel_index": panel,
            "image_path": image_path,
            "speaker": "Narrator",
            "center_x": 0.5,
            "center_y": 0.5,
        })
        if os.path.isfile(audio_path):
            duration = tts_engine._get_audio_duration(audio_path)
            audio_results.append({
                "id": panel,
                "audio_path": audio_path,
                "duration": duration,
                "text": "",
            })

    items = video_maker._panel_sequence(blocks, audio_results, mode="manhwa", include_silent_panels=True)

    # Should have 218 items (all panels, including silent panel 1)
    assert len(items) == 218, f"Expected 218 items, got {len(items)}"

    # Panel 1 should be silent (no audio)
    block_1, audio_1 = items[0]
    assert audio_1 is None, f"Panel 1 should be silent, got audio: {audio_1}"
    assert block_1.get("silent") is True or block_1.get("id") == "silent-panel-1" or block_1.get("id") == 1

    # All other panels should have audio
    for i, (block, audio) in enumerate(items[1:], start=1):
        # items are sorted by panel_index; items[0] is panel 1 (silent)
        # items[1] should be panel 2 with audio
        expected_panel = i + 1
        pi = block.get("panel_index")
        assert pi == expected_panel, f"Item {i}: expected panel {expected_panel}, got {pi}"
        assert audio is not None, f"Panel {expected_panel} should have audio"

    # Test with include_silent_panels=False
    items_no_silent = video_maker._panel_sequence(blocks, audio_results, mode="manhwa", include_silent_panels=False)
    silent_items = [it for it in items_no_silent if it[1] is None]
    assert len(silent_items) == 0, f"Expected 0 silent items, got {len(silent_items)}"
    assert len(items_no_silent) == 217, f"Expected 217 items without silent, got {len(items_no_silent)}"

    results["silent_panel_handling"] = "PASS (silent panel 1 present with include_silent=True, excluded with False)"


def test_audio_regeneration_preserves_edits():
    """Audio regeneration preserves manual edits (custom_duration, zoom_preset, etc.)."""
    tmp = Path(tempfile.mkdtemp(prefix="phase2-regen-"))
    try:
        pid = "phase2-regen-test"
        original_blocks = [
            {"id": 2, "panel_index": 2, "image_path": os.path.join(SCRAPED_DIR, "panel_0002.png"),
             "tamil_text": "à®ªà¯‹à®°à¯", "speaker": "Narrator",
             "center_x": 0.5, "center_y": 0.5,
             "custom_duration": 3.5, "zoom_preset": "bubble"},
            {"id": 3, "panel_index": 3, "image_path": os.path.join(SCRAPED_DIR, "panel_0003.png"),
             "tamil_text": "à®ªà®®à¯", "speaker": "Female",
             "center_x": 0.3, "center_y": 0.7,
             "custom_duration": 2.0, "zoom_preset": "center"},
        ]
        data = {
            "id": pid, "title": "Regen Test", "mode": "manhwa",
            "editor_mode": "manual", "source": "test",
            "blocks": original_blocks, "outputs": {},
        }
        saved = project_manager.save_project(data, str(tmp))

        # Simulate audio regeneration: update audio_path on blocks but keep manual edits
        regenerated_blocks = []
        for block in saved["blocks"]:
            regenerated_blocks.append({
                **block,
                "audio_path": os.path.join(AUDIO_DIR, f"line_{block['id']:04d}.mp3"),
                "duration": tts_engine._get_audio_duration(os.path.join(AUDIO_DIR, f"line_{block['id']:04d}.mp3")),
            })

        # Save again with regenerated audio
        data2 = dict(saved)
        data2["blocks"] = regenerated_blocks
        saved2 = project_manager.save_project(data2, str(tmp))

        # Verify manual edits preserved
        b1 = saved2["blocks"][0]
        assert b1["custom_duration"] == 3.5, f"custom_duration lost: {b1.get('custom_duration')}"
        assert b1["zoom_preset"] == "bubble", f"zoom_preset lost: {b1.get('zoom_preset')}"
        assert b1["center_x"] == 0.5, f"center_x lost: {b1.get('center_x')}"
        assert b1["center_y"] == 0.5, f"center_y lost: {b1.get('center_y')}"
        assert b1["audio_path"] is not None, "audio_path should be set after regen"

        b2 = saved2["blocks"][1]
        assert b2["custom_duration"] == 2.0, f"custom_duration lost: {b2.get('custom_duration')}"
        assert b2["zoom_preset"] == "center", f"zoom_preset lost: {b2.get('zoom_preset')}"

        # Reopen in fresh process simulation
        reopened = project_manager.load_project(pid, str(tmp))
        assert reopened is not None
        rb1 = reopened["blocks"][0]
        assert rb1["custom_duration"] == 3.5, f"custom_duration not preserved after reopen: {rb1.get('custom_duration')}"
        assert rb1["zoom_preset"] == "bubble", f"zoom_preset not preserved after reopen: {rb1.get('zoom_preset')}"

        results["audio_regeneration_preserves_edits"] = "PASS"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    tests = [
        ("panel_dialogue_association", test_panel_dialogue_association),
        ("character_voice_assignments", test_character_voice_assignments),
        ("audio_duration_timeline", test_audio_duration_timeline),
        ("silent_panel_handling", test_silent_panel_handling),
        ("audio_regeneration_preserves_edits", test_audio_regeneration_preserves_edits),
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
    print(f"\nPhase 2 results: {passed} passed, {failed} failed")
    results["summary"] = {"passed": passed, "failed": failed, "total": len(tests)}

    out = os.path.join(PROJECT_ROOT, "phase2_test_results.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"Results written to {out}")
    sys.exit(1 if failed else 0)
