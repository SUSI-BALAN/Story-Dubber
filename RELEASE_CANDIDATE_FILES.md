# Clean source release-candidate file list

Include only these application paths after reviewing the current diff:

- Root: `desktop_app.py`, `launch_desktop.bat`, `launch_browser.bat`, `start.bat`, `.gitignore`.
- Backend: application `.py` files in `backend/` and `backend/extractors/`, excluding `test_*.py`, `task09_*.py`, and `benchmark_*.py`; `requirements.txt` and `requirements-offline-translation.txt`.
- Frontend: `frontend/index.html`, `frontend/package.json`, `frontend/package-lock.json`, `frontend/vite.config.js`, `frontend/src/*.jsx`, `frontend/src/*.css`.
- Documentation: `README.md`, `INSTALLATION_GUIDE.md`, `PROJECT_STATUS.md`, `RELEASE_READINESS.md`, `FINAL_ACCEPTANCE_REPORT.md`, `PHYSICAL_OFFLINE_CHECKLIST.md`, `THIRD_PARTY_NOTICES.md`, `CHANGELOG.md`.

Exclude `.release-backups/`, tracked `.pyc`, `output/`, `.venv/`, `node_modules/`, caches, downloaded models, build artifacts, tests, benchmarks, and all `backend/assets/` until redistribution rights are resolved. This list is a packaging proposal, not a built or tested installer. Do not remove the excluded tracked files from the working tree or history as part of this task.
