import unittest
import tempfile
from unittest.mock import patch

import translator
import project_manager
from extractors import manhwa_ocr


class Task12QualityTests(unittest.TestCase):
    def setUp(self):
        # Mocked providers stand in for configured endpoints and installed models.
        self.enterContext(patch.object(translator, "_provider_skip_reason", return_value=None))
        self.enterContext(patch.object(translator, "_GOOGLE_COOLDOWN_UNTIL", 0.0))

    def test_narration_style_persists_with_project(self):
        with tempfile.TemporaryDirectory() as workspace:
            project_manager.save_project({"id": "style-check", "mode": "manhwa",
                                          "narration_style": "cinematic_storytelling", "blocks": []}, workspace)
            self.assertEqual(project_manager.load_project("style-check", workspace)["narration_style"],
                             "cinematic_storytelling")

    def test_nearby_ocr_lines_group_without_inventing_words(self):
        boxes = [
            {"bbox": [10, 10, 120, 30], "text": "WHY'D YOU", "confidence": .99},
            {"bbox": [12, 34, 145, 54], "text": "MAKE ME YOUR", "confidence": .99},
            {"bbox": [11, 58, 130, 78], "text": "ADJUTANT?!", "confidence": .99},
        ]
        groups = manhwa_ocr._group_boxes_by_bubble(boxes)
        self.assertEqual(len(groups), 1)
        self.assertEqual(" ".join(item["text"] for item in groups[0]), "WHY'D YOU MAKE ME YOUR ADJUTANT?!")

    def test_styles_validate_and_keep_provider_choice(self):
        source = "Why'd you make me your adjutant?!"
        with patch.object(translator, "_llm_tanglish_script", return_value="ஏன் என்னை உங்க assistant-ஆ போட்டீங்க?!") as llm:
            result = translator.translate_page_script(source, mode="manhwa", cache={}, glossary={},
                                                      narration_style="cinematic_storytelling", provider_only="llm")
        self.assertIn("ஏன்", result)
        self.assertEqual(llm.call_args.kwargs["narration_style"], "cinematic_storytelling")
        with self.assertRaisesRegex(RuntimeError, "Unknown narration style"):
            translator.translate_page_script(source, narration_style="invented")

    def test_sensitive_meaning_requires_review_without_replacing_draft(self):
        item = {"id": 1, "panel_index": 1, "original_text": "Wow, I'd really get killed if I get caught.",
                "speaker": "Male", "ocr_review": ["Possible clipped or incomplete OCR dialogue; compare the panel"]}
        with patch.object(translator, "load_glossary", return_value={}), \
             patch.object(translator, "translate_page_script", return_value="நான் மாட்டிக்கிட்டா என்னைக் கொன்னுடுவாங்க!"):
            translator.translate_story_blocks([item], mode="manhwa")
        self.assertFalse(item["translation_failed"])
        self.assertIn("மாட்டிக்கிட்டா", item["tamil_text"])
        self.assertEqual(len(item["translation_review"]), 2)


if __name__ == "__main__":
    unittest.main()
