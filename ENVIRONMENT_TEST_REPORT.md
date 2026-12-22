# Environment Test Report

Observed on 2026-12-19. These are point-in-time environment checks, not application acceptance.

## Runtime checks

| Check | Result | Evidence |
|---|---|---|
| Python | PASS | `python --version` -> Python 3.13.7 |
| Node.js | PASS | `node --version` -> v26.7.0 |
| npm | PASS with PowerShell-specific invocation | `npm --version` was blocked because PowerShell selected `npm.ps1` under execution policy; `npm.cmd --version` -> 11.11.0. |
| Python package consistency | PASS for installed packages only | `python -m pip check` -> “No broken requirements found.” This does not establish that project requirements are installed. |
| FFmpeg on PATH | NOT FOUND | `ffmpeg -version` failed because no command was found. `imageio_ffmpeg` is installed and the renderer has a bundled-binary lookup path, not exercised here. |
| FFprobe on PATH | NOT FOUND | `ffprobe -version` failed because no command was found. |
| NVIDIA device | DETECTED | `nvidia-smi` identified GeForce RTX 2050, 4096 MiB; snapshot showed 723 MiB allocated and 18% utilization. This is a transient reading with Windows processes listed. |
| PyTorch / CUDA runtime (global Python) | NOT AVAILABLE | `import torch` failed with `ModuleNotFoundError` in the global interpreter. |
| PyTorch / CUDA runtime (`backend/.venv`) | PASS | PyTorch 2.14.1+cu126; `torch.cuda.is_available()` -> True; device -> NVIDIA GeForce RTX 2050. |
| Frontend dependencies | PRESENT | `frontend/node_modules` exists. No install or upgrade was performed. |
| Output directory | PRESENT | Existing outputs and project/media folders found. No files were created, modified, or removed during this check. |
| Disk free space | PASS | `shutil.disk_usage('D:\\')` -> 31.06 GiB free of 149.34 GiB. |
| Output write access | PASS (access check) | `os.access('output', os.W_OK)` -> True. This checks permissions without creating a file. |
| Model files in backend tree | NOT FOUND | Filename scan for common `.pt`, `.pth`, `.onnx`, `.bin`, `.safetensors`, and `.model` extensions returned no matches. External caches were not scanned. |

## Python module availability

Checked with `importlib.util.find_spec` in the active Python 3.13 environment:

| Capability / module | Result |
|---|---|
| FastAPI, Uvicorn | Present |
| PyMuPDF (`fitz`), python-docx | Present |
| requests, NumPy, MoviePy, Pillow | Present |
| EasyOCR, OpenCV (`cv2`) | Present |
| ebooklib, BeautifulSoup | Present |
| deep-translator, edge-tts | Present |
| PyTorch | Present in `backend/.venv` (2.14.1+cu126); absent globally |
| Playwright, pywebview | Present |
| mutagen | Missing (optional; code has a MoviePy fallback) |

Both global and `backend/.venv` `pip check` passed. The project virtualenv contains the main declared processing dependencies; the global interpreter is incomplete and should not be used for application runs. No installation was attempted.

## Blockers for later phases

- EasyOCR/OpenCV and PyTorch/CUDA import in the project virtualenv; actual OCR model files/runtime remain unverified.
- CUDA availability is confirmed, but GPU headroom is limited and the observed 723 MiB use is transient. Keep workload tests staged.
- Online translation and Edge TTS modules are present; network availability was not tested.
- Direct FFmpeg/ffprobe commands are unavailable. The bundled FFmpeg executable runs (`9.0.2`); render behavior still needs a small disposable fixture. No `ffprobe` executable was found.
- `mutagen` is missing; audio duration probing may use the existing fallback path.
- Disk has 31.06 GiB free and the output directory reports writable; no write test was performed.
- Node/npm are available through `node` and `npm.cmd`; direct `npm` invokes a blocked PowerShell script shim.

## Commands actually run

`python --version`, `node --version`, `npm --version`, `npm.cmd --version`, `ffmpeg -version`, `ffprobe -version`, global and virtualenv `python -m pip check`, global and virtualenv dependency import-spec probes, virtualenv PyTorch/CUDA probe, `nvidia-smi`, bundled FFmpeg version probe, a backend model-extension scan, `Test-Path frontend/node_modules`, `Get-ChildItem output`, `Get-PSDrive -Name D`, a denied `Get-CimInstance Win32_LogicalDisk` query, and virtualenv `shutil.disk_usage`/output access probe.

No package installation, application startup, model load, OCR, translation, TTS, or render was performed in this phase.
