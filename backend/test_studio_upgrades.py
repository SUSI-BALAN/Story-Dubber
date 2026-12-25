"""Integration checks for the studio upgrade API routes.

Run from the repository root with ``backend/.venv/Scripts/python.exe
backend/test_studio_upgrades.py``. A temporary workspace is used so the test
does not alter the user's normal output data. Translation and voice generation
use deterministic local fixtures; the video/audio/subtitle export is real.
"""

from __future__ import annotations

import json
import math
import tempfile
import wave
import asyncio
from pathlib import Path
from urllib.parse import urlencode
from unittest.mock import patch

import main
import model_manager


class _Response:
    def __init__(self, status_code: int, body: bytes):
        self.status_code = status_code
        self.content = body
        self.text = body.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.content)


class _ApiClient:
    """Minimal ASGI client so this test does not require Starlette TestClient."""

    def __init__(self):
        self.csrf = None
        self.cookie = None

    def get(self, path: str, params: dict | None = None) -> _Response:
        query = urlencode(params or {})
        return self._request("GET", path, query, None)

    def post(self, path: str, json: dict) -> _Response:
        body = __import__("json").dumps(json, ensure_ascii=False).encode("utf-8")
        return self._request("POST", path, "", body)

    def _request(self, method: str, path: str, query: str, body: bytes | None) -> _Response:
        if self.csrf is None and path != "/api/session":
            bootstrap = self._request("GET", "/api/session", "", None)
            assert bootstrap.status_code == 200, bootstrap.text
            self.csrf = bootstrap.json()["csrf_token"]
        request_body = body or b""
        received = False
        sent = []

        async def receive():
            nonlocal received
            if received:
                return {"type": "http.disconnect"}
            received = True
            return {"type": "http.request", "body": request_body, "more_body": False}

        async def send(message):
            sent.append(message)

        headers = [(b"host", b"testserver")]
        if self.cookie:
            headers.append((b"cookie", self.cookie.encode("ascii")))
        if method not in ("GET", "HEAD", "OPTIONS"):
            headers.append((b"x-story-dubber-csrf", self.csrf.encode("ascii")))
        if body is not None:
            headers.append((b"content-type", b"application/json"))
        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": query.encode("ascii"),
            "root_path": "",
            "headers": headers,
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
            "state": {},
        }
        asyncio.run(main.app(scope, receive, send))
        response_start = next(item for item in sent if item["type"] == "http.response.start")
        response_body = b"".join(
            item.get("body", b"")
            for item in sent
            if item["type"] == "http.response.body"
        )
        if path == "/api/session":
            for name, value in response_start["headers"]:
                if name.lower() == b"set-cookie":
                    self.cookie = value.decode("ascii").split(";", 1)[0]
        return _Response(response_start["status"], response_body)


def _make_wav(path: Path, seconds: float = 0.35) -> None:
    sample_rate = 16_000
    count = max(1, int(sample_rate * seconds))
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(sample_rate)
        frames = bytearray()
        for index in range(count):
            sample = int(1800 * math.sin(2 * math.pi * 440 * index / sample_rate))
            frames.extend(sample.to_bytes(2, "little", signed=True))
        output.writeframes(frames)


def _check_model_status_and_unloading(client: _ApiClient) -> None:
    response = client.get("/api/system-status")
    assert response.status_code == 200, response.text
    status = response.json()
    gpu = status.get("gpu")
    assert isinstance(gpu, dict), status
    for key in ("name", "free_gb", "total_gb", "used_gb", "cuda_available"):
        assert key in gpu, f"Missing GPU status field {key}: {gpu}"
    for key in ("free_gb", "total_gb", "used_gb"):
        assert isinstance(gpu[key], (int, float)), f"Invalid {key}: {gpu[key]!r}"
    assert isinstance(status.get("engines"), dict), status
    print(f"PASS /api/system-status: {gpu}")

    events: list[tuple[str, object]] = []
    original_choose_device = model_manager._choose_device
    original_empty_cache = model_manager._empty_cuda_cache
    model_manager.unload_active()
    model_manager._choose_device = lambda _required=1.2: "cpu"
    model_manager._empty_cuda_cache = lambda: None
    try:
        for kind in model_manager.MODEL_KINDS:
            handle = {"model": kind}
            model_manager.before_load(
                kind,
                unload=lambda loaded, active=kind: events.append((active, loaded)),
            )
            model_manager.mark_active(handle, "cpu")
        model_manager.unload_active()
        assert [kind for kind, _ in events] == list(model_manager.MODEL_KINDS), events
        assert all(handle == {"model": kind} for kind, handle in events), events
        assert model_manager.active_model() is None
        print("PASS sequential model unloading: ocr -> translator -> tts_local")
    finally:
        model_manager.unload_active()
        model_manager._choose_device = original_choose_device
        model_manager._empty_cuda_cache = original_empty_cache


def _check_glossary(client: _ApiClient, workspace: Path) -> None:
    glossary = {"Alice": "அலிஸ்"}
    saved = client.post(
        "/api/glossary",
        json={"workspace_dir": str(workspace), "glossary": glossary},
    )
    assert saved.status_code == 200, saved.text
    loaded = client.get(
        "/api/glossary", params={"workspace_dir": str(workspace)}
    )
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["glossary"] == glossary, loaded.json()

    class LocalTranslator:
        def translate(self, source: str) -> str:
            # The narration pipeline protects the configured character name.
            assert "Alice" not in source, source
            assert "__T0__" in source, source
            return "__T0__ சிரிச்சா."

    with patch.object(main.translator, "_llm_tanglish_script", return_value=None), patch.object(
        main.translator,
        "_build_translators",
        return_value={"google": LocalTranslator(), "mymemory": None},
    ):
        translated = client.post(
            "/api/translate",
            json={
                "workspace_dir": str(workspace),
                "blocks": [{"id": 1, "original_text": "Alice smiled."}],
            },
        )
    assert translated.status_code == 200, translated.text
    result = translated.json()["blocks"][0]["tamil_text"]
    assert "அலிஸ்" in result and "__T0__" not in result, result
    print("PASS /api/glossary and /api/translate: custom name preserved")


def _check_characters_and_render(client: _ApiClient, workspace: Path) -> None:
    created = client.post(
        "/api/characters",
        json={
            "workspace_dir": str(workspace),
            "character": {
                "id": "studio-test-character",
                "name": "Test Hero",
                "role": "Female",
                "default_emotion": "Happy",
                "pitch": "+5Hz",
                "rate": "+3%",
                "engine": "edge-tts",
            },
        },
    )
    assert created.status_code == 200, created.text
    profile = created.json()["character"]
    listed = client.get(
        "/api/characters", params={"workspace_dir": str(workspace)}
    )
    assert listed.status_code == 200, listed.text
    assert profile in listed.json()["characters"], listed.json()

    audio_path = workspace / "audio" / "studio_fixture.wav"
    audio_path.parent.mkdir(parents=True, exist_ok=True)
    _make_wav(audio_path)
    observed_blocks: list[dict] = []

    def fixture_audio(blocks, audio_dir, emotion_override=None, **kwargs):
        assert audio_dir == str(workspace / "audio")
        observed_blocks.extend(dict(block) for block in blocks)
        block = blocks[0]
        return [{
            "id": block["id"],
            "audio_path": str(audio_path),
            "duration": main.tts_engine._get_audio_duration(audio_path),
            "text": block["tamil_text"],
        }]

    with patch.object(main.tts_engine, "generate_audio", side_effect=fixture_audio):
        rendered = client.post(
            "/api/render",
            json={
                "workspace_dir": str(workspace),
                "mode": "book",
                "aspect_ratio": "16:9",
                "output_name": "studio_upgrade_check",
                "blocks": [{
                    "id": 1,
                    "original_text": "Alice smiled.",
                    "tamil_text": "அலிஸ் மகிழ்ச்சியாக இருந்தாள்",
                    "character_id": "studio-test-character",
                }],
            },
        )
    assert rendered.status_code == 200, rendered.text
    assert len(observed_blocks) == 1, observed_blocks
    assigned = observed_blocks[0]
    for key, expected in (
        ("speaker", "Female"),
        ("pitch", "+5Hz"),
        ("rate", "+3%"),
        ("emotion", "Happy"),
        ("engine", "edge-tts"),
    ):
        assert assigned.get(key) == expected, (key, assigned)

    body = rendered.json()
    assert body.get("srt_path") and body.get("vtt_path"), body
    artifacts = {
        "MP4": (Path(body["video_path"]), b"ftyp"),
        "MP3": (Path(body["audio_path"]), None),
        "SRT": (Path(body["srt_path"]), None),
        "VTT": (Path(body["vtt_path"]), b"WEBVTT"),
    }
    for label, (path, signature) in artifacts.items():
        assert path.is_file() and path.stat().st_size > 0, f"{label} missing: {path}"
        data = path.read_bytes()
        if label == "MP4":
            assert signature in data[:32], f"Invalid MP4 header: {path}"
        elif label == "MP3":
            assert data.startswith(b"ID3") or data[:1] == b"\xff", (
                f"Invalid MP3 header: {path}"
            )
        elif signature:
            assert data.startswith(signature), f"Invalid {label} file: {path}"
        if label == "SRT":
            assert b"-->" in data and "அலிஸ்" in data.decode("utf-8"), data[:200]
        print(f"PASS /api/render {label}: {path.stat().st_size:,} bytes")
    print("PASS /api/characters: profile persisted and assigned to render block")


@patch.object(model_manager, "ram_info", return_value={"free_gb": 10, "total_gb": 16, "used_gb": 6, "percent": 37.5})
def main_test(_ram_info) -> int:
    with tempfile.TemporaryDirectory(prefix="studio-upgrades-") as temp:
        workspace = Path(temp) / "workspace"
        workspace.mkdir()
        client = _ApiClient()
        _check_model_status_and_unloading(client)
        _check_glossary(client, workspace)
        _check_characters_and_render(client, workspace)

        # Confirm profile JSON was written to disk before temporary cleanup.
        data = json.loads((workspace / "characters.json").read_text(encoding="utf-8"))
        assert data[0]["id"] == "studio-test-character", data
    print("ALL STUDIO UPGRADE CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main_test())
