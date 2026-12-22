# Offline Mode Status

## Current State

**Acceptance update (2026-12-19):** The UI's Local Offline translation mode now selects `opus_mt_dra`, loads model/tokenizer with `local_files_only=True`, uses an isolated offline translation-result cache, and does not fall back online. Cache-only provider API validation passed for 25 lines with an online-provider guard. Physical network disconnection and actual desktop restart while disconnected remain **NOT TESTED**; do not claim disconnected-network success. See `OFFLINE_NETWORK_TEST.md` and `OFFLINE_TRANSLATION_QUALITY.md`.

Offline capabilities tested in this environment:

| Feature | Status | Internet Required | Test Result | Evidence |
|---------|--------|-------------------|-------------|----------|
| Edge TTS (ta-IN-ValluvarNeural, ta-IN-PallaviNeural) | Present | Yes | PASS | `test_e2e_small.py` real voice preview/full voice |
| Offline MMS-Tamil TTS (facebook/mms-tts-tam) | Present | No (model cached) | PASS | `_synthesize_mms` produced 29,740 byte WAV for "வணக்கம்" |
| Offline pyttsx3/Windows SAPI TTS | Present | No | PASS | `_synthesize_offline` produced WAV for "வணக்கம்" |
| Offline IndicF5 TTS (ai4bharat/IndicF5) | Present | No (model not installed) | NOT TESTED | `indicf5` package not installed |
| Online translation (Google/MyMemory) | Present | Yes | PASS | `test_e2e_small.py` real 5-line translation to Tamil |
| **Offline opus-mt-en-dra translation (English→Tamil)** | Present | No (model ~293 MB cached) | **PASS** | 25/25 sentences produced valid Tamil; `_translate_opus_mt_dra` |
| Offline IndicTrans2 translation | Present | No (gated model) | FAIL | Gated HF repo, requires authentication |
| Offline Argos translation | Present | No (package missing) | FAIL | `argtrans` package not installed |
| Tamil→English offline | Not supported | N/A | NOT TESTED | opus-mt-en-dra is English→Dravidian only |
| No API key required | Confirmed | N/A | PASS | All engines use bundled/local models |

## Runtime Verification

- Edge TTS — PASS: real female voice preview; real five-clip full-voice track
- MMS Tamil offline TTS — PASS: synthesized Tamil text to 29,740 byte WAV
- pyttx3/SAPI offline TTS — PASS: synthesized Tamil text to WAV
- **Offline opus-mt-en-dra translation — PASS**: 25/25 English→Tamil sentences produced valid Tamil Unicode output (e.g. "Hello, how are you?" → "ஹலோ, எப்படி இருக்கிறீர்கள்?"). Model: Helsinki-NLP/opus-mt-en-dra (77M params, ~293 MB, loads in ~3.5s on CUDA from cache, ~29s first download).
- Offline translation — FAIL for IndicTrans2 (gated) and Argos (missing pkg)
- Tamil→English — NOT SUPPORTED by opus-mt-en-dra (English→Dravidian only)

## Fallback Chain

TTS: edge-tts (online) → MMS Tamil (offline, ~140 MB) → pyttsx3/SAPI (offline, Windows built-in)

Translation: GoogleTranslator (online) → MyMemory (online) → **opus-mt-en-dra (offline)** → Argos (offline, missing) → IndicTrans2 (offline, gated)

## Offline Translation Provider Details

- **Model**: Helsinki-NLP/opus-mt-en-dra (English → Dravidian languages including Tamil)
- **Size**: ~293 MB (77M parameters)
- **VRAM**: ~0.8 GB on CUDA, ~0.4 GB on CPU
- **RAM**: ~0.5 GB additional for tokenizer + model overhead
- **Load time**: ~3.5s from cache on CUDA, ~29s first download
- **Target prefix**: Requires `>>tam<<` prefix before source text for Tamil output
- **Tamil→English**: Not supported by this model (would require Helsinki-NLP/opus-mt-mul-en)
- **Installation**: `pip install transformers torch sentencepiece` (already in backend/.venv)
- **Model cache**: `~/.cache/huggingface/hub/models--Helsinki-NLP--opus-mt-en-dra/`

## Known Gaps

- Offline translation with network disconnected not yet tested in this session (model loads from HF cache)
- Tamil→English offline translation not supported (needs separate model)
- `backend/requirements.txt` has optional local model dependencies commented out — not guaranteed by default install
- No runtime label in UI identifying which features require internet
- Edge TTS failure → offline fallback not tested end-to-end

## Files

- `backend/translator.py` — Google/MyMemory online; opus-mt-en-dra offline (NEW); Argos/IndicTrans2 offline hooks
- `backend/tts_engine.py` — Edge TTS (primary), MMS-Tamil, IndicF5, pyttsx3/SAPI fallback
- `backend/requirements.txt` — Optional local dependencies commented out
