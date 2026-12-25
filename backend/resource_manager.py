"""Global resource manager for the Tamil Story Dubber.

Monitors system RAM, process memory, NVIDIA VRAM (when available), CPU usage
and free disk space. Enforces safety limits so the 16 GB / 4 GB VRAM target
machine never starts more heavyweight work than it can sustain:

* one active render job at a time
* one OCR batch at a time
* one local TTS synthesis task at a time
* pause/reject new heavyweight tasks when available RAM falls below a
  configurable safety threshold (~4 GB reserved for Windows/backgrounds)

Duplicate OCR / TTS / render jobs are suppressed by key. All state is guarded
by a re-entrant lock so the FastAPI threadpool and desktop window can share it
safely.

Nothing here imports torch at module import time; CUDA info is delegated to
``backend.model_manager`` which is already lazy and failure-tolerant.
"""

from __future__ import annotations

import os
import shutil
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, Optional

import psutil

import model_manager


class ResourceLevel(str, Enum):
    OK = "ok"
    WARNING = "warning"
    CRITICAL = "critical"


@dataclass
class ResourceSnapshot:
    ram_total_gb: float
    ram_used_gb: float
    ram_available_gb: float
    ram_percent: float
    ram_level: ResourceLevel
    cpu_percent: float
    vram_total_gb: float
    vram_used_gb: float
    vram_free_gb: float
    vram_level: ResourceLevel
    disk_total_gb: float
    disk_used_gb: float
    disk_free_gb: float
    disk_level: ResourceLevel
    active_model: Optional[str]
    active_device: Optional[str]
    warnings: list[str]
    timestamp: str


# Safety defaults for the 16 GB DDR5 + RTX 2050 4 GB target machine.
DEFAULT_RAM_RESERVE_GB = 4.0
DEFAULT_RAM_CRITICAL_GB = 1.5   # reject new heavy tasks below this available
DEFAULT_RAM_WARNING_GB = 3.0    # warn below this available
DEFAULT_VRAM_CRITICAL_GB = 0.5
DEFAULT_VRAM_WARNING_GB = 1.0
DEFAULT_DISK_CRITICAL_GB = 2.0
DEFAULT_DISK_WARNING_GB = 5.0
DEFAULT_CPU_WARNING = 85.0
LOW_MEMORY_MODE_ENV = "STORY_DUBBER_LOW_MEMORY"

_JOB_TYPES = ("render", "ocr", "tts", "translation")


def _env_low_memory() -> bool:
    return str(os.getenv(LOW_MEMORY_MODE_ENV, "")).strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _level_for(value: float, warning: float, critical: float, inverted: bool = True) -> ResourceLevel:
    """Classify a resource value.

    When ``inverted`` is True (RAM available, VRAM free, disk free), lower is
    worse. When False (percent used), higher is worse.
    """
    if inverted:
        if value <= critical:
            return ResourceLevel.CRITICAL
        if value <= warning:
            return ResourceLevel.WARNING
        return ResourceLevel.OK
    if value >= critical:
        return ResourceLevel.CRITICAL
    if value >= warning:
        return ResourceLevel.WARNING
    return ResourceLevel.OK


class ResourceManager:
    """Process-wide singleton for resource monitoring and job gating."""

    def __init__(self) -> None:
        self._lock = threading.RLock()

        # Configurable thresholds.
        self.ram_reserve_gb = DEFAULT_RAM_RESERVE_GB
        self.ram_critical_gb = DEFAULT_RAM_CRITICAL_GB
        self.ram_warning_gb = DEFAULT_RAM_WARNING_GB
        self.vram_critical_gb = DEFAULT_VRAM_CRITICAL_GB
        self.vram_warning_gb = DEFAULT_VRAM_WARNING_GB
        self.disk_critical_gb = DEFAULT_DISK_CRITICAL_GB
        self.disk_warning_gb = DEFAULT_DISK_WARNING_GB
        self.cpu_warning = DEFAULT_CPU_WARNING
        self.low_memory_mode = _env_low_memory()

        # One active job per heavy type.
        self._active_job: Dict[str, Optional[str]] = {jt: None for jt in _JOB_TYPES}

        # Duplicate suppression: (job_type, key) -> job_id
        self._duplicate_keys: Dict[tuple[str, str], str] = {}

        # Warning listeners (frontend pollers can register).
        self._warning_listeners: list[Callable[[ResourceSnapshot], None]] = []

        self._last_snapshot: Optional[ResourceSnapshot] = None
        self._last_snapshot_time = 0.0
        self._snapshot_interval = 2.0

    # ------------------------------------------------------------------ #
    # Configuration
    # ------------------------------------------------------------------ #
    def set_low_memory_mode(self, enabled: bool) -> bool:
        with self._lock:
            self.low_memory_mode = bool(enabled)
            self._last_snapshot = None
            return self.low_memory_mode

    def low_memory_enabled(self) -> bool:
        with self._lock:
            return bool(self.low_memory_mode)

    def configure(self, **kwargs) -> None:
        with self._lock:
            for key, value in kwargs.items():
                if hasattr(self, key):
                    setattr(self, key, value)

    def add_warning_listener(self, listener: Callable[[ResourceSnapshot], None]) -> None:
        with self._lock:
            self._warning_listeners.append(listener)

    def _notify_listeners(self, snapshot: ResourceSnapshot) -> None:
        for listener in list(self._warning_listeners):
            try:
                listener(snapshot)
            except Exception:  # listeners must never break the manager
                pass

    # ------------------------------------------------------------------ #
    # Snapshot
    # ------------------------------------------------------------------ #
    def snapshot(self, force: bool = False) -> ResourceSnapshot:
        now = time.monotonic()
        if (
            not force
            and self._last_snapshot is not None
            and now - self._last_snapshot_time < self._snapshot_interval
        ):
            return self._last_snapshot

        with self._lock:
            ram = model_manager.ram_info()
            vram = model_manager.vram_info()

            ram_available = float(ram.get("free_gb") or 0.0)
            ram_total = float(ram.get("total_gb") or 0.0)
            ram_used = float(ram.get("used_gb") or 0.0)
            ram_percent = float(ram.get("percent") or 0.0)

            try:
                cpu_percent = float(psutil.cpu_percent(interval=None))
            except Exception:  # noqa: BLE001 - monitoring must not take down the API
                cpu_percent = 100.0

            vram_free = float(vram.get("free_gb") or 0.0)
            vram_total = float(vram.get("total_gb") or 0.0)
            vram_used = float(vram.get("used_gb") or 0.0)

            gib = 1024 ** 3
            try:
                disk = shutil.disk_usage(os.path.abspath(os.path.dirname(__file__)))
                disk_total = disk.total / gib
                disk_used = disk.used / gib
                disk_free = disk.free / gib
            except OSError:  # fail closed: unknown disk capacity must not admit work
                disk_total = 0.0
                disk_used = 0.0
                disk_free = 0.0

            warnings: list[str] = []
            ram_level = _level_for(ram_available, self.ram_warning_gb, self.ram_critical_gb, True)
            vram_level = _level_for(vram_free, self.vram_warning_gb, self.vram_critical_gb, True)
            disk_level = _level_for(disk_free, self.disk_warning_gb, self.disk_critical_gb, True)
            cpu_level = _level_for(cpu_percent, self.cpu_warning, 95.0, False)

            if ram_level == ResourceLevel.CRITICAL:
                warnings.append(
                    f"Available RAM critically low ({ram_available:.1f} GB free). "
                    "Heavyweight tasks are paused."
                )
            elif ram_level == ResourceLevel.WARNING:
                warnings.append(
                    f"Available RAM low ({ram_available:.1f} GB free). "
                    "Consider freeing memory before rendering."
                )
            if vram_level == ResourceLevel.CRITICAL:
                warnings.append(
                    f"GPU VRAM critically low ({vram_free:.1f} GB free). "
                    "Using CPU fallback."
                )
            elif vram_level == ResourceLevel.WARNING:
                warnings.append(f"GPU VRAM low ({vram_free:.1f} GB free).")
            if disk_level == ResourceLevel.CRITICAL:
                warnings.append(
                    f"Disk space critically low ({disk_free:.1f} GB free). "
                    "Rendering may fail."
                )
            elif disk_level == ResourceLevel.WARNING:
                warnings.append(f"Disk space low ({disk_free:.1f} GB free).")
            if cpu_level != ResourceLevel.OK:
                warnings.append(f"CPU usage high ({cpu_percent:.0f}%).")

            snap = ResourceSnapshot(
                ram_total_gb=round(ram_total, 2),
                ram_used_gb=round(ram_used, 2),
                ram_available_gb=round(ram_available, 2),
                ram_percent=round(ram_percent, 1),
                ram_level=ram_level,
                cpu_percent=round(cpu_percent, 1),
                vram_total_gb=round(vram_total, 2),
                vram_used_gb=round(vram_used, 2),
                vram_free_gb=round(vram_free, 2),
                vram_level=vram_level,
                disk_total_gb=round(disk_total, 2),
                disk_used_gb=round(disk_used, 2),
                disk_free_gb=round(disk_free, 2),
                disk_level=disk_level,
                active_model=model_manager.active_model(),
                active_device=model_manager.active_device(),
                warnings=warnings,
                timestamp=_now_iso(),
            )
            self._last_snapshot = snap
            self._last_snapshot_time = now
            self._notify_listeners(snap)
            return snap

    # ------------------------------------------------------------------ #
    # Job gating
    # ------------------------------------------------------------------ #
    def can_start_heavy(
        self,
        job_type: str,
        job_id: str,
        required_ram_gb: float = 0.0,
        required_vram_gb: float = 0.0,
        parent_job_id: Optional[str] = None,
    ) -> tuple[bool, str]:
        """Return ``(allowed, reason)`` for starting a heavyweight job.

        Rejects when:
        * job_type is unknown,
        * a job of the same type is already active (different job_id),
        * available RAM is below the configured reserve plus the job's
          requirement,
        * free VRAM is below the critical threshold plus the job's requirement
          (when a GPU is present).
        """
        if job_type not in _JOB_TYPES:
            return False, f"Unknown job type: {job_type}"

        snap = self.snapshot()
        with self._lock:
            current = self._active_job.get(job_type)
            if current is not None and current != job_id:
                return False, f"A {job_type} job is already active ({current})"

            for active_type, active_id in self._active_job.items():
                if active_id is None or active_type == job_type:
                    continue
                nested_render_tts = (
                    job_type == "tts"
                    and active_type == "render"
                    and parent_job_id == active_id
                )
                if not nested_render_tts:
                    return False, (
                        f"A {active_type} job is already active ({active_id}); "
                        f"{job_type} work must wait"
                    )

            ram_reserve = max(self.ram_reserve_gb, self.ram_critical_gb)
            need_ram = required_ram_gb + ram_reserve
            if snap.ram_available_gb < max(need_ram, 0.0):
                return False, (
                    f"Not enough available RAM "
                    f"({snap.ram_available_gb:.1f} GB free, need "
                    f"{need_ram:.1f} GB including {ram_reserve:.1f} GB reserve)"
                )

            if model_manager.cuda_available() and required_vram_gb > 0:
                need_vram = required_vram_gb + self.vram_critical_gb
                if snap.vram_free_gb < max(need_vram, 0.0):
                    return False, (
                        f"Not enough free VRAM "
                        f"({snap.vram_free_gb:.1f} GB free, need "
                        f"{need_vram:.1f} GB including {self.vram_critical_gb:.1f} GB reserve)"
                    )

            if job_type == "render" and snap.disk_free_gb < self.disk_critical_gb:
                return False, (
                    f"Not enough free disk space "
                    f"({snap.disk_free_gb:.1f} GB free, need "
                    f"{self.disk_critical_gb:.1f} GB reserve)"
                )

            return True, "ok"

    def register_job(self, job_type: str, job_id: str) -> bool:
        """Mark a job type as active. Returns False if another job is active."""
        if job_type not in _JOB_TYPES:
            return False
        with self._lock:
            current = self._active_job.get(job_type)
            if current is not None and current != job_id:
                return False
            self._active_job[job_type] = job_id
            return True

    def release_job(self, job_type: str, job_id: str) -> None:
        """Release a job slot if it belongs to this job_id."""
        if job_type not in _JOB_TYPES:
            return
        with self._lock:
            if self._active_job.get(job_type) == job_id:
                self._active_job[job_type] = None

    def active_job(self, job_type: str) -> Optional[str]:
        with self._lock:
            return self._active_job.get(job_type)

    def all_jobs_free(self) -> bool:
        with self._lock:
            return all(v is None for v in self._active_job.values())

    # ------------------------------------------------------------------ #
    # Duplicate suppression
    # ------------------------------------------------------------------ #
    def check_duplicate(self, job_type: str, key: str) -> Optional[str]:
        """Return the existing job_id for this (type, key), or None."""
        if job_type not in _JOB_TYPES:
            return None
        with self._lock:
            return self._duplicate_keys.get((job_type, key))

    def mark_duplicate(self, job_type: str, key: str, job_id: str) -> None:
        if job_type not in _JOB_TYPES:
            return
        with self._lock:
            self._duplicate_keys[(job_type, key)] = job_id

    def unmark_duplicate(self, job_type: str, key: str) -> None:
        if job_type not in _JOB_TYPES:
            return
        with self._lock:
            self._duplicate_keys.pop((job_type, key), None)

    # ------------------------------------------------------------------ #
    # Convenience: combined gate + duplicate check
    # ------------------------------------------------------------------ #
    def acquire(
        self,
        job_type: str,
        job_id: str,
        key: Optional[str] = None,
        required_ram_gb: float = 0.0,
        required_vram_gb: float = 0.0,
        parent_job_id: Optional[str] = None,
    ) -> tuple[bool, str]:
        """Atomically check duplicates, gate resources, and register a job.

        Returns ``(ok, reason)``. When ``key`` is given, a duplicate job with
        the same key causes rejection (the existing job_id is returned in the
        reason).
        """
        if job_type not in _JOB_TYPES:
            return False, f"Unknown job type: {job_type}"

        with self._lock:
            if key is not None:
                existing = self._duplicate_keys.get((job_type, key))
                if existing is not None and existing != job_id:
                    return False, f"Duplicate {job_type} job already running ({existing})"

            allowed, reason = self.can_start_heavy(
                job_type,
                job_id,
                required_ram_gb,
                required_vram_gb,
                parent_job_id=parent_job_id,
            )
            if not allowed:
                return False, reason

            if not self.register_job(job_type, job_id):
                return False, f"Could not register {job_type} job (slot taken)"

            if key is not None:
                self._duplicate_keys[(job_type, key)] = job_id
            return True, "ok"

    def release(self, job_type: str, job_id: str, key: Optional[str] = None) -> None:
        self.release_job(job_type, job_id)
        if key is not None:
            self.unmark_duplicate(job_type, key)


# Module-level singleton.
resource_manager = ResourceManager()


def get_resource_manager() -> ResourceManager:
    return resource_manager
