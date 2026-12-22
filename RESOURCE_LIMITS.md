# Resource Limits

These defaults are conservative starting points for the observed 16 GB RAM / RTX 2050 4 GB machine. They are safeguards, not hardware guarantees.

## Offline translation model resource footprint

| Component | RAM | VRAM | Load time (cached) |
|-----------|-----|------|-------------------|
| Helsinki-NLP/opus-mt-en-dra (~293 MB weights) | ~0.5 GB | ~0.8 GB (CUDA) / ~0.4 GB (CPU) | ~3.5s CUDA / ~15s CPU |
| (During translation) | +0.1 GB per batch | — | ~0.1s per sentence |

The opus-mt-en-dra model is released on first translation use and cached in the HuggingFace cache (`~/.cache/huggingface/hub/`). Subsequent loads are fast. It shares the `translator` model_manager slot, so it cannot run concurrently with IndicTrans2 or the OCR reader. It uses the same 4 GiB RAM reserve as other heavy jobs.

## Current admission defaults

| Resource | Warning | Reject / stop | Behavior |
|---|---:|---:|---|
| Available RAM | Below 3.0 GiB | Below the configured 4.0 GiB reserve plus the job's declared requirement | Heavy work is rejected before start. Active OCR also stops at 4.0 GiB available RAM between panels. |
| Free VRAM | Below 1.0 GiB | Below 0.5 GiB plus the job's declared requirement | CUDA-dependent jobs are rejected when CUDA is available and free VRAM is insufficient; model manager chooses CPU when possible. |
| Free disk | Below 5.0 GiB | Below 2.0 GiB for render admission | Unknown disk capacity is treated as 0 GiB free. |
| CPU | At/above 85% | At/above 95% is critical classification | CPU is reported; admission currently focuses on RAM, VRAM, and render disk reserve. |
| Heavy jobs | — | One active job type globally | OCR, translation, TTS preview/full voice, and render exclude one another. Render may acquire a nested TTS slot for its own audio-preparation phase. |
| FFmpeg segment workers | — | One worker | Segments are processed sequentially. |

The resource manager samples whole-system RAM/CPU/GPU/disk status. It does not predict the exact memory needed by a source chapter. The 4 GiB OCR reserve check is deliberately between panels; a single panel inference can temporarily consume more memory before control returns.

## Measured bounded runs

### Release blocker retest (2026-12-19)

The sequential 5/15/60 full-resolution fresh-render suite ran with one-second whole-system RAM/VRAM/CPU sampling. Baseline: 9.85 GiB RAM used / 5.98 GiB available; 0.77 GiB VRAM used / 3.23 GiB free; CPU 8.5%. Across 68 samples: peak RAM used 10.79 GiB, minimum available RAM 5.03 GiB, peak VRAM used 0.77 GiB, minimum VRAM free 3.23 GiB, peak sampled CPU 91.6%. All render cases passed; the 218-panel render was not run. See `phase5_test_results.json` for per-output streams, duration, sync and decode checks.

CPU reached 91.6% in at least one one-second sample, while sampled RAM remained above the configured 4 GiB reserve. Brief transients between samples may be higher. These are whole-system measurements, not per-process allocations.

The latest five-panel end-to-end sampler collected 24 one-second-ish snapshots over 24.2 seconds: peak system RAM used 8.86 GiB, minimum available RAM 6.96 GiB, peak GPU memory used 1.26 GiB, and peak sampled CPU 30.5%. These are whole-machine readings and discrete samples, not application-only allocation or continuous hardware telemetry.

The synthetic-media renderer stages sampled:

| Panels | Duration | Peak system RAM used | Minimum available RAM | Peak GPU memory used | Peak sampled CPU |
|---:|---:|---:|---:|---:|---:|
| 15 | 14.3 s | 8.44 GiB | 7.38 GiB | 0.77 GiB | 31.0% |
| 30 | 27.5 s | 8.42 GiB | 7.40 GiB | 0.77 GiB | 28.5% |
| 60 | 53.9 s | 8.38 GiB | 7.44 GiB | 0.77 GiB | 31.6% |

All rendered in draft mode, sequentially, from generated fixture panels and audio. They do not establish full-resolution long-chapter performance or OCR/TTS memory at those panel counts.

## Operator guidance

- Keep projects on the desired workspace drive and check free space before rendering.
- Use one Story-Dubber instance and one heavy operation at a time.
- Prefer draft output for initial review. Stop if available RAM approaches 4 GiB, VRAM becomes critical, free disk approaches 2 GiB, the UI hangs, or driver errors appear.
- The full 218-panel chapter has not been run. It requires a separate explicit approval after reviewing the staged evidence.
