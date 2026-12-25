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
import logging
import os
import re
import textwrap
import threading
import importlib.util
from file_lock import locked
import time
import urllib.request
from urllib.parse import urlsplit
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Tuple

from narration_quality import OCR_ACRONYMS, manhwa_ocr_correction, narration_failure, narration_issues
import story_memory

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
# The tagged batch format maps line N to ``LINE_MARKER_BASE + N`` and the
# numeric marker regex only recognizes indices up to ``888999``. Capping a
# single batch at 900 lines keeps every marker in range even when the caller
# requests a huge ``batch_size`` (1,000+ line single-page chapters are split
# into several ordered batches instead of overflowing the marker space).
MAX_BATCH_LINES = 900
MAX_CHARS = 4500
REQUEST_TIMEOUT = 10.0
DEFAULT_MAX_RETRIES = 2
DEFAULT_BASE_DELAY = 0.6
FALLBACK_DELAY = 0.15
MYMEMORY_WORKERS = 4
MYMEMORY_MAX_CHARS = 499  # MyMemory rejects inputs of 500+ chars (strict <)
CACHE_FILENAME = "translation_cache.json"
GLOSSARY_FILENAME = "glossary.json"

# Offline engine that keeps names/terms consistent even without the network.
INDICTRANS2_MODEL_NAME = "ai4bharat/indictrans2-en-indic-dist-200M"
INDICTRANS2_TARGET_TOKEN = "tam_Taml"

# Offline English-to-Dravidian (includes Tamil) MarianMT model.
# Requires a ``>>tam<<`` target-language prefix before the source text.
# No API key, subscription, or internet required after weights are downloaded.
OPUS_MT_DRA_MODEL_NAME = "Helsinki-NLP/opus-mt-en-dra"
OPUS_MT_DRA_TARGET_PREFIX = ">>tam<<"

logger = logging.getLogger(__name__)

# Pure numeric markers (six digits, on their own line) that Google Translate
# passes through untouched. Index N maps to ``LINE_MARKER_BASE + N``.
LINE_MARKER_BASE = 888000
LINE_MARKER_RE = re.compile(r"(?:^|\n)[ \t]*(888\d{3,})[ \t]*(?=\n|$)")
# Glossary terms are swapped for numeric placeholders (distinct range from the
# line markers) so Google leaves them untouched and names stay consistent.
GLOSSARY_MARKER_BASE = 770000
TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")
SOURCE_TAG_RE = re.compile(r"\[\[\s*L\d+\s*\]\]", re.IGNORECASE)
WHITESPACE_RE = re.compile(r"\s+")
_SPOKEN_TAMIL = {
    "ஆகவே": "அதனால", "ஆனால்": "ஆனா", "அப்போது": "அப்போ",
    "இப்போது": "இப்போ", "ஏனென்றால்": "ஏன்னா", "எனினும்": "இருந்தாலும்",
    "மிகவும்": "ரொம்ப", "நீங்கள்": "நீங்க", "உங்கள்": "உங்க",
    "அவர்கள்": "அவங்க",
}
_TERM_RE = re.compile(r"(?i:\b(?:level|skill|dungeon|system|power|rank)\b)|\b[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})+\b")
_GAME_TERM_RE = re.compile(r"(?i:\b(?:level|skill|dungeon|system|power|rank)\b)")
NARRATION_PROMPT_VERSION = "tanglish-6"
CONTINUITY_CHARS = 400
_GOOGLE_COOLDOWN_UNTIL = 0.0


def provider_status() -> dict:
    """Describe configured and locally available translation paths without loading models."""
    configured = os.getenv("STORY_DUBBER_LLM_PROVIDER", "").strip().lower() or None
    model = os.getenv("STORY_DUBBER_LLM_MODEL", "").strip() or None
    opus_cache = os.path.isdir(os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub", "models--Helsinki-NLP--opus-mt-en-dra", "snapshots"))
    return {
        "configured_provider": configured,
        "configured_model": model,
        "llm_configured": bool(configured and model),
        "online_translation": True,
        "google_cooldown_seconds": max(0, round(_GOOGLE_COOLDOWN_UNTIL - time.monotonic())),
        "offline_opus_cached": opus_cache and importlib.util.find_spec("transformers") is not None,
        "fallback_chain": "Manhwa Fast Online: optional LLM → Google → MyMemory → OPUS-MT → Argos → IndicTrans2. Local Offline: eligible loopback Ollama → OPUS-MT → Argos → IndicTrans2.",
        "capability": "Online Google translation and cached offline providers are available according to preflight; optional LLM is never required.",
    }


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _offline_ollama_url(endpoint: str) -> Optional[str]:
    """Canonicalize literal loopback URLs without DNS, proxies or redirects."""
    try:
        url = urlsplit(endpoint)
        if (url.scheme != "http" or url.hostname not in ("localhost", "127.0.0.1", "::1")
                or url.username is not None or url.password is not None
                or url.query or url.fragment or url.path != "/api/generate"):
            return None
        host = "[::1]" if url.hostname == "::1" else "127.0.0.1"
        return f"http://{host}:{url.port or 11434}/api/generate"
    except ValueError:
        return None


def _ollama_cloud_disabled(open_request, endpoint: str) -> bool:
    status_url = endpoint.removesuffix("/api/generate") + "/api/status"
    with open_request(status_url, timeout=3) as response:
        status = json.load(response)
    return status["cloud"]["disabled"] is True


def polish_spoken_tamil(text: str) -> str:
    """Convert common formal connectors/pronouns to conversational Tamil."""
    for formal, spoken in _SPOKEN_TAMIL.items():
        text = re.sub(r"(?<![\w\u0B80-\u0BFF])" + re.escape(formal) + r"(?![\w\u0B80-\u0BFF])", spoken, text)
    return re.sub(r"\s+([,.!?…])", r"\1", WHITESPACE_RE.sub(" ", text)).strip()


def split_spoken_lines(text: str, max_words: int = 14) -> List[str]:
    """Split translated prose into short, punctuation-safe TTS lines."""
    sentences = re.split(r"(?<=[.!?…])\s+|\s*,\s+", text.strip())
    lines: List[str] = []
    for sentence in sentences:
        words = sentence.split()
        while words:
            part, words = words[:max_words], words[max_words:]
            value = " ".join(part).strip(" ,")
            if value:
                lines.append(value if value.endswith((".", "!", "?", "…")) else value + ".")
    return lines


def _provider_skip_reason(provider, *, offline):
    if provider == "llm":
        kind = os.getenv("STORY_DUBBER_LLM_PROVIDER", "").strip().lower()
        model = os.getenv("STORY_DUBBER_LLM_MODEL", "").strip()
        endpoint = os.getenv("STORY_DUBBER_LLM_ENDPOINT", "").strip()
        credential = endpoint if kind == "ollama" else os.getenv("STORY_DUBBER_LLM_API_KEY", "").strip()
        if kind not in ("ollama", "gemini") or not model or not credential:
            return "Optional LLM is not configured"
        if offline and (kind != "ollama" or not _offline_ollama_url(endpoint)):
            return "Optional LLM is unavailable in offline mode"
    elif provider == "argos":
        if _get_argos_translator() is None:
            return "No installed Argos translation to Tamil"
    elif provider in (OPUS_MT_DRA_MODEL_NAME, INDICTRANS2_MODEL_NAME):
        state = _OPUS_MT_DRA_STATE if provider == OPUS_MT_DRA_MODEL_NAME else _INDICTRANS2_STATE
        if state["model"] is None:
            try:
                from huggingface_hub import try_to_load_from_cache

                cached = try_to_load_from_cache(provider, "config.json")
            except (ImportError, OSError):
                cached = None
            if not isinstance(cached, str):
                return "Model is unavailable in the local cache"
            available = _opus_mt_dra_available if provider == OPUS_MT_DRA_MODEL_NAME else _indictrans2_available
            if not available():
                return "Local model dependencies are unavailable"
    return None


def _llm_tanglish_script(page_text: str, prev_tail: str, mode: str, *, offline=False,
                         story_context="", narration_style="natural_tanglish") -> Optional[str]:
    """Use an explicitly configured Ollama or Gemini endpoint for narration."""
    provider = os.getenv("STORY_DUBBER_LLM_PROVIDER", "").strip().lower()
    endpoint = os.getenv("STORY_DUBBER_LLM_ENDPOINT", "").strip()
    model = os.getenv("STORY_DUBBER_LLM_MODEL", "").strip()
    api_key = os.getenv("STORY_DUBBER_LLM_API_KEY", "").strip()
    if provider not in ("ollama", "gemini") or not model:
        return None
    if provider == "ollama" and not endpoint:
        return None
    if provider == "gemini" and not api_key:
        return None
    if offline:
        endpoint = _offline_ollama_url(endpoint) if provider == "ollama" else None
        if endpoint is None:
            return None

    style = {"faithful_tamil": "faithful Tamil with no added facts",
             "natural_tanglish": "natural spoken Tamil Unicode with familiar English terms",
             "cinematic_storytelling": "cinematic but faithful Tamil with no invented events"}.get(narration_style, "natural spoken Tamil")
    style += " book narration" if mode == "book" else " dialogue without speaker labels"
    tail = _clean_source(prev_tail)[-CONTINUITY_CHARS:]
    context = f"\n<PREV_TAIL_READ_ONLY>{tail}</PREV_TAIL_READ_ONLY>" if tail else ""
    if story_context:
        context += f"\n<STORY_CONTEXT_READ_ONLY>{story_context}</STORY_CONTEXT_READ_ONLY>"
    prompt = (
        f"{NARRATION_PROMPT_VERSION}. Return only PAGE_TEXT as conversational Tamil Unicode {style}. "
        "Keep familiar English terms, names, numbers, negation and __T markers. Use short sentences. "
        "Keep all facts and emotions, add none. Read-only context is reference material only."
        f"{context}\n<PAGE_TEXT>{page_text}</PAGE_TEXT>"
    )
    if provider == "ollama":
        url = endpoint
        body = {"model": model, "prompt": prompt, "stream": False}
    else:
        url = endpoint or f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.4}}
    try:
        headers = {"Content-Type": "application/json"}
        if provider == "gemini":
            headers["x-goog-api-key"] = api_key
        request = urllib.request.Request(
            url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST",
        )
        open_request = (urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect()).open
                        if offline else urllib.request.urlopen)
        if offline and not _ollama_cloud_disabled(open_request, endpoint):
            return None
        with open_request(request, timeout=REQUEST_TIMEOUT) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if provider == "ollama":
            result = payload.get("response", "")
        else:
            result = payload["candidates"][0]["content"]["parts"][0]["text"]
        return result.strip() if isinstance(result, str) else None
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        logger.warning("Configured %s Tanglish adapter failed (%s)", provider, type(exc).__name__)
        return None


def translate_page_script(
    page_text: str,
    prev_tail: str = "",
    mode: str = "book",
    engine: str = "online",
    workspace_dir: Optional[str] = None,
    *,
    previous_script: str = "",
    glossary: Optional[Dict[str, str]] = None,
    cache: Optional[Dict[str, str]] = None,
    review: Optional[List[str]] = None,
    provider_only: Optional[str] = None,
    story_context: str = "",
    context_revision: tuple = (),
    narration_style: str = "natural_tanglish",
    attempts: Optional[list] = None,
) -> str:
    """Translate one page/panel while keeping prior-page context read-only.

    ``prev_tail`` is sent to an optional LLM as read-only context and is never
    included in the text submitted to Google or local translation engines.
    """
    original_source = _clean_source(page_text)
    source = _provider_source(original_source, mode)
    if not source:
        return ""
    selected = str(engine or "online").strip().lower()
    if narration_style not in ("faithful_tamil", "natural_tanglish", "cinematic_storytelling"):
        raise RuntimeError("Unknown narration style")
    if selected not in ("online", "offline", "opus_mt_dra", "indictrans2"):
        raise RuntimeError("Unknown narration engine")
    _, ocr_warnings = manhwa_ocr_correction(original_source) if mode == "manhwa" else (original_source, [])
    terms: Dict[str, str] = {}
    def mask(value):
        index = len(terms)
        while (token := f"__T{index}__") in source or token in terms:
            index += 1
        terms[token] = value
        return token

    glossary = load_glossary(workspace_dir) if glossary is None else glossary
    lookup = {term.lower(): value for term, value in glossary.items()}
    pattern = "|".join(re.escape(term) for term in sorted(lookup, key=len, reverse=True))
    llm_source = source
    if pattern:
        llm_source = re.sub(
            r"(?<!\w)(?:" + pattern + r")(?!\w)",
            lambda match: mask(lookup[match.group().lower()]),
            source, flags=re.IGNORECASE,
        )
    glossary_tokens = dict(terms)
    term_re = _GAME_TERM_RE if mode == "manhwa" else _TERM_RE
    protected = term_re.sub(lambda match: mask(match.group()), llm_source)
    required_terms = [match.group() for match in term_re.finditer(llm_source)]
    tail = _clean_source(prev_tail)[-CONTINUITY_CHARS:]
    llm_options = {"story_context": story_context} if story_context else {}
    if narration_style != "natural_tanglish":
        llm_options["narration_style"] = narration_style
    previous_script = previous_script[-1200:]
    rejected: List[str] = []
    provider_failures: List[str] = []
    tamil_letters = sum(char.isalpha() and "\u0B80" <= char <= "\u0BFF" for char in llm_source)
    latin_letters = len(re.findall(r"[A-Za-z]", re.sub(r"__T\d+__", "", llm_source)))
    tamil_dominant = tamil_letters > latin_letters

    def validate(result, placeholders, required=()):
        failure = narration_failure(result)
        if failure:
            rejected.append(failure)
            return None
        for token in placeholders:
            expected = llm_source.count(token) if token in glossary_tokens else protected.count(token)
            if result.count(token) != expected:
                rejected.append("Missing or altered protected term")
                return None
        if any(not re.search(r"(?<!\w)" + re.escape(term) + r"(?![A-Za-z])", result, re.I)
               for term in required):
            rejected.append("Missing protected term")
            return None
        if any(token not in placeholders for token in re.findall(r"__T\d+__", result)):
            rejected.append("Unexpected glossary marker")
            return None
        lines = split_spoken_lines(polish_spoken_tamil(result) if narration_style != "faithful_tamil" else result)
        for token, term in placeholders.items():
            lines = [line.replace(token, term) for line in lines]
        if mode == "book":
            prior = split_spoken_lines(previous_script)
            for count in range(min(len(prior), len(lines)), 0, -1):
                if prior[-count:] == lines[:count]:
                    lines = lines[count:]
                    break
        candidate = "\n".join(lines)
        failure = narration_failure(candidate)
        if failure:
            rejected.append(failure)
            return None
        quality_source = llm_source
        for token, term in glossary_tokens.items():
            quality_source = quality_source.replace(token, term)
        issues = narration_issues(quality_source, candidate, protected_terms=tuple(terms.values()),
                                 mode=mode, narration_style=narration_style)
        return candidate, issues

    def translate_segments(translate, width):
        """Translate around placeholders for MT models that mangle marker tokens."""
        output: List[str] = []
        for part in re.split(r"(__T\d+__)", protected):
            if not part:
                continue
            if part in terms:
                output.append(terms[part])
                continue
            core = part.strip()
            if not core or not re.search(r"[^\W\d_]", core):
                output.append(part)
                continue
            lead = part[: len(part) - len(part.lstrip())]
            trail = part[len(part.rstrip()) :]
            chunks = textwrap.wrap(
                core, width, break_long_words=False, break_on_hyphens=False
            ) or [core]
            translated = []
            for chunk in chunks:
                piece = translate(chunk)
                if not isinstance(piece, str) or not piece.strip():
                    return ""
                translated.append(piece.strip())
            output.append(lead + " ".join(translated) + trail)
        return "".join(output)

    cache_path = os.path.join(os.path.dirname(_translation_cache_path(workspace_dir)), "page_script_cache.json")
    shared_cache = cache is not None
    cache = _load_translation_cache(cache_path) if cache is None else cache
    global _GOOGLE_COOLDOWN_UNTIL
    attempts = [] if attempts is None else attempts
    providers = []
    google_state = {"google_only": True}
    def translate_mymemory(text):
        result, error, exc = _translate_online(
            "mymemory", _build_translators().get("mymemory"), text, 1, DEFAULT_BASE_DELAY
        )
        if not result:
            provider_failures.append(f"mymemory: {type(exc).__name__ if exc else 'no text returned'}")
        return result

    if selected in ("online", "offline", "opus_mt_dra", "indictrans2"):
        if selected == "online":
            providers.extend([
                ("llm", lambda _: _llm_tanglish_script(llm_source, tail, mode, **llm_options)),
                ("google", lambda text: _translate_single(
                    text, _build_translators(google_only=True), DEFAULT_BASE_DELAY, google_state
                )),
                ("mymemory", translate_mymemory),
            ])
        elif selected == "offline" or provider_only == "llm":
            providers.append(("llm", lambda _: _llm_tanglish_script(llm_source, tail, mode, offline=True, **llm_options)))
        local = {
            OPUS_MT_DRA_MODEL_NAME: _translate_opus_mt_dra, "argos": _translate_offline,
            INDICTRANS2_MODEL_NAME: _translate_indictrans2,
        }
        preferred = {"offline": OPUS_MT_DRA_MODEL_NAME, "opus_mt_dra": OPUS_MT_DRA_MODEL_NAME,
                     "indictrans2": INDICTRANS2_MODEL_NAME}.get(selected)
        if selected == "online" and mode != "manhwa":
            preferred = "argos"
        providers.extend(sorted(local.items(), key=lambda entry: entry[0] != preferred))

    candidates = []
    for provider, translate in providers:
        if provider_only and provider != provider_only:
            continue
        if provider != "llm" and tamil_dominant and not provider_only:
            break
        config = [
            os.getenv(f"STORY_DUBBER_LLM_{name}", "") for name in ("PROVIDER", "ENDPOINT", "MODEL")
        ] if provider == "llm" else []
        glossary_revision = sorted((str(key), str(value)) for key, value in glossary.items())
        key = _cache_key(json.dumps(
            [NARRATION_PROMPT_VERSION, provider, provider_only, config, selected, mode, narration_style, source, tail,
             previous_script, glossary_revision, context_revision, story_context],
            ensure_ascii=False, sort_keys=True,
        ))
        if not ocr_warnings and _has_tamil(cache.get(key, "")):
            attempts.append({"provider": provider, "status": "cached"})
            return cache[key]
        candidates.append((provider, translate, key))
    fallback_draft = None
    for provider, translate, key in candidates:
        if provider == "mymemory" and mode != "manhwa" and not provider_only and not google_state.get("google_rate_limited"):
            continue
        if provider == "google" and not provider_only and time.monotonic() < _GOOGLE_COOLDOWN_UNTIL:
            attempts.append({"provider": provider, "status": "skipped", "reason": "HTTP 429 cooldown"})
            continue
        skip_reason = _provider_skip_reason(provider, offline=selected != "online")
        if skip_reason:
            attempts.append({"provider": provider, "status": "skipped", "reason": skip_reason})
            continue
        failures_before = len(provider_failures)
        rejected_before = len(rejected)
        try:
            # Bound fallback inputs so the existing providers never silently truncate a page.
            if provider == "llm":
                result = validate(translate(llm_source), glossary_tokens, required_terms)
            else:
                width = MAX_CHARS if provider == "google" else 220
                chunks = textwrap.wrap(protected, width,
                                       break_long_words=False, break_on_hyphens=False)
                translated = []
                for chunk in chunks:
                    part = translate(chunk)
                    if provider == "google" and google_state.get("google_rate_limited"):
                        _GOOGLE_COOLDOWN_UNTIL = time.monotonic() + 120
                    if not isinstance(part, str) or not part.strip():
                        break
                    translated.append(part)
                complete = len(translated) == len(chunks)
                if not complete:
                    detail = google_state.get("last_error") if provider == "google" else None
                    if provider == OPUS_MT_DRA_MODEL_NAME:
                        detail = _OPUS_MT_DRA_STATE.get("load_error")
                    provider_failures.append(detail or f"{provider}: returned empty or unavailable text")
                result = validate(" ".join(translated), terms) if complete else None
                if result is None and complete and terms:
                    result = validate(translate_segments(translate, width), {})
        except Exception as exc:  # noqa: BLE001
            logger.warning("Page translation provider failed (%s)", type(exc).__name__)
            provider_failures.append(f"{provider}: {type(exc).__name__}")
            attempts.append({"provider": provider, "status": "failed", "reason": type(exc).__name__})
            continue
        if result is not None:
            candidate, warnings = result
            attempts.append({"provider": provider, "status": "draft" if warnings or ocr_warnings else "success"})
            if warnings:
                if fallback_draft is None:
                    fallback_draft = result
                continue
            if ocr_warnings:
                if review is not None:
                    review.extend(ocr_warnings)
            else:
                cache[key] = candidate
                if workspace_dir and not shared_cache:
                    _save_translation_cache(cache_path, {key: candidate})
            return candidate
        reason = "; ".join(dict.fromkeys(provider_failures[failures_before:] + rejected[rejected_before:]))
        attempts.append({"provider": provider, "status": "failed", "reason": reason or "Unavailable"})
    if fallback_draft is not None:
        script, warnings = fallback_draft
        if review is not None:
            review.extend(ocr_warnings + warnings)
        return script
    if tamil_dominant and not provider_only:
        candidate = validate(llm_source, glossary_tokens, required_terms)
        if candidate is not None:
            script, warnings = candidate
            if review is not None:
                review.extend(ocr_warnings + warnings)
            return script
    if review is not None:
        review.extend(ocr_warnings)
        review.extend(dict.fromkeys([f"Provider {entry['provider']}: {entry['reason']}" for entry in attempts if "reason" in entry] + rejected
                                     or ["No configured provider returned Tamil narration; check online access or cached offline models."]))
    raise RuntimeError("Translation unavailable: no eligible provider produced valid Tamil narration.")


def translate_story_blocks(items, workspace_dir=None, engine="online", mode=None,
                           *, memory=None, profiles=(), scope="", previous_block=None,
                           narration_style="natural_tanglish"):
    """Translate in reading order using the current project and adjacent blocks."""
    glossary = load_glossary(workspace_dir)
    memory = story_memory.normalize_memory(memory)
    cache_path = os.path.join(os.path.dirname(_translation_cache_path(workspace_dir)), "page_script_cache.json")
    cache = _load_translation_cache(cache_path)
    saved_keys = set(cache)

    def _checkpoint() -> None:
        """Persist pages finished so far so an interrupted run can resume."""
        pending = {
            key: value for key, value in cache.items() if key not in saved_keys
        }
        if pending:
            _save_translation_cache(cache_path, pending)
            saved_keys.update(pending)

    previous = previous_block
    for item in items:
        page = story_memory.book_page_number(item)
        block_mode = (str(mode).strip().lower() if mode else "") or (
            "manhwa" if item.get("panel_index") is not None else "book"
        )
        source = _clean_source(item.get("original_text") or item.get("text"))
        if item.get("source_kind") == "possible_credit" and item.get("narration_approved") is not True:
            item.update(translated=False, translation_failed=True,
                        translation_review=item.get("ocr_review") or ["Possible credit or watermark; review source."])
            continue
        if not source or item.get("narration_approved") is True:
            item.setdefault("tamil_text", "")
            item["translated"] = True
            item["translation_failed"] = False
            item.pop("translation_review", None)
            item.pop("prev_script", None)
            _checkpoint()
            previous = item
            continue
        previous_page = story_memory.book_page_number(previous) if previous is not None else None
        adjacent_pages = page is not None and previous_page == page - 1
        consecutive = previous is not None and (block_mode == "manhwa" or adjacent_pages
                                                  or (page is None and previous_page is None))
        tail = prior = ""
        previous_revision = ""
        if consecutive:
            prior_source = _clean_source(previous.get("original_text") or previous.get("text"))
            prior = str(previous.get("tamil_text") or "")
            tail = " ".join(re.split(r"(?<=[.!?…])\s+", prior_source)[-2:])[-CONTINUITY_CHARS:]
            previous_revision = _cache_key(json.dumps([prior_source, prior], ensure_ascii=False))
        if block_mode == "book":
            if not consecutive:
                tail = str(item.get("prev_tail") or "")[-CONTINUITY_CHARS:]
                prior = str(item.get("prev_script") or "")[-1200:]
        else:
            prior = ""
            # For Manhwa, context may disambiguate dialogue, but repeated lines
            # from different speakers are valid.
        current = source
        if tail and block_mode == "book" and (page is not None or not consecutive):
            sentences = re.split(r"(?<=[.!?…])\s+", source)
            ending = re.split(r"(?<=[.!?…])\s+", tail.strip())
            for count in range(min(len(ending), len(sentences)), 0, -1):
                if sentences[:count] == ending[-count:]:
                    current = " ".join(sentences[count:])
                    break
        review: List[str] = []
        attempts: list = []
        item["translation_attempts"] = attempts
        approved_prior = prior if consecutive and previous.get("narration_approved") is True else ""
        tail, context, project_terms = story_memory.select_context(memory, profiles, item, current, tail, approved_prior)
        context_revision = (story_memory.VERSION, memory["context_budget"], scope, previous_revision)
        try:
            if not current:
                raise RuntimeError("Page repeats the preceding page ending")
            script = translate_page_script(current, tail, block_mode, engine, workspace_dir,
                                           previous_script=prior, glossary={**glossary, **project_terms},
                                           cache=cache, review=review, story_context=context,
                                           context_revision=context_revision, narration_style=narration_style,
                                           attempts=attempts)
        except RuntimeError as exc:
            item["translated"] = False
            item["translation_failed"] = True
            item["translation_review"] = review or [str(exc)]
        else:
            item.update(tamil_text=script, translated=True, translation_failed=False,
                        narration_approved=False)
            concerns = [*(item.get("ocr_review") or []), *review]
            if re.search(r"\b(?:admiral|adjutant|captain|commander|caught|captured|kidnapped)\b", source, re.I):
                concerns.append("Review military title or capture meaning against the source")
            if "?" in source and "?" not in script:
                concerns.append("Review question intent against the source")
            if concerns:
                item["translation_review"] = list(dict.fromkeys(concerns))
            else:
                item.pop("translation_review", None)
        item.pop("prev_script", None)
        _checkpoint()
        previous = item
    return items

_CACHE_LOCK = threading.RLock()
_ARGOS_CACHE: dict = {"checked": False, "translator": None}
_GLOSSARY_CTX = threading.local()
_INDICTRANS2_LOCK = threading.Lock()
_INDICTRANS2_STATE: dict = {
    "model": None,
    "tokenizer": None,
    "failed": False,
}

_OPUS_MT_DRA_LOCK = threading.Lock()
_OPUS_MT_DRA_STATE: dict = {
    "model": None,
    "tokenizer": None,
    "failed": False,
}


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


def _indictrans2_available() -> bool:
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def _release_indictrans2() -> None:
    """Drop the loaded IndicTrans2 model (registered as its unload callback)."""
    _INDICTRANS2_STATE["model"] = None
    _INDICTRANS2_STATE["tokenizer"] = None


def _get_indictrans2():
    """Lazily load IndicTrans2, asking the model manager to free VRAM first."""
    with _INDICTRANS2_LOCK:
        if _INDICTRANS2_STATE["model"] is not None:
            return _INDICTRANS2_STATE["model"], _INDICTRANS2_STATE["tokenizer"]
        if _INDICTRANS2_STATE["failed"]:
            return None, None
        if not _indictrans2_available():
            _INDICTRANS2_STATE["failed"] = True
            logger.warning("IndicTrans2 requested but torch/transformers missing")
            return None, None
        try:
            import torch
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

            import model_manager

            device = model_manager.before_load(
                "translator",
                unload=lambda _handle=None: _release_indictrans2(),
                required_gb=model_manager.MIN_FREE_VRAM_GB,
            )
            tokenizer = AutoTokenizer.from_pretrained(
                INDICTRANS2_MODEL_NAME, trust_remote_code=True, local_files_only=True
            )
            model = AutoModelForSeq2SeqLM.from_pretrained(
                INDICTRANS2_MODEL_NAME, trust_remote_code=True, local_files_only=True
            )
            if device == "cuda" and torch.cuda.is_available():
                model = model.half().to("cuda")
            else:
                model = model.to("cpu")
            model.eval()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not load IndicTrans2 model: %s", exc)
            _INDICTRANS2_STATE["failed"] = True
            try:
                import model_manager

                model_manager.unload_active("translator")
            except Exception:  # noqa: BLE001
                pass
            return None, None

        _INDICTRANS2_STATE["model"] = model
        _INDICTRANS2_STATE["tokenizer"] = tokenizer
        try:
            import model_manager

            model_manager.mark_active(model, device)
        except Exception:  # noqa: BLE001
            pass
        return model, tokenizer


def _translate_indictrans2(text: str) -> Optional[str]:
    """Translate one string with IndicTrans2 (English -> Tamil), or ``None``."""
    model, tokenizer = _get_indictrans2()
    if model is None or tokenizer is None:
        return None
    try:
        import torch

        inputs = tokenizer(
            text[:MAX_CHARS], return_tensors="pt", truncation=True, max_length=512
        )
        inputs = {key: value.to(model.device) for key, value in inputs.items()}
        with torch.no_grad():
            generated = model.generate(
                **inputs,
                forced_bos_token_id=tokenizer.convert_tokens_to_ids(
                    INDICTRANS2_TARGET_TOKEN
                ),
                max_length=512,
                num_beams=4,
            )
        result = tokenizer.batch_decode(generated, skip_special_tokens=True)[0]
    except Exception as exc:  # noqa: BLE001
        logger.warning("IndicTrans2 translation failed: %s", exc)
        return None
    return result.strip() if result else None


def _translate_group_indictrans2(
    pairs: List[Tuple[dict, str]],
    updates: Dict[str, str],
) -> bool:
    """Translate ``pairs`` line-by-line with IndicTrans2.

    Returns ``False`` when the model cannot be loaded so the caller can fall
    back to the fast online batch engine.
    """
    model, _tokenizer = _get_indictrans2()
    if model is None:
        return False
    for item, text in pairs:
        result = _translate_indictrans2(text)
        _store_translation(item, text, result, updates)
    return True


def _opus_mt_dra_available() -> bool:
    try:
        import torch  # noqa: F401
        from transformers import MarianMTModel, MarianTokenizer  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def _release_opus_mt_dra() -> None:
    """Drop the loaded opus-mt-en-dra model (registered as its unload callback)."""
    _OPUS_MT_DRA_STATE["model"] = None
    _OPUS_MT_DRA_STATE["tokenizer"] = None


def _get_opus_mt_dra():
    """Lazily load Helsinki-NLP/opus-mt-en-dra (English -> Dravidian incl. Tamil).

    Coordinates with ``model_manager`` to free VRAM before loading. Returns
    ``(model, tokenizer)`` or ``(None, None)`` when unavailable.
    """
    with _OPUS_MT_DRA_LOCK:
        if _OPUS_MT_DRA_STATE["model"] is not None:
            return _OPUS_MT_DRA_STATE["model"], _OPUS_MT_DRA_STATE["tokenizer"]
        if time.monotonic() < _OPUS_MT_DRA_STATE.get("retry_after", 0):
            return None, None
        if not _opus_mt_dra_available():
            _OPUS_MT_DRA_STATE["failed"] = True
            _OPUS_MT_DRA_STATE.update(retry_after=time.monotonic() + 30,
                                      load_error="Marian translation dependencies unavailable")
            logger.warning("opus-mt-en-dra requested but torch/transformers missing")
            return None, None
        try:
            import torch
            from transformers import MarianMTModel, MarianTokenizer

            import model_manager

            device = model_manager.before_load(
                "translator",
                unload=lambda _handle=None: _release_opus_mt_dra(),
                required_gb=model_manager.MIN_FREE_VRAM_GB,
            )
            # An explicitly offline provider must never resolve a missing
            # artifact from Hugging Face or another network source.
            tokenizer = MarianTokenizer.from_pretrained(
                OPUS_MT_DRA_MODEL_NAME, local_files_only=True
            )
            model = MarianMTModel.from_pretrained(
                OPUS_MT_DRA_MODEL_NAME, local_files_only=True
            )
            if device == "cuda" and torch.cuda.is_available():
                model = model.to("cuda")
            else:
                model = model.to("cpu")
            model.eval()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not load opus-mt-en-dra model: %s", exc)
            _OPUS_MT_DRA_STATE["failed"] = True
            _OPUS_MT_DRA_STATE.update(retry_after=time.monotonic() + 30,
                                      load_error=f"Local model load failed ({type(exc).__name__})")
            try:
                import model_manager

                model_manager.unload_active("translator")
            except Exception:  # noqa: BLE001
                pass
            return None, None

        _OPUS_MT_DRA_STATE["model"] = model
        _OPUS_MT_DRA_STATE["tokenizer"] = tokenizer
        _OPUS_MT_DRA_STATE.update(failed=False, retry_after=0, load_error=None)
        try:
            import model_manager

            model_manager.mark_active(model, device)
        except Exception:  # noqa: BLE001
            pass
        return model, tokenizer


def _translate_opus_mt_dra(text: str) -> Optional[str]:
    """Translate one string with opus-mt-en-dra (English -> Tamil), or ``None``."""
    model, tokenizer = _get_opus_mt_dra()
    if model is None or tokenizer is None:
        return None
    try:
        import torch

        prefixed = f"{OPUS_MT_DRA_TARGET_PREFIX} {text[:MAX_CHARS]}"
        inputs = tokenizer(
            prefixed, return_tensors="pt", padding=True, truncation=True, max_length=512
        )
        inputs = {key: value.to(model.device) for key, value in inputs.items()}
        with torch.no_grad():
            generated = model.generate(**inputs, max_length=512, num_beams=4)
        result = tokenizer.batch_decode(generated, skip_special_tokens=True)[0]
    except Exception as exc:  # noqa: BLE001
        logger.warning("opus-mt-en-dra translation failed: %s", exc)
        return None
    return result.strip() if result else None


def _translate_group_opus_mt_dra(
    pairs: List[Tuple[dict, str]],
    updates: Dict[str, str],
) -> bool:
    """Translate ``pairs`` line-by-line with opus-mt-en-dra.

    Returns ``False`` when the model cannot be loaded so the caller can fall
    back to another engine.
    """
    model, _tokenizer = _get_opus_mt_dra()
    if model is None:
        return False
    for item, text in pairs:
        result = _translate_opus_mt_dra(text)
        if not result or not _has_tamil(result):
            raise RuntimeError(
                "Offline translation failed: opus-mt-en-dra returned empty or non-Tamil text."
            )
        _store_translation(item, text, result, updates)
    return True


def _has_tamil(text: str) -> bool:
    return bool(TAMIL_RE.search(text or ""))


def _clean_text(text: str) -> str:
    return WHITESPACE_RE.sub(" ", str(text or "")).strip()


def _clean_source(text: str) -> str:
    return _clean_text(SOURCE_TAG_RE.sub(" ", str(text or "")))


def _provider_source(source: str, mode: str) -> str:
    """Normalize provider input while leaving the saved OCR text intact."""
    if mode != "manhwa":
        return source
    cleaned = re.sub(r"(?<=[A-Za-z])_+(?=[A-Za-z])", " ", source)
    cleaned = cleaned.replace("’", "'").replace("‘", "'")
    cleaned = re.sub(r" +([,.!?;:])", r"\1", cleaned)
    cleaned, _ = manhwa_ocr_correction(cleaned)
    cleaned = re.sub(r"(?<=[A-Za-z])'([A-Z])\b", lambda match: "'" + match.group(1).lower(), cleaned)
    latin = re.findall(r"[A-Za-z]", cleaned)
    if latin and sum(char.isupper() for char in latin) > len(latin) / 2:
        # Scanlation lettering often changes case mid-word. The glossary is
        # matched case-insensitively and still restores confirmed names.
        cleaned = re.sub(r"\b[A-Za-z]+\b",
                         lambda match: match.group() if match.group() in OCR_ACRONYMS else match.group().lower(),
                         cleaned)
    return cleaned


def _cache_key(source_text: str, target_lang: str = TARGET_LANGUAGE) -> str:
    raw = f"{source_text}{target_lang}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _protected_cache_key(
    source_text: str, target_lang: str = TARGET_LANGUAGE
) -> str:
    """Hash protected text together with the placeholder -> Tamil target map.

    Placeholder numbers alone do not identify the final narration because the
    glossary target restored for a placeholder can change independently.
    """
    targets = getattr(_GLOSSARY_CTX, "targets", None) or {}
    payload = json.dumps(
        [str(target_lang), str(source_text), sorted(targets.items())],
        ensure_ascii=False,
        sort_keys=True,
    )
    return _cache_key(payload, str(target_lang))


def _translation_cache_path(workspace_dir: Optional[str]) -> str:
    value = str(workspace_dir or "").strip()
    if value:
        base = os.path.abspath(os.path.expanduser(value))
        return os.path.join(base, "ocr_cache", CACHE_FILENAME)
    return os.path.join(_PROJECT_ROOT, "output", CACHE_FILENAME)


def _glossary_path(workspace_dir: Optional[str]) -> str:
    value = str(workspace_dir or "").strip()
    if value:
        base = os.path.abspath(os.path.expanduser(value))
        return os.path.join(base, GLOSSARY_FILENAME)
    return os.path.join(_PROJECT_ROOT, "output", GLOSSARY_FILENAME)


def _clean_glossary(glossary) -> Dict[str, str]:
    if not isinstance(glossary, dict):
        return {}
    cleaned: Dict[str, str] = {}
    for source, target in glossary.items():
        source_text = str(source or "").strip()
        target_text = str(target or "").strip()
        if source_text and target_text:
            cleaned[source_text] = target_text
    return cleaned


def load_glossary(workspace_dir: Optional[str] = None) -> Dict[str, str]:
    """Load the per-workspace character/term glossary (``glossary.json``)."""
    path = _glossary_path(workspace_dir)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, TypeError):
        return {}
    return _clean_glossary(data)


def save_glossary(
    glossary,
    workspace_dir: Optional[str] = None,
) -> Dict[str, str]:
    """Persist the per-workspace glossary and return the cleaned mapping."""
    cleaned = _clean_glossary(glossary)
    path = _glossary_path(workspace_dir)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temp_path = f"{path}.tmp"
        with open(temp_path, "w", encoding="utf-8") as handle:
            json.dump(cleaned, handle, ensure_ascii=False, indent=2)
        os.replace(temp_path, path)
    except (OSError, TypeError, ValueError) as exc:
        raise RuntimeError(f"Could not save glossary: {exc}") from exc
    return cleaned


def _build_placeholder_maps(
    glossary: Dict[str, str],
) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Map source terms to numeric placeholders and placeholders to targets.

    Longer terms are mapped first so ``"Sir Siyoon"`` wins over ``"Siyoon"``.
    The assignment is deterministic for a given glossary.
    """
    term_placeholders: Dict[str, str] = {}
    placeholder_targets: Dict[str, str] = {}
    ordered = sorted(glossary, key=lambda term: (-len(term), term))
    for index, source in enumerate(ordered):
        target = glossary[source]
        if not source or not target:
            continue
        placeholder = str(GLOSSARY_MARKER_BASE + index)
        term_placeholders[source] = placeholder
        placeholder_targets[placeholder] = target
    return term_placeholders, placeholder_targets


def _protect_terms(text: str, term_placeholders: Dict[str, str]) -> str:
    """Replace glossary source terms with numeric placeholders before translation."""
    if not text or not term_placeholders:
        return text
    for source in sorted(term_placeholders, key=lambda term: (-len(term), term)):
        placeholder = term_placeholders[source]
        if source.isascii() and re.fullmatch(r"[\w\s\-'.]+", source):
            pattern = r"(?<!\w)" + re.escape(source) + r"(?!\w)"
            text = re.sub(pattern, placeholder, text, flags=re.IGNORECASE)
        else:
            text = text.replace(source, placeholder)
    return text


def _set_glossary_context(placeholder_targets: Dict[str, str]) -> None:
    _GLOSSARY_CTX.targets = placeholder_targets or {}


def _clear_glossary_context() -> None:
    _GLOSSARY_CTX.targets = {}


def _restore_terms(text: str) -> str:
    """Swap numeric placeholders back to their Tamil glossary targets."""
    if not text:
        return text
    targets = getattr(_GLOSSARY_CTX, "targets", None)
    if not targets:
        return text
    for placeholder, target in targets.items():
        if placeholder in text:
            text = text.replace(placeholder, target)
    return text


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


def _prune_invalid_cache_entries_unlocked(path: str) -> None:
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
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, path)
        except (OSError, TypeError, ValueError):
            try:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except OSError:
                pass


def _prune_invalid_cache_entries(path: str) -> None:
    with _CACHE_LOCK, locked(path):
        _prune_invalid_cache_entries_unlocked(path)


def _save_translation_cache(path: str, updates: Dict[str, str]) -> None:
    if not updates:
        return
    with _CACHE_LOCK, locked(path):
        merged = _load_translation_cache(path)
        merged.update(updates)
        temp_path = f"{path}.tmp"
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(merged, handle, ensure_ascii=False, separators=(",", ":"))
                handle.flush()
                os.fsync(handle.fileno())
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


def _build_translators(google_only: bool = False) -> Dict[str, object]:
    _install_request_timeout()
    try:
        google: Optional[GoogleTranslator] = GoogleTranslator(
            source="auto", target=TARGET_LANGUAGE
        )
    except Exception:  # noqa: BLE001
        google = None
    return {
        "google": google,
        "mymemory": None if google_only else _make_mymemory(),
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
    google_only = state.get("google_only")
    for engine_name in (("google",) if google_only else ("mymemory", "google")):
        if engine_name == "google" and state.get("google_rate_limited"):
            continue
        time.sleep(FALLBACK_DELAY)
        result, error, exc = _translate_online(
            engine_name,
            translators.get(engine_name),
            text,
            1,
            base_delay,
        )
        if _is_rate_limit_error(exc):
            state["google_rate_limited"] = True
        if not result:
            state["last_error"] = f"{engine_name}: {'HTTP 429 rate limit' if _is_rate_limit_error(exc) else type(exc).__name__ if exc else error}"
        if result and _has_tamil(result):
            return _clean_text(_restore_terms(result))

    if google_only:
        return None
    offline = _translate_offline(text)
    if offline and _has_tamil(offline):
        return _clean_text(_restore_terms(offline))

    offline = _translate_opus_mt_dra(text)
    if offline and _has_tamil(offline):
        return _clean_text(_restore_terms(offline))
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
        return _clean_text(_restore_terms(result))
    return None


def _mymemory_workers() -> int:
    try:
        import resource_manager

        if resource_manager.get_resource_manager().low_memory_enabled():
            return 1
    except Exception:  # noqa: BLE001
        pass
    return max(1, int(MYMEMORY_WORKERS))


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

    targets = getattr(_GLOSSARY_CTX, "targets", None)

    def worker(pair: Tuple[dict, str]):
        # Worker threads do not inherit the calling thread's glossary context.
        if targets:
            _GLOSSARY_CTX.targets = targets
        _item, text = pair
        result = _translate_mymemory(text, base_delay)
        if not result:
            offline = _translate_offline(text)
            if offline and _has_tamil(offline):
                result = _clean_text(_restore_terms(offline))
        if not result:
            offline = _translate_opus_mt_dra(text)
            if offline and _has_tamil(offline):
                result = _clean_text(_restore_terms(offline))
        return pair, result

    with ThreadPoolExecutor(max_workers=_mymemory_workers()) as executor:
        for (item, text), result in executor.map(worker, pairs):
            _store_translation(item, text, result, updates)


def _mark_translation_failed(item: dict) -> None:
    """Leave a failed line empty and flagged so subtitles/TTS skip it."""
    item["tamil_text"] = ""
    item["translated"] = False
    item["translation_failed"] = True


def _store_translation(
    item: dict,
    source_text: str,
    result: Optional[str],
    updates: Dict[str, str],
) -> None:
    if result and _has_tamil(result):
        tamil_text = _clean_text(_restore_terms(result))
        item["tamil_text"] = tamil_text
        item["translated"] = True
        item["translation_failed"] = False
        updates[_protected_cache_key(source_text)] = tamil_text
        return

    if _has_tamil(source_text):
        tamil_text = _clean_text(_restore_terms(source_text))
        item["tamil_text"] = tamil_text
        item["translated"] = True
        item["translation_failed"] = False
        updates[_protected_cache_key(source_text)] = tamil_text
        return

    _mark_translation_failed(item)


def _pack_batches(
    pairs: List[Tuple[dict, str]],
    max_lines: Optional[int] = None,
) -> List[List[Tuple[dict, str]]]:
    batches: List[List[Tuple[dict, str]]] = []
    batch: List[Tuple[dict, str]] = []
    batch_chars = 0

    # Never exceed the marker-safe line count, even if the caller asks for a
    # larger batch_size (large single-page chapters arrive as many small,
    # order-preserving batches).
    line_limit = MAX_BATCH_LINES
    if max_lines is not None:
        line_limit = max(1, min(int(max_lines), MAX_BATCH_LINES))

    for pair in pairs:
        text = _clean_source(pair[1])
        tag_overhead = len(str(LINE_MARKER_BASE + len(batch))) + 1
        addition = len(text) + tag_overhead
        if batch and (
            batch_chars + addition > MAX_BATCH_CHARS
            or len(batch) >= line_limit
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


def _stamp_line_metadata(items: List[dict]) -> None:
    """Attach stable ``line_id`` and ``panel_index`` without reordering items.

    Empty-text and silent-panel marker blocks are ordinary entries: they keep
    their position in the list and receive the same metadata as dialogue lines
    so a bulk translation can be merged back by ``line_id`` (falling back to
    ``id``) without losing panels or shuffling 1,000+ line chapters.
    """
    for index, item in enumerate(items):
        if item.get("line_id") in (None, ""):
            fallback = item.get("id")
            item["line_id"] = (
                fallback if fallback not in (None, "") else index + 1
            )
        if "panel_index" not in item:
            item["panel_index"] = None


def translate_items(
    items: List[dict],
    batch_size: Optional[int] = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    base_delay: float = DEFAULT_BASE_DELAY,
    workspace_dir: Optional[str] = None,
        engine: str = "online",
) -> List[dict]:
    """Translate every block into Tamil using tagged batches and disk caching.

    Args:
        items: Dialogue blocks containing ``original_text``.
        batch_size: Optional maximum number of lines per tagged request.
        max_retries: Retry attempts for the batch Google request.
        base_delay: Base seconds for exponential backoff.
        workspace_dir: Workspace root for ``ocr_cache/translation_cache.json``
            and the per-workspace ``glossary.json`` character/term glossary.
            When omitted, ``output/`` is used.
        engine: ``"online"`` (fast Google/MyMemory batch engine, default),
            ``"indictrans2"`` (local ai4bharat model when installed, with CPU
            fallback), ``"opus_mt_dra"`` or ``"offline"`` (local
            Helsinki-NLP/opus-mt-en-dra English->Tamil model). Explicit local
            engines use local providers only.

    Returns:
        The same list, mutated in place. Every block gets a ``tamil_text``.
        Successfully translated blocks set ``translated`` to ``True``; failed
        lines leave ``tamil_text`` empty and set ``translation_failed`` to
        ``True`` so subtitles and TTS skip them instead of speaking a
        placeholder.
    """
    if not items:
        return items

    _stamp_line_metadata(items)

    engine = str(engine or "online").strip().lower()

    cache_path = _translation_cache_path(workspace_dir)
    if engine in ("opus_mt_dra", "offline"):
        cache_dir = os.path.dirname(cache_path)
        cache_path = os.path.join(cache_dir, "translation_cache.opus_mt_dra.json")
    elif engine == "indictrans2":
        cache_path = os.path.join(os.path.dirname(cache_path), "translation_cache.indictrans2.json")
    _prune_invalid_cache_entries(cache_path)
    cache = _load_translation_cache(cache_path)
    updates: Dict[str, str] = {}
    pending: List[Tuple[dict, str]] = []

    # Protect glossary character/term names with numeric placeholders so they
    # survive translation untouched and stay consistent across chapters.
    glossary = load_glossary(workspace_dir)
    term_placeholders, placeholder_targets = _build_placeholder_maps(glossary)
    _set_glossary_context(placeholder_targets)

    try:
        for item in items:
            source_text = _clean_source(item.get("original_text", "") or "")
            if not source_text:
                item["tamil_text"] = _clean_text(
                    item.get("tamil_text", "") or ""
                )
                item["translated"] = True
                continue

            protected_text = _protect_terms(source_text, term_placeholders)
            cached = cache.get(_protected_cache_key(protected_text))
            if cached and _has_tamil(cached):
                item["tamil_text"] = cached
                item["translated"] = True
                continue

            pending.append((item, protected_text))

        max_lines = None
        if batch_size is not None:
            try:
                max_lines = max(1, int(batch_size))
            except (TypeError, ValueError):
                max_lines = None

        if pending:
            handled = False
            if engine == "indictrans2":
                handled = _translate_group_indictrans2(pending, updates)
                if not handled:
                    raise RuntimeError("Offline translation unavailable: IndicTrans2 did not load from the local cache.")

            if not handled and engine in ("opus_mt_dra", "offline"):
                handled = False
                handled = _translate_group_opus_mt_dra(pending, updates)
                if not handled:
                    raise RuntimeError(
                        "Offline translation unavailable: Helsinki-NLP/opus-mt-en-dra "
                        "could not load from the local Hugging Face cache. "
                        "Connect once to download the model, then retry offline."
                    )

            if not handled and engine not in ("opus_mt_dra", "offline"):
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
                    if updates:
                        # Checkpoint each finished batch so a crash can resume.
                        _save_translation_cache(cache_path, updates)
                        updates.clear()

        for item in items:
            tamil_text = _clean_text(
                _restore_terms(item.get("tamil_text", "") or "")
            )
            source_text = _clean_source(item.get("original_text", "") or "")
            if source_text and not _has_tamil(tamil_text):
                if engine in ("opus_mt_dra", "offline"):
                    raise RuntimeError(
                        "Offline translation failed to produce Tamil text for one or more lines."
                    )
                _mark_translation_failed(item)
                continue
            item["tamil_text"] = tamil_text
            item["translated"] = True
            item["translation_failed"] = False

        _save_translation_cache(cache_path, updates)
    finally:
        _clear_glossary_context()

    return items
