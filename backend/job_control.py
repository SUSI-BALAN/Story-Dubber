"""Thread-safe control plane for long-running, resumable studio jobs.

The HTTP layer and worker threadpool share a single ``JobControl`` instance.
Jobs can be paused, resumed or cancelled between dialogue lines/batches while
their durable checkpoints live in ``project.json``. Process restarts lose the
in-memory events but not the persisted ``voice_job`` checkpoint, so callers can
start the same project again and reuse every valid cached line.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional


class JobCancelled(RuntimeError):
    """Raised at the next safe boundary after a cancellation request."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class _Job:
    job_id: str
    project_id: Optional[str]
    workspace: str
    total: int
    started_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)
    finished_at: Optional[str] = None
    completed: int = 0
    status: str = "running"
    message: str = ""
    error: Optional[str] = None
    options: Dict = field(default_factory=dict)
    completed_ids: List = field(default_factory=list)
    pause_event: threading.Event = field(default_factory=threading.Event)
    cancel_event: threading.Event = field(default_factory=threading.Event)
    active: bool = True


class JobControl:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._jobs: Dict[str, _Job] = {}

    def start(
        self,
        job_id: str,
        project_id: Optional[str],
        workspace: str,
        total: int,
        options: Optional[Dict] = None,
        completed_ids: Optional[List] = None,
    ) -> Dict:
        with self._lock:
            job = _Job(
                job_id=str(job_id),
                project_id=project_id,
                workspace=str(workspace or ""),
                total=max(0, int(total or 0)),
                options=dict(options or {}),
                completed_ids=list(completed_ids or []),
                completed=len(set(map(str, completed_ids or []))),
            )
            self._jobs[job.job_id] = job
            return self._public(job)

    def _public(self, job: _Job) -> Dict:
        return {
            "id": job.job_id,
            "project_id": job.project_id,
            "workspace": job.workspace,
            "total": job.total,
            "completed": job.completed,
            "status": job.status,
            "message": job.message,
            "error": job.error,
            "started_at": job.started_at,
            "updated_at": job.updated_at,
            "finished_at": job.finished_at,
            "paused": job.pause_event.is_set(),
            "cancel_requested": job.cancel_event.is_set(),
            "active": job.active,
            "resumable": job.status in ("paused", "interrupted", "cancelled", "failed"),
            "options": dict(job.options),
            "completed_ids": list(job.completed_ids),
        }

    def snapshot(self, job_id: str) -> Optional[Dict]:
        with self._lock:
            job = self._jobs.get(str(job_id))
            return self._public(job) if job else None

    def find_active(
        self,
        workspace: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> Optional[Dict]:
        wanted_workspace = str(workspace or "")
        with self._lock:
            for job in self._jobs.values():
                if not job.active:
                    continue
                if project_id and job.project_id != project_id:
                    continue
                if wanted_workspace and job.workspace != wanted_workspace:
                    continue
                return self._public(job)
        return None

    def update(
        self,
        job_id: str,
        *,
        completed: Optional[int] = None,
        total: Optional[int] = None,
        message: Optional[str] = None,
        completed_id=None,
        options: Optional[Dict] = None,
    ) -> Optional[Dict]:
        with self._lock:
            job = self._jobs.get(str(job_id))
            if not job:
                return None
            if total is not None:
                job.total = max(0, int(total))
            if completed is not None:
                job.completed = max(0, int(completed))
            if completed_id is not None:
                value = str(completed_id)
                if value not in job.completed_ids:
                    job.completed_ids.append(value)
                job.completed = min(job.total, len(job.completed_ids)) if job.total else len(job.completed_ids)
            if message is not None:
                job.message = str(message)
            if options is not None:
                job.options = dict(options)
            job.updated_at = _now_iso()
            return self._public(job)

    def request_pause(self, job_id: str) -> Optional[Dict]:
        with self._lock:
            job = self._jobs.get(str(job_id))
            if not job or not job.active:
                return None
            job.pause_event.set()
            if job.status == "running":
                job.status = "paused"
            job.updated_at = _now_iso()
            return self._public(job)

    def resume(self, job_id: str) -> Optional[Dict]:
        with self._lock:
            job = self._jobs.get(str(job_id))
            if not job or not job.active:
                return None
            job.pause_event.clear()
            if job.status == "paused":
                job.status = "running"
            job.updated_at = _now_iso()
            return self._public(job)

    def request_cancel(self, job_id: str) -> Optional[Dict]:
        with self._lock:
            job = self._jobs.get(str(job_id))
            if not job or not job.active:
                return None
            job.cancel_event.set()
            job.status = "cancelling"
            job.updated_at = _now_iso()
            return self._public(job)

    def wait_if_paused(self, job_id: str) -> None:
        """Block while paused and raise ``JobCancelled`` on cancellation."""
        delay = 0.02
        while True:
            with self._lock:
                job = self._jobs.get(str(job_id))
                if not job:
                    return
                if job.cancel_event.is_set():
                    job.status = "cancelled"
                    job.updated_at = _now_iso()
                    raise JobCancelled("Job cancelled by user")
                if not job.pause_event.is_set():
                    if job.status == "paused":
                        job.status = "running"
                        job.updated_at = _now_iso()
                    return
                if job.status != "paused":
                    job.status = "paused"
                    job.updated_at = _now_iso()
            time.sleep(delay)
            delay = min(delay * 1.5, 0.2)

    def finish(self, job_id: str, status: str, error: Optional[str] = None) -> Optional[Dict]:
        with self._lock:
            job = self._jobs.get(str(job_id))
            if not job:
                return None
            job.status = str(status)
            job.error = error
            job.finished_at = _now_iso()
            job.updated_at = job.finished_at
            job.active = False
            job.pause_event.clear()
            return self._public(job)


job_control = JobControl()
