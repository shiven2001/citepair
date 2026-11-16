"""Match each cited reference to a PDF in the folder.

The order is: a file named after the bib key, then a PDF whose opening pages
carry the reference's title, then a file named after the printed number.
Numbers shift when a citation is added or removed, so a numbered file is
used only when its first page shows it is the cited work.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from claimcite.bib import BibEntry
from claimcite.pdftext import author_in_text, page_texts, pdf_meta_title, squash, title_strength


@dataclass
class IndexedPdf:
    path: Path
    opening: str = ""
    meta_title: str = ""
    error: str = ""
    squashed: str = ""

    @property
    def readable(self) -> bool:
        return not self.error and len(self.opening.strip()) > 40


@dataclass
class PdfMatch:
    path: Path | None = None
    status: str = "no_pdf"  # matches, wrong_pdf, no_pdf, unreadable
    how: str = ""  # bibkey, title, number
    notes: list[str] = field(default_factory=list)


def index_pdfs(pdf_dir: Path | None) -> list[IndexedPdf]:
    if pdf_dir is None or not pdf_dir.is_dir():
        return []
    items = []
    for path in sorted(pdf_dir.rglob("*")):
        if path.suffix.lower() != ".pdf" or any(part.startswith(".") for part in path.relative_to(pdf_dir).parts):
            continue
        item = IndexedPdf(path)
        try:
            item.opening = "\n".join(page_texts(path, limit=2))
            item.meta_title = pdf_meta_title(path)
            item.squashed = squash(item.opening)
        except Exception as exc:
            item.error = str(exc) or exc.__class__.__name__
        items.append(item)
    return items


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).lower()


def _strength(entry: BibEntry | None, item: IndexedPdf) -> float:
    if entry is None or not item.readable:
        return 0.0
    return title_strength(entry.get("title"), entry.get("author"), item.opening, item.meta_title, item.squashed)


def _confirms(entry: BibEntry | None, item: IndexedPdf) -> bool:
    """For a file named after the bib key: the title, or the first author."""
    if entry is None or not item.readable:
        return False
    return _strength(entry, item) > 0 or author_in_text(entry.get("author"), item.opening[:3000])


def match_all(
    keys: list[str],
    entries: dict[str, BibEntry],
    labels: dict[str, str],
    pdfs: list[IndexedPdf],
) -> tuple[dict[str, PdfMatch], list[IndexedPdf]]:
    """Return a match for every key, and the PDFs no key used."""
    by_stem: dict[str, IndexedPdf] = {}
    for item in pdfs:
        by_stem.setdefault(_safe(item.path.stem), item)
    results: dict[str, PdfMatch] = {}
    pending: list[str] = []

    # 1. A file named after the bib key.
    for key in keys:
        entry = entries.get(key)
        item = by_stem.get(_safe(key))
        if item is None:
            pending.append(key)
            continue
        if not item.readable:
            results[key] = PdfMatch(item.path, "unreadable", "bibkey",
                                    [item.error or "no text layer (scanned?); run OCR first"])
        elif entry is None or _confirms(entry, item):
            results[key] = PdfMatch(item.path, "matches", "bibkey")
        else:
            pending.append(key)
            results[key] = PdfMatch(item.path, "wrong_pdf", "bibkey",
                                    [f"{item.path.name} does not show this title or first author"])

    # 2. A PDF whose opening pages carry the title. Strongest pairs first.
    #    A whole-title match may serve two keys (a duplicated bib entry);
    #    a weaker match only takes a PDF nobody has claimed.
    pairs = []
    for key in pending:
        entry = entries.get(key)
        for item in pdfs:
            strength = _strength(entry, item)
            if strength > 0:
                pairs.append((strength, key, item))
    pairs.sort(key=lambda p: (-p[0], p[1], str(p[2].path)))
    claimed: set[Path] = {m.path for m in results.values() if m.status == "matches" and m.path}
    found: dict[str, PdfMatch] = {}
    for strength, key, item in pairs:
        if key in found:
            continue
        if strength < 2 and item.path in claimed:
            continue
        notes = list(results[key].notes) if key in results else []
        found[key] = PdfMatch(item.path, "matches", "title", notes)
        claimed.add(item.path)
    results.update(found)

    # 3. A file named after the printed label, checked against its first page.
    for key in pending:
        if key in found:
            continue
        label = labels.get(key, "")
        item = by_stem.get(_safe(label)) if label else None
        if item is None:
            results.setdefault(key, PdfMatch())
            continue
        entry = entries.get(key)
        if not item.readable:
            results[key] = PdfMatch(item.path, "unreadable", "number",
                                    [item.error or "no text layer (scanned?); run OCR first"])
        elif _strength(entry, item) > 0:
            results[key] = PdfMatch(item.path, "matches", "number")
            claimed.add(item.path)
        elif key not in results:
            results[key] = PdfMatch(item.path, "wrong_pdf", "number", [
                f"{item.path.name} is a different work, and no PDF in the folder has this title"
            ])
    used = {m.path for m in results.values() if m.status in ("matches", "unreadable") and m.path}
    unused = [item for item in pdfs if item.path not in used]
    return results, unused
