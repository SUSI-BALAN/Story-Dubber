"""Exclusive lifecycle manager for heavyweight local AI models.

The app targets a 4 GB RTX 2050 laptop GPU (plus 16 GB system RAM), so only one
CUDA-heavy model may live on the GPU at a time. Before a new model (``ocr``,
``translator`` or ``tts_local``) is loaded, any previously active model is
unloaded and both ``gc.collect()`` and ``torch.cuda.empty_cache()`` are run.
When the GPU is absent, or free VRAM drops under :data:`MIN_FREE_VRAM_GB`, the
caller is told to use the CPU instead via :func:`before_load`.

Nothing here imports ``torch`` at module import time; every CUDA call is guarded
so the app keeps working on CPU-only installs and inside the desktop window
(``desktop_app.py``) without pulling in heavy dependencies.
"""

from __future__ import annotations

import gc
import importlib.util
import logging
import threading
from typing import Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

# A 4 GB card needs ~1.2 GB free before another model is worth loading onto it.
MIN_FREE_VRAM_GB = 1.2

MODEL_KINDS = ("ocr", "translator", "tts_local")

_ACTIVE_LOCK = threading.RLock()
_ACTIVE: Dict[str, object] = {
    "kind": None,
    "handle": None,
    "unload": None,
    "device": None,
}


# --------------------------------------------------------------------------- #
# Torch / CUDA helpers (all lazy and failure-tolerant)
# --------------------------------------------------------------------------- #
def _load_torch():
    """Return the ``torch`` module, or ``None`` when it is not installed."""
    try:
        import torch  # noqa: WPS433 - intentionally lazy
    except Exception:  # noqa: BLE001
        return None
    return torch


def cuda_available() -> bool:
    torch = _load_torch()
    if torch is None:
        return False
    try:
        return bool(torch.cuda.is_available())
    except Exception:  # noqa: BLE001
        return False


def _empty_cuda_cache() -> None:
    gc.collect()
    torch = _load_torch()
    if torch is None:
        return
    try:
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()
    except Exception:  # noqa: BLE001
        pass


def release_memory() -> None:
    """Collect garbage and flush cached CUDA memory (safe on CPU-only installs)."""
    _empty_cuda_cache()


def can_use_gpu(required_gb: float = MIN_FREE_VRAM_GB) -> bool:
    """Return True only when CUDA exists and at least ``required_gb`` is free."""
    if not cuda_available():
        return False
    try:
        return free_vram_gb() >= max(float(required_gb), 0.0)
    except Exception:  # noqa: BLE001
        return False


def vram_info() -> Dict[str, object]:
    """Return GPU name plus free/total VRAM in GB (zeros when no GPU)."""
    info: Dict[str, object] = {
        "name": "CPU",
        "free_gb": 0.0,
        "total_gb": 0.0,
        "used_gb": 0.0,
        "cuda_available": False,
    }
    torch = _load_torch()
    if torch is None:
        return info
    try:
        if not torch.cuda.is_available():
            return info
        device = torch.cuda.current_device()
        name = torch.cuda.get_device_name(device)
        free_bytes, total_bytes = torch.cuda.mem_get_info(device)
        gib = float(1024 ** 3)
        free_gb = round(free_bytes / gib, 2)
        total_gb = round(total_bytes / gib, 2)
        info.update(
            {
                "name": name,
                "free_gb": free_gb,
                "total_gb": total_gb,
                "used_gb": round(max(total_gb - free_gb, 0.0), 2),
                "cuda_available": True,
            }
        )
    except Exception:  # noqa: BLE001
        pass
    return info


def free_vram_gb() -> float:
    return float(vram_info().get("free_gb", 0.0) or 0.0)


def ram_info() -> Dict[str, object]:
    """Return system RAM used/total in GB (zeros when it cannot be read)."""
    info: Dict[str, object] = {
        "total_gb": 0.0,
        "used_gb": 0.0,
        "free_gb": 0.0,
        "percent": 0.0,
    }
    gib = float(1024 ** 3)
    try:
        import psutil  # type: ignore

        memory = psutil.virtual_memory()
        total = memory.total / gib
        used = (memory.total - memory.available) / gib
        info.update(
            {
                "total_gb": round(total, 2),
                "used_gb": round(used, 2),
                "free_gb": round(memory.available / gib, 2),
                "percent": round(float(memory.percent), 1),
            }
        )
        return info
    except Exception:  # noqa: BLE001
        pass
    try:
        import ctypes
        import sys

        if sys.platform != "win32":
            raise RuntimeError("not windows")

        class _MemoryStatusEx(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = _MemoryStatusEx()
        status.dwLength = ctypes.sizeof(_MemoryStatusEx)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return info
        total = status.ullTotalPhys / gib
        free = status.ullAvailPhys / gib
        info.update(
            {
                "total_gb": round(total, 2),
                "used_gb": round(max(total - free, 0.0), 2),
                "free_gb": round(free, 2),
                "percent": round(float(status.dwMemoryLoad), 1),
            }
        )
    except Exception:  # noqa: BLE001
        pass
    return info


def _choose_device(required_gb: float = MIN_FREE_VRAM_GB) -> str:
    """Return ``"cuda"`` only if a GPU exists and enough VRAM is free."""
    if not cuda_available():
        return "cpu"
    try:
        if free_vram_gb() < max(required_gb, 0.0):
            return "cpu"
    except Exception:  # noqa: BLE001
        return "cpu"
    return "cuda"


# --------------------------------------------------------------------------- #
# Lifecycle API
# --------------------------------------------------------------------------- #
def _run_unload_callback() -> None:
    unload = _ACTIVE.get("unload")
    handle = _ACTIVE.get("handle")
    if callable(unload):
        try:
            unload(handle)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Model unload callback failed: %s", exc)


def unload_active(kind: Optional[str] = None) -> None:
    """Unload the active model, collect garbage and empty the CUDA cache.

    When ``kind`` is provided only that model kind is unloaded; otherwise any
    active model is released.
    """
    with _ACTIVE_LOCK:
        active_kind = _ACTIVE.get("kind")
        if active_kind is None:
            _empty_cuda_cache()
            return
        if kind is not None and active_kind != kind:
            return
        _run_unload_callback()
        _ACTIVE.update(
            {"kind": None, "handle": None, "unload": None, "device": None}
        )
    _empty_cuda_cache()


def before_load(
    kind: str,
    unload: Optional[Callable[[object], None]] = None,
    required_gb: float = MIN_FREE_VRAM_GB,
) -> str:
    """Prepare to load ``kind`` and return the device to use (``cuda``/``cpu``).

    Any *different* active heavyweight model is first unloaded with
    ``gc.collect()`` + ``torch.cuda.empty_cache()``. The returned device is
    ``"cpu"`` automatically when there is no GPU or free VRAM is below
    ``required_gb`` (default :data:`MIN_FREE_VRAM_GB`).
    """
    kind = str(kind or "").strip().lower()
    with _ACTIVE_LOCK:
        active_kind = _ACTIVE.get("kind")
        if active_kind is not None and active_kind != kind:
            _run_unload_callback()
            _ACTIVE.update(
                {"kind": None, "handle": None, "unload": None, "device": None}
            )
            _empty_cuda_cache()

        device = _choose_device(required_gb)
        _ACTIVE.update(
            {
                "kind": kind or None,
                "handle": None,
                "unload": unload,
                "device": device,
            }
        )
        if device != "cuda" and cuda_available():
            logger.info(
                "Free VRAM %.2f GB < %.2f GB required; using CPU for '%s'",
                free_vram_gb(),
                required_gb,
                kind,
            )
        return device


def mark_active(handle: object = None, device: Optional[str] = None) -> None:
    """Record that the model prepared by :func:`before_load` is now loaded."""
    with _ACTIVE_LOCK:
        _ACTIVE["handle"] = handle
        if device is not None:
            _ACTIVE["device"] = device


def active_model() -> Optional[str]:
    with _ACTIVE_LOCK:
        return _ACTIVE.get("kind")  # type: ignore[return-value]


def active_device() -> Optional[str]:
    with _ACTIVE_LOCK:
        return _ACTIVE.get("device")  # type: ignore[return-value]


# --------------------------------------------------------------------------- #
# Engine discovery / status
# --------------------------------------------------------------------------- #
def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:  # noqa: BLE001
        return False


def available_engines() -> Dict[str, List[str]]:
    """Return which translation/TTS engines are usable online vs offline."""
    online: List[str] = []
    offline: List[str] = []

    if _has_module("deep_translator"):
        online.extend(["google", "mymemory"])
    if _has_module("edge_tts"):
        online.append("edge_tts")

    if _has_module("argostranslate"):
        offline.append("argos")
    if _has_module("transformers") and _has_module("torch"):
        offline.append("indictrans2")
        offline.append("mms_tamil")
    if _has_module("easyocr"):
        offline.append("easyocr_ocr")
    if _has_module("pyttsx3"):
        offline.append("pyttsx3")
    if _has_module("System.Speech") or _has_module("pythoncom"):
        offline.append("windows_sapi")

    return {"online": online, "offline": offline}


def system_status() -> Dict[str, object]:
    """Return GPU/VRAM and RAM details, the active model and available engines."""
    return {
        "gpu": vram_info(),
        "ram": ram_info(),
        "active_model": active_model(),
        "active_device": active_device(),
        "min_free_vram_gb": MIN_FREE_VRAM_GB,
        "engines": available_engines(),
    }


def free_memory() -> Dict[str, object]:
    """Unload the active cached model, collect garbage and empty the CUDA cache."""
    had_active = active_model() is not None
    unload_active()
    _empty_cuda_cache()
    return {
        "status": "ok",
        "unloaded": had_active,
        "system": system_status(),
    }
