"""Read a local reference PDF and check that it is the cited work."""

from __future__ import annotations

import re
from pathlib import Path


STOP = {
    "a", "an", "the", "of", "for", "and", "with", "on", "in", "to", "from",
    "by", "using", "via", "into", "over", "under", "its", "their", "this",
    "that", "based", "toward", "towards",
}


def content_words(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w for w in words if len(w) > 2 and w not in STOP]


def title_in_text(title: str, page: str) -> bool:
    """True when the bibliography title is present, not merely a shared word."""
    wanted = content_words(title)
    if not wanted:
        return False
    hay = set(content_words(page))
    # Also accept the raw page so short tokens like '3d' survive the length filter.
    raw = set(re.findall(r"[a-z0-9]+", page.lower()))
    hit = sum(1 for w in wanted if w in hay or w in raw)
    if len(wanted) == 1:
        return wanted[0] in raw and len(raw) < 400
    return hit / len(wanted) >= 0.8


def author_in_text(author: str, page: str) -> bool:
    if not author:
        return False
    surname = author.split(" and ")[0].split(",")[0].strip().split()[-1]
    surname = re.sub(r"[^A-Za-z]", "", surname)
    if len(surname) < 3:
        return False
    return surname.lower() in page.lower()


def pdf_pages(path: Path, limit: int = 2) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts = []
    for page in reader.pages[:limit]:
        parts.append(page.extract_text() or "")
    return "\n".join(parts)


def pdf_excerpt(path: Path, hint: str, pages: int = 4, chars: int = 3500) -> str:
    """First pages, plus any later page that shares words with the claim."""
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    first = []
    for page in reader.pages[:2]:
        first.append(page.extract_text() or "")
    hint_words = set(content_words(hint))
    extra = []
    if hint_words:
        for index, page in enumerate(reader.pages[2:pages], start=3):
            text = page.extract_text() or ""
            overlap = hint_words & set(content_words(text))
            if len(overlap) >= 3:
                extra.append(f"\n[page {index}]\n{text}")
                if sum(len(x) for x in extra) > chars:
                    break
    body = "\n".join(first) + "".join(extra)
    return body[:chars]
