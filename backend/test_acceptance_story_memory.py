"""Independent story-memory acceptance across Book and Manhwa workflows."""

import io
import os
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pymupdf as fitz
from fastapi.testclient import TestClient
from PIL import Image

import main
import resource_manager
import translator


class StoryMemoryAcceptanceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.workspace = folder.name
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        snapshot = SimpleNamespace(
            ram_available_gb=8.0, vram_free_gb=3.0, disk_free_gb=10.0
        )
        snapshot_patch = patch.object(
            resource_manager.get_resource_manager(), "snapshot", return_value=snapshot
        )
        snapshot_patch.start()
        self.addCleanup(snapshot_patch.stop)
        self.llm_calls = []

        def fake_llm(text, prev_tail="", mode="book", **kwargs):
            self.llm_calls.append(
                {"text": text, "tail": prev_tail, "mode": mode, "kwargs": dict(kwargs)}
            )
            tokens = " ".join(re.findall(r"__T\d+__", text))
            if "finds the silver key" in text:
                body = "வெள்ளி சாவியைக் கண்டுபிடித்தாள்."
            elif "hides" in text and "silver key" in text:
                body = "வெள்ளி சாவியை மறைக்கிறாள்."
            elif "opens the heavy door" in text:
                body = "கனமான கதவைத் திறக்கிறாள்."
            elif "waits by the gate" in text:
                tokens = ""
                body = "Arun வாசலில் காத்திருக்கிறான்."
            elif "finds a brass key" in text:
                body = "பித்தளைச் சாவியைக் கண்டுபிடிக்கிறாள்."
            elif "smiles at" in text:
                body = "Arun சிரிக்கிறான்."
            else:
                self.fail(f"Unexpected LLM source: {text}")
            return f"{tokens} {body}".strip()

        translator_patches = (
            patch.object(translator, "_llm_tanglish_script", side_effect=fake_llm),
            patch.object(translator, "_translate_single",
                         side_effect=AssertionError("network fallback")),
            patch.object(translator, "_build_translators",
                         side_effect=AssertionError("network fallback")),
        )
        for item in translator_patches:
            item.start()
            self.addCleanup(item.stop)

    def _pdf_bytes(self):
        stream = io.BytesIO()
        with fitz.open() as document:
            for number, prose in (
                (1, "Moon finds the silver key."),
                (2, "Moon hides the silver key."),
            ):
                page = document.new_page()
                page.insert_text(
                    (60, 60),
                    f"Running Title\n{prose}\n{number}\nPublisher Name",
                )
            document.save(stream)
        return stream.getvalue()

    def _save(self, project_id, mode, blocks, memory, source):
        response = self.client.post(
            "/api/projects/save",
            json={
                "workspace_dir": self.workspace,
                "id": project_id,
                "title": f"Acceptance {mode}",
                "mode": mode,
                "source": source,
                "blocks": blocks,
                "story_memory": memory,
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["project"]

    def _reopen(self, project_id):
        response = self.client.get(
            f"/api/projects/{project_id}",
            params={"workspace_dir": self.workspace},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["project"]

    def test_book_and_manhwa_memory_saved_alias_voice_and_retranslation(self):
        profile_response = self.client.post(
            "/api/characters",
            json={
                "workspace_dir": self.workspace,
                "character": {
                    "id": "nila",
                    "name": "Nila",
                    "aliases": ["Moon"],
                    "pronunciation": "நிலா",
                    "role": "Female",
                    "gender": "female",
                    "engine": "edge-tts",
                    "pitch": "+4Hz",
                    "rate": "+2%",
                },
            },
        )
        self.assertEqual(profile_response.status_code, 200, profile_response.text)
        self.assertEqual(
            profile_response.json()["character"]["aliases"], ["Moon"]
        )

        pdf_path = Path(self.workspace) / "acceptance.pdf"
        pdf_path.write_bytes(self._pdf_bytes())
        with pdf_path.open("rb") as handle:
            extracted = self.client.post(
                "/api/extract/book",
                data={"workspace_dir": self.workspace},
                files={"file": ("acceptance.pdf", handle, "application/pdf")},
            )
        self.assertEqual(extracted.status_code, 200, extracted.text)
        book_blocks = extracted.json()["blocks"]
        self.assertEqual([block["page_number"] for block in book_blocks], [1, 2])
        self.assertEqual(
            [block["original_text"] for block in book_blocks],
            ["Moon finds the silver key.", "Moon hides the silver key."],
        )

        book_memory = {
            "character_ids": ["nila"],
            "scene_summary": "The vault holds the silver key.",
            "events": "Nila found the silver key.",
            "relationships": "Nila trusts Arun.",
            "glossary": {"Moon": "நிலா"},
        }
        book_blocks[0].update(
            character_id="nila", speaker_confirmed=True, speaker="Female"
        )
        self._save("accept-book", "book", book_blocks, book_memory, "acceptance.pdf")
        translated = self.client.post(
            "/api/translate",
            json={
                "workspace_dir": self.workspace,
                "project_id": "accept-book",
                "mode": "book",
                "engine": "online",
                "blocks": book_blocks,
            },
        )
        self.assertEqual(translated.status_code, 200, translated.text)
        book_translated = translated.json()["blocks"]
        self.assertEqual(len(book_translated), 2)
        self.assertTrue(all(block.get("translated") for block in book_translated))
        self.assertEqual(
            book_translated[0]["tamil_text"], "நிலா வெள்ளி சாவியைக் கண்டுபிடித்தாள்."
        )
        self.assertEqual(
            book_translated[1]["tamil_text"], "நிலா வெள்ளி சாவியை மறைக்கிறாள்."
        )
        self.assertEqual([call["mode"] for call in self.llm_calls], ["book", "book"])
        for call in self.llm_calls:
            self.assertIn("__T0__", call["text"])
            self.assertNotIn("Moon", call["text"])
        first_context = self.llm_calls[0]["kwargs"]["story_context"]
        self.assertIn("Nila", first_context)
        self.assertIn("The vault holds the silver key.", first_context)
        second_context = self.llm_calls[1]["kwargs"]["story_context"]
        self.assertIn("Nila", second_context)
        self.assertIn("Nila found the silver key.", second_context)

        manual = "நிலா வெள்ளிச் சாவியை முதல்ல எடுத்தாள்."
        book_translated[0].update(narration_approved=True, tamil_text=manual)
        saved = self._save(
            "accept-book", "book", book_translated, book_memory, "acceptance.pdf"
        )
        self.assertEqual(saved["blocks"][0]["tamil_text"], manual)
        reopened = self._reopen("accept-book")
        self.assertEqual(reopened["blocks"][0]["tamil_text"], manual)
        self.assertTrue(reopened["blocks"][0]["narration_approved"])
        self.assertEqual(reopened["story_memory"]["scene_summary"], book_memory["scene_summary"])

        self.llm_calls.clear()
        retranslated = self.client.post(
            "/api/translate",
            json={
                "workspace_dir": self.workspace,
                "project_id": "accept-book",
                "blocks": [dict(reopened["blocks"][1])],
            },
        )
        self.assertEqual(retranslated.status_code, 200, retranslated.text)
        self.assertEqual(len(self.llm_calls), 1)
        self.assertIn(manual, self.llm_calls[0]["kwargs"]["story_context"])
        self.assertIn("Previous approved narration", self.llm_calls[0]["kwargs"]["story_context"])
        corrected_page = retranslated.json()["blocks"][0]
        self.assertEqual(
            corrected_page["tamil_text"], "நிலா வெள்ளி சாவியை மறைக்கிறாள்."
        )

        updated_blocks = [dict(block) for block in reopened["blocks"]]
        updated_blocks[1]["tamil_text"] = corrected_page["tamil_text"]
        self._save("accept-book", "book", updated_blocks, book_memory, "acceptance.pdf")
        reopened = self._reopen("accept-book")
        self.assertEqual(reopened["blocks"][0]["tamil_text"], manual)
        self.assertEqual(
            reopened["blocks"][1]["tamil_text"], "நிலா வெள்ளி சாவியை மறைக்கிறாள்."
        )

        self.llm_calls.clear()
        approved_skip = self.client.post(
            "/api/translate",
            json={
                "workspace_dir": self.workspace,
                "project_id": "accept-book",
                "blocks": [dict(reopened["blocks"][0])],
            },
        )
        self.assertEqual(approved_skip.status_code, 200, approved_skip.text)
        self.assertEqual(approved_skip.json()["blocks"][0]["tamil_text"], manual)
        self.assertEqual(self.llm_calls, [])

        cached_retry = self.client.post(
            "/api/translate",
            json={
                "workspace_dir": self.workspace,
                "project_id": "accept-book",
                "blocks": [dict(reopened["blocks"][1])],
            },
        )
        self.assertEqual(cached_retry.status_code, 200, cached_retry.text)
        self.assertEqual(
            cached_retry.json()["blocks"][0]["tamil_text"],
            "நிலா வெள்ளி சாவியை மறைக்கிறாள்.",
        )
        self.assertEqual(self.llm_calls, [])

        manhwa_sources = [
            "Moon opens the heavy door.",
            "Arun waits by the gate.",
            "Moon finds a brass key.",
            "Arun smiles at Moon.",
        ]

        def fake_ocr(panels, source_language=None):
            self.assertEqual(len(panels), 4)
            return [
                {
                    "id": index,
                    "image_path": panels[index - 1],
                    "panel_index": index,
                    "bbox": [10, 10, 150, 50],
                    "original_text": text,
                    "speaker": "Male",
                    "center_x": 0.5,
                    "center_y": 0.2 + index * 0.1,
                }
                for index, text in enumerate(manhwa_sources, start=1)
            ]

        uploads = []
        for index in range(4):
            stream = io.BytesIO()
            Image.new("RGB", (300, 420), (25 + index * 30, 40, 65)).save(
                stream, format="PNG"
            )
            uploads.append(("files", (f"panel{index + 1}.png", stream.getvalue(), "image/png")))
        with patch.object(main, "extract_text_from_images", side_effect=fake_ocr), \
             patch.object(main, "release_ocr_resources"):
            manhwa_response = self.client.post(
                "/api/extract/manhwa",
                data={"workspace_dir": self.workspace},
                files=uploads,
            )
        self.assertEqual(manhwa_response.status_code, 200, manhwa_response.text)
        manhwa_blocks = manhwa_response.json()["blocks"]
        self.assertEqual(len(manhwa_blocks), 4)
        self.assertEqual(
            [block["original_text"] for block in manhwa_blocks], manhwa_sources
        )
        self.assertEqual([block["panel_index"] for block in manhwa_blocks], [1, 2, 3, 4])

        manhwa_memory = {
            "character_ids": ["nila"],
            "scene_summary": "Harbor at dawn.",
            "events": "Arun keeps watch by the harbor.",
            "glossary": {"Moon": "நிலா"},
        }
        self._save("accept-manhwa", "manhwa", manhwa_blocks, manhwa_memory, "panels")
        self.llm_calls.clear()
        manhwa_translated = self.client.post(
            "/api/translate",
            json={
                "workspace_dir": self.workspace,
                "project_id": "accept-manhwa",
                "mode": "manhwa",
                "blocks": manhwa_blocks,
            },
        )
        self.assertEqual(manhwa_translated.status_code, 200, manhwa_translated.text)
        manhwa_results = manhwa_translated.json()["blocks"]
        self.assertEqual(len(manhwa_results), 4)
        self.assertEqual(
            [block["tamil_text"] for block in manhwa_results],
            [
                "நிலா கனமான கதவைத் திறக்கிறாள்.",
                "Arun வாசலில் காத்திருக்கிறான்.",
                "நிலா பித்தளைச் சாவியைக் கண்டுபிடிக்கிறாள்.",
                "நிலா Arun சிரிக்கிறான்.",
            ],
        )
        self.assertEqual(len(self.llm_calls), 4)
        self.assertTrue(all(call["mode"] == "manhwa" for call in self.llm_calls))
        for call in self.llm_calls:
            context = call["kwargs"]["story_context"]
            self.assertNotIn("vault", context.lower())
            self.assertNotIn(manual, context)
        first_manhwa_context = self.llm_calls[0]["kwargs"]["story_context"]
        self.assertIn("Harbor at dawn.", first_manhwa_context)
        self.assertIn("Nila", first_manhwa_context)

        self._save("accept-manhwa", "manhwa", manhwa_results, manhwa_memory, "panels")
        reopened_manhwa = self._reopen("accept-manhwa")
        self.assertEqual(
            [block["tamil_text"] for block in reopened_manhwa["blocks"]],
            [block["tamil_text"] for block in manhwa_results],
        )
        self.assertEqual(reopened_manhwa["story_memory"]["scene_summary"], "Harbor at dawn.")

        captured_blocks = []

        def fake_tts(blocks, audio_dir, emotion_override=None, **kwargs):
            self.assertFalse(kwargs.get("acquire_resources"))
            captured_blocks.extend(blocks)
            results = []
            for block in blocks:
                out_path = Path(audio_dir) / f"line_{int(block['id']):04d}.mp3"
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(b"ID3acceptance")
                results.append(
                    {
                        "id": block["id"],
                        "speaker": block.get("speaker"),
                        "emotion": block.get("emotion") or "Neutral",
                        "text": block.get("tamil_text"),
                        "audio_path": str(out_path),
                        "engine": "edge-tts",
                        "duration": 1.0,
                    }
                )
            return results

        def fake_concat(paths, out_path, *_args, **_kwargs):
            Path(out_path).write_bytes(b"ID3track")
            return out_path

        with patch.object(main.tts_engine, "generate_audio", side_effect=fake_tts), \
             patch.object(main, "_concat_audio", side_effect=fake_concat):
            voice = self.client.post(
                "/api/generate-full-voice",
                json={
                    "workspace_dir": self.workspace,
                    "project_id": "accept-book",
                    "default_voice_engine": "edge-tts",
                },
            )
        self.assertEqual(voice.status_code, 200, voice.text)
        assigned = next(block for block in captured_blocks if block["id"] == 1)
        self.assertEqual(assigned["character_id"], "nila")
        self.assertTrue(assigned["speaker_confirmed"])
        self.assertEqual(assigned["speaker"], "Female")
        self.assertEqual(assigned["engine"], "edge-tts")
        self.assertEqual(assigned["pitch"], "+4Hz")
        self.assertEqual(assigned["rate"], "+2%")
        self.assertEqual(voice.json()["count"], 2)
        self.assertEqual(voice.json()["job"]["status"], "completed")


if __name__ == "__main__":
    unittest.main()
