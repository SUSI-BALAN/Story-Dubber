"""Rerender the saved original book with its measured voice cues."""
from pathlib import Path

import project_manager
import video_maker

root = Path(__file__).resolve().parents[1] / "output" / "task09_live"
project = project_manager.load_project("task09-book", str(root))
blocks = project["blocks"]
audio = [{"id": block["id"], "audio_path": block["audio_path"],
          "duration": block["duration"], "text": block["tamil_text"]} for block in blocks]
result = video_maker.render_video(
    blocks, audio, mode="book", cover_image=str(root / "book_cover.png"),
    cover_only=True, full_voice_path=project["full_voice_path"],
    full_voice_cues=project["full_voice_cues"], output_name="task09-book-fixed",
    output_dir=str(root / "videos"), audio_output_dir=str(root / "audio"),
    workspace_dir=str(root), draft=True,
)
print(result["video_path"], result["srt_path"])
