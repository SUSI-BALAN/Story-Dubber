"""Book text extraction and dialogue chunking.

Supports PDF, EPUB, DOCX and TXT inputs. Extracts text chapter by chapter,
splits each chapter into 2-3 sentence chunks and tags quoted dialogue as
Female/Male (alternating) while unquoted prose becomes Narrator narration.
"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from typing import Iterable, List, Optional

import docx
try:
    import pymupdf as fitz
except ImportError:  # compatibility with older PyMuPDF releases
    import fitz  # type: ignore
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


def extract_book_cover(file_path: str, output_dir: str, page: int = 1) -> str | None:
    """Extract a front-cover image from a PDF, EPUB or DOCX book.

    PDFs use the requested 1-based page (default page 1) rendered at 150 DPI;
    EPUBs use the embedded cover image (or first image); DOCX uses the first
    embedded image. Returns the saved image path inside ``output_dir`` or
    ``None`` when no cover exists.
    """
    ext = os.path.splitext(file_path)[1].lower()
    base = os.path.splitext(os.path.basename(file_path))[0]
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", base).strip("_") or "book"
    try:
        os.makedirs(output_dir, exist_ok=True)
    except OSError:
        return None

    if ext == ".pdf":
        try:
            with fitz.open(file_path) as doc:
                if not doc.page_count:
                    return None
                try:
                    page_number = int(page)
                except (TypeError, ValueError):
                    page_number = 1
                page_number = min(max(page_number, 1), doc.page_count)
                pdf_page = doc.load_page(page_number - 1)
                pix = pdf_page.get_pixmap(dpi=150)
                out = os.path.join(
                    output_dir, f"{safe}_cover_p{page_number}.png"
                )
                pix.save(out)
                return out
        except Exception:  # noqa: BLE001
            return None

    if ext == ".epub":
        try:
            book = epub.read_epub(file_path)
            images = []
            for item in book.get_items():
                name = str(item.get_name() or "")
                if not name.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")):
                    continue
                content = item.get_content()
                if content:
                    images.append((name, content))
            if not images:
                return None
            name, content = next(
                (pair for pair in images if "cover" in pair[0].lower()),
                images[0],
            )
            suffix = os.path.splitext(name)[1].lower() or ".jpg"
            out = os.path.join(output_dir, f"{safe}_cover{suffix}")
            with open(out, "wb") as handle:
                handle.write(content)
            return out
        except Exception:  # noqa: BLE001
            return None

    if ext == ".docx":
        try:
            document = docx.Document(file_path)
            for rel in document.part.rels.values():
                if "image" not in str(rel.reltype or "").lower():
                    continue
                part = rel.target_part
                suffix = os.path.splitext(str(part.partname))[1].lower() or ".png"
                out = os.path.join(output_dir, f"{safe}_cover{suffix}")
                with open(out, "wb") as handle:
                    handle.write(part.blob)
                return out
        except Exception:  # noqa: BLE001
            return None

    return None


_HYPHEN_ENDINGS = ("-", "\u2010", "\u2011", "\u2012", "\u2013")


def clean_pdf_page_text(raw_text: str) -> str:
    """Join PDF line-wrap artifacts into smooth paragraphs.

    Hyphenated words split across lines are re-joined without the hyphen, and
    consecutive non-empty lines are joined with a single space. Blank lines are
    preserved as paragraph breaks.
    """
    if not raw_text:
        return ""
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    paragraphs: List[str] = []
    current = ""

    for raw_line in normalized.split("\n"):
        line = re.sub(r"[ \t]+", " ", raw_line).strip()
        if not line:
            if current:
                paragraphs.append(current)
                current = ""
            continue

        # Drop boilerplate copyright/footnote noise before joining lines while
        # keeping ordinary prose that merely starts with one of these words.
        if re.match(
            r"^(?:©|copyright\s*(?:©\s*)?\d{4}\b|all rights reserved\.?\s*$|\*\s*\d+\b)",
            line,
            re.IGNORECASE,
        ):
            continue
        if not current:
            current = line
            continue

        if current.endswith(_HYPHEN_ENDINGS) and line:
            if line[0].islower():
                current = current[:-1] + line
            else:
                current = current + line
        else:
            current = current + " " + line

    if current:
        paragraphs.append(current)

    cleaned = "\n\n".join(p for p in paragraphs if p.strip())
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()


def count_book_pages(file_path: str) -> int:
    """Return the number of logical pages in a book file."""
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".pdf":
        with fitz.open(file_path) as doc:
            return int(doc.page_count)
    if ext == ".epub":
        try:
            book = epub.read_epub(file_path)
            return max(
                1,
                sum(
                    1
                    for item in book.get_items()
                    if item.get_type() == 9
                ),
            )
        except Exception:  # noqa: BLE001
            return 1
    if ext in (".docx", ".txt"):
        return 1
    raise ValueError(f"Unsupported file type: {ext}")


def _extract_pdf_page_blocks(
    file_path: str,
    start_page: Optional[int] = None,
    end_page: Optional[int] = None,
) -> List[dict]:
    source = os.path.basename(file_path)
    with fitz.open(file_path) as doc:
        total_pages = int(doc.page_count)
        if total_pages <= 0:
            return []
        try:
            start = int(start_page) if start_page not in (None, "") else 1
        except (TypeError, ValueError):
            start = 1
        try:
            end = int(end_page) if end_page not in (None, "") else total_pages
        except (TypeError, ValueError):
            end = total_pages
        start = min(max(start, 1), total_pages)
        end = min(max(end, 1), total_pages)
        if end < start:
            raise ValueError(
                f"end_page ({end}) must be greater than or equal to start_page ({start})"
            )

        @lru_cache(maxsize=4)
        def raw_lines(number: int) -> List[str]:
            return doc.load_page(number - 1).get_text("text").strip().splitlines()

        def page_text(number: int) -> str:
            lines = raw_lines(number)
            if len(lines) < 3:
                return clean_pdf_page_text("\n".join(lines))
            neighbors = [raw_lines(other) for other in (number - 1, number + 1)
                         if 1 <= other <= total_pages]
            drop = {
                index for index, line in enumerate(lines)
                if re.fullmatch(rf"(?:page\s*)?{number}", line.strip(), re.IGNORECASE)
            }
            for index in (0, -1):
                edge = lines[index].strip()
                if edge and len(edge.split()) <= 12 and not edge.endswith((".", "!", "?")):
                    if any(len(other) >= 3 and other[index].strip() == edge for other in neighbors):
                        drop.add(index % len(lines))
            return clean_pdf_page_text("\n".join(line for index, line in enumerate(lines) if index not in drop))

        blocks: List[dict] = []
        previous_text = page_text(start - 1) if start > 1 else ""
        for page_number in range(start, end + 1):
            text = page_text(page_number)
            tail = " ".join(_split_sentences(previous_text)[-2:])[-600:]
            blocks.append(
                {
                    "id": page_number,
                    "line_id": f"P{page_number:04d}",
                    "page_number": page_number,
                    "image_path": source,
                    "original_text": text,
                    "prev_tail": tail,
                    "tamil_text": "",
                    "speaker": "Narrator",
                }
            )
            previous_text = text
        return blocks


def extract_book_blocks(
    file_path: str,
    granularity: str = "page",
    start_page: Optional[int] = None,
    end_page: Optional[int] = None,
) -> List[dict]:
    """Extract structured dialogue blocks from a book file.

    Args:
        file_path: Path to a ``.pdf``, ``.epub``, ``.docx`` or ``.txt`` file.
        granularity: ``"page"`` (default) makes each PDF page one script block
            with ``page_number`` and ``line_id`` like ``"P0001"``. Any other
            value falls back to the sentence-chunk extractor.
        start_page: Optional 1-based first PDF page (inclusive).
        end_page: Optional 1-based last PDF page (inclusive).

    Returns:
        A list of blocks ``[{"id", "image_path", "original_text", "speaker"}]``.
    """
    ext = os.path.splitext(file_path)[1].lower()
    if ext not in (".pdf", ".epub", ".docx", ".txt"):
        raise ValueError(f"Unsupported file type: {ext}")

    if ext == ".pdf" and str(granularity or "page").lower() == "page":
        return _extract_pdf_page_blocks(file_path, start_page, end_page)

    if ext == ".pdf":
        chapters = _extract_pdf_chapters(file_path)
    elif ext == ".epub":
        chapters = _extract_epub_chapters(file_path)
    elif ext == ".docx":
        chapters = _extract_docx_chapters(file_path)
    else:
        chapters = _extract_txt_chapters(file_path)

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
