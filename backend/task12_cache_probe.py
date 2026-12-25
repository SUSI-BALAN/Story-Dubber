"""Live two-panel edit probe using cached MMS and FFmpeg."""
from pathlib import Path
import hashlib

import tts_engine
import video_maker
import model_manager

root = Path(__file__).resolve().parents[1] / "output" / "task12_cache_probe"
root.mkdir(parents=True, exist_ok=True)
panels = Path(__file__).resolve().parents[1] / "output" / "task09_live"
blocks = [
    {"id": 1, "panel_index": 1, "image_path": str(panels / "original_panel_1.png"),
     "tamil_text": "நிலா வரைபடத்தைக் கண்டாள்.", "speaker": "Female", "engine": "mms-tamil"},
    {"id": 2, "panel_index": 2, "image_path": str(panels / "original_panel_2.png"),
     "tamil_text": "பாலம் அருகில் இருக்கிறது.", "speaker": "Male", "engine": "mms-tamil"},
]


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(label):
    audio = tts_engine.generate_audio(blocks, str(root / "clips"), default_voice_engine="mms-tamil")
    hashes = [digest(item["audio_path"]) for item in audio]
    result = video_maker.render_video(blocks, audio, mode="manhwa", output_name=label,
                                      output_dir=str(root / "videos"), audio_output_dir=str(root / "audio"),
                                      workspace_dir=str(root), draft=True)
    count = len(list((root / "videos" / "segment_cache").glob("*.mp4")))
    return hashes, count, result


before, before_count, _ = run("before-edit")
model_manager.release_memory()
blocks[1]["tamil_text"] = "பாலம் இங்கே அருகில் இருக்கிறது."
after, after_count, _ = run("after-edit")
assert before[0] == after[0] and before[1] != after[1]
assert after_count == before_count + 1, (before_count, after_count)
print("UNCHANGED_CLIP_REUSED", True, "EDITED_CLIP_REGENERATED", True,
      "SEGMENT_CACHE", before_count, after_count)
