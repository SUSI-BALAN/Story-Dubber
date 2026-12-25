# Installation and Offline Use

## Release-candidate setup on Windows

Recommended test machine: Windows 11, 16 GB RAM, Ryzen 7 class CPU, RTX 2050 4 GB or comparable. Keep the repository and `backend/.venv` in the application folder; choose a separate persistent workspace for projects and exports. Model caches remain under the user profile unless explicitly configured. No installer or portable distribution is verified yet.

Create the venv and install reviewed dependencies manually, then run `npm.cmd ci` and `npm.cmd run build` in `frontend`. Run `launch_desktop.bat` for the PyWebView application, or `launch_browser.bat` for a browser. Both use the local session bootstrap and read-only preflight; the desktop launcher leaves Python errors visible. Missing dependencies or models are never downloaded by these launchers. Close the native window to stop its in-process backend; browser/development server windows require closing their server console windows.

`backend/.venv/Scripts/python.exe -B backend/launcher_preflight.py --desktop` checks the selected venv, required imports, built UI, FFmpeg, FFprobe, and cache presence without loading models. FFprobe or optional offline models may warn; missing core dependencies or frontend build stop desktop launch. If Tamil text renders as boxes, install a licensed Tamil font or provide the existing font only after its redistribution rights are verified.

Online Edge TTS and Google translation require network access; local OPUS-MT and MMS require previously cached models. OPUS output can omit or change story meaning even when automatic checks pass. Review each Tamil line with a bilingual reader before approval. See `FINAL_ACCEPTANCE_REPORT.md` and `PHYSICAL_OFFLINE_CHECKLIST.md` for uncompleted release checks.

## Current dependency audit

`backend/requirements.txt` contains the application dependencies and does not pin or install PyTorch. The working environment currently has torch 2.14.1+cu126, CUDA runtime 12.6, Transformers 4.57.6 and sentencepiece 0.2.3. Preserve the working torch/CUDA installation when installing the app; do not let a generic requirements install replace it.

Offline English-to-Tamil translation needs:

- PyTorch (`torch`), installed in a build matching the host's CPU/CUDA setup.
- `transformers`.
- `sentencepiece`.
- Cached `Helsinki-NLP/opus-mt-en-dra` model weights and tokenizer files (~308 MB weights plus tokenizer/config files).

`backend/requirements-offline-translation.txt` pins only the tested Transformers and SentencePiece versions and deliberately excludes torch. In the existing venv:

```powershell
cd "D:\AI ass\tamil-story-dubber"
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-offline-translation.txt
```

Only run that install if the two packages are missing or incompatible. Install PyTorch separately using a build appropriate for the computer, before downloading the model. Keep the existing CUDA/PyTorch versions when they are already working.

## Download the model before disconnecting

Start the backend once while connected and select **Local Offline** to trigger model download. Or from the project root:

```powershell
@'
from transformers import MarianMTModel, MarianTokenizer
name = "Helsinki-NLP/opus-mt-en-dra"
MarianTokenizer.from_pretrained(name)
MarianMTModel.from_pretrained(name)
print("Model and tokenizer cached")
'@ | backend\.venv\Scripts\python.exe -
```

Default cache location: `%USERPROFILE%\.cache\huggingface\hub\models--Helsinki-NLP--opus-mt-en-dra`. Set `HF_HOME` before download if a different persistent location is required; keep the same setting for later launches. Verify the cache contains weights, config, vocab and tokenizer files. Do not delete it before offline use.

## Launch

FFmpeg 9.1 and FFprobe 9.1 are installed in the existing WinGet Gyan FFmpeg full build on this machine. The executable directory is already on PATH. Story-Dubber now checks the installed WinGet package in its media-tool discovery path and falls back to the bundled imageio FFmpeg if needed. No external executable was downloaded or added to system PATH during this acceptance run.

Desktop app:

```powershell
cd "D:\AI ass\tamil-story-dubber"
.\launch_desktop.bat
```

Browser app:

```powershell
cd "D:\AI ass\tamil-story-dubber"
.\launch_browser.bat
```

Manual backend:

```powershell
cd "D:\AI ass\tamil-story-dubber\backend"
.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

## After disconnecting

Use **Local Offline** in the translation mode selector. It selects the cached opus-mt-en-dra model. If the local model cannot load, translation returns a clear error; it will not silently switch to Google or MyMemory. The default **Fast Online** mode still requires internet. Scraping chapter URLs and Edge TTS also require internet; local file import, cached offline translation, local render, and installed offline TTS are separate capabilities.

## Troubleshooting

- **Offline model cache error:** reconnect once, use the same Windows profile/cache location, select Local Offline to download, and confirm the snapshot contains the model weight, config, vocab and SentencePiece files.
- **Torch/CUDA import or DLL error:** restore the PyTorch build matched to the installed Python and CUDA/CPU configuration; do not upgrade torch as a first troubleshooting step.
- **Model loads on CPU slowly:** expected fallback when CUDA is unavailable or rejected by resource checks. Allow extra time and preserve RAM reserve.
- **Tamil text but poor meaning:** review the script, add canonical names/terms to the glossary, and correct model omissions before TTS. See `OFFLINE_TRANSLATION_QUALITY.md`.
- **No video export:** verify FFmpeg is available; the current acceptance host had bundled FFmpeg but no standalone `ffprobe` on PATH.
- **No chapter URL import / Edge TTS:** reconnect; those online features are not supplied by offline translation.

## Installation status

Current project environment: installed runtime dependencies were sufficient for the tested offline model; no packages were installed or upgraded in this acceptance run. A clean-machine installation has not been performed.
