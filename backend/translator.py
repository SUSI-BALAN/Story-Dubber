"""Free Tamil translation using deep-translator.

Translates each dialogue block's ``original_text`` into ``tamil_text`` in
batches with retry/backoff so transient rate-limit errors never crash a job.
"""

from __future__ import annotations

import time
from typing import List

from deep_translator import GoogleTranslator

DEFAULT_BATCH_SIZE = 10
DEFAULT_MAX_RETRIES = 4
DEFAULT_BASE_DELAY = 1.0
MAX_CHARS = 4500


def _translate_with_retry(
    translator: GoogleTranslator,
    text: str,
    max_retries: int,
    base_delay: float,
) -> str:
    """Translate one string, retrying with exponential backoff on failure."""
    if not text or not text.strip():
        return ""

    for attempt in range(max_retries + 1):
        try:
            result = translator.translate(text[:MAX_CHARS])
            return result or text
        except Exception:
            if attempt >= max_retries:
                return text
            time.sleep(base_delay * (2 ** attempt))
    return text


def translate_items(
    items: List[dict],
    batch_size: int = DEFAULT_BATCH_SIZE,
    max_retries: int = DEFAULT_MAX_RETRIES,
    base_delay: float = DEFAULT_BASE_DELAY,
) -> List[dict]:
    """Add a ``tamil_text`` field to every dialogue item.

    Items are processed in small batches with a short pause between batches to
    stay under rate limits. Each item is retried individually so one failure
    does not abort the whole batch.

    Args:
        items: Dialogue blocks containing ``original_text``.
        batch_size: Number of items translated before pausing.
        max_retries: Retry attempts per item.
        base_delay: Base seconds for exponential backoff.

    Returns:
        The same list, mutated in place, with ``tamil_text`` populated.
    """
    if not items:
        return items

    translator = GoogleTranslator(source="auto", target="ta")

    for start in range(0, len(items), batch_size):
        batch = items[start : start + batch_size]
        for item in batch:
            text = item.get("original_text", "")
            item["tamil_text"] = _translate_with_retry(
                translator, text, max_retries, base_delay
            )

        if start + batch_size < len(items):
            time.sleep(base_delay)

    return items
