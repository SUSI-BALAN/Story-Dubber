"""Local end-to-end smoke test for the Tamil Story Dubber API.

Run from the repository root after starting both servers:
    python backend/test_e2e.py

The script creates a small English book and panel in the system temp folder,
then checks the real extraction, translation, voice, rendering, CORS, and file
download paths. It intentionally leaves the final MP4/MP3 in output/.
"""

from __future__ import annotations

import io
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError as exc:  # pragma: no cover - environment diagnostic
    raise SystemExit("Pillow is required. Install backend/requirements.txt first.") from exc


ROOT = Path(__file__).resolve().parents[1]
BACKEND = "http://127.0.0.1:8000"
FRONTEND = "http://127.0.0.1:5173"
OUTPUT_NAME = "tamil_story_dubber_e2e"
TAMIL_SAMPLE = "தமிழ் கதை"


def request(url: str, *, method: str = "GET", data: bytes | None = None, headers=None, timeout=240):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {url} returned HTTP {exc.code}: {detail}") from exc


def multipart(fields: dict[str, str], files: dict[str, tuple[str, bytes, str]]) -> tuple[bytes, str]:
    boundary = f"----KadhaiE2E{int(time.time() * 1000)}"
    pieces: list[bytes] = []
    for name, value in fields.items():
        pieces.extend((f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode(),))
    for name, (filename, content, content_type) in files.items():
        header = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"; "
            f"filename=\"{filename}\"\r\nContent-Type: {content_type}\r\n\r\n"
        ).encode()
        pieces.extend((header, content, b"\r\n"))
    pieces.append(f"--{boundary}--\r\n".encode())
    return b"".join(pieces), f"multipart/form-data; boundary={boundary}"


def check_font_coverage() -> Path:
    candidates = [
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "Nirmala.ttc",
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "latha.ttf",
        Path("/usr/share/fonts/truetype/noto/NotoSansTamil-Regular.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSansTamilUI-Regular.ttf"),
        Path("/Library/Fonts/NotoSansTamil-Regular.ttf"),
    ]
    font_path = next((path for path in candidates if path.is_file()), None)
    if font_path is None:
        raise RuntimeError("No Tamil Unicode font found; install Nirmala UI, Latha, or Noto Sans Tamil.")

    # Check the chosen font can draw the Tamil sample before doing an expensive render.
    font = ImageFont.truetype(str(font_path), 72)
    mask = font.getmask(TAMIL_SAMPLE)
    if mask.getbbox() is None or not any(mask):
        raise RuntimeError(f"Tamil font produced no visible glyphs: {font_path}")
    print(f"PASS Tamil font renders sample glyphs: {font_path}")
    return font_path


def main() -> int:
    print("Checking frontend and backend availability...")
    status, _, html = request(FRONTEND)
    assert status == 200 and b"/src/main.jsx" in html, "Frontend did not serve the Vite app"
    status, _, health = request(f"{BACKEND}/api/health")
    assert status == 200 and b"healthy" in health, "Backend health check failed"
    print("PASS frontend and backend are responding")

    status, headers, _ = request(
        f"{BACKEND}/api/render",
        method="OPTIONS",
        headers={
            "Origin": FRONTEND,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert status in (200, 204) and headers.get("Access-Control-Allow-Origin"), "CORS preflight failed"
    print("PASS CORS preflight")

    temp = Path(tempfile.gettempdir())
    book = temp / "kadhai_e2e_sample.txt"
    book.write_text("The little moon shines above the quiet village.", encoding="utf-8")
    book_body, book_type = multipart({}, {"file": (book.name, book.read_bytes(), "text/plain")})
    status, _, body = request(
        f"{BACKEND}/api/extract/book", method="POST", data=book_body,
        headers={"Content-Type": book_type},
    )
    import json

    book_result = json.loads(body)
    assert status == 200 and book_result.get("blocks"), "Book extraction returned no blocks"
    print(f"PASS /api/extract/book: {len(book_result['blocks'])} block(s)")

    panel = Image.new("RGB", (960, 360), "white")
    draw = ImageDraw.Draw(panel)
    draw.rounded_rectangle((22, 22, 938, 338), radius=32, outline="#222222", width=5)
    draw.text((80, 130), "The moon is bright", fill="#111111", font=ImageFont.truetype("arial.ttf", 66))
    panel_bytes = io.BytesIO()
    panel.save(panel_bytes, format="PNG")
    panel_body, panel_type = multipart({}, {"files": ("e2e-panel.png", panel_bytes.getvalue(), "image/png")})
    status, _, body = request(
        f"{BACKEND}/api/extract/manhwa", method="POST", data=panel_body,
        headers={"Content-Type": panel_type}, timeout=240,
    )
    manhwa_result = json.loads(body)
    assert status == 200 and manhwa_result.get("blocks"), "Manhwa OCR returned no blocks"
    print(f"PASS /api/extract/manhwa: {len(manhwa_result['blocks'])} OCR block(s)")

    original = book_result["blocks"][0]
    translate_body = json.dumps({"blocks": [original]}, ensure_ascii=False).encode("utf-8")
    status, _, body = request(
        f"{BACKEND}/api/translate", method="POST", data=translate_body,
        headers={"Content-Type": "application/json"}, timeout=120,
    )
    translated = json.loads(body)["blocks"][0]
    tamil_text = translated.get("tamil_text", "")
    assert status == 200 and any("\u0b80" <= char <= "\u0bff" for char in tamil_text), (
        "Translation did not return Tamil Unicode. Check the free translation service/network."
    )
    print("PASS /api/translate: Tamil Unicode returned")

    preview_body = json.dumps({"text": tamil_text, "speaker": "Narrator", "pitch": "+0Hz", "rate": "+0%"}, ensure_ascii=False).encode("utf-8")
    status, _, body = request(
        f"{BACKEND}/api/preview-voice", method="POST", data=preview_body,
        headers={"Content-Type": "application/json"}, timeout=180,
    )
    preview = json.loads(body)
    assert status == 200 and preview.get("audio_url"), "Voice preview did not return an audio URL"
    audio_status, _, audio_data = request(preview["audio_url"])
    assert audio_status == 200 and (audio_data.startswith(b"ID3") or audio_data[:1] == b"\xff"), "Preview MP3 is not downloadable"
    print("PASS /api/preview-voice: downloadable MP3")

    check_font_coverage()
    render_block = {
        **translated,
        "id": 94001,
        "original_text": original.get("original_text", ""),
        "tamil_text": tamil_text,
        "speaker": "Narrator",
        "pitch": "+0Hz",
        "rate": "+0%",
        "image_path": "e2e-background",
    }
    manhwa_block = {
        **render_block,
        "id": 94002,
        "original_text": manhwa_result["blocks"][0].get("original_text", ""),
        "speaker": manhwa_result["blocks"][0].get("speaker", "Male"),
        "image_path": manhwa_result["blocks"][0]["image_path"],
    }
    render_jobs = (
        ("Book", "book", OUTPUT_NAME, render_block),
        ("Manhwa", "manhwa", f"{OUTPUT_NAME}_manhwa", manhwa_block),
    )
    for label, mode, output_name, block in render_jobs:
        render_body = json.dumps({
            "blocks": [block], "mode": mode, "aspect_ratio": "16:9",
            "output_name": output_name,
        }, ensure_ascii=False).encode("utf-8")
        status, _, body = request(
            f"{BACKEND}/api/render", method="POST", data=render_body,
            headers={"Content-Type": "application/json"}, timeout=600,
        )
        rendered = json.loads(body)
        assert status == 200 and rendered.get("video_url") and rendered.get("audio_url"), (
            f"{label} render did not return HTTP 200 and both URLs"
        )
        print(f"PASS /api/render ({label}): HTTP {status}")

        for artifact, url, signature in (
            ("MP4", rendered["video_url"], b"ftyp"),
            ("MP3", rendered["audio_url"], b"ID3"),
        ):
            file_status, response_headers, content = request(url, timeout=120)
            assert file_status == 200 and len(content) > 1000, (
                f"{label} {artifact} download failed or was empty"
            )
            if artifact == "MP4":
                assert signature in content[:32], f"{label} output is not an MP4 container"
            else:
                assert content.startswith(signature) or content[:1] == b"\xff", (
                    f"{label} output is not MP3"
                )
            path_key = "video_path" if artifact == "MP4" else "audio_path"
            local_path = Path(rendered[path_key]).resolve()
            output_root = (ROOT / "output").resolve()
            assert local_path.is_relative_to(output_root), (
                f"{label} {artifact} path escaped output/: {local_path}"
            )
            assert local_path.is_file() and local_path.stat().st_size > 1000, (
                f"{label} {artifact} missing or empty in output/"
            )
            print(
                f"PASS {label} {artifact}: saved and downloadable "
                f"({len(content):,} bytes; {response_headers.get('Content-Type')})"
            )

    print("\nALL E2E CHECKS PASSED")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # Keep CLI output concise and actionable.
        print(f"E2E FAILURE: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
