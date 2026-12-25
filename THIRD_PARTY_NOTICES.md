# Third-party inventory for release review

This is an inventory, not a redistribution clearance. No model, font, music, FFmpeg binary, or browser runtime should enter a release package until its exact source, version, license text, attribution, and redistribution terms have been checked and retained.

| Component | Repository source | Packaging decision |
| --- | --- | --- |
| Python packages | `backend/requirements.txt`, `backend/requirements-offline-translation.txt` | Install into a local venv after reviewing each resolved version and license. Optional torch/CUDA stack needs separate review. |
| JavaScript packages | `frontend/package.json` and lockfile | Build React UI locally; retain a versioned license inventory before distribution. |
| OPUS-MT, MMS Tamil, EasyOCR, optional IndicTrans2/IndicF5 | User model caches | Do not bundle. Confirm each model card and license before any redistribution. |
| Noto Sans Tamil font | `backend/assets/fonts/NotoSansTamil-Regular.ttf` | License file/provenance is not present; block font redistribution until resolved. System Tamil font fallback can be used locally. |
| Background music | `backend/assets/bgm/action.wav`, `calm.wav`, `suspense.wav` | Provenance and permission are not documented; block redistribution and public exports using them until resolved. |
| FFmpeg/FFprobe and Playwright browser | External installations or caches | Do not bundle yet. Review exact binary build, enabled codecs, LGPL/GPL obligations, notices, and browser redistribution terms. |

The repository has no project `LICENSE` file. Public distribution remains blocked pending an owner-selected project license and the inventory above.
