"""Free Tamil translation using deep-translator with an offline fallback.

Translates each dialogue block's ``original_text`` into ``tamil_text``. Short
lines are joined with a sentinel delimiter so one request covers a whole
batch, and every web request is paced (0.4 s) to avoid HTTP 429 errors. If
Google is rate-limited or offline, MyMemory is tried next, and an installed
Argos Translate en->ta model is the final zero-rate-limit fallback.
"""

from __future__ import annotations

import re
import time
from typing import Dict, List, Optional, Tuple

# Trust the OS certificate store when it is available (helps behind proxies /
# corporate HTTPS interception) but never require it.
try:  # pragma: no cover - environment dependent
    import pip_system_certs.wrapt_requests  # noqa: F401
except Exception:  # noqa: BLE001
    pass

from deep_translator import GoogleTranslator, MyMemoryTranslator

# Argos Translate is entirely optional and fully offline once models are
# installed. Import failures must not stop online translation from working.
try:  # pragma: no cover - optional dependency
    import argostranslate.translate as _argos_translate
except Exception:  # noqa: BLE001
    _argos_translate = None  # type: ignore[assignment]

DEFAULT_BATCH_SIZE = 10
DEFAULT_MAX_RETRIES = 4
DEFAULT_BASE_DELAY = 1.0
MAX_CHARS = 4500

# Pacing avoids bursts that Google treats as HTTP 429.
PACING_DELAY = 0.4
# Sentinel that translation engines almost never alter, so joined batches can
# be split back into their original lines.
BATCH_DELIMITER = "\n@@__KADHAI_BREAK__@@\n"
BATCH_SPLIT_RE = re.compile(r"\s*@@__KADHAI_BREAK__@@\s*")
# Lines up to this length may be bundled into a single request.
SHORT_LINE_MAX_CHARS = 180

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

    target = next((lang for lang in languages if lang.code == "ta"), None)
    if target is None:
        return None

    # Prefer English source, then try every other installed language.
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
    """Translate ``text`` with Argos Translate if models are installed."""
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


def _translate_online(
    engine_name: str,
    engine,
    text: str,
    max_retries: int,
    base_delay: float,
) -> Tuple[Optional[str], str]:
    """Try one web translator with pacing, retries, and exponential backoff.

    Returns ``(result, last_error)``; ``result`` is ``None`` on failure.
    """
    if engine is None:
        return None, f"{engine_name} is unavailable"

    last_error = f"{engine_name} returned no text"
    for attempt in range(max_retries + 1):
        # Pace every call (including retries) so bursts do not trigger 429.
        time.sleep(PACING_DELAY)
        try:
            result = engine.translate(text[:MAX_CHARS])
            if result and result.strip():
                return result, ""
            return None, f"{engine_name} returned empty text"
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc) or exc.__class__.__name__
            if attempt >= max_retries:
                break
            time.sleep(base_delay * (2 ** attempt))
    return None, last_error


def _translate_with_retry(
    translators: Dict[str, object],
    text: str,
    max_retries: int,
    base_delay: float,
) -> Tuple[str, bool]:
    """Translate one string online, then fall back to offline Argos Translate.

    Order: Google -> MyMemory -> installed Argos en->ta model. Argos has no
    rate limits, so a job can still finish when every web translator is 429.

    Returns:
        ``(text, translated)``. ``translated`` is ``True`` only when a real
        translation was produced by an engine.

    Raises:
        RuntimeError: If web translation and the offline fallback all fail, so
            callers surface a clear error instead of fake success.
    """
    if not text or not text.strip():
        return "", True

    errors: List[str] = []
    for engine_name in ("google", "mymemory"):
        result, last_error = _translate_online(
            engine_name,
            translators.get(engine_name),
            text,
            max_retries,
            base_delay,
        )
        if result:
            return result, True
        if last_error:
            errors.append(last_error)

    offline = _translate_offline(text)
    if offline:
        return offline, True

    detail = "; ".join(errors) or "web translators unavailable"
    raise RuntimeError(
        "Translation failed: all web translators failed and no offline "
        f"Argos Translate model is installed ({detail}). Install "
        "argostranslate and an English->Tamil model to work offline."
    )


def _make_mymemory() -> Optional[MyMemoryTranslator]:
    """Build the secondary free web translator, if available."""
    try:
        return MyMemoryTranslator(source="en-US", target="ta-IN")
    except Exception:  # noqa: BLE001
        return None


def _group_short_lines(pairs: List[Tuple[dict, str]]):
    """Yield groups of short lines that fit in one joined translation request."""
    group: List[Tuple[dict, str]] = []
    group_len = 0

    for pair in pairs:
        text = pair[1]
        if not text.strip() or len(text) > SHORT_LINE_MAX_CHARS:
            if group:
                yield group
                group = []
                group_len = 0
            yield [pair]
            continue

        extra = len(text) + (len(BATCH_DELIMITER) if group else 0)
        if group and group_len + extra > MAX_CHARS:
            yield group
            group = []
            group_len = 0
            extra = len(text)
        group.append(pair)
        group_len += extra

    if group:
        yield group


def _split_batch(translated: str, expected: int) -> Optional[List[str]]:
    """Split a joined translation back into ``expected`` non-empty lines."""
    if not translated:
        return None
    parts = [part.strip() for part in BATCH_SPLIT_RE.split(translated)]
    if len(parts) != expected:
        return None
    return parts


def _translate_and_store(
    pair: Tuple[dict, str],
    translators: Dict[str, object],
    max_retries: int,
    base_delay: float,
) -> None:
    item, text = pair
    try:
        tamil_text, translated = _translate_with_retry(
            translators, text, max_retries, base_delay
        )
    except RuntimeError as exc:
        raise RuntimeError(
            f"Could not translate line {item.get('id', '?')}: {exc}"
        ) from exc
    item["tamil_text"] = tamil_text
    item["translated"] = translated


def translate_items(
    items: List[dict],
    batch_size: int = DEFAULT_BATCH_SIZE,
    max_retries: int = DEFAULT_MAX_RETRIES,
    base_delay: float = DEFAULT_BASE_DELAY,
) -> List[dict]:
    """Add ``tamil_text`` and ``translated`` fields to every dialogue item.

    Short lines are joined with a sentinel delimiter and translated together to
    minimise request volume, while every web call is paced by
    :data:`PACING_DELAY` to avoid HTTP 429. If Google is rate-limited,
    MyMemory is tried, and an installed Argos en->ta model is the final
    zero-rate-limit fallback. Joined results that fail to split are retried
    line-by-line.

    Args:
        items: Dialogue blocks containing ``original_text``.
        batch_size: Number of items processed before an extra pause.
        max_retries: Retry attempts per web request.
        base_delay: Base seconds for exponential backoff.

    Returns:
        The same list, mutated in place, with ``tamil_text`` and ``translated``.
    """
    if not items:
        return items

    try:
        google: Optional[GoogleTranslator] = GoogleTranslator(
            source="auto", target="ta"
        )
    except Exception:  # noqa: BLE001
        google = None
    translators: Dict[str, object] = {
        "google": google,
        "mymemory": _make_mymemory(),
    }

    for start in range(0, len(items), batch_size):
        batch = items[start : start + batch_size]
        pairs = [(item, item.get("original_text", "") or "") for item in batch]

        for group in _group_short_lines(pairs):
            if len(group) == 1:
                _translate_and_store(group[0], translators, max_retries, base_delay)
                continue

            joined = BATCH_DELIMITER.join(text for _, text in group)
            parts: Optional[List[str]] = None
            try:
                joined_translation, _ = _translate_with_retry(
                    translators, joined, max_retries, base_delay
                )
                parts = _split_batch(joined_translation, len(group))
            except RuntimeError:
                parts = None

            if parts:
                for (item, _text), part in zip(group, parts):
                    item["tamil_text"] = part
                    item["translated"] = True
            else:
                # The engine may have mangled the delimiter; translate singly.
                for pair in group:
                    _translate_and_store(pair, translators, max_retries, base_delay)

        if start + batch_size < len(items):
            time.sleep(base_delay)

    return items
