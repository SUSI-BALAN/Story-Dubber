"""Process-level offline probe for cached OPUS and MMS; no model downloads."""
import os
import socket
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import translator
import tts_engine

attempts = []
original_connect = socket.socket.connect
original_getaddrinfo = socket.getaddrinfo


def checked_connect(sock, address):
    host = address[0] if isinstance(address, tuple) else ""
    if host not in ("127.0.0.1", "::1", "localhost"):
        attempts.append(str(host))
        raise OSError("External network blocked by Task 09 probe")
    return original_connect(sock, address)


def checked_getaddrinfo(host, *args, **kwargs):
    if host not in ("127.0.0.1", "::1", "localhost", None):
        attempts.append(str(host))
        raise OSError("External DNS blocked by Task 09 probe")
    return original_getaddrinfo(host, *args, **kwargs)


socket.socket.connect = checked_connect
socket.getaddrinfo = checked_getaddrinfo
root = Path(__file__).resolve().parents[1] / "output" / "task09_live"
try:
    text = translator.translate_page_script(
        "Nila crossed the bridge and opened the gate.", engine="opus_mt_dra",
        workspace_dir=str(root), cache={}, glossary={"Nila": "நிலா"},
        provider_only=translator.OPUS_MT_DRA_MODEL_NAME,
    )
    print("OFFLINE_OPUS", repr(text))
    clips = tts_engine.generate_audio(
        [{"id": 91, "tamil_text": "நிலா பாலத்தைக் கடந்து கதவைத் திறந்தாள்.",
          "speaker": "Female", "engine": "mms-tamil"}],
        str(root / "offline_audio"), reuse_existing=False,
        default_voice_engine="mms-tamil",
    )
    print("OFFLINE_MMS", clips[0]["duration"], clips[0]["audio_path"])
    print("BLOCKED_NETWORK_ATTEMPTS", attempts)
finally:
    socket.socket.connect = original_connect
    socket.getaddrinfo = original_getaddrinfo
