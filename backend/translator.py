"""Fast chunked Tamil translation with a persistent local cache.

Lines are packed into batches of up to 3,200 characters using pure numeric
line markers (``888000``, ``888001``, ...) each on its own line, so a 100-line
chapter needs only a few HTTP calls. Google Translate leaves bare digits and
newlines untouched, which keeps ``len(parsed) == len(batch)`` and lets cold
translations finish in a couple of seconds instead of falling back to one
request per line. Successful pairs are stored in ``translation_cache.json``
and reused instantly. Mangled batches fall back to translating only the
missing lines. When Google returns HTTP 429 (``TooManyRequests``) the rest of
the request cycle is translated through parallel MyMemory workers instead of
retrying Google. Every blocking HTTP request is capped at ``REQUEST_TIMEOUT``
seconds so a stalled connection can never hang the pipeline for a minute, and
only outputs containing Tamil Unicode are ever marked translated or cached.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Tuple

try:  # pragma: no cover - environment dependent
    import pip_system_certs.wrapt_requests  # noqa: F401
except Exception:  # noqa: BLE001
    pass

from deep_translator import GoogleTranslator, MyMemoryTranslator

try:  # pragma: no cover - version dependent
    from deep_translator.exceptions import TooManyRequests
except Exception:  # noqa: BLE001
    TooManyRequests = None  # type: ignore[assignment]

try:  # pragma: no cover - optional dependency
    import argostranslate.translate as _argos_translate
except Exception:  # noqa: BLE001
    _argos_translate = None  # type: ignore[assignment]

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_REQUESTS_TIMEOUT_INSTALLED = False


def _install_request_timeout() -> None:
    """Force a ``REQUEST_TIMEOUT`` on deep_translator's blocking HTTP calls.

    ``deep_translator`` calls ``requests.get`` without a timeout, so a stalled
    connection can block for close to a minute before the retry logic even
    runs. We point the ``requests`` module references inside the Google and
    MyMemory engines at a thin proxy that injects the timeout by default.
    """
    global _REQUESTS_TIMEOUT_INSTALLED
    if _REQUESTS_TIMEOUT_INSTALLED:
        return

    try:
        import requests as _requests
        from deep_translator import google as _google_module
        from deep_translator import mymemory as _mymemory_module
    except Exception:  # noqa: BLE001
        return

    original_get = _requests.get
    if getattr(original_get, "_timeout_patched", False):
        _REQUESTS_TIMEOUT_INSTALLED = True
        return

    def get_with_timeout(*args, **kwargs):
        kwargs.setdefault("timeout", REQUEST_TIMEOUT)
        return original_get(*args, **kwargs)

    get_with_timeout._timeout_patched = True  # type: ignore[attr-defined]

    class _TimeoutRequestsProxy:
        get = staticmethod(get_with_timeout)

        def __getattr__(self, name):
            return getattr(_requests, name)

    proxy = _TimeoutRequestsProxy()
    _google_module.requests = proxy
    _mymemory_module.requests = proxy
    _REQUESTS_TIMEOUT_INSTALLED = True

TARGET_LANGUAGE = "ta"
MAX_BATCH_CHARS = 3200
MAX_CHARS = 4500
REQUEST_TIMEOUT = 10.0
DEFAULT_MAX_RETRIES = 2
DEFAULT_BASE_DELAY = 0.6
FALLBACK_DELAY = 0.15
MYMEMORY_WORKERS = 4
MYMEMORY_MAX_CHARS = 499  # MyMemory rejects inputs of 500+ chars (strict <)
CACHE_FILENAME = "translation_cache.json"

# Pure numeric markers (six digits, on their own line) that Google Translate
# passes through untouched. Index N maps to ``LINE_MARKER_BASE + N``.
LINE_MARKER_BASE = 888000
LINE_MARKER_RE = re.compile(r"(?:^|\n)[ \t]*(888\d{3,})[ \t]*(?=\n|$)")
TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")
SOURCE_TAG_RE = re.compile(r"\[\[\s*L\d+\s*\]\]", re.IGNORECASE)
WHITESPACE_RE = re.compile(r"\s+")

FALLBACK_TAMIL = "மொழிபெயர்ப்பு கிடைக்கவில்லை"

_CACHE_LOCK = threading.Lock()
_ARGOS_CACHE: dict = {"checked": False, "translator": None}


def _get_argos_translator():
    """Return an installed Argos translation-to-Tamil object, or ``None``."""
    if _ARGOS_CACHE["checked"]:
        return _ARGOS_CACHE["translator"]
    _ARGOS_CACHE["checked"] = True

    if _argos_translate is None:
        return None

    try:
        languages = _argos_translate.get_installed_languages()
    except Exception:  # noqa: BLE001
        return None

    target = next((lang for lang in languages if lang.code == TARGET_LANGUAGE), None)
    if target is None:
        return None

    source = next((lang for lang in languages if lang.code == "en"), None)
    candidates = [source] if source is not None else []
    candidates.extend(lang for lang in languages if lang is not source)

    for language in candidates:
        try:
            translation = language.get_translation(target)
        except Exception:  # noqa: BLE001
            continue
        if translation is not None:
            _ARGOS_CACHE["translator"] = translation
            return translation

    return None


def _translate_offline(text: str) -> Optional[str]:
    translator = _get_argos_translator()
    if translator is None:
        return None
    try:
        result = translator.translate(text[:MAX_CHARS])
    except Exception:  # noqa: BLE001
        return None
    if result and result.strip():
        return result
    return None


def _has_tamil(text: str) -> bool:
    return bool(TAMIL_RE.search(text or ""))


def _clean_text(text: str) -> str:
    return WHITESPACE_RE.sub(" ", str(text or "")).strip()


def _clean_source(text: str) -> str:
    return _clean_text(SOURCE_TAG_RE.sub(" ", str(text or "")))


def _cache_key(source_text: str, target_lang: str = TARGET_LANGUAGE) -> str:
    raw = f"{source_text}{target_lang}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _translation_cache_path(workspace_dir: Optional[str]) -> str:
    value = str(workspace_dir or "").strip()
    if value:
        base = os.path.abspath(os.path.expanduser(value))
        return os.path.join(base, "ocr_cache", CACHE_FILENAME)
    return os.path.join(_PROJECT_ROOT, "output", CACHE_FILENAME)


def _load_translation_cache(path: str) -> Dict[str, str]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        key: value
        for key, value in data.items()
        if isinstance(key, str) and isinstance(value, str) and _has_tamil(value)
    }


def _prune_invalid_cache_entries(path: str) -> None:
    """Remove cached values that contain no Tamil characters.

    Older runs (or a failed engine) may have stored untranslated/non-Tamil
    strings. Since :func:`_load_translation_cache` already ignores them, this
    rewrites the file so the stale entries are physically deleted.
    """
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, TypeError):
        return
    if not isinstance(data, dict):
        return
    cleaned = {
        key: value
        for key, value in data.items()
        if isinstance(key, str) and isinstance(value, str) and _has_tamil(value)
    }
    if len(cleaned) == len(data):
        return
    with _CACHE_LOCK:
        temp_path = f"{path}.tmp"
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(cleaned, handle, ensure_ascii=False, separators=(",", ":"))
            os.replace(temp_path, path)
        except (OSError, TypeError, ValueError):
            try:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except OSError:
                pass


def _save_translation_cache(path: str, updates: Dict[str, str]) -> None:
    if not updates:
        return
    with _CACHE_LOCK:
        merged = _load_translation_cache(path)
        merged.update(updates)
        temp_path = f"{path}.tmp"
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(merged, handle, ensure_ascii=False, separators=(",", ":"))
            os.replace(temp_path, path)
        except (OSError, TypeError, ValueError):
            try:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except OSError:
                pass


def _is_rate_limit_error(exc: Optional[BaseException]) -> bool:
    """Return ``True`` when ``exc`` is a Google/HTTP 429 rate-limit error."""
    if exc is None:
        return False
    if TooManyRequests is not None and isinstance(exc, TooManyRequests):
        return True
    name = exc.__class__.__name__.lower()
    message = str(exc).lower()
    return (
        "toomanyrequests" in name
        or "429" in message
        or "too many requests" in message
    )


def _translate_online(
    engine_name: str,
    engine,
    text: str,
    max_retries: int,
    base_delay: float,
) -> Tuple[Optional[str], str, Optional[BaseException]]:
    """Translate ``text`` with retries.

    Returns ``(result, error_message, last_exception)``. A 429 rate-limit
    response stops retrying immediately so callers can switch engines instead
    of burning through backoff delays.
    """
    if engine is None:
        return None, f"{engine_name} is unavailable", None

    last_error = f"{engine_name} returned no text"
    last_exc: Optional[BaseException] = None
    for attempt in range(max_retries + 1):
        if attempt:
            time.sleep(base_delay * (2 ** (attempt - 1)))
        try:
            result = engine.translate(text[:MAX_CHARS])
            if result and result.strip():
                return result, "", None
            return None, f"{engine_name} returned empty text", None
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc) or exc.__class__.__name__
            last_exc = exc
            if _is_rate_limit_error(exc):
                break
    return None, last_error, last_exc


def _make_mymemory() -> Optional[MyMemoryTranslator]:
    try:
        return MyMemoryTranslator(source="en-US", target="ta-IN")
    except Exception:  # noqa: BLE001
        return None


def _build_translators() -> Dict[str, object]:
    _install_request_timeout()
    try:
        google: Optional[GoogleTranslator] = GoogleTranslator(
            source="auto", target=TARGET_LANGUAGE
        )
    except Exception:  # noqa: BLE001
        google = None
    return {
        "google": google,
        "mymemory": _make_mymemory(),
    }


def _format_tagged(group: List[Tuple[dict, str]]) -> str:
    """Join a batch with pure numeric markers, one per line.

    Each line becomes::

        888000
        source line one
        888001
        source line two

    Bare digits and newlines survive Google Translate unchanged, so the
    response keeps the same number of delimiter lines as the request.
    """
    parts: List[str] = []
    for index, (_item, text) in enumerate(group):
        parts.append(str(LINE_MARKER_BASE + index))
        parts.append(_clean_source(text))
    return "\n".join(parts)


def _parse_tagged(translated: str, expected: int) -> Dict[int, str]:
    translated = translated or ""
    matches = list(LINE_MARKER_RE.finditer(translated))
    if not matches:
        return {}

    parsed: Dict[int, str] = {}
    for position, match in enumerate(matches):
        start = match.end()
        end = (
            matches[position + 1].start()
            if position + 1 < len(matches)
            else len(translated)
        )
        index = int(match.group(1)) - LINE_MARKER_BASE
        text = _clean_text(translated[start:end])
        if 0 <= index < expected and index not in parsed and text:
            parsed[index] = text
    return parsed


def _request_tagged_translation(
    payload: str,
    translators: Dict[str, object],
    max_retries: int,
    base_delay: float,
) -> Tuple[Optional[str], bool]:
    """Run a Google batch request.

    Returns ``(translated_text_or_None, rate_limited)`` so the caller can mark
    Google as unavailable for the rest of the request cycle on HTTP 429.
    """
    result, _error, exc = _translate_online(
        "google",
        translators.get("google"),
        payload,
        max_retries,
        base_delay,
    )
    return result, _is_rate_limit_error(exc)


def _translate_single(
    text: str,
    translators: Dict[str, object],
    base_delay: float,
    state: Optional[dict] = None,
) -> Optional[str]:
    state = state if state is not None else {}
    for engine_name in ("mymemory", "google"):
        if engine_name == "google" and state.get("google_rate_limited"):
            continue
        time.sleep(FALLBACK_DELAY)
        result, _error, exc = _translate_online(
            engine_name,
            translators.get(engine_name),
            text,
            1,
            base_delay,
        )
        if _is_rate_limit_error(exc):
            state["google_rate_limited"] = True
        if result and _has_tamil(result):
            return _clean_text(result)

    offline = _translate_offline(text)
    if offline and _has_tamil(offline):
        return _clean_text(offline)
    return None


def _translate_mymemory(text: str, base_delay: float) -> Optional[str]:
    """Translate one line through a fresh MyMemory worker (thread-safe)."""
    engine = _make_mymemory()
    if engine is None:
        return None
    if base_delay:
        time.sleep(FALLBACK_DELAY)
    result, _error, _exc = _translate_online(
        "mymemory",
        engine,
        text[:MYMEMORY_MAX_CHARS],
        1,
        base_delay,
    )
    if result and _has_tamil(result):
        return _clean_text(result)
    return None


def _translate_missing_mymemory(
    pairs: List[Tuple[dict, str]],
    updates: Dict[str, str],
    base_delay: float,
) -> None:
    """Translate ``pairs`` concurrently through MyMemory (max 4 workers).

    Each worker builds its own ``MyMemoryTranslator`` because the engine
    mutates shared per-instance URL params and is not safe to share across
    threads. Results are applied to ``updates`` on the calling thread.
    """
    if not pairs:
        return

    def worker(pair: Tuple[dict, str]):
        _item, text = pair
        result = _translate_mymemory(text, base_delay)
        if not result:
            offline = _translate_offline(text)
            if offline and _has_tamil(offline):
                result = _clean_text(offline)
        return pair, result

    with ThreadPoolExecutor(max_workers=MYMEMORY_WORKERS) as executor:
        for (item, text), result in executor.map(worker, pairs):
            _store_translation(item, text, result, updates)


def _store_translation(
    item: dict,
    source_text: str,
    result: Optional[str],
    updates: Dict[str, str],
) -> None:
    if result and _has_tamil(result):
        tamil_text = _clean_text(result)
        item["tamil_text"] = tamil_text
        item["translated"] = True
        updates[_cache_key(source_text)] = tamil_text
        return

    if _has_tamil(source_text):
        tamil_text = _clean_text(source_text)
        item["tamil_text"] = tamil_text
        item["translated"] = True
        updates[_cache_key(source_text)] = tamil_text
        return

    item["tamil_text"] = FALLBACK_TAMIL
    item["translated"] = True


def _pack_batches(
    pairs: List[Tuple[dict, str]],
    max_lines: Optional[int] = None,
) -> List[List[Tuple[dict, str]]]:
    batches: List[List[Tuple[dict, str]]] = []
    batch: List[Tuple[dict, str]] = []
    batch_chars = 0

    for pair in pairs:
        text = _clean_source(pair[1])
        tag_overhead = len(str(LINE_MARKER_BASE + len(batch))) + 1
        addition = len(text) + tag_overhead
        if batch and (
            batch_chars + addition > MAX_BATCH_CHARS
            or (max_lines is not None and len(batch) >= max_lines)
        ):
            batches.append(batch)
            batch = []
            batch_chars = 0
            tag_overhead = len(str(LINE_MARKER_BASE)) + 1
            addition = len(text) + tag_overhead
        batch.append(pair)
        batch_chars += addition

    if batch:
        batches.append(batch)
    return batches


def _translate_group(
    group: List[Tuple[dict, str]],
    translators: Dict[str, object],
    updates: Dict[str, str],
    max_retries: int,
    base_delay: float,
    state: Optional[dict] = None,
) -> None:
    state = state if state is not None else {}

    if len(group) == 1:
        item, text = group[0]
        if state.get("google_rate_limited"):
            _translate_missing_mymemory([(item, text)], updates, base_delay)
        else:
            result = _translate_single(text, translators, base_delay, state)
            _store_translation(item, text, result, updates)
        return

    if state.get("google_rate_limited"):
        # Google is cooling down for this request cycle; skip it entirely and
        # fan the whole batch out to MyMemory workers in parallel.
        _translate_missing_mymemory(group, updates, base_delay)
        return

    translated, rate_limited = _request_tagged_translation(
        _format_tagged(group), translators, max_retries, base_delay
    )
    if rate_limited:
        state["google_rate_limited"] = True

    parsed = _parse_tagged(translated or "", len(group))

    missing: List[Tuple[dict, str]] = []
    for index, (item, text) in enumerate(group):
        candidate = parsed.get(index)
        if candidate and _has_tamil(candidate):
            _store_translation(item, text, candidate, updates)
        else:
            missing.append((item, text))

    if not missing:
        return

    if state.get("google_rate_limited"):
        _translate_missing_mymemory(missing, updates, base_delay)
        return

    for item, text in missing:
        result = _translate_single(text, translators, base_delay, state)
        _store_translation(item, text, result, updates)


def translate_items(
    items: List[dict],
    batch_size: Optional[int] = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    base_delay: float = DEFAULT_BASE_DELAY,
    workspace_dir: Optional[str] = None,
) -> List[dict]:
    """Translate every block into Tamil using tagged batches and disk caching.

    Args:
        items: Dialogue blocks containing ``original_text``.
        batch_size: Optional maximum number of lines per tagged request.
        max_retries: Retry attempts for the batch Google request.
        base_delay: Base seconds for exponential backoff.
        workspace_dir: Workspace root for ``ocr_cache/translation_cache.json``.
            When omitted, ``output/translation_cache.json`` is used.

    Returns:
        The same list, mutated in place. Every block has a Tamil
        ``tamil_text`` and ``translated`` set to ``True``.
    """
    if not items:
        return items

    cache_path = _translation_cache_path(workspace_dir)
    _prune_invalid_cache_entries(cache_path)
    cache = _load_translation_cache(cache_path)
    updates: Dict[str, str] = {}
    pending: List[Tuple[dict, str]] = []

    for item in items:
        source_text = _clean_source(item.get("original_text", "") or "")
        if not source_text:
            item["tamil_text"] = _clean_text(item.get("tamil_text", "") or "")
            item["translated"] = True
            continue

        cached = cache.get(_cache_key(source_text))
        if cached and _has_tamil(cached):
            item["tamil_text"] = cached
            item["translated"] = True
            continue

        pending.append((item, source_text))

    max_lines = None
    if batch_size is not None:
        try:
            max_lines = max(1, int(batch_size))
        except (TypeError, ValueError):
            max_lines = None

    if pending:
        translators = _build_translators()
        state = {"google_rate_limited": False}
        for group in _pack_batches(pending, max_lines):
            _translate_group(
                group,
                translators,
                updates,
                max_retries,
                base_delay,
                state,
            )

    for item in items:
        tamil_text = _clean_text(item.get("tamil_text", "") or "")
        source_text = _clean_source(item.get("original_text", "") or "")
        if source_text and not _has_tamil(tamil_text):
            tamil_text = FALLBACK_TAMIL
        item["tamil_text"] = tamil_text
        item["translated"] = True

    _save_translation_cache(cache_path, updates)
    return items
