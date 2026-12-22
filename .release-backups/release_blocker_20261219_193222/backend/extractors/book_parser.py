"""Book text extraction and dialogue chunking.

Supports PDF, EPUB, DOCX and TXT inputs. Extracts text chapter by chapter,
splits each chapter into 2-3 sentence chunks and tags quoted dialogue as
Female/Male (alternating) while unquoted prose becomes Narrator narration.
"""

from __future__ import annotations

import os
import re
from typing import Iterable, List

import docx
import fitz  # pymupdf
from ebooklib import epub

_QUOTE_RE = re.compile(r'[""\u201c\u201d\'"\u2018\u2019](.+?)[""\u201c\u201d\'"\u2018\u2019]')
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(\u201c\u2018])")


def _split_sentences(text: str) -> List[str]:
    """Split text into sentences, preserving reasonable punctuation."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    sentences = _SENTENCE_RE.split(text)
    return [s.strip() for s in sentences if s.strip()]


def _chunk_sentences(sentences: List[str], size: int = 3) -> List[str]:
    """Group sentences into chunks of 2-3 sentences."""
    chunks: List[str] = []
    i = 0
    while i < len(sentences):
        remaining = len(sentences) - i
        take = size if remaining >= size else remaining
        if take == 1 and chunks:
            chunks[-1] = chunks[-1] + " " + sentences[i]
            i += 1
            continue
        chunks.append(" ".join(sentences[i : i + take]))
        i += take
    return chunks


def _build_blocks(pieces: Iterable[str], image_path: str, start_id: int) -> List[dict]:
    """Turn text pieces into structured blocks, tagging speakers."""
    blocks: List[dict] = []
    block_id = start_id
    dialogue_flip = True

    for piece in pieces:
        if _QUOTE_RE.search(piece):
            speaker = "Female" if dialogue_flip else "Male"
            dialogue_flip = not dialogue_flip
        else:
            speaker = "Narrator"

        blocks.append(
            {
                "id": block_id,
                "image_path": image_path,
                "original_text": piece,
                "speaker": speaker,
            }
        )
        block_id += 1

    return blocks


def _extract_pdf_chapters(path: str) -> List[str]:
    chapters: List[str] = []
    with fitz.open(path) as doc:
        for page in doc:
            text = page.get_text("text")
            if text and text.strip():
                chapters.append(text)
    return chapters


def _extract_epub_chapters(path: str) -> List[str]:
    chapters: List[str] = []
    book = epub.read_epub(path)
    for item in book.get_items():
        if item.get_type() == 9:  # ebooklib.ITEM_DOCUMENT
            html = item.get_content().decode("utf-8", errors="ignore")
            text = re.sub(r"<[^>]+>", " ", html)
            text = re.sub(r"\s+", " ", text).strip()
            if text:
                chapters.append(text)
    return chapters


def _extract_docx_chapters(path: str) -> List[str]:
    document = docx.Document(path)
    return ["\n".join(p.text for p in document.paragraphs)]


def _extract_txt_chapters(path: str) -> List[str]:
    with open(path, "r", encoding="utf-8", errors="ignore") as handle:
        content = handle.read()
    hashtag_parts = re.split(r"(?im)^\s*chapter\s+\d+.*$", content)
    parts = [p.strip() for p in hashtag_parts if p.strip()]
    return parts or [content]


def extract_book_blocks(file_path: str) -> List[dict]:
    """Extract structured dialogue blocks from a book file.

    Args:
        file_path: Path to a ``.pdf``, ``.epub``, ``.docx`` or ``.txt`` file.

    Returns:
        A list of blocks ``[{"id", "image_path", "original_text", "speaker"}]``.
    """
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".pdf":
        chapters = _extract_pdf_chapters(file_path)
    elif ext == ".epub":
        chapters = _extract_epub_chapters(file_path)
    elif ext == ".docx":
        chapters = _extract_docx_chapters(file_path)
    elif ext == ".txt":
        chapters = _extract_txt_chapters(file_path)
    else:
        raise ValueError(f"Unsupported file type: {ext}")

    blocks: List[dict] = []
    next_id = 1
    source = os.path.basename(file_path)

    for chapter_text in chapters:
        sentences = _split_sentences(chapter_text)
        for chunk in _chunk_sentences(sentences):
            piece_blocks = _build_blocks([chunk], source, next_id)
            blocks.extend(piece_blocks)
            next_id += len(piece_blocks)

    return blocks
