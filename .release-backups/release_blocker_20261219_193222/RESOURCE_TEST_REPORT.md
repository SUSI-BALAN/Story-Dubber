# Resource Test Report

## Current runtime snapshot

Captured before the isolated render tests using `/api/resource-status`:

- RAM: 15.82 GiB total, 7.90 GiB available (50.1% used).
- CPU: 10.8% at the sampled instant.
- GPU: RTX 2050, 4.00 GiB total, 3.23 GiB free (0.77 GiB used).
- D: disk: 149.34 GiB total, 31.06 GiB free.
- Resource levels: RAM/VRAM/disk `ok`; no warnings; no active model.

These are transient readings, not workload peaks.

## Findings and fixes

- Fixed malformed RAM and VRAM rejection returns in `backend/resource_manager.py`. Previously each branch returned a one-item tuple, violating the `(allowed, reason)` contract. New tests assert the rejection reason and verify no active slot remains held.
- Added fail-soft CPU and disk monitoring. CPU read exceptions report 100% (warning/critical classification); disk read `OSError` reports zero free capacity and a critical disk level so the manager does not treat missing disk data as safe.

## Tests actually run

`backend/.venv/Scripts/python.exe -m unittest backend.test_resource_manager -v`

- PASS: RAM rejection includes a reason, enforces the configured 4 GiB reserve, and does not reserve a job slot.
- PASS: VRAM rejection includes a reason and does not reserve a job slot.
- PASS: duplicate render admission is rejected; release frees the slot and key for later work.
- PASS: globally exclusive OCR/translation/TTS/render admission, with nested TTS allowed only for its owning render.
- PASS: render is rejected when free disk falls below the configured 2 GiB reserve.
- PASS: CPU monitoring failure does not raise and is classified as high CPU.
- PASS: disk monitoring failure produces a critical snapshot.

Also passed: live `/api/system-status` and `/api/resource-status` snapshot retrieval, Python compilation, API-level HTTP 503 rejection checks, and the existing isolated studio integration (which includes one-panel rendering).

## Limits

- Admission decision concurrency was made atomic and tested through conflicting job acquisitions; no high-volume stress test was performed.
- Cancellation and exception release paths still need endpoint-level verification.
- Five-panel and 15/30/60-panel runs were sampled at approximately one-second intervals; these system-level samples can miss short peaks and are not app-only memory readings.
- The current test suite does not use pytest because pytest is not installed in the project virtualenv; the added admission checks use standard-library `unittest`.
