"""Input-aware cache identity and low-memory mode regressions."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

import main
import resource_manager
import translator
import tts_engine
import video_maker


class CacheIdentityTests(unittest.TestCase):
    def test_line_translation_cache_tracks_glossary_target_changes(self):
        with tempfile.TemporaryDirectory() as workspace:
            calls = []

            def fake_group(group, translators, updates, max_retries, base_delay, state):
                for item, protected in group:
                    calls.append(protected)
                    result = protected.replace("The ", "").replace(
                        "is here.", "இங்கே இருக்கிறது."
                    )
                    item["tamil_text"] = result
                    updates[translator._protected_cache_key(protected)] = result

            translator.save_glossary({"key": "சாவி"}, workspace)
            with patch.object(translator, "_build_translators", return_value=object()), \
                 patch.object(translator, "_translate_group", side_effect=fake_group):
                first = [{"original_text": "The key is here."}]
                translator.translate_items(first, workspace_dir=workspace, engine="online")
                self.assertEqual(first[0]["tamil_text"], "சாவி இங்கே இருக்கிறது.")
                self.assertEqual(len(calls), 1)

                translator.save_glossary({"key": "திறவுகோல்"}, workspace)
                second = [{"original_text": "The key is here."}]
                translator.translate_items(second, workspace_dir=workspace, engine="online")
                self.assertEqual(second[0]["tamil_text"], "திறவுகோல் இங்கே இருக்கிறது.")
                self.assertEqual(len(calls), 2)

                third = [{"original_text": "The key is here."}]
                translator.translate_items(third, workspace_dir=workspace, engine="online")
                self.assertEqual(third[0]["tamil_text"], "திறவுகோல் இங்கே இருக்கிறது.")
                self.assertEqual(len(calls), 2)

    def test_tts_fingerprint_ids_and_crash_resume_reuse(self):
        preset = {
            "gender": "female", "emotion": "Neutral", "voice": "ta-IN-PallaviNeural",
            "pitch": "+4Hz", "rate": "+2%", "volume": "+0%",
        }
        with tempfile.TemporaryDirectory() as folder:
            ref = Path(folder) / "ref.wav"
            ref.write_bytes(b"one")
            base = tts_engine._tts_fingerprint(
                "நிலா வந்தாள்.", "Female", preset, "indicf5", str(ref), "ref"
            )
            variants = []
            for field, value in (
                ("emotion", "Sad"), ("voice", "other"), ("pitch", "-2Hz"),
                ("rate", "-3%"), ("volume", "+10%"), ("gender", "male"),
            ):
                changed = dict(preset)
                changed[field] = value
                variants.append(tts_engine._tts_fingerprint(
                    "நிலா வந்தாள்.", "Female", changed, "indicf5", str(ref), "ref"
                ))
            variants.append(tts_engine._tts_fingerprint(
                "நிலா வந்தாள்.", "Female", preset, "edge-tts", str(ref), "ref"
            ))
            variants.append(tts_engine._tts_fingerprint(
                "நிலா வந்தாள்.", "Female", preset, "indicf5", str(ref), "changed"
            ))
            ref.write_bytes(b"two")
            os.utime(ref, ns=(2_000_000_000, 2_000_000_000))
            variants.append(tts_engine._tts_fingerprint(
                "நிலா வந்தாள்.", "Female", preset, "indicf5", str(ref), "ref"
            ))
            self.assertTrue(all(value != base for value in variants))

        with tempfile.TemporaryDirectory() as audio_dir:
            synthesized = []

            def fake_batch(jobs, on_done=None):
                for _text, out_path, _preset, _label in jobs:
                    Path(out_path).write_bytes(b"ID3fake-audio")
                    synthesized.append(out_path)
                    if on_done:
                        on_done(True)
                return [True for _ in jobs]

            block = {
                "id": 1, "tamil_text": "நிலா வந்தாள்.", "speaker": "Female",
                "engine": "edge-tts",
            }
            patches = (
                patch.object(tts_engine, "_synthesize_batch", side_effect=fake_batch),
                patch.object(tts_engine, "_get_audio_duration", return_value=1.5),
                patch.object(tts_engine, "_normalize_loudness", side_effect=lambda p: p),
                patch.object(tts_engine, "_is_valid_audio_file",
                             side_effect=lambda p: os.path.isfile(p)),
                patch.object(tts_engine, "cleanup_invalid_preview_files"),
                patch.object(tts_engine, "_offline_fallback",
                             side_effect=AssertionError("unexpected fallback")),
            )
            with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5]:
                first = tts_engine.generate_audio(
                    [dict(block)], audio_dir, acquire_resources=False
                )
                self.assertEqual(len(synthesized), 1)
                self.assertEqual(Path(first[0]["audio_path"]).name, "line_0001.mp3")

                resumed = tts_engine.generate_audio(
                    [dict(block)], audio_dir, acquire_resources=False
                )
                self.assertEqual(len(synthesized), 1)
                self.assertEqual(resumed[0]["audio_path"], first[0]["audio_path"])
                self.assertEqual(resumed[0]["duration"], 1.5)

                changed = dict(block, tamil_text="அவள் திரும்பினாள்.")
                tts_engine.generate_audio(
                    [changed], audio_dir, acquire_resources=False
                )
                self.assertEqual(len(synthesized), 2)

            cache = json.loads(
                Path(tts_engine._tts_cache_path(audio_dir)).read_text(encoding="utf-8")
            )
            saved = cache[tts_engine._normalize_audio_key(synthesized[0])]
            self.assertTrue(saved["fingerprint"])
            self.assertEqual(saved["duration"], 1.5)


class ResourceModeTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.manager = resource_manager.get_resource_manager()
        self.addCleanup(self.manager.set_low_memory_mode, False)

    def test_resource_mode_endpoint_and_edge_concurrency(self):
        enabled = self.client.post("/api/resource-mode", json={"low_memory": True})
        self.assertEqual(enabled.status_code, 200)
        self.assertTrue(enabled.json()["low_memory_mode"])
        self.assertEqual(tts_engine._edge_concurrency(), 1)
        status = self.client.get("/api/resource-status")
        self.assertTrue(status.json()["low_memory_mode"])

        disabled = self.client.post("/api/resource-mode", json={"low_memory": False})
        self.assertEqual(disabled.status_code, 200)
        self.assertFalse(disabled.json()["low_memory_mode"])
        self.assertEqual(
            tts_engine._edge_concurrency(), max(1, int(tts_engine.EDGE_MAX_CONCURRENCY))
        )

    def test_low_memory_limits_translation_fallback_workers(self):
        workers = []

        class FakeExecutor:
            def __init__(self, max_workers=None):
                workers.append(max_workers)

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def map(self, function, pairs):
                return [(pair, None) for pair in pairs]

        pairs = [({"original_text": "She arrived."}, "She arrived.")]
        with patch.object(self.manager, "set_low_memory_mode") as setter:
            setter.side_effect = lambda value: setattr(self.manager, "low_memory_mode", bool(value))
            self.manager.set_low_memory_mode(False)
            with patch.object(translator, "_translate_mymemory", return_value=None), \
                 patch.object(translator, "_translate_offline", return_value=None), \
                 patch.object(translator, "_translate_opus_mt_dra", return_value=None), \
                 patch.object(translator, "ThreadPoolExecutor", FakeExecutor):
                translator._translate_missing_mymemory(pairs, {}, 0)
                self.manager.set_low_memory_mode(True)
                translator._translate_missing_mymemory(pairs, {}, 0)
        self.assertEqual(workers, [max(1, translator.MYMEMORY_WORKERS), 1])


class TranslationResumeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.workspace = folder.name
        self.calls = []

    def _pages(self):
        return [
            {"id": 1, "page_number": 1, "original_text": "She arrived."},
            {"id": 2, "page_number": 2, "original_text": "She left."},
        ]

    def _provider(self, abort_on=None, fail_on=None):
        def fake_llm(text, prev_tail="", mode="book", **kwargs):
            self.calls.append(text)
            if abort_on and abort_on in text:
                raise KeyboardInterrupt("simulated crash")
            if fail_on and fail_on in text:
                return None
            if "left" in text:
                return "அவ கிளம்பினாள்."
            return "அவ வந்தாள்."

        return fake_llm

    def _offline_blockers(self):
        return (
            patch.object(translator, "_translate_single", return_value=None),
            patch.object(translator, "_translate_offline", return_value=None),
            patch.object(translator, "_translate_opus_mt_dra", return_value=None),
            patch.object(translator, "_translate_indictrans2", return_value=None),
        )

    def test_interrupted_translation_resumes_from_checkpoint(self):
        blockers = self._offline_blockers()
        with patch.object(translator, "_llm_tanglish_script",
                          side_effect=self._provider(abort_on="She left.")), \
             blockers[0], blockers[1], blockers[2], blockers[3]:
            with self.assertRaises(KeyboardInterrupt):
                translator.translate_story_blocks(
                    self._pages(), self.workspace, mode="book"
                )
        self.assertEqual(self.calls, ["She arrived.", "She left."])
        cache_path = os.path.join(
            os.path.dirname(translator._translation_cache_path(self.workspace)),
            "page_script_cache.json",
        )
        self.assertEqual(len(json.loads(Path(cache_path).read_text(encoding="utf-8"))), 1)

        self.calls.clear()
        pages = self._pages()
        with patch.object(translator, "_llm_tanglish_script",
                          side_effect=self._provider()), \
             blockers[0], blockers[1], blockers[2], blockers[3]:
            translator.translate_story_blocks(pages, self.workspace, mode="book")
        self.assertEqual(self.calls, ["She left."])
        self.assertEqual([page["tamil_text"] for page in pages],
                         ["அவ வந்தாள்.", "அவ கிளம்பினாள்."])

    def test_failed_page_retry_keeps_successful_pages_cached(self):
        blockers = self._offline_blockers()
        with patch.object(translator, "_llm_tanglish_script",
                          side_effect=self._provider(fail_on="She left.")), \
             blockers[0], blockers[1], blockers[2], blockers[3]:
            first = self._pages()
            translator.translate_story_blocks(first, self.workspace, mode="book")
        self.assertTrue(first[0]["translated"])
        self.assertTrue(first[1]["translation_failed"])
        self.assertIn("She arrived.", self.calls)

        self.calls.clear()
        second = self._pages()
        with patch.object(translator, "_llm_tanglish_script",
                          side_effect=self._provider()), \
             blockers[0], blockers[1], blockers[2], blockers[3]:
            translator.translate_story_blocks(second, self.workspace, mode="book")
        self.assertEqual(self.calls, ["She left."])
        self.assertFalse(second[1]["translation_failed"])
        self.assertEqual(second[1]["tamil_text"], "அவ கிளம்பினாள்.")


class CheckpointDurabilityTests(unittest.TestCase):
    def test_tts_journal_survives_crash_and_compacts(self):
        with tempfile.TemporaryDirectory() as folder:
            key = os.path.join(folder, "line_0001.mp3")
            tts_engine._save_tts_cache(
                folder, {key: {"fingerprint": "fp-one", "duration": 1.25}}
            )
            self.assertFalse(os.path.exists(tts_engine._tts_cache_path(folder)))
            normalized = tts_engine._normalize_audio_key(key)
            self.assertEqual(tts_engine._load_tts_cache(folder)[normalized]["fingerprint"], "fp-one")

            with open(tts_engine._tts_journal_path(folder), "a", encoding="utf-8") as handle:
                handle.write('["torn", {"fingerprint": ')
            self.assertEqual(tts_engine._load_tts_cache(folder)[normalized]["duration"], 1.25)

            tts_engine.flush_tts_cache(folder)
            self.assertFalse(os.path.exists(tts_engine._tts_journal_path(folder)))
            saved = json.loads(
                Path(tts_engine._tts_cache_path(folder)).read_text(encoding="utf-8")
            )
            self.assertEqual(saved[normalized]["fingerprint"], "fp-one")

    def test_low_memory_cleanup_unloads_local_model_only_when_enabled(self):
        manager = resource_manager.get_resource_manager()
        manager.set_low_memory_mode(False)
        self.addCleanup(manager.set_low_memory_mode, False)
        with patch.object(tts_engine.gc, "collect") as collect, \
             patch("model_manager.unload_active") as unload:
            tts_engine._low_memory_cleanup("indicf5")
            unload.assert_not_called()
            collect.assert_not_called()

            manager.set_low_memory_mode(True)
            tts_engine._low_memory_cleanup("indicf5")
            unload.assert_called_once_with("tts_local")
            collect.assert_called_once()

            unload.reset_mock()
            tts_engine._low_memory_cleanup("edge-tts")
            unload.assert_not_called()

    def test_low_memory_does_not_weaken_admission_reserve(self):
        manager = resource_manager.get_resource_manager()
        manager.set_low_memory_mode(False)
        self.addCleanup(manager.set_low_memory_mode, False)
        snapshot = SimpleNamespace(
            ram_available_gb=4.2, vram_free_gb=3.0, disk_free_gb=10.0
        )
        with patch.object(manager, "snapshot", return_value=snapshot):
            before = manager.can_start_heavy("ocr", "job-a", required_ram_gb=0.5)
            manager.set_low_memory_mode(True)
            after = manager.can_start_heavy("ocr", "job-b", required_ram_gb=0.5)
            self.assertEqual(before, after)
            self.assertFalse(after[0])
            self.assertIn("reserve", after[1])


class VideoSegmentCacheTests(unittest.TestCase):
    def test_segment_key_invalidates_only_changed_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / "panel.png"
            audio = Path(folder) / "line.mp3"
            image.write_bytes(b"image")
            audio.write_bytes(b"audio")
            base = dict(
                image_path=str(image), audio_path=str(audio), duration=2.5,
                zoom_preset="bubble", tamil_text="வரி ஒன்று.",
                subtitle_style={"color": "white", "size": 10},
                render_params={"fps": 24, "size": [1080, 1920]},
            )
            first = video_maker._segment_cache_key(**base)
            self.assertEqual(video_maker._segment_cache_key(**base), first)
            for field, value in (
                ("tamil_text", "வரி இரண்டு."),
                ("duration", 3.0),
                ("zoom_preset", "wide"),
                ("subtitle_style", {"color": "yellow", "size": 10}),
                ("render_params", {"fps": 30, "size": [1080, 1920]}),
            ):
                self.assertNotEqual(
                    video_maker._segment_cache_key(**dict(base, **{field: value})),
                    first,
                    field,
                )
            audio.write_bytes(b"changed-audio")
            self.assertNotEqual(video_maker._segment_cache_key(**base), first)


if __name__ == "__main__":
    unittest.main()
