"""Real local-Uvicorn checkpoint, pause, restart and resume probe."""
import hashlib
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import requests

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

backend = Path(__file__).resolve().parent
root = backend.parent / "output" / "task09_recovery"
root.mkdir(parents=True, exist_ok=True)
cancel_mode = "--cancel" in sys.argv
project_id = "task09-recovery-cancel" if cancel_mode else "task09-recovery"
protected = backend.parent / "output" / "task09_live" / "videos" / "task09-book-fixed_1.mp4"
protected_hash = hashlib.sha256(protected.read_bytes()).hexdigest()
with socket.socket() as probe:
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
base = f"http://127.0.0.1:{port}"


def start_server():
    process = subprocess.Popen(
        [sys.executable, "-B", "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=backend, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=os.environ.copy(),
    )
    for _ in range(100):
        try:
            if requests.get(base + "/api/health", timeout=0.5).status_code == 200:
                return process
        except requests.RequestException:
            time.sleep(0.1)
    raise RuntimeError("Local Uvicorn did not start")


class LocalSession(requests.Session):
    def __init__(self):
        super().__init__()
        self.trust_env = False

    def get(self, path, **kwargs):
        return super().get(base + path, timeout=kwargs.pop("timeout", 150), **kwargs)

    def post(self, path, **kwargs):
        return super().post(base + path, timeout=kwargs.pop("timeout", 150), **kwargs)


def client():
    session = LocalSession()
    result = session.get("/api/session")
    result.raise_for_status()
    session.headers["X-Story-Dubber-CSRF"] = result.json()["csrf_token"]
    return session


def stop_server(process):
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


server = start_server()
try:
    with client() as api:
        blocks = [
            {"id": index, "original_text": f"Original recovery line {index}.",
             "tamil_text": tamil, "narration_approved": True,
             "speaker": "Narrator", "engine": "mms-tamil"}
            for index, tamil in enumerate([
                "நிலா சிறிய பாலத்தை மெதுவாகக் கடந்தாள்.",
                "தோட்டத்தில் ஒரு நீல நிற மலரைக் கண்டாள்.",
                "அவள் அந்த மலரை நண்பனுக்குக் காட்டினாள்.",
            ], 1)
        ]
        payload = {"id": project_id, "title": "Recovery probe", "mode": "book",
                   "workspace_dir": str(root), "blocks": blocks}
        saved = api.post("/api/projects/save", json=payload)
        saved.raise_for_status()
        responses = []

        def generate():
            try:
                with client() as worker:
                    responses.append(worker.post("/api/generate-full-voice", json={
                        "workspace_dir": str(root), "project_id": project_id, "batch_size": 1,
                        "default_voice_engine": "mms-tamil",
                    }))
            except Exception as exc:
                responses.append(exc)

        worker = threading.Thread(target=generate, daemon=True)
        worker.start()
        manifest = root / "projects" / project_id / "project.json"
        for _ in range(800):
            try:
                state = json.loads(manifest.read_text(encoding="utf-8"))
                if (state.get("voice_job") or {}).get("completed_ids"):
                    break
            except (OSError, json.JSONDecodeError):
                pass
            time.sleep(0.05)
        else:
            raise RuntimeError("No real provider checkpoint within 40 seconds")
        first = state["blocks"][0]["audio_path"]
        first_hash = hashlib.sha256(Path(first).read_bytes()).hexdigest()
        paused = api.post("/api/generate-full-voice/pause", json={
            "workspace_dir": str(root), "project_id": project_id})
        print("PAUSE", paused.status_code, paused.text[:200])
        if paused.status_code != 200:
            raise RuntimeError("Pause missed active job")
        for _ in range(100):
            state = json.loads(manifest.read_text(encoding="utf-8"))
            if (state.get("voice_job") or {}).get("status") == "paused":
                break
            time.sleep(0.05)
        else:
            raise RuntimeError("Paused checkpoint was not persisted")
        print("CHECKPOINT", state["voice_job"]["completed_ids"])
        if cancel_mode:
            cancelled = api.post("/api/generate-full-voice/cancel", json={
                "workspace_dir": str(root), "project_id": project_id})
            print("CANCEL", cancelled.status_code)
            cancelled.raise_for_status()
            worker.join(timeout=15)
            state = json.loads(manifest.read_text(encoding="utf-8"))
            print("CANCELLED_CHECKPOINT", state["voice_job"]["status"])
    stop_server(server)
    worker.join(timeout=10)
    server = start_server()
    with client() as api:
        status = api.get("/api/generate-full-voice/status", params={
            "workspace_dir": str(root), "project_id": project_id})
        print("AFTER_RESTART", status.status_code, status.json().get("job", {}).get("status"))
        resumed = api.post("/api/generate-full-voice/resume", json={
            "workspace_dir": str(root), "project_id": project_id})
        print("RESUME", resumed.status_code)
        resumed.raise_for_status()
        assert resumed.json()["job"]["status"] == "completed"
    assert hashlib.sha256(Path(first).read_bytes()).hexdigest() == first_hash
    assert hashlib.sha256(protected.read_bytes()).hexdigest() == protected_hash
    print("REUSED_FIRST_CLIP", first, "PROTECTED_EXPORT_UNCHANGED", True)
finally:
    stop_server(server)
