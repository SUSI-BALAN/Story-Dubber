"""Read-only Windows launcher checks. No downloads or imports of heavy models."""
import importlib.util
import os
import shutil
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
desktop = "--desktop" in sys.argv
errors = []
warnings = []
if Path(sys.prefix).resolve() != (root / "backend" / ".venv").resolve():
    errors.append("Use backend\\.venv\\Scripts\\python.exe")
for module in ("fastapi", "uvicorn", "multipart", "pymupdf", "easyocr", "edge_tts", "moviepy", "webview"):
    if module == "webview" and not desktop:
        continue
    if importlib.util.find_spec(module) is None:
        if module == "pymupdf" and importlib.util.find_spec("fitz") is not None:
            warnings.append("Legacy PyMuPDF 'fitz' module detected; upgrade to the pymupdf import when approved.")
        else:
            errors.append(f"Missing Python module: {module}")
if desktop and not (root / "frontend" / "dist" / "index.html").is_file():
    errors.append("Frontend build missing. Run: cd frontend && npm.cmd run build")
try:
    import imageio_ffmpeg
    ffmpeg = shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe()
except Exception:
    ffmpeg = shutil.which("ffmpeg")
if not ffmpeg or not Path(ffmpeg).is_file():
    errors.append("FFmpeg missing. Install it manually and add it to PATH.")
ffprobe = shutil.which("ffprobe")
if not ffprobe and ffmpeg:
    ffprobe = str(Path(ffmpeg).with_name("ffprobe.exe"))
if not ffprobe or not Path(ffprobe).is_file():
    warnings.append("FFprobe missing; precise stream checks are unavailable.")
if importlib.util.find_spec("torch") is None or importlib.util.find_spec("transformers") is None:
    warnings.append("Offline OPUS/MMS providers unavailable until their optional packages and cached models are present.")
hf_cache = Path(os.environ.get("HF_HOME", str(Path.home() / ".cache" / "huggingface"))) / "hub"
for name in ("Helsinki-NLP--opus-mt-en-dra", "facebook--mms-tts-tam"):
    if not (hf_cache / f"models--{name}" / "snapshots").is_dir():
        warnings.append(f"Cached model not found: {name}; offline provider may be unavailable.")
easyocr_cache = Path(os.environ.get("EASYOCR_MODULE_PATH", str(Path.home() / ".EasyOCR"))) / "model"
if not (easyocr_cache / "craft_mlt_25k.pth").is_file():
    warnings.append("Cached EasyOCR detection weights not found; OCR may require a manual model setup.")
if not os.environ.get("STORY_DUBBER_LLM_PROVIDER"):
    warnings.append("Optional LLM provider is not configured.")
for item in warnings:
    print("WARNING:", item)
for item in errors:
    print("ERROR:", item)
print("Preflight:", "FAILED" if errors else "PASS")
sys.exit(1 if errors else 0)
