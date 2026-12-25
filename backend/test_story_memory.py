"""Synthetic project memory, retrieval, and offline narration regressions."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import character_manager
import main
import project_manager
import story_memory
import translator


class StoryMemoryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.workspace = folder.name

    def test_project_reads_preserve_saved_modification_time(self):
        first = "2026-12-20T10:00:00Z"
        second = "2026-12-21T10:00:00Z"
        with patch.object(project_manager, "_now", side_effect=[first, second]):
            project_manager.save_project({"id": "clock", "created_at": first}, self.workspace)
            self.assertEqual(project_manager.load_project("clock", self.workspace)["updated_at"], first)
            self.assertEqual(project_manager.list_projects(self.workspace)[0]["updated_at"], first)
            project_manager.save_project({"id": "clock", "title": "Renamed"}, self.workspace)
        self.assertEqual(project_manager.load_project("clock", self.workspace)["updated_at"], second)

    def test_legacy_load_save_reset_and_isolation(self):
        path = Path(project_manager.project_dir("legacy", self.workspace)) / "project.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"id": "legacy", "title": "Old book", "blocks": [
            {"id": 1, "text": "Hello", "tamil_text": "வணக்கம்."}
        ]}), encoding="utf-8")
        legacy = project_manager.load_project("legacy", self.workspace)
        self.assertEqual(legacy["story_memory"], story_memory.normalize_memory(None))
        memory = {"scene": "Vault", "events": "Nila found a key.", "glossary": {"key": "சாவி"}}
        request = main.SaveProjectRequest(id="legacy", story_memory=memory)
        project_manager.save_project(main._project_payload(request), self.workspace)
        project_manager.save_project({"id": "other", "story_memory": {"scene": "Dock"}}, self.workspace)
        project_manager.save_project({"id": "legacy", "title": "Edited"}, self.workspace)
        self.assertEqual(project_manager.load_project("legacy", self.workspace)["story_memory"]["scene"], "Vault")
        self.assertEqual(project_manager.load_project("other", self.workspace)["story_memory"]["events"], "")
        project_manager.save_project({"id": "legacy", "story_memory": {}}, self.workspace)
        reset = project_manager.load_project("legacy", self.workspace)
        self.assertEqual(reset["story_memory"]["scene"], "")
        self.assertEqual(reset["blocks"][0]["tamil_text"], "வணக்கம்.")

    def test_aliases_select_pronunciation_and_confirmed_voice(self):
        profile = character_manager.upsert_character(
            {"id": "nila", "name": "Nila", "aliases": "Moon, Captain Nila",
             "pronunciation": "நிலா", "role": "Female", "engine": "indicf5"},
            self.workspace,
        )
        character_manager.upsert_character({"id": "nila", "aliases": ["Moon", "Captain"]}, self.workspace)
        saved = character_manager.get_character(profile["id"], self.workspace)
        self.assertEqual(saved["pronunciation"], "நிலா")
        self.assertEqual(saved["aliases"], ["Moon", "Captain"])
        blocks = [{"character_id": "nila", "speaker_confirmed": True},
                  {"character_id": "nila", "speaker_confirmed": False, "speaker": "Narrator"}]
        main._apply_character_profiles(blocks, self.workspace)
        self.assertEqual((blocks[0]["speaker"], blocks[0]["engine"]), ("Female", "indicf5"))
        self.assertEqual(blocks[1]["speaker"], "Narrator")
        memory = story_memory.normalize_memory({"relationships": "Nila is Arun's sister.\nRavi raised Usha."})
        _, context, terms = story_memory.select_context(memory, [saved], blocks[0], "Moon arrives.", "")
        self.assertEqual(terms, {"Moon": "நிலா"})
        self.assertIn("Confirmed speaker: Nila", context)
        self.assertIn("Nila is Arun's sister.", context)
        self.assertNotIn("Ravi", context)

    def test_context_budget_excludes_unrelated_profiles_and_facts(self):
        memory = story_memory.normalize_memory({"context_budget": 100, "scene_summary": "The vault is dark.",
            "glossary": {"vault": "பெட்டகம்", "harbor": "துறைமுகம்"}})
        profiles = [{"id": "nila", "name": "Nila"}, {"id": "arun", "name": "Arun"}]
        tail, context, terms = story_memory.select_context(memory, profiles, {}, "Nila looks in the vault.", "x" * 60)
        self.assertLessEqual(len(tail) + len(context), 100)
        self.assertIn("Nila", context)
        self.assertNotIn("Arun", context)
        self.assertEqual(terms, {"Nila": "Nila", "vault": "பெட்டகம்"})
        self.assertEqual(story_memory.select_context(
            story_memory.normalize_memory({"context_budget": 0}), profiles, {}, "Nila", "tail"
        )[:2], ("", ""))

    def test_saved_page_context_cache_revisions_and_approved_narration(self):
        first = {"id": 1, "page_number": 1, "original_text": "She found a key.",
                 "tamil_text": "அவ சாவியைக் கண்டுபிடிச்சா.", "narration_approved": True}
        second = {"id": 2, "page_number": 2, "original_text": "She hid it."}
        project_manager.save_project({"id": "book-one", "mode": "book", "blocks": [first, second],
                                      "story_memory": {"scene_summary": "The key was silver."}}, self.workspace)
        project_manager.save_project({"id": "book-two", "mode": "book", "blocks": [second]}, self.workspace)

        def translate_second(project_id="book-one"):
            request = main.TranslateRequest(project_id=project_id, blocks=[dict(second)])
            return main._translate_project_blocks(request, self.workspace)

        with patch.object(translator, "_llm_tanglish_script", return_value="அவ அதை ஒளிச்சு வச்சா.") as llm:
            translate_second()
            self.assertEqual(llm.call_args.args[:2], ("She hid it.", "She found a key."))
            self.assertIn("The key was silver.", llm.call_args.kwargs["story_context"])
            self.assertIn(first["tamil_text"], llm.call_args.kwargs["story_context"])
            translate_second()
            self.assertEqual(llm.call_count, 1)
            project_manager.save_project({"id": "book-one", "story_memory": {"scene_summary": "The key was brass."}}, self.workspace)
            translate_second()
            self.assertEqual(llm.call_count, 2)
            first["tamil_text"] = "அவ சாவியை எடுத்தா."
            project_manager.save_project({"id": "book-one", "blocks": [first, second]}, self.workspace)
            translate_second()
            self.assertEqual(llm.call_count, 3)
            self.assertIn(first["tamil_text"], llm.call_args.kwargs["story_context"])
            translate_second("book-two")
            self.assertEqual(llm.call_count, 4)
            self.assertEqual(llm.call_args.args[1], "")
            self.assertFalse(llm.call_args.kwargs)
            result = translator.translate_story_blocks([dict(first)], self.workspace, mode="book")
            self.assertEqual(result[0]["tamil_text"], first["tamil_text"])
            self.assertEqual(llm.call_count, 4)

    def test_offline_memory_never_contact_external_configured_provider(self):
        blocks = [{"id": 1, "original_text": "She returned."}]
        with patch.dict("os.environ", {"STORY_DUBBER_LLM_PROVIDER": "ollama",
                                      "STORY_DUBBER_LLM_MODEL": "mock",
                                      "STORY_DUBBER_LLM_ENDPOINT": "https://example.invalid/api/generate"}), \
             patch("socket.socket.connect", side_effect=AssertionError("network disabled")) as connect, \
             patch("urllib.request.build_opener", side_effect=AssertionError("external opener")) as opener, \
             patch.object(translator, "_translate_opus_mt_dra", return_value="அவ திரும்பி வந்தா."):
            translator.translate_story_blocks(blocks, self.workspace, "offline",
                                               memory={"scene_summary": "She opens the gate."})
        self.assertEqual(blocks[0]["tamil_text"], "அவ திரும்பி வந்தா.")
        connect.assert_not_called()
        opener.assert_not_called()


if __name__ == "__main__":
    unittest.main()
