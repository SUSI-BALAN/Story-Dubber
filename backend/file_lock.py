"""Small Windows/Unix advisory file lock for cross-process cache transactions."""

from contextlib import contextmanager
import os
import threading
import time

_MAP_LOCK = threading.Lock()
_THREAD_LOCKS = {}


@contextmanager
def locked(path: str, timeout: float = 30.0):
    key = os.path.normcase(os.path.abspath(path))
    with _MAP_LOCK:
        thread_lock = _THREAD_LOCKS.setdefault(key, threading.RLock())
    with thread_lock:
        os.makedirs(os.path.dirname(key), exist_ok=True)
        with open(key + ".lock", "a+b") as handle:
            deadline = time.monotonic() + timeout
            while True:
                try:
                    handle.seek(0)
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"Timed out waiting for file lock: {key}")
                    time.sleep(0.05)
            try:
                yield
            finally:
                handle.seek(0)
                if os.name == "nt":
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
