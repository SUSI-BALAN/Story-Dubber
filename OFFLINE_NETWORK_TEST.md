# Offline Network Test

## Result

Preflight update: 2026-12-19 20:23 Asia/Kolkata. Project backup and cache checks are complete. The physical disconnect itself still awaits the user's explicit confirmation.

| Check | Status | Evidence |
|---|---|---|
| Local weights and tokenizer files exist | PASS | Hugging Face cache snapshot contains `pytorch_model.bin` (307,882,461 bytes), config, vocab, source/target SentencePiece models and tokenizer config. A second snapshot also contains `model.safetensors` (307,857,920 bytes). |
| Cached-only model loading | PASS | `from_pretrained(..., local_files_only=True)` with `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`. |
| Offline provider API returns Tamil | PASS | 25/25 lines through `translate_items(engine="opus_mt_dra")`; 25 unique outputs. Full actual output is in `OFFLINE_TRANSLATION_QUALITY.md`. |
| Google/MyMemory not called on offline selection | PASS | Public API-level call ran with `_build_translators` replaced by an assertion that raises if the online provider factory is invoked. The call completed. Static branch inspection confirms only the local opus provider is selected for `offline`/`opus_mt_dra`. |
| Missing local model gives clear failure | PASS | Forced model-unavailable probe returned: `Offline translation unavailable: Helsinki-NLP/opus-mt-en-dra could not load from the local Hugging Face cache. Connect once to download the model, then retry offline.` Online-provider factory was guarded. |
| Fresh process after provider run | PARTIALLY VERIFIED | The 25-line API test ran in a new Python process after a separate cache-only process exited. The desktop application itself was not closed and reopened. |
| Physically disconnected network | BLOCKED | The network adapter was not disabled; this test awaits explicit user confirmation. Do not treat Hugging Face offline flags as proof of a disconnected host. |

| Preflight project backup | PASS | `.release-backups\release_blocker_20261219_193222` contains the project and output data (initial copy: 4,078 files / 1,664,867,668 bytes; current copy: 4,087 files / 1,667,425,918 bytes after adding fixtures and a pre-edit test-script copy; excludes only `.git`, `backend/.venv`, and `frontend/node_modules`). |
| Cache files rechecked before physical test | PASS | `snapshot_download(repo_id="Helsinki-NLP/opus-mt-en-dra", local_files_only=True)` resolved the cache locally; config, vocab, both SentencePiece models, tokenizer config and 307,882,461-byte `pytorch_model.bin` were present. |
| Offline provider preflight | PASS (prior evidence) | One fresh line translated in `HF_HUB_OFFLINE=1`/`TRANSFORMERS_OFFLINE=1`; online provider factory replaced with an assertion. Provider code uses `local_files_only=True` and an isolated `translation_cache.opus_mt_dra.json`. |
| Prepared first/restart test harness | PASS (preparation only) | Existing `run_offline_acceptance.py` was inspected and syntax-checked; it calls only `127.0.0.1:8000`. A pre-edit copy is retained. Error responses now write JSON evidence and the exit code checks the `translated` flag. No translation test was run in this review. |

## Exact test context

- Model: `Helsinki-NLP/opus-mt-en-dra`, English to Dravidian with `>>tam<<` target prefix.
- Cache: `%USERPROFILE%\.cache\huggingface\hub\models--Helsinki-NLP--opus-mt-en-dra` (currently `C:\Users\susib\.cache\huggingface\hub\...`).
- Runtime observed: Python 3.13.7, torch 2.14.1+cu126, Transformers 4.57.6, sentencepiece 0.2.3, CUDA 12.6 available.
- The explicit provider downloads no model artifacts because `local_files_only=True` is passed to tokenizer and model loaders.
- Offline translation outputs use `translation_cache.opus_mt_dra.json`, separate from online-provider results, so a previous Google/MyMemory translation cannot masquerade as an opus-model result.
- Online translation remains available only when the caller selects `online`; offline failures propagate to the API as an error and do not invoke Google or MyMemory.

## Required physical disconnect procedure

This release gate still needs a witnessed operator run:

1. Confirm the cache folder above contains model weights, config, vocab and both SentencePiece files.
2. Disconnect Wi-Fi/Ethernet using Windows Settings or disable the active adapter.
3. Start the desktop app with `launch_desktop.bat` and select **Local Offline**.
4. Translate 25 uncached English lines. Verify no connection and that every block has Tamil output; compare with `OFFLINE_TRANSLATION_QUALITY.md`.
5. Close the actual desktop window and backend completely, keep the network disconnected, relaunch, then translate another uncached line.
6. Temporarily run with an isolated/empty Hugging Face cache in a disposable profile and verify the clear cache error. Do not remove the user's real model cache.
7. Record the operator, date, adapter state, app process restart, and results here before changing the physical-disconnect status to PASS.

**Release gate: NOT PASSED.** Offline-cache behavior passes, but the user-required disconnected-network test is not established.

## Next step requiring the user

Please disconnect Wi-Fi and Ethernet using Windows Settings or the physical adapter controls, then reply **“Disconnected; ready.”** Do not disable the network through this assistant. Keep the model cache intact. After your confirmation, restart Story-Dubber and leave the desktop app open. Manually select **Local Offline** in the UI and report that selection, then I can run the 25-line local API check. The prepared script explicitly sends `engine="opus_mt_dra"`; it validates the same backend provider but does not inspect the UI button state. The smaller post-restart check follows only after closing and reopening the app while still disconnected.

The 25 new sentences and post-restart five-sentence set are prepared in `.release-backups\release_blocker_20261219_193222\offline-acceptance\run_offline_acceptance.py`. With the desktop app running locally after your disconnect, run from the project root:

```powershell
backend\.venv\Scripts\python.exe .release-backups\release_blocker_20261219_193222\offline-acceptance\run_offline_acceptance.py full
```

After the full run, close Story-Dubber, confirm shutdown, relaunch it while still disconnected, then run:

```powershell
backend\.venv\Scripts\python.exe .release-backups\release_blocker_20261219_193222\offline-acceptance\run_offline_acceptance.py smoke
```

These scripts call only `127.0.0.1:8000`; result JSON files contain the actual translations or errors. Keep the application open while each script runs. They are prepared but have **NOT BEEN RUN** because physical disconnection and app restarts require the user.
