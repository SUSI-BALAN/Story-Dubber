import unittest
from unittest.mock import patch

import translator
from narration_quality import narration_issues

real_provider_skip_reason = translator._provider_skip_reason


class ManhwaTranslationTests(unittest.TestCase):
    def setUp(self):
        # Mocked providers stand in for configured endpoints and installed models.
        self.enterContext(patch.object(translator, "_provider_skip_reason", return_value=None))
        self.enterContext(patch.object(translator, "_GOOGLE_COOLDOWN_UNTIL", 0.0))

    def test_uppercase_ocr_normalizes_provider_input_and_keeps_source(self):
        source = "NILA__FOUND THE MAP. THE GATE’S OPEN!"
        self.assertEqual(translator._provider_source(source, "manhwa"), "nila found the map. the gate's open!")
        self.assertEqual(translator._provider_source(source, "book"), source)
        self.assertNotIn("Possible missing name or acronym", narration_issues(source, "நிலா வரைபடத்தை கண்டாள். வாசல் திறந்தது."))

    def test_mixed_case_ocr_warning_is_reviewable_and_never_cached(self):
        source = "HOW Did TOSSING BALLS AROLND AND SHOWERING With DUDES Go TODAY?"
        block = {"id": 1, "panel_index": 2, "original_text": source}
        cache = {}
        with patch.object(translator, "_load_translation_cache", return_value=cache), \
             patch.object(translator, "_llm_tanglish_script", return_value=None), \
             patch.object(translator, "_translate_single", return_value=None) as google, \
             patch.object(translator, "_translate_online", return_value=(
                 "இன்னைக்கு ball toss பண்ணி பசங்களோட shower எடுத்தது எப்படி?", None, None)):
            translator.translate_story_blocks([block], mode="manhwa")
        self.assertIn("around", google.call_args.args[0])
        self.assertEqual(block["original_text"], source)
        self.assertFalse(block["translation_failed"])
        self.assertIs(block["narration_approved"], False)
        self.assertIn("ball toss", block["tamil_text"])
        self.assertEqual(len(block["translation_review"]), 1)
        self.assertIn("AROLND", block["translation_review"][0])
        self.assertEqual(block["translation_attempts"][-1]["status"], "draft")
        self.assertFalse(cache)

    def test_unconfigured_and_uninstalled_providers_are_skipped(self):
        attempts = []
        with patch.dict("os.environ", {"STORY_DUBBER_LLM_PROVIDER": ""}), \
             patch.object(translator._provider_skip_reason, "side_effect", real_provider_skip_reason), \
             patch.object(translator, "_get_argos_translator", return_value=None), \
             patch("huggingface_hub.try_to_load_from_cache", return_value=None), \
             patch.object(translator, "_translate_single", return_value="English only"), \
             patch.object(translator, "_translate_online", return_value=(None, "empty", None)), \
             patch.object(translator, "_llm_tanglish_script") as llm, \
             patch.object(translator, "_translate_opus_mt_dra") as opus:
            with self.assertRaisesRegex(RuntimeError, "Translation unavailable"):
                translator.translate_page_script("Hello!", mode="manhwa", cache={}, glossary={}, attempts=attempts)
        llm.assert_not_called()
        opus.assert_not_called()
        statuses = {attempt["provider"]: attempt["status"] for attempt in attempts}
        self.assertEqual(statuses["google"], "failed")
        self.assertEqual(statuses["mymemory"], "failed")
        for provider in ("llm", "argos", translator.OPUS_MT_DRA_MODEL_NAME, translator.INDICTRANS2_MODEL_NAME):
            self.assertEqual(statuses[provider], "skipped")

    def test_mixed_case_variants_normalize_consistently(self):
        original = "HoW DiD TOSSING BALLS AROUND AND SHOWERING With DUDES Go TODAY?"
        noisy = "HOW Did TOSSING BALLS AROLND AND SHOWERING With DUDES Go TODAY?"
        self.assertEqual(translator._provider_source(original, "manhwa"),
                         translator._provider_source(noisy, "manhwa"))
        self.assertNotIn("Possible missing name or acronym", narration_issues(noisy, "இன்னைக்கு எப்படி இருந்தது?"))
        self.assertIn("Possible missing name or acronym",
                      narration_issues("We saw Maya by the gate.", "வாசல் அருகே பார்த்தோம்.", mode="manhwa"))

    def test_hallucinated_profanity_does_not_replace_reviewable_draft(self):
        source = "How did tossing balls around and showering with dudes go today?"
        review = []
        with patch.object(translator, "_llm_tanglish_script", return_value=None), \
             patch.object(translator, "_translate_single", return_value=None), \
             patch.object(translator, "_translate_online", return_value=(
                 "இன்று பந்துகளை எறிந்து பசங்களோட குளிச்சது எப்படி? इधर", None, None)), \
             patch.object(translator, "_translate_opus_mt_dra", return_value="பந்துகள் motherfucking எப்படி?"), \
             patch.object(translator, "_translate_offline", return_value=None), \
             patch.object(translator, "_translate_indictrans2", return_value=None):
            result = translator.translate_page_script(source, mode="manhwa", cache={}, glossary={}, review=review)
        self.assertNotIn("motherfucking", result)
        self.assertIn("Unexpected language fragment", review)
        self.assertTrue(narration_issues(source, "பந்துகள் motherfucking எப்படி?"))

    def test_real_acronym_still_requires_review(self):
        self.assertIn("Possible missing name or acronym", narration_issues("USE HP NOW!", "இப்போது பயன்படுத்து!"))

    def test_empty_google_and_429_fall_back_to_local(self):
        source = "NILA FOUND THE MAP."
        review = []
        with patch.object(translator, "_llm_tanglish_script", return_value=None), \
             patch.object(translator, "_translate_single", return_value=None), \
             patch.object(translator, "_translate_online", return_value=(None, "empty", None)), \
             patch.object(translator, "_translate_offline", return_value=None), \
             patch.object(translator, "_translate_opus_mt_dra", return_value="நிலா வரைபடத்தைக் கண்டாள்."), \
             patch.object(translator, "_translate_indictrans2", return_value=None):
            try:
                result = translator.translate_page_script(source, mode="manhwa", cache={}, glossary={}, review=review)
            except RuntimeError as exc:
                self.fail(f"{exc}: {review}")
        self.assertIn("நிலா", result)

        class Limited:
            def translate(self, _text):
                raise RuntimeError("HTTP 429 Too Many Requests")
        with patch.object(translator, "_build_translators", return_value={"google": Limited()}), \
             patch.object(translator.time, "sleep"), \
             patch.object(translator, "_llm_tanglish_script", return_value=None), \
             patch.object(translator, "_translate_offline", return_value=None), \
             patch.object(translator, "_translate_online", wraps=translator._translate_online), \
             patch.object(translator, "_translate_opus_mt_dra", return_value="நிலா வரைபடத்தைக் கண்டாள்."):
            result = translator.translate_page_script(source, mode="manhwa", cache={}, glossary={})
        self.assertIn("நிலா", result)

    def test_failed_retry_preserves_approved_and_does_not_cache_failure(self):
        approved = {"id": 1, "panel_index": 1, "original_text": "NILA FOUND A MAP.", "tamil_text": "ஒப்புதல்", "narration_approved": True}
        failed = {"id": 2, "panel_index": 2, "original_text": "THE GATE IS OPEN.", "tamil_text": "", "translation_failed": True}
        cache = {}
        with patch.object(translator, "_load_translation_cache", return_value=cache), \
             patch.object(translator, "_save_translation_cache"), \
             patch.object(translator, "load_glossary", return_value={}), \
             patch.object(translator, "_llm_tanglish_script", return_value=None), \
             patch.object(translator, "_translate_single", return_value=None), \
             patch.object(translator, "_translate_online", return_value=(None, "empty", None)), \
             patch.object(translator, "_translate_offline", return_value=None), \
             patch.object(translator, "_translate_opus_mt_dra", return_value=None), \
             patch.object(translator, "_translate_indictrans2", return_value=None):
            translator.translate_story_blocks([approved, failed], engine="online", mode="manhwa")
        self.assertEqual(approved["tamil_text"], "ஒப்புதல்")
        self.assertTrue(failed["translation_failed"])
        self.assertFalse(cache)
        self.assertTrue(any("google" in reason.lower() for reason in failed["translation_review"]))
        with patch.object(translator, "_load_translation_cache", return_value=cache), \
             patch.object(translator, "_save_translation_cache"), \
             patch.object(translator, "load_glossary", return_value={}), \
             patch.object(translator, "_llm_tanglish_script", return_value=None), \
             patch.object(translator, "_translate_single", return_value=None), \
             patch.object(translator, "_translate_online", return_value=(None, "empty", None)), \
             patch.object(translator, "_translate_offline", return_value=None), \
             patch.object(translator, "_translate_opus_mt_dra", return_value="வாசல் திறந்திருக்கிறது."), \
             patch.object(translator, "_translate_indictrans2", return_value=None):
            translator.translate_story_blocks([approved, failed], engine="online", mode="manhwa")
        self.assertEqual(approved["tamil_text"], "ஒப்புதல்")
        self.assertFalse(failed["translation_failed"])
        self.assertIn("வாசல்", failed["tamil_text"])


if __name__ == "__main__":
    unittest.main()
