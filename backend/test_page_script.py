"""Focused tests for page narration translation and TTS line formatting."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf as fitz
import project_manager
import translator
from benchmark_narration import CASES, run
from extractors.book_parser import extract_book_blocks
from narration_quality import narration_issues


class PageScriptTests(unittest.TestCase):
    def setUp(self):
        # Mocked providers stand in for configured endpoints and installed models.
        self.enterContext(patch.object(translator, "_provider_skip_reason", return_value=None))
        self.enterContext(patch.object(translator, "_GOOGLE_COOLDOWN_UNTIL", 0.0))

    def test_synthetic_reference_suite_covers_both_modes_without_exact_matching(self):
        self.assertEqual({case[0] for case in CASES}, {"book", "manhwa"})
        references = run("references")["cases"]
        self.assertEqual(len(references), 24)
        self.assertFalse([case for case in references if case["heuristics"]])
        self.assertEqual(narration_issues("The jar has 12 beads.", "ஜாடியில் ௧௨ மணிகள் இருக்கு."), [])

    def test_suspicious_candidate_becomes_unapproved_draft(self):
        source = "The clerk gave Maya 12 coins."
        manual = "Mayaகிட்ட 12 காசு கொடுத்தாங்க.\n"
        items = [{"original_text": source, "tamil_text": manual}]
        with tempfile.TemporaryDirectory() as workspace, \
             patch.object(translator, "_llm_tanglish_script", return_value="அவ வந்தா. அவ வந்தா. 你好"), \
             patch.object(translator, "_translate_single", return_value=""), \
             patch.object(translator, "_translate_offline", return_value=None), \
             patch.object(translator, "_translate_indictrans2", return_value=None), \
             patch.object(translator, "_translate_opus_mt_dra", return_value=None):
            translator.translate_story_blocks(items, workspace)
        self.assertEqual(items[0]["original_text"], source)
        self.assertIn("அவ வந்தா", items[0]["tamil_text"])
        self.assertFalse(items[0]["translation_failed"])
        self.assertIs(items[0]["narration_approved"], False)
        self.assertTrue({"Repeated narration sentence", "Unexpected language fragment",
                         "Missing or changed number or date", "Possible missing name or acronym"}
                        <= set(items[0]["translation_review"]))

    def test_quality_flags_untranslated_passage_and_accepts_alternative(self):
        source = "The door did not open."
        self.assertEqual(narration_issues(source, "கதவு திறக்கவே இல்ல."), [])
        result = "The door did not open again today. கதவு."
        self.assertIn("Possible untranslated English passage", narration_issues(source, result))
        self.assertIn("Possible missing negation", narration_issues(source, "கதவு திறந்துச்சு."))
        self.assertIn("Unexpected number or date", narration_issues(source, "கதவு 4 மணிக்குத் திறக்கல."))

    def test_tamil_dominant_source_skips_conventional_translation(self):
        source = "அந்த blue switch-ஐ மட்டும் அழுத்து!"
        with patch.object(translator, "_llm_tanglish_script", return_value=None), \
             patch.object(translator, "_translate_offline") as argos:
            result = translator.translate_page_script(source, engine="offline", cache={})
        argos.assert_not_called()
        self.assertEqual(result, source)

    def test_offline_ollama_disables_proxies_and_redirects(self):
        config = {"STORY_DUBBER_LLM_PROVIDER": "ollama", "STORY_DUBBER_LLM_MODEL": "installed",
                  "STORY_DUBBER_LLM_ENDPOINT": "http://localhost:11434/api/generate"}
        with patch.dict("os.environ", config), \
             patch("urllib.request.urlopen", side_effect=AssertionError("Global opener")) as external, \
             patch("urllib.request.build_opener") as build:
            opener = build.return_value
            opener.open.side_effect = [
                io.BytesIO(b'{"cloud":{"disabled":true}}'),
                io.BytesIO(json.dumps({"response": "அவ வந்தா."}).encode()),
            ]
            result = translator.translate_page_script("She arrived.", engine="offline", cache={})
            self.assertEqual(result, "அவ வந்தா.")
            self.assertEqual(opener.open.call_args.args[0].full_url, "http://127.0.0.1:11434/api/generate")
            proxy_handler, redirect_handler = build.call_args.args
            self.assertEqual(proxy_handler.proxies, {})
            self.assertIsNone(redirect_handler.redirect_request(None, None, 302, "", {}, "http://example.com"))
            opener.open.reset_mock()
            opener.open.side_effect = [io.BytesIO(b'{"cloud":{"disabled":false}}')]
            self.assertIsNone(translator._llm_tanglish_script("She arrived.", "", "book", offline=True))
            opener.open.assert_called_once_with("http://127.0.0.1:11434/api/status", timeout=3)
            build.reset_mock()
            for endpoint in ("https://example.com/api/generate",
                             "http://localhost@example.com/api/generate",
                             "http://localhost/api/generate?redirect=1"):
                with patch.dict("os.environ", {"STORY_DUBBER_LLM_ENDPOINT": endpoint}):
                    self.assertIsNone(translator._llm_tanglish_script("She arrived.", "", "book", offline=True))
            build.assert_not_called()
            external.assert_not_called()

    def test_two_pdf_pages_keep_one_script_each_and_remove_overlap(self):
        with tempfile.TemporaryDirectory() as workspace:
            path = Path(workspace) / "book.pdf"
            with fitz.open() as document:
                for number, prose in enumerate(
                    ("Maya finds the door.", "Maya finds the door. She opens it."), start=1
                ):
                    page = document.new_page()
                    page.insert_text((60, 60), f"Running Title\n{prose}\n{number}\nPublisher Name")
                document.save(path)
            blocks = extract_book_blocks(str(path))
            self.assertEqual([block["page_number"] for block in blocks], [1, 2])
            self.assertEqual(blocks[1]["prev_tail"], "Maya finds the door.")
            self.assertEqual(blocks[1]["original_text"], "Maya finds the door. She opens it.")
            first = "மாயா கதவைப் பார்த்தா."
            with patch.object(translator, "_llm_tanglish_script", side_effect=[
                first, first + " அவ கதவைத் திறந்தா.",
            ]) as llm:
                translator.translate_story_blocks(blocks, workspace, mode="book")
            llm.assert_called_with("She opens it.", "Maya finds the door.", "book")
            self.assertEqual([block["tamil_text"] for block in blocks],
                             [first, "அவ கதவைத் திறந்தா."])
            self.assertEqual(extract_book_blocks(str(path), start_page=2)[0]["prev_tail"],
                             "Maya finds the door.")

    def test_glossary_survives_fallback_and_changes_cache_identity(self):
        cache = {}
        with patch.object(translator, "_llm_tanglish_script", return_value="அவ வந்தா."), \
             patch.object(translator, "_translate_single", return_value="__T0__ வந்தா.") as google:
            for name in ("Maya", "Maaya"):
                result = translator.translate_page_script(
                    "Maya arrived.", glossary={"Maya": name}, cache=cache,
                )
                self.assertEqual(result, f"{name} வந்தா.")
            translator.translate_page_script("Maya arrived.", glossary={"Maya": "Maaya"}, cache=cache)
            self.assertEqual(google.call_count, 2)

    def test_invalid_llm_and_google_fall_through_to_valid_local_result(self):
        for invalid in ("", None, {}, "Only English", "```\nதமிழ்\n```", "௧"):
            with self.subTest(invalid=invalid), \
                 patch.object(translator, "_llm_tanglish_script", return_value=invalid), \
                 patch.object(translator, "_translate_single", return_value=""), \
                 patch.object(translator, "_translate_offline", return_value="அவ வந்தா."):
                self.assertEqual(translator.translate_page_script("She arrived.", cache={}), "அவ வந்தா.")

    def test_cache_distinguishes_llm_models_and_previous_page_context(self):
        cache = {}
        with patch.dict("os.environ", {"STORY_DUBBER_LLM_MODEL": "first"}), \
             patch.object(translator, "_llm_tanglish_script", return_value="அவ வந்தா.") as llm:
            for tail in ("Earlier.", "Later.", "Later."):
                translator.translate_page_script("She arrived.", tail, cache=cache)
            with patch.dict("os.environ", {"STORY_DUBBER_LLM_MODEL": "second"}):
                translator.translate_page_script("She arrived.", "Later.", cache=cache)
            self.assertEqual(llm.call_count, 3)

    def test_offline_blocks_network_even_with_gemini_configured(self):
        with patch.dict("os.environ", {"STORY_DUBBER_LLM_PROVIDER": "gemini",
                                      "STORY_DUBBER_LLM_MODEL": "mock",
                                      "STORY_DUBBER_LLM_API_KEY": "fake"}), \
             patch("socket.socket.connect", side_effect=AssertionError("Network blocked")) as connect, \
             patch("urllib.request.urlopen", side_effect=AssertionError("Network blocked")) as urlopen, \
             patch.object(translator, "_build_translators", side_effect=AssertionError("Online provider")) as online, \
             patch.object(translator, "_translate_opus_mt_dra", return_value="அவ வந்தா."):
            self.assertEqual(translator.translate_page_script("She arrived.", engine="opus_mt_dra", cache={}), "அவ வந்தா.")
        connect.assert_not_called()
        urlopen.assert_not_called()
        online.assert_not_called()

    def test_legacy_project_keeps_dialogue_order_speaker_and_existing_edit(self):
        with tempfile.TemporaryDirectory() as workspace:
            project = project_manager.save_project({"mode": "manhwa", "blocks": [
                {"id": 8, "text": "Look out!", "speaker": "Female", "panel_index": 2},
                {"id": 3, "text": "I'm fine.", "speaker": "Male", "tamil_text": "நான் நல்லா இருக்கேன்.",
                 "panel_index": 3},
            ]}, workspace)
            blocks = project_manager.load_project(project["id"], workspace)["blocks"]
            with patch.object(translator, "_llm_tanglish_script", side_effect=["கவனமா இரு!", None]) as llm, \
                 patch.object(translator, "_translate_single", return_value=None), \
                 patch.object(translator, "_translate_online", return_value=(None, "Unavailable", None)), \
                 patch.object(translator, "_translate_offline", return_value=None), \
                 patch.object(translator, "_translate_opus_mt_dra", return_value=None), \
                 patch.object(translator, "_translate_indictrans2", return_value=None):
                translator.translate_story_blocks(blocks, workspace)
            llm.assert_any_call("Look out!", "", "manhwa")
            self.assertEqual([(block["id"], block["speaker"]) for block in blocks], [(8, "Female"), (3, "Male")])
            self.assertEqual(blocks[0]["tamil_text"], "கவனமா இரு!")
            self.assertEqual(blocks[1]["tamil_text"], "நான் நல்லா இருக்கேன்.")
            self.assertTrue(blocks[1]["translation_failed"])

    def test_configured_llm_adapters_decode_provider_response(self):
        for provider, payload in (
            ("ollama", {"response": "அவ வந்தா."}),
            ("gemini", {"candidates": [{"content": {"parts": [{"text": "அவ வந்தா."}]}}]}),
        ):
            with self.subTest(provider=provider), patch.dict("os.environ", {
                "STORY_DUBBER_LLM_PROVIDER": provider, "STORY_DUBBER_LLM_MODEL": "mock",
                "STORY_DUBBER_LLM_ENDPOINT": "http://localhost:11434/api/generate",
                "STORY_DUBBER_LLM_API_KEY": "fake",
            }), patch("urllib.request.urlopen", return_value=io.BytesIO(
                json.dumps(payload).encode("utf-8")
            )) as request:
                self.assertEqual(translator._llm_tanglish_script("She arrived.", "Earlier.", "book"), "அவ வந்தா.")
                sent = request.call_args.args[0]
                self.assertIn("PREV_TAIL_READ_ONLY", sent.data.decode("utf-8"))
                self.assertEqual(request.call_args.kwargs["timeout"], translator.REQUEST_TIMEOUT)

    def test_llm_receives_read_only_tail_and_page_text(self):
        seen = {}
        def adapter(page_text, prev_tail, mode):
            seen.update(page=page_text, tail=prev_tail, mode=mode)
            return "நம்ம hero இப்போ system-ஐ புரிஞ்சுக்கிறான்."
        with patch.object(translator, "_llm_tanglish_script", side_effect=adapter), patch.object(translator, "_translate_single", side_effect=AssertionError("Google should not run")):
            result = translator.translate_page_script("The hero understands the system.", "The hero found a clue.", mode="manhwa")
        self.assertEqual(seen, {"page": "The hero understands the system.", "tail": "The hero found a clue.", "mode": "manhwa"})
        self.assertNotIn("found a clue", result)

    def test_llm_failure_falls_back_to_google_before_offline(self):
        with patch.object(translator, "_llm_tanglish_script", return_value=None), patch.object(translator, "_build_translators", return_value={}), patch.object(translator, "_translate_single", return_value="நம்ம கதை தொடருது.") as google, patch.object(translator, "_translate_offline", side_effect=AssertionError("offline should not run")):
            result = translator.translate_page_script("The story continues.")
        google.assert_called_once()
        self.assertIn("நம்ம கதை தொடருது", result)

    def test_prev_tail_is_context_only(self):
        seen = {}
        with patch.object(translator, "_llm_tanglish_script", return_value=None), patch.object(translator, "_translate_single", side_effect=lambda text, *_: (seen.update(source=text) or "நம்ம கதை தொடருது.")), patch.object(translator, "_build_translators", return_value={}):
            result = translator.translate_page_script("The story continues.", "The hero arrived.", engine="online")
        self.assertNotIn("The hero arrived", seen["source"])
        self.assertIn("நம்ம கதை தொடருது", result)


    def test_offline_terms_and_spoken_polish(self):
        seen = {}
        with patch.object(translator, "_translate_opus_mt_dra", return_value=None), \
             patch.object(translator, "_translate_offline", side_effect=lambda text: (seen.update(source=text) or "ஆனால் உங்கள் __T0__ மிகவும் உயர்ந்தது.")):
            result = translator.translate_page_script("Your level is very high.", engine="offline")
        self.assertIn("__T0__", seen["source"])
        self.assertIn("ஆனா உங்க level ரொம்ப உயர்ந்தது.", result)


    def test_online_error_falls_back_offline(self):
        with patch.object(translator, "_llm_tanglish_script", return_value=None), patch.object(translator, "_build_translators", return_value={}), patch.object(translator, "_translate_single", side_effect=TimeoutError("timeout")), patch.object(translator, "_translate_offline", return_value="நம்ம பயணம் தொடருது."):
            self.assertIn("நம்ம பயணம் தொடருது", translator.translate_page_script("The journey continues."))


    def test_short_lines_have_clean_punctuation(self):
        result = translator.split_spoken_lines("ஒன்று, இரண்டு, மூன்று, நான்கு, ஐந்து, ஆறு, ஏழு, எட்டு, ஒன்பது, பத்து, பதினொன்று, பன்னிரண்டு, பதின்மூன்று, பதினான்கு, பதினைந்து.")
        self.assertTrue(all(line.endswith(".") and not line.startswith(" ") for line in result))
        self.assertTrue(all(len(line.split()) <= 14 for line in result))
