"""Download manhwa panel images from a chapter URL and OCR them.

Fetches a chapter page, collects panel image URLs with requests +
BeautifulSoup, downloads them into ``output/scraped/`` and passes the saved
images to :mod:`manhwa_ocr` for text extraction.
"""

from __future__ import annotations

import os
import re
from typing import List
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from .manhwa_ocr import extract_text_from_images

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SCRAPED_DIR = os.path.join(_PROJECT_ROOT, "output", "scraped")
_VALID_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif")
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36"
    )
}


def _collection_dir(chapter_url: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", urlparse(chapter_url).netloc + urlparse(chapter_url).path)
    slug = slug.strip("_")[:80] or "chapter"
    return os.path.join(_SCRAPED_DIR, slug)


def _collect_image_urls(chapter_url: str, html: str) -> List[str]:
    soup = BeautifulSoup(html, "html.parser")
    urls: List[str] = []
    seen = set()
    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src") or img.get("data-lazy-src")
        if not src:
            continue
        absolute = urljoin(chapter_url, src.strip())
        if absolute in seen:
            continue
        path = urlparse(absolute).path.lower()
        if path.endswith(_VALID_EXT):
            seen.add(absolute)
            urls.append(absolute)
    return urls


def scrape_and_extract(chapter_url: str) -> List[dict]:
    """Download panels from ``chapter_url`` then OCR them.

    Args:
        chapter_url: URL of the manhwa chapter page.

    Returns:
        Structured dialogue blocks from :func:`manhwa_ocr.extract_text_from_images`.
    """
    response = requests.get(chapter_url, headers=_HEADERS, timeout=30)
    response.raise_for_status()

    image_urls = _collect_image_urls(chapter_url, response.text)
    if not image_urls:
        return []

    target_dir = _collection_dir(chapter_url)
    os.makedirs(target_dir, exist_ok=True)

    saved_paths: List[str] = []
    for index, image_url in enumerate(image_urls, start=1):
        try:
            img_resp = requests.get(image_url, headers=_HEADERS, timeout=30)
            img_resp.raise_for_status()
        except requests.RequestException:
            continue
        ext = os.path.splitext(urlparse(image_url).path)[1].lower() or ".jpg"
        filename = os.path.join(target_dir, f"panel_{index:04d}{ext}")
        with open(filename, "wb") as handle:
            handle.write(img_resp.content)
        saved_paths.append(filename)

    return extract_text_from_images(saved_paths)
