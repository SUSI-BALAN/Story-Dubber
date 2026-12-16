"""Universal manhwa chapter scraper (static HTML + Playwright fallback).

Works with most chapter-reader themes used across the manhwa sites listed on
everythingmoe.com. The scraper runs in tiers:

* **Tier 1** – fetch the chapter HTML and extract panel URLs from common reader
  containers (Madara, MangaStream/Themesia, Webtoons/Tapas, generic readers).
* **Tier 2** – when Tier 1 yields fewer than two panels (React/Next.js SPAs,
  lazy-loaded readers, anti-bot pages), launch headless Chromium with
  Playwright, block ad/analytics domains, auto-scroll the page and collect
  large, correctly-shaped ``<img>``/``<canvas>`` panels.

Images are downloaded with the browser context (or a Referer-bearing session)
so CDN hotlink protection and cookies never block panel fetching.
"""

from __future__ import annotations

import base64
import gc
import hashlib
import html as html_lib
import io
import json
import os
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from PIL import Image, UnidentifiedImageError

from . import panel_splitter
from .manhwa_ocr import extract_text_from_images

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SCRAPED_DIR = os.path.join(_PROJECT_ROOT, "output", "scraped")
os.environ.setdefault(
    "PLAYWRIGHT_BROWSERS_PATH",
    os.path.join(_PROJECT_ROOT, "backend", ".venv", "ms-playwright"),
)

_VALID_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif")
_IMAGE_EXT_BY_TYPE = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/avif": ".avif",
}

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

_HEADERS = {
    "User-Agent": _USER_AGENT,
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,image/apng,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9,ko;q=0.7",
    "Upgrade-Insecure-Requests": "1",
}

# Per-domain browser profiles: each site gets its own clean User-Agent and
# Referer so hotlink checks and CDN rules are satisfied without cross-site
# header leakage.
_DOMAIN_PROFILES = {
    "webtoons.com": {"referer": "https://www.webtoons.com/", "user_agent": _USER_AGENT},
    "pstatic.net": {"referer": "https://www.webtoons.com/", "user_agent": _USER_AGENT},
    "tapas.io": {"referer": "https://tapas.io/", "user_agent": _USER_AGENT},
    "mangagg.com": {"referer": "https://mangagg.com/", "user_agent": _USER_AGENT},
    "mangadex.org": {"referer": "https://mangadex.org/", "user_agent": _USER_AGENT},
    "mangakakalot.com": {"referer": "https://mangakakalot.com/", "user_agent": _USER_AGENT},
    "manganato.com": {"referer": "https://manganato.com/", "user_agent": _USER_AGENT},
    "asurascans.com": {"referer": "https://asurascans.com/", "user_agent": _USER_AGENT},
    "reaperscans.com": {"referer": "https://reaperscans.com/", "user_agent": _USER_AGENT},
}

_RETRY_STATUSES = (429, 503)
_MAX_RETRIES = 4
_BASE_BACKOFF_SECONDS = 0.75
_MAX_BACKOFF_SECONDS = 12.0
_STREAM_CHUNK_SIZE = 64 * 1024


def _host_key(url: str) -> str:
    host = (urlparse(url or "").hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _domain_profile(url: str) -> Dict[str, str]:
    host = _host_key(url)
    for domain, profile in _DOMAIN_PROFILES.items():
        if host == domain or host.endswith("." + domain):
            return profile
    parsed = urlparse(url or "")
    origin = f"{parsed.scheme}://{parsed.netloc}/" if parsed.scheme and parsed.netloc else ""
    return {"referer": origin or _WEBTOONS_BASE, "user_agent": _USER_AGENT}


def _domain_headers(url: str, referer: Optional[str] = None, accept: Optional[str] = None) -> Dict[str, str]:
    profile = _domain_profile(url)
    headers = dict(_HEADERS)
    headers["User-Agent"] = profile.get("user_agent") or _USER_AGENT
    headers["Referer"] = referer or profile.get("referer") or url
    if accept:
        headers["Accept"] = accept
    return headers


def _retry_delay(attempt: int, response: Optional[requests.Response] = None) -> float:
    if response is not None:
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                return max(0.0, min(float(retry_after), _MAX_BACKOFF_SECONDS * 2))
            except (TypeError, ValueError):
                pass
    return min(_MAX_BACKOFF_SECONDS, _BASE_BACKOFF_SECONDS * (2 ** attempt))


def _request_with_retry(
    session: requests.Session,
    url: str,
    *,
    headers: Dict[str, str],
    timeout: int = 30,
    stream: bool = False,
    max_retries: int = _MAX_RETRIES,
) -> requests.Response:
    """GET with exponential backoff on HTTP 429/503 and transient errors."""
    last_error: Optional[Exception] = None
    for attempt in range(max_retries + 1):
        try:
            response = session.get(
                url, headers=headers, timeout=timeout, stream=stream
            )
            if response.status_code in _RETRY_STATUSES and attempt < max_retries:
                delay = _retry_delay(attempt, response)
                response.close()
                time.sleep(delay)
                continue
            return response
        except requests.RequestException as exc:
            last_error = exc
            if attempt >= max_retries:
                raise
            time.sleep(_retry_delay(attempt))
    if last_error is not None:
        raise last_error
    raise requests.RequestException(f"Request failed without response: {url}")

# Priority order matters: these are the common reader containers across the
# sites listed on everythingmoe.com.
_IMAGE_SELECTORS = (
    ".reading-content img",          # Madara
    ".wp-manga-chapter-img",         # Madara
    "#readerarea img",               # MangaStream / Themesia
    ".rdminimal img",                # MangaStream / Themesia
    "img._images",                   # Webtoons
    "img.content__img",              # Tapas
    ".chapter-content img",
    ".viewer-img",
    ".page-img",
    '[class*="reader"] img',
    '[class*="chapter"] img',
)

_CHAPTER_HINTS = (
    "chapter",
    "chap",
    "episode",
    "reader",
    "/read",
    "viewer",
    "/view",
    "/detail",
    "/c/",
    "/ch/",
    "/ep/",
    "/ep-",
    "/ep_",
)

_NON_PANEL_TOKENS = (
    "logo",
    "avatar",
    "favicon",
    "sprite",
    "emoji",
    "spinner",
    "loading",
    "placeholder",
    "1x1",
    "pixel.gif",
    "bg_transparency",
    "spacer",
    "tracker",
    "doubleclick",
    "googlesyndication",
)

_WEBTOONS_BASE = "https://www.webtoons.com/"
_WEBTOONS_COOKIES = {
    "pagGDPR": "true",
    "needGDPR": "false",
    "locale": "en",
}
_WEBTOONS_IMAGE_SELECTOR = "#_imageList img._images"
_WEBTOONS_CACHE_VERSION = 2

_BLOCKED_AD_DOMAINS = (
    "doubleclick.net",
    "googlesyndication.com",
    "popads.net",
    "google-analytics.com",
    "googletagmanager.com",
    "googletagservices.com",
    "amazon-adsystem.com",
    "adservice.google.com",
    "adnxs.com",
    "adsafeprotected.com",
    "taboola.com",
    "outbrain.com",
    "criteo.com",
    "facebook.net",
)

_MAX_SCROLL_STEPS = 400
_SCROLL_STEP_PX = 800
_SCROLL_PAUSE_MS = 300
_MAX_PANELS = 300


def _collection_dir(chapter_url: str, scraped_root: Optional[str] = None) -> str:
    slug = re.sub(
        r"[^a-zA-Z0-9]+",
        "_",
        urlparse(chapter_url).netloc + urlparse(chapter_url).path,
    )
    slug = slug.strip("_")[:80] or "chapter"
    return os.path.join(scraped_root or _SCRAPED_DIR, slug)


def _is_webtoons_host(host: str) -> bool:
    host = (host or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host == "webtoons.com" or host.endswith(".webtoons.com")


def _is_webtoons_viewer(chapter_url: str) -> bool:
    parsed = urlparse(chapter_url or "")
    return _is_webtoons_host(parsed.hostname or "") and "/viewer" in parsed.path.lower()


def _is_webtoons_asset(url: str) -> bool:
    host = (urlparse(url or "").hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return (
        host == "pstatic.net"
        or host.endswith(".pstatic.net")
        or _is_webtoons_host(host)
    )


def _image_headers(chapter_url: str, image_url: str) -> dict:
    """Per-domain headers for panel downloads with CDN-safe Referer values."""
    if _is_webtoons_asset(image_url) or _is_webtoons_viewer(chapter_url):
        headers = _domain_headers(image_url, referer=_WEBTOONS_BASE)
        headers["Accept-Language"] = "en-US,en;q=0.9"
        headers["Accept"] = "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"
        return headers
    host_key = _host_key(image_url)
    known = host_key in _DOMAIN_PROFILES or any(
        host_key.endswith("." + domain) for domain in _DOMAIN_PROFILES
    )
    if known:
        headers = _domain_headers(image_url)
    else:
        headers = _domain_headers(chapter_url, referer=chapter_url)
    headers["Accept"] = "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"
    return headers


def _apply_webtoons_session(session: requests.Session) -> None:
    for name, value in _WEBTOONS_COOKIES.items():
        session.cookies.set(name, value, domain=".webtoons.com", path="/")
    session.headers["Accept-Language"] = "en-US,en;q=0.9"


def _webtoons_cookie_list() -> List[dict]:
    return [
        {
            "name": name,
            "value": value,
            "domain": ".webtoons.com",
            "path": "/",
        }
        for name, value in _WEBTOONS_COOKIES.items()
    ]


def _validate_chapter_url(chapter_url: str) -> None:
    """Reject homepages and series/directory pages with a clear message."""
    parsed = urlparse(chapter_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Please paste a valid http(s) chapter/episode reader URL.")

    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]

    if host == "everythingmoe.com" or host.endswith(".everythingmoe.com"):
        raise ValueError(
            "Please paste a specific chapter/episode reader URL, not a "
            "directory or homepage."
        )

    path = parsed.path.strip("/")
    if not path:
        raise ValueError(
            "Please paste a specific chapter/episode reader URL, not a "
            "directory or homepage."
        )

    haystack = "/" + path.lower()
    if any(hint in haystack for hint in _CHAPTER_HINTS):
        return

    segments = [segment for segment in path.split("/") if segment]
    if len(segments) >= 2 and any(char.isdigit() for char in segments[-1]):
        return

    query = parsed.query.lower()
    if re.search(r"(chapter|chap|episode|ep|ch|no)=?[-_]?\d+", query):
        return

    raise ValueError(
        "Please paste a specific chapter/episode reader URL, not a "
        "directory or homepage."
    )


def _pick_from_srcset(srcset: str) -> Optional[str]:
    """Return the largest candidate from a ``srcset`` attribute."""
    best_url: Optional[str] = None
    best_score = -1.0
    for part in (srcset or "").split(","):
        pieces = part.strip().split()
        if not pieces or pieces[0].startswith("data:"):
            continue
        descriptor = pieces[1] if len(pieces) > 1 else "1x"
        score = float(descriptor[:-1]) if descriptor[:-1].replace(".", "", 1).isdigit() else 1.0
        if score > best_score:
            best_score = score
            best_url = pieces[0]
    return best_url


def _normalize_url(value: Optional[str], base_url: str) -> Optional[str]:
    if not value:
        return None
    value = html_lib.unescape(str(value)).strip()
    if not value or value.startswith(("data:", "javascript:", "about:", "#")):
        return None
    if value.startswith("//"):
        value = "https:" + value
    absolute = urljoin(base_url, value)
    if urlparse(absolute).scheme not in ("http", "https"):
        return None
    return absolute


def _looks_like_non_panel(url: str) -> bool:
    lower = url.lower()
    path = urlparse(lower).path
    if path.endswith((".svg", ".ico", ".css", ".js")):
        return True
    return any(token in lower for token in _NON_PANEL_TOKENS)


def _image_url_from_tag(tag, base_url: str) -> Optional[str]:
    for attr in ("data-src", "data-url", "data-lazy-src", "data-original"):
        url = _normalize_url(tag.get(attr), base_url)
        if url:
            return url

    for attr in ("data-srcset", "srcset"):
        picked = _pick_from_srcset(tag.get(attr) or "")
        url = _normalize_url(picked, base_url)
        if url:
            return url

    return _normalize_url(tag.get("src"), base_url)


def _collect_static_panel_urls(chapter_url: str, html: str) -> List[str]:
    """Tier 1: extract panel URLs from static HTML in selector priority order."""
    soup = BeautifulSoup(html, "html.parser")
    urls: List[str] = []
    seen = set()

    def add(url: Optional[str]) -> bool:
        if not url or url in seen or _looks_like_non_panel(url):
            return False
        seen.add(url)
        urls.append(url)
        return True

    if _is_webtoons_viewer(chapter_url):
        # Webtoons readers expose the real panel URL in data-url, while src is
        # often a transparent/placeholder image.
        for selector in (_WEBTOONS_IMAGE_SELECTOR, "#_imageList img"):
            found = False
            for tag in soup.select(selector):
                for attr in ("data-url", "src"):
                    url = _normalize_url(tag.get(attr), chapter_url)
                    if add(url):
                        found = True
                        break
            if found:
                break
        if urls:
            return urls

    for selector in _IMAGE_SELECTORS:
        found = False
        for tag in soup.select(selector):
            if add(_image_url_from_tag(tag, chapter_url)):
                found = True
        if found and len(urls) >= 2:
            break

    if len(urls) < 2:
        for tag in soup.find_all("img"):
            add(_image_url_from_tag(tag, chapter_url))

    return urls


def _fetch_static(session: requests.Session, chapter_url: str):
    referer = _WEBTOONS_BASE if _is_webtoons_viewer(chapter_url) else chapter_url
    headers = _domain_headers(chapter_url, referer=referer)
    if _is_webtoons_viewer(chapter_url):
        headers["Accept-Language"] = "en-US,en;q=0.9"
    response = _request_with_retry(
        session, chapter_url, headers=headers, timeout=30
    )
    response.raise_for_status()
    return response


def _block_ads(route) -> None:
    url = route.request.url.lower()
    if any(domain in url for domain in _BLOCKED_AD_DOMAINS):
        route.abort()
    else:
        route.continue_()


def _auto_scroll(page) -> None:
    """Scroll smoothly until the document height stops growing."""
    stable = 0
    last_height = page.evaluate(
        "() => document.body ? document.body.scrollHeight : 0"
    )
    for _ in range(_MAX_SCROLL_STEPS):
        page.evaluate(f"window.scrollBy(0, {_SCROLL_STEP_PX})")
        page.wait_for_timeout(_SCROLL_PAUSE_MS)
        height = page.evaluate(
            "() => document.body ? document.body.scrollHeight : 0"
        )
        if height <= last_height:
            stable += 1
            if stable >= 2:
                break
        else:
            stable = 0
            last_height = height


_COLLECT_IMAGES_JS = r"""
() => {
  const absolute = value => {
    try { return new URL(value, location.href).href; } catch (err) { return ''; }
  };
  const pickSrcset = value => {
    if (!value) return '';
    let best = '', bestScore = -1;
    for (const part of value.split(',')) {
      const pieces = part.trim().split(/\s+/);
      if (!pieces[0] || pieces[0].startsWith('data:')) continue;
      const descriptor = pieces[1] || '1x';
      const score = parseFloat(descriptor) || 1;
      if (score > bestScore) { bestScore = score; best = pieces[0]; }
    }
    return best;
  };
  const pick = img => {
    for (const attr of ['data-url', 'data-src', 'data-lazy-src', 'data-original']) {
      const value = img.getAttribute(attr);
      if (value) return absolute(value);
    }
    const fromSet = pickSrcset(img.getAttribute('data-srcset') || img.getAttribute('srcset'));
    if (fromSet) return absolute(fromSet);
    const src = img.currentSrc || img.src || '';
    return src ? absolute(src) : '';
  };
  return Array.from(document.images).map(img => {
    const rect = img.getBoundingClientRect();
    const style = window.getComputedStyle(img);
    return {
      url: pick(img),
      top: rect.top + window.scrollY,
      left: rect.left + window.scrollX,
      naturalWidth: img.naturalWidth || 0,
      naturalHeight: img.naturalHeight || 0,
      width: rect.width,
      height: rect.height,
      alt: img.alt || '',
      className: typeof img.className === 'string' ? img.className : '',
      id: img.id || '',
      visible: rect.width > 0 && rect.height > 0 &&
        style.visibility !== 'hidden' && style.display !== 'none'
    };
  });
}
"""

_COLLECT_CANVAS_JS = r"""
() => {
  return Array.from(document.querySelectorAll('canvas')).map(canvas => {
    const rect = canvas.getBoundingClientRect();
    let data = '';
    try {
      if (canvas.width >= 350 && canvas.height >= 300 &&
          rect.width > 0 && rect.height > 0) {
        data = canvas.toDataURL('image/png');
      }
    } catch (err) { data = ''; }
    return {
      data: data,
      top: rect.top + window.scrollY,
      left: rect.left + window.scrollX,
      width: canvas.width,
      height: canvas.height,
      className: typeof canvas.className === 'string' ? canvas.className : '',
      id: canvas.id || ''
    };
  }).filter(item => item.data);
}
"""


def _is_panel_candidate(
    width: float,
    height: float,
    fingerprint: str,
) -> bool:
    if width < 350 or height < 300:
        return False
    if height > 0 and (width / height) > 3.5:
        return False
    haystack = fingerprint.lower()
    if any(token in haystack for token in _NON_PANEL_TOKENS):
        return False
    return True


def _select_dynamic_panels(
    image_items: List[dict],
    canvas_items: List[dict],
) -> List[dict]:
    """Filter and order Tier 2 images/canvases top-to-bottom."""
    panels: List[dict] = []
    seen = set()

    for item in image_items:
        if not item.get("visible"):
            continue
        url = item.get("url") or ""
        if not url or url in seen or _looks_like_non_panel(url):
            continue
        width = float(item.get("naturalWidth") or item.get("width") or 0)
        height = float(item.get("naturalHeight") or item.get("height") or 0)
        fingerprint = " ".join(
            str(item.get(key, "")) for key in ("url", "alt", "className", "id")
        )
        if not _is_panel_candidate(width, height, fingerprint):
            continue
        seen.add(url)
        panels.append(
            {
                "url": url,
                "top": float(item.get("top") or 0),
                "left": float(item.get("left") or 0),
            }
        )

    for item in canvas_items:
        width = float(item.get("width") or 0)
        height = float(item.get("height") or 0)
        fingerprint = " ".join(
            str(item.get(key, "")) for key in ("className", "id")
        )
        if not _is_panel_candidate(width, height, fingerprint):
            continue
        panels.append(
            {
                "data_url": item.get("data"),
                "top": float(item.get("top") or 0),
                "left": float(item.get("left") or 0),
            }
        )

    panels.sort(key=lambda panel: (panel.get("top", 0.0), panel.get("left", 0.0)))
    return panels[:_MAX_PANELS]


def _has_image_signature(data: bytes) -> bool:
    if not data:
        return False
    if data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a")):
        return True
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True
    if data[4:8] == b"ftyp":
        return True
    return False


def _extension_for(url: str, content_type: str) -> str:
    content_type = (content_type or "").split(";")[0].strip().lower()
    if content_type in _IMAGE_EXT_BY_TYPE:
        return _IMAGE_EXT_BY_TYPE[content_type]
    ext = os.path.splitext(urlparse(url).path)[1].lower()
    return ext if ext in _VALID_EXT else ".jpg"


def _save_panel_bytes(
    target_dir: str,
    index: int,
    data: bytes,
    content_type: str,
    source_url: str,
) -> Optional[str]:
    if not _has_image_signature(data):
        return None
    try:
        with Image.open(io.BytesIO(data)) as image:
            width, height = image.size
            image.verify()
    except (OSError, UnidentifiedImageError, ValueError):
        return None
    if width < 350 or height < 300 or width / height > 3.5:
        return None
    path = os.path.join(target_dir, f"panel_{index:04d}.png")
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            if image.mode in ("RGBA", "LA") or "transparency" in image.info:
                converted = image.convert("RGBA")
            else:
                converted = image.convert("RGB")
            converted.save(path, format="PNG")
    except (OSError, UnidentifiedImageError, ValueError):
        return None
    return path


def _save_panel_file(
    source_path: str,
    target_dir: str,
    index: int,
    content_type: str,
    source_url: str,
) -> Optional[str]:
    """Validate a streamed temp image file and save it as ``panel_XXXX.png``."""
    try:
        with open(source_path, "rb") as handle:
            signature = handle.read(16)
    except OSError:
        return None
    if not _has_image_signature(signature):
        return None
    try:
        with Image.open(source_path) as image:
            width, height = image.size
            image.verify()
    except (OSError, UnidentifiedImageError, ValueError):
        return None
    if width < 350 or height < 300 or width / height > 3.5:
        return None
    path = os.path.join(target_dir, f"panel_{index:04d}.png")
    try:
        with Image.open(source_path) as image:
            image.load()
            if image.mode in ("RGBA", "LA") or "transparency" in image.info:
                converted = image.convert("RGBA")
            else:
                converted = image.convert("RGB")
            converted.save(path, format="PNG")
    except (OSError, UnidentifiedImageError, ValueError):
        return None
    return path


def _download_panel_stream(
    session: requests.Session,
    url: str,
    chapter_url: str,
    target_dir: str,
    index: int,
) -> Optional[str]:
    """Stream one panel to a temp file in chunks, then validate and save PNG."""
    headers = _image_headers(chapter_url, url)
    try:
        response = _request_with_retry(
            session, url, headers=headers, timeout=30, stream=True
        )
        response.raise_for_status()
    except requests.RequestException:
        return None
    content_type = response.headers.get("Content-Type", "")
    temp_path: Optional[str] = None
    try:
        fd, temp_path = tempfile.mkstemp(
            prefix=f"panel_dl_{index:04d}_", suffix=".part", dir=target_dir
        )
        with os.fdopen(fd, "wb") as handle:
            for chunk in response.iter_content(chunk_size=_STREAM_CHUNK_SIZE):
                if chunk:
                    handle.write(chunk)
    except (OSError, requests.RequestException):
        return None
    finally:
        try:
            response.close()
        except Exception:  # noqa: BLE001
            pass
    try:
        if not temp_path:
            return None
        return _save_panel_file(
            temp_path, target_dir, index, content_type, url
        )
    finally:
        if temp_path:
            try:
                os.remove(temp_path)
            except OSError:
                pass


def _clear_panel_outputs(panel_dir: str) -> None:
    """Remove previously generated panel images and OCR strips."""
    try:
        entries = os.listdir(panel_dir)
    except OSError:
        return
    for name in entries:
        lower = name.lower()
        if not lower.endswith(".png"):
            continue
        if not (
            lower.startswith("panel_")
            or lower.startswith("strip_")
            or lower.startswith("split_tmp_")
        ):
            continue
        try:
            os.remove(os.path.join(panel_dir, name))
        except OSError:
            pass


def _renumber_panels(paths: List[str]) -> List[str]:
    """Ensure saved panels are contiguous ``panel_0001.png``, ``panel_0002.png``..."""
    result: List[str] = []
    for new_index, path in enumerate(paths, start=1):
        target = os.path.join(
            os.path.dirname(path), f"panel_{new_index:04d}.png"
        )
        if os.path.normcase(os.path.abspath(path)) != os.path.normcase(
            os.path.abspath(target)
        ):
            try:
                os.replace(path, target)
                path = target
            except OSError:
                pass
        result.append(os.path.abspath(path))
    return result


def save_uploaded_panels(
    image_paths: List[str],
    workspace_dir: Optional[str] = None,
) -> List[str]:
    """Normalize uploaded Manhwa images into ``<workspace>/scraped/panel_XXXX.png``.

    Tall continuous strips are sliced along whitespace gutters into clean
    individual panels before being written under the canonical panel names.
    """
    panel_dir = os.path.join(_workspace_base(workspace_dir), "scraped")
    os.makedirs(panel_dir, exist_ok=True)
    _clear_panel_outputs(panel_dir)
    saved: List[str] = []
    for source in image_paths:
        try:
            with Image.open(source) as image:
                image.load()
                panels = panel_splitter.split_pil_image(image)
        except (OSError, UnidentifiedImageError, ValueError):
            continue
        for panel in panels:
            target = os.path.join(panel_dir, f"panel_{len(saved) + 1:04d}.png")
            try:
                if panel.mode in ("RGBA", "LA") or "transparency" in panel.info:
                    converted = panel.convert("RGBA")
                else:
                    converted = panel.convert("RGB")
                converted.save(target, format="PNG")
            except (OSError, ValueError):
                continue
            saved.append(os.path.abspath(target))
    gc.collect()
    return saved


def _decode_data_url(data_url: str) -> Optional[bytes]:
    marker = ";base64,"
    if not data_url or marker not in data_url:
        return None
    try:
        return base64.b64decode(data_url.split(marker, 1)[1])
    except (ValueError, TypeError):
        return None


def _download_static_panels(
    urls: List[str],
    chapter_url: str,
    target_dir: str,
    session: requests.Session,
) -> List[str]:
    """Download Tier 1 panels concurrently with hotlink-safe headers."""

    def download(index_url: Tuple[int, str]) -> Optional[str]:
        index, url = index_url
        return _download_panel_stream(
            session, url, chapter_url, target_dir, index
        )

    tasks = list(enumerate(urls, start=1))
    if not tasks:
        return []

    with ThreadPoolExecutor(max_workers=10) as executor:
        return [
            path
            for path in executor.map(download, tasks)
            if path
        ]


def _scrape_with_playwright(
    chapter_url: str,
    target_dir: str,
    max_panels: Optional[int] = None,
) -> List[str]:
    """Tier 2: render the reader, auto-scroll, and download panels in-browser."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise RuntimeError(
            "Dynamic reader detected but Playwright is not installed. Run "
            "'pip install playwright' and 'playwright install chromium'."
        ) from exc

    saved: List[str] = []
    webtoons = _is_webtoons_viewer(chapter_url)

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(
                headless=True,
                args=["--disable-blink-features=AutomationControlled"],
            )
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                "Could not launch headless Chromium for this reader. Run "
                "'playwright install chromium' and retry."
            ) from exc

        context = browser.new_context(
            user_agent=_USER_AGENT,
            viewport={"width": 1366, "height": 1200},
            locale="en" if webtoons else "en-US",
            extra_http_headers={
                "Referer": _WEBTOONS_BASE if webtoons else chapter_url,
                "Accept-Language": (
                    "en-US,en;q=0.9" if webtoons else "en-US,en;q=0.9,ko;q=0.7"
                ),
            },
        )
        if webtoons:
            context.add_cookies(_webtoons_cookie_list())
        context.route("**/*", _block_ads)
        page = context.new_page()

        try:
            try:
                page.goto(chapter_url, wait_until="domcontentloaded", timeout=60000)
            except Exception:  # noqa: BLE001 - some SPAs never fire DOMContentLoaded
                page.goto(chapter_url, wait_until="commit", timeout=60000)
            try:
                page.wait_for_load_state("networkidle", timeout=5000)
            except Exception:  # noqa: BLE001
                pass
            page.wait_for_timeout(1000)

            _auto_scroll(page)

            image_items = page.evaluate(_COLLECT_IMAGES_JS) or []
            canvas_items = page.evaluate(_COLLECT_CANVAS_JS) or []
            panels = _select_dynamic_panels(image_items, canvas_items)
            if max_panels is not None:
                panels = panels[:max_panels]

            for panel in panels:
                if panel.get("data_url"):
                    data = _decode_data_url(panel["data_url"])
                    if not data:
                        continue
                    path = _save_panel_bytes(
                        target_dir, len(saved) + 1, data, "image/png", "canvas.png"
                    )
                    if path:
                        saved.append(path)
                    continue

                url = panel.get("url")
                if not url:
                    continue
                response = None
                for attempt in range(_MAX_RETRIES + 1):
                    try:
                        response = context.request.get(
                            url,
                            headers=_image_headers(chapter_url, url),
                            timeout=60000,
                        )
                    except Exception:  # noqa: BLE001
                        response = None
                    if (
                        response is not None
                        and response.status in _RETRY_STATUSES
                        and attempt < _MAX_RETRIES
                    ):
                        time.sleep(_retry_delay(attempt))
                        continue
                    break
                if response is None or not response.ok:
                    continue
                data = response.body()
                content_type = response.headers.get("content-type", "")
                path = _save_panel_bytes(
                    target_dir, len(saved) + 1, data, content_type, url
                )
                if path:
                    saved.append(path)
        finally:
            try:
                browser.close()
            except Exception:  # noqa: BLE001
                pass

    return saved


def _image_size(path: str) -> Optional[Tuple[int, int]]:
    try:
        with Image.open(path) as image:
            return image.size
    except (OSError, ValueError):
        return None


def _compose_strip(paths: List[str], index: int) -> Optional[str]:
    """Vertically concatenate ``paths`` into one PNG strip, or return None."""
    opened: List[Image.Image] = []
    try:
        for path in paths:
            with Image.open(path) as source:
                opened.append(source.convert("RGB"))
        if not opened:
            return None

        width = max(image.width for image in opened)
        height = sum(image.height for image in opened)
        composite = Image.new("RGB", (width, height), (255, 255, 255))
        top = 0
        for image in opened:
            x = (width - image.width) // 2
            composite.paste(image, (x, top))
            top += image.height

        base_dir = os.path.dirname(paths[0])
        first = os.path.splitext(os.path.basename(paths[0]))[0]
        last = os.path.splitext(os.path.basename(paths[-1]))[0]
        out_path = os.path.join(base_dir, f"strip_{index:04d}_{first}_{last}.png")
        composite.save(out_path, format="PNG")
        return out_path
    except (OSError, ValueError):
        return None
    finally:
        for image in opened:
            try:
                image.close()
            except Exception:  # noqa: BLE001
                pass


def _stitch_webtoon_strips_with_map(
    image_paths: List[str],
    max_height: int = 4500,
) -> Tuple[List[str], Dict[str, List[str]]]:
    """Group same-width slices and build composite strips for OCR.

    Returns ``(ocr_image_paths, map)`` where ``map`` links each OCR image back
    to its source slice crops. Singleton groups keep their original crop path.
    """
    try:
        max_height = max(1, int(max_height))
    except (TypeError, ValueError):
        max_height = 4500

    groups: List[List[Tuple[int, str]]] = []
    current: List[Tuple[int, str]] = []
    current_width: Optional[int] = None
    current_height = 0

    for index, path in enumerate(image_paths):
        size = _image_size(path)
        if size is None:
            if current:
                groups.append(current)
                current = []
                current_width = None
                current_height = 0
            groups.append([(index, path)])
            continue

        width, height = size
        if (
            current
            and current_width is not None
            and abs(width - current_width) <= 4
            and current_height + height <= max_height
        ):
            current.append((index, path))
            current_width = max(current_width, width)
            current_height += height
        else:
            if current:
                groups.append(current)
            current = [(index, path)]
            current_width = width
            current_height = height

    if current:
        groups.append(current)

    ocr_paths: List[str] = []
    source_map: Dict[str, List[str]] = {}

    for group_number, group in enumerate(groups, start=1):
        source_paths = [path for _index, path in group]
        if len(group) == 1:
            ocr_paths.append(source_paths[0])
            source_map[source_paths[0]] = [source_paths[0]]
            continue

        composite = _compose_strip(source_paths, group_number)
        if composite:
            ocr_paths.append(composite)
            source_map[composite] = source_paths
        else:
            # Compositing failed; keep the original slices usable for OCR.
            ocr_paths.extend(source_paths)
            for path in source_paths:
                source_map[path] = [path]

    return ocr_paths, source_map


def stitch_webtoon_strips(
    image_paths: List[str],
    max_height: int = 4500,
) -> List[str]:
    """Return OCR-ready image paths, vertically stitching same-width slices.

    Consecutive panels whose widths differ by at most 4 px are concatenated
    into composite strips no taller than ``max_height`` so speech bubbles that
    cross slice boundaries stay intact for EasyOCR. The original slice crops
    are left untouched on disk for ``video_maker.py``. Singleton strips are
    returned as their original paths.
    """
    ocr_paths, _source_map = _stitch_webtoon_strips_with_map(
        image_paths, max_height
    )
    return ocr_paths


def _remap_block_to_source_slice(
    block: dict,
    members: List[str],
) -> None:
    """Point an OCR block at the concrete slice containing its bubble.

    OCR runs on a vertically stitched composite. This converts the block's
    normalized composite coordinates into normalized coordinates inside the
    matching slice so ``video_maker.py`` focuses on the bubble in the crop it
    actually renders.
    """
    if not members:
        return

    composite_size = _image_size(str(block.get("image_path") or ""))
    center_x = block.get("center_x")
    center_y = block.get("center_y")
    if composite_size is None or (center_x is None and block.get("bbox") is None):
        block["image_path"] = members[0]
        return

    try:
        composite_width, composite_height = composite_size
        raw_bbox = block.get("bbox")
        if isinstance(raw_bbox, (list, tuple)) and len(raw_bbox) == 4:
            x1, y1, x2, y2 = (float(value) for value in raw_bbox)
        else:
            cx = float(center_x) * composite_width
            cy = float(center_y) * composite_height
            x1 = x2 = cx
            y1 = y2 = cy
        absolute_y = (y1 + y2) / 2.0
    except (TypeError, ValueError):
        block["image_path"] = members[0]
        return

    top = 0
    fallback = None
    chosen = None
    for index, path in enumerate(members):
        size = _image_size(path)
        if size is None:
            continue
        width, height = size
        entry = (path, width, height, top)
        fallback = fallback or entry
        if absolute_y < top + height or index == len(members) - 1:
            chosen = entry
            break
        top += height

    chosen = chosen or fallback
    if chosen is None:
        block["image_path"] = members[0]
        return

    path, width, height, top = chosen
    x_offset = (composite_width - width) / 2.0

    def clamp(value: float, upper: float) -> int:
        return int(round(min(max(value, 0.0), upper)))

    local_x1 = clamp(x1 - x_offset, width)
    local_y1 = clamp(y1 - top, height)
    local_x2 = clamp(x2 - x_offset, width)
    local_y2 = clamp(y2 - top, height)
    if local_x2 < local_x1:
        local_x1, local_x2 = local_x2, local_x1
    if local_y2 < local_y1:
        local_y1, local_y2 = local_y2, local_y1
    block["image_path"] = os.path.abspath(path)
    block["bbox"] = [local_x1, local_y1, local_x2, local_y2]
    center_x = ((local_x1 + local_x2) / 2.0) / max(width, 1)
    center_y = ((local_y1 + local_y2) / 2.0) / max(height, 1)
    block["center_x"] = round(min(max(center_x, 0.0), 1.0), 4)
    block["center_y"] = round(min(max(center_y, 0.0), 1.0), 4)


def _include_all_panels(saved: List[str], blocks: List[dict]) -> List[dict]:
    """Return blocks in exact panel order with a silent beat for empty panels.

    Every downloaded panel (``panel_0001`` ... ``panel_NNNN``) stays in the
    sequence: dialogue blocks are sorted by panel index, panels without OCR
    text receive a silent placeholder block, and ids are renumbered run 1..N.
    """
    ordered = sorted(blocks, key=lambda block: int(block.get("panel_index") or 0))
    by_panel: Dict[int, List[dict]] = {}
    for block in ordered:
        by_panel.setdefault(int(block.get("panel_index") or 0), []).append(block)

    merged: List[dict] = []
    for panel_index, path in enumerate(saved, start=1):
        panel_blocks = by_panel.get(panel_index)
        if panel_blocks:
            merged.extend(panel_blocks)
            continue
        merged.append(
            {
                "id": 0,
                "image_path": os.path.abspath(path),
                "panel_index": panel_index,
                "bbox": None,
                "original_text": "",
                "tamil_text": "",
                "speaker": "Narrator",
                "silent": True,
                "center_x": 0.5,
                "center_y": 0.5,
            }
        )

    for new_id, block in enumerate(merged, start=1):
        block["id"] = new_id
    return merged


def _workspace_base(workspace_dir: Optional[str]) -> str:
    if workspace_dir and str(workspace_dir).strip():
        return os.path.abspath(os.path.expanduser(str(workspace_dir).strip()))
    return os.path.join(_PROJECT_ROOT, "output")


def _url_hash(chapter_url: str) -> str:
    return hashlib.sha256(chapter_url.encode("utf-8")).hexdigest()[:24]


def _cache_path(workspace_dir: Optional[str], chapter_url: str) -> str:
    return os.path.join(_workspace_base(workspace_dir), "ocr_cache", f"{_url_hash(chapter_url)}.json")


def _cache_language(source_language: Optional[str]) -> str:
    return str(source_language or "en").strip().lower() or "en"


def _load_cached_blocks(
    cache_path: str,
    source_language: Optional[str],
) -> Optional[List[dict]]:
    try:
        with open(cache_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("version") != _WEBTOONS_CACHE_VERSION:
        return None
    if payload.get("source_language") != _cache_language(source_language):
        return None

    panels = payload.get("panels")
    blocks = payload.get("blocks")
    if not isinstance(panels, list) or not panels or not isinstance(blocks, list):
        return None
    for panel in panels:
        if not isinstance(panel, str) or not os.path.isfile(panel):
            return None
    for block in blocks:
        if not isinstance(block, dict):
            return None
        image_path = block.get("image_path")
        if not image_path or not os.path.isfile(str(image_path)):
            return None
    return _include_all_panels(panels, blocks)


def _write_cached_blocks(
    cache_path: str,
    chapter_url: str,
    source_language: Optional[str],
    panels: List[str],
    blocks: List[dict],
) -> None:
    payload = {
        "version": _WEBTOONS_CACHE_VERSION,
        "url": chapter_url,
        "source_language": _cache_language(source_language),
        "created_at": time.time(),
        "panels": panels,
        "blocks": blocks,
    }
    temp_path = f"{cache_path}.tmp"
    try:
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        with open(temp_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        os.replace(temp_path, cache_path)
    except (OSError, TypeError, ValueError):
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except OSError:
            pass


def _split_tall_panels(saved: List[str], target_dir: str) -> List[str]:
    """Slice tall downloaded Webtoon strips into clean individual panel files."""
    expanded: List[str] = []
    for path in saved:
        expanded.extend(
            panel_splitter.split_image_in_place(path, output_dir=target_dir)
        )
    gc.collect()
    return expanded


def scrape_and_extract(
    chapter_url: str,
    source_language: Optional[str] = None,
    max_panels: Optional[int] = None,
    workspace_dir: Optional[str] = None,
    force_refetch: bool = False,
    return_meta: bool = False,
):
    """Download panels from ``chapter_url`` then OCR them.

    Args:
        chapter_url: URL of a specific chapter/episode reader page.
        source_language: ``"en"`` (default), ``"ko"`` or ``"auto"``.
        max_panels: Optional limit for bounded previews and smoke tests.
        workspace_dir: Optional storage root. Defaults to ``output/``.

    Cached results in ``<workspace>/ocr_cache/<url_hash>.json`` are reused when
    their panel files still exist and the source language matches.
        force_refetch: Skip the cache read and run the scrape/OCR again.
        return_meta: Return ``{"blocks": [...], "cached": bool}`` instead of a list.

    Returns:
        Structured dialogue blocks from :func:`manhwa_ocr.extract_text_from_images`,
        or a meta dict when ``return_meta`` is true.

    Raises:
        ValueError: If ``chapter_url`` is a homepage or series/directory page.
    """
    chapter_url = (chapter_url or "").strip()
    _validate_chapter_url(chapter_url)
    if max_panels is not None and max_panels < 1:
        raise ValueError("max_panels must be a positive integer when provided.")

    cache_enabled = max_panels is None
    cache_path = _cache_path(workspace_dir, chapter_url)
    if cache_enabled and not force_refetch:
        cached = _load_cached_blocks(cache_path, source_language)
        if cached is not None:
            return {"blocks": cached, "cached": True} if return_meta else cached

    workspace = _workspace_base(workspace_dir)
    target_dir = os.path.join(workspace, "scraped")
    os.makedirs(target_dir, exist_ok=True)
    _clear_panel_outputs(target_dir)

    session = requests.Session()
    session.headers.update(_HEADERS)
    if _is_webtoons_viewer(chapter_url):
        _apply_webtoons_session(session)
    static_urls: List[str] = []
    static_error: Optional[Exception] = None
    try:
        response = _fetch_static(session, chapter_url)
        static_urls = _collect_static_panel_urls(chapter_url, response.text)
        if max_panels is not None:
            static_urls = static_urls[:max_panels]
    except requests.RequestException as exc:
        static_error = exc

    saved: List[str] = []
    if static_urls:
        saved = _download_static_panels(
            static_urls, chapter_url, target_dir, session
        )

    dynamic_error: Optional[Exception] = None
    if len(saved) < 2:
        try:
            dynamic_saved = _scrape_with_playwright(
                chapter_url, target_dir, max_panels
            )
        except Exception as exc:  # noqa: BLE001
            dynamic_error = exc
            dynamic_saved = []
        if len(dynamic_saved) > len(saved):
            saved = dynamic_saved

    if not saved and static_urls:
        saved = _download_static_panels(
            static_urls, chapter_url, target_dir, session
        )

    if not saved:
        details: List[str] = []
        if static_error:
            details.append(f"static fetch failed: {static_error}")
        if dynamic_error:
            details.append(f"browser fetch failed: {dynamic_error}")
        if details:
            raise RuntimeError(
                "No manhwa panels could be downloaded from that chapter "
                f"({'; '.join(details)})."
            )
        return {"blocks": [], "cached": False} if return_meta else []

    session.close()
    saved = _split_tall_panels(saved, target_dir)
    saved = _renumber_panels(saved)

    # OCR taller composite strips so bubbles crossing slice boundaries stay
    # whole, then point each block back at an individual crop for rendering.
    ocr_images, source_map = _stitch_webtoon_strips_with_map(saved)
    blocks = extract_text_from_images(ocr_images, source_language)
    saved_abs = {os.path.abspath(path): index for index, path in enumerate(saved, start=1)}
    for block in blocks:
        members = source_map.get(block.get("image_path"))
        if members and len(members) > 1:
            _remap_block_to_source_slice(block, members)
    real_blocks = []
    for block in blocks:
        image_path = os.path.abspath(str(block.get("image_path") or ""))
        block["image_path"] = image_path
        if image_path in saved_abs:
            block["panel_index"] = saved_abs[image_path]
            if "bbox" not in block:
                block["bbox"] = None
            real_blocks.append(block)
    blocks = _include_all_panels(saved, real_blocks)
    if cache_enabled and blocks:
        _write_cached_blocks(
            cache_path, chapter_url, source_language, saved, blocks
        )
    return {"blocks": blocks, "cached": False} if return_meta else blocks
