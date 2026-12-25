"""Small original-media live acceptance run; no downloads or installations."""
import json
import os
import sys
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["EASYOCR_MODULE_PATH"] = str(Path.home() / ".EasyOCR")

import pymupdf as fitz
from PIL import Image, ImageDraw, ImageFont

import main
import project_manager
import translator
import tts_engine
import video_maker
from extractors.book_parser import extract_book_blocks
from extractors.manhwa_ocr import extract_text_from_images


def run():
    root = Path(__file__).resolve().parents[1] / "output" / "task09_live"
    root.mkdir(parents=True, exist_ok=True)
    pdf = root / "original_two_pages.pdf"
    pages = [
        "Nila carried the blue lantern into the library. She found a map on the table.",
        "The map showed a small bridge. Nila crossed it and reached the garden.",
    ]
    with fitz.open() as document:
        for number, story in enumerate(pages, 1):
            page = document.new_page(width=612, height=792)
            page.insert_text((72, 60), "The Lantern Map", fontsize=12)
            page.insert_text((72, 130), story, fontsize=14)
            page.insert_text((72, 750), f"Page {number}", fontsize=10)
        document.save(pdf)
    book = extract_book_blocks(str(pdf))
    assert len(book) == 2 and [b["page_number"] for b in book] == [1, 2]
    assert "The Lantern Map" not in book[0]["original_text"]
    assert "Page 1" not in book[0]["original_text"]
    assert "Nila" in book[1]["original_text"] and book[1]["prev_tail"]
    print("BOOK_EXTRACT", json.dumps([{"page": b["page_number"], "text": b["original_text"], "tail": b["prev_tail"]} for b in book]))

    panel_text = ["NILA FOUND A MAP", "THE BRIDGE IS NEAR", "WE REACHED THE GARDEN"]
    panels = []
    font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 42)
    for number, caption in enumerate(panel_text, 1):
        path = root / f"original_panel_{number}.png"
        image = Image.new("RGB", (900, 500), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((50, 70, 850, 220), outline="black", width=4)
        draw.text((75, 110), caption, fill="black", font=font)
        image.save(path)
        panels.append(str(path))
    ocr = extract_text_from_images(panels, "en")
    assert len(ocr) >= 3
    assert [block["panel_index"] for block in ocr] == sorted(block["panel_index"] for block in ocr)
    print("PANEL_OCR", json.dumps([{"panel": b["panel_index"], "text": b["original_text"]} for b in ocr]))

    memory = {"scene": "Nila follows a map to a garden", "glossary": {"Nila": "நிலா"}}
    sample = [dict(book[0])]
    try:
        translated = translator.translate_story_blocks(sample, str(root), engine="opus_mt_dra", mode="book", memory=memory)
        print("OPUS_TRANSLATION", json.dumps(translated, ensure_ascii=True, default=str))
    except Exception as exc:
        print("OPUS_ERROR", type(exc).__name__, str(exc)[:300])

    approved = [
        "நிலா நீல விளக்கை எடுத்துக்கொண்டு நூலகத்திற்குள் சென்றாள். மேசையில் ஒரு வரைபடத்தைக் கண்டாள்.",
        "அந்த வரைபடத்தில் ஒரு சிறிய பாலம் இருந்தது. நிலா அதைக் கடந்து தோட்டத்தை அடைந்தாள்.",
    ]
    for block, tamil in zip(book, approved):
        block.update(tamil_text=tamil, narration_approved=True, engine="mms-tamil")
    saved = project_manager.save_project({"id": "task09-book", "title": "Original lantern story", "mode": "book", "blocks": book, "story_memory": memory}, str(root))
    reopened = project_manager.load_project(saved["id"], str(root))
    assert reopened["story_memory"]["glossary"]["Nila"] == "நிலா"
    assert all(b["narration_approved"] for b in reopened["blocks"])
    print("BOOK_REOPEN", reopened["id"], len(reopened["blocks"]))

    try:
        audio = tts_engine.generate_audio(book, str(root / "book_audio"), default_voice_engine="mms-tamil")
        print("MMS_AUDIO", json.dumps([{"id": a["id"], "duration": a["duration"], "path": a["audio_path"]} for a in audio]))
        paths = [a["audio_path"] for a in audio]
        track = root / "book_full_voice.mp3"
        cues = main._concat_audio(paths, str(track), ["Narrator"] * len(paths), page_numbers=[1, 2])
        duration = main._measured_audio_duration(str(track))
        print("BOOK_CUES", json.dumps({"cues": cues, "track_duration": duration, "drift": duration - cues[-1]["end"]}))
        for block, item in zip(book, audio):
            block.update(audio_path=item["audio_path"], duration=item["duration"])
        project_manager.save_project({"id": saved["id"], "blocks": book, "full_voice_path": str(track),
                                      "full_voice_duration": duration, "full_voice_cues": [dict(c, id=b["id"], audio_path=b["audio_path"]) for b, c in zip(book, cues)]}, str(root))
        reopened = project_manager.load_project(saved["id"], str(root))
        assert len(reopened["full_voice_cues"]) == 2
        cover = root / "book_cover.png"
        Image.new("RGB", (720, 1080), "#243045").save(cover)
        rendered = video_maker.render_video(book, audio, mode="book", cover_image=str(cover), cover_only=True,
                                            full_voice_path=str(track), output_name="task09-book", output_dir=str(root / "videos"),
                                            audio_output_dir=str(root / "audio"), workspace_dir=str(root), draft=True,
                                            full_voice_cues=reopened["full_voice_cues"])
        print("BOOK_EXPORT", json.dumps({k: rendered.get(k) for k in ("video_path", "audio_path", "srt_path", "vtt_path")}))
    except Exception as exc:
        print("MMS_OR_BOOK_EXPORT_ERROR", type(exc).__name__, str(exc)[:300])

    panel_tamil = [
        "நிலா ஒரு வரைபடத்தைக் கண்டாள்.",
        "பாலம் அருகில் இருக்கிறது.",
        "நாம் தோட்டத்தை அடைந்தோம்.",
    ]
    speakers = ["Female", "Male", "Female"]
    for number, block in enumerate(ocr[:3]):
        block.update(tamil_text=panel_tamil[number], narration_approved=True,
                     speaker=speakers[number], character_id=f"character-{speakers[number].lower()}")
    try:
        edge_blocks = [dict(block, engine="edge-tts") for block in ocr[:3]]
        panel_audio = tts_engine.generate_audio(edge_blocks, str(root / "panel_audio"), default_voice_engine="edge-tts")
        print("EDGE_AUDIO", json.dumps([{"id": a["id"], "speaker": a["speaker"], "duration": a["duration"]} for a in panel_audio]))
    except Exception as exc:
        print("EDGE_ERROR", type(exc).__name__, str(exc)[:250])
        panel_audio = []
    if not panel_audio:
        try:
            mms_blocks = [dict(block, engine="mms-tamil") for block in ocr[:3]]
            panel_audio = tts_engine.generate_audio(mms_blocks, str(root / "panel_audio_mms"), default_voice_engine="mms-tamil")
            print("PANEL_MMS_AUDIO", len(panel_audio))
        except Exception as exc:
            print("PANEL_MMS_ERROR", type(exc).__name__, str(exc)[:250])
    if panel_audio:
        try:
            rendered = video_maker.render_video(ocr[:3], panel_audio, mode="manhwa", output_name="task09-panels",
                                                output_dir=str(root / "videos"), audio_output_dir=str(root / "audio"),
                                                workspace_dir=str(root), draft=True)
            print("PANEL_EXPORT", json.dumps({k: rendered.get(k) for k in ("video_path", "audio_path", "srt_path", "vtt_path")}))
        except Exception as exc:
            print("PANEL_EXPORT_ERROR", type(exc).__name__, str(exc)[:250])
    return root, ocr


if __name__ == "__main__":
    run()
