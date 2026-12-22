# Offline Network Test

## Result

| Check | Status | Evidence |
|---|---|---|
| Local weights and tokenizer files exist | PASS | Hugging Face cache snapshot contains `pytorch_model.bin` (307,882,461 bytes), config, vocab, source/target SentencePiece models and tokenizer config. A second snapshot also contains `model.safetensors` (307,857,920 bytes). |
| Cached-only model loading | PASS | `from_pretrained(..., local_files_only=True)` with `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`. |
| Offline provider API returns Tamil | PASS | 25/25 lines through `translate_items(engine="opus_mt_dra")`; 25 unique outputs. Full actual output is in `OFFLINE_TRANSLATION_QUALITY.md`. |
| Google/MyMemory not called on offline selection | PASS | Public API-level call ran with `_build_translators` replaced by an assertion that raises if the online provider factory is invoked. The call completed. Static branch inspection confirms only the local opus provider is selected for `offline`/`opus_mt_dra`. |
| Missing local model gives clear failure | PASS | Forced model-unavailable probe returned: `Offline translation unavailable: Helsinki-NLP/opus-mt-en-dra could not load from the local Hugging Face cache. Connect once to download the model, then retry offline.` Online-provider factory was guarded. |
| Fresh process after provider run | PARTIALLY VERIFIED | The 25-line API test ran in a new Python process after a separate cache-only process exited. The desktop application itself was not closed and reopened. |
| Physically disconnected network | NOT TESTED | This environment did not disable the network adapter or otherwise isolate the host. Do not treat Hugging Face offline flags as proof of a disconnected host. |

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
