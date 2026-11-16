"""Read a local reference PDF, check that it is the cited work, and find
the passages most likely to support a claim."""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path


STOP = {
    "a", "an", "the", "of", "for", "and", "with", "on", "in", "to", "from",
    "by", "using", "via", "into", "over", "under", "its", "their", "this",
    "that", "based", "toward", "towards", "are", "was", "were", "has", "have",
    "been", "can", "not", "but", "such", "these", "those", "which", "also",
    "than", "more", "most", "each", "both", "they", "them", "our", "cite",
}
MAX_PAGES = 120


def content_words(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w for w in words if len(w) > 2 and w not in STOP]


def squash(text: str) -> str:
    """Lowercase letters and digits only. Survives line breaks, hyphenation,
    ligatures, and accents, so a title split across lines still matches."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", text.lower())


def clean_title(title: str) -> str:
    """Drop bracketed notes such as "[software]" or "[Online]" from a bib title."""
    return " ".join(re.sub(r"\[[^\]]*\]", " ", title or "").split())


def _digitless(text: str) -> str:
    return re.sub(r"[0-9]", "", text)


def title_in_text(title: str, page: str) -> bool:
    """True when the bibliography title is present, not merely a shared word."""
    title = clean_title(title)
    wanted = content_words(title)
    if not wanted:
        return False
    whole = squash(title)
    if len(whole) >= 12 and whole in squash(page):
        return True
    hay = set(content_words(page))
    # Also accept the raw page so short tokens like '3d' survive the length filter.
    raw = set(re.findall(r"[a-z0-9]+", page.lower()))
    hit = sum(1 for w in wanted if w in hay or w in raw)
    if len(wanted) == 1:
        return wanted[0] in raw and len(raw) < 400
    return hit / len(wanted) >= 0.8


def first_surname(author: str) -> str:
    if not author:
        return ""
    first = author.split(" and ")[0].strip()
    surname = first.split(",")[0].strip() if "," in first else (first.split() or [""])[-1]
    return re.sub(r"[^A-Za-z]", "", unicodedata.normalize("NFKD", surname))


def author_in_text(author: str, page: str) -> bool:
    surname = first_surname(author)
    if len(surname) < 3:
        return False
    return surname.lower() in squash(page)


def title_strength(title: str, author: str, page: str, meta_title: str = "", squashed: str | None = None) -> float:
    """How strongly the opening pages show that this PDF is the cited work.

    2 or more: the whole title appears (squashed) in the opening pages or in
    the PDF metadata. 1: most title words appear and so does the first
    author's surname. 0: not shown.
    """
    title = clean_title(title)
    whole = squash(title)
    if not whole:
        return 0.0
    hay = squashed if squashed is not None else squash(page)
    surname = first_surname(author).lower()
    has_author = len(surname) >= 3 and surname in hay
    bonus = 0.5 if has_author else 0.0
    # A title of one or two words ("Blender", "Unreal Engine") is usually a
    # product name that other papers mention. It must sit at the very top of
    # page 1 and the first author must appear too.
    long_title = len(content_words(title)) >= 3 and len(whole) >= 15
    if meta_title and long_title and squash(meta_title) == whole:
        return 2.5 + bonus
    position = hay.find(whole)
    if position >= 0:
        if long_title:
            return 2.0 + bonus + (0.25 if position < 1500 else 0.0)
        if has_author and position < 400:
            return 1.5
        return 0.0
    # Line-numbered preprints put margin digits inside the title
    # ("2Pavement Crack ... 3and Unsupervised"). Compare without digits.
    if long_title and not re.search(r"[0-9]", whole) and len(whole) >= 20:
        position = _digitless(hay).find(whole)
        if position >= 0:
            return 1.75 + bonus + (0.25 if position < 1500 else 0.0)
    # Most title words, found inside the squashed page so glued tokens
    # still count, plus the first author.
    wanted = [w for w in content_words(title) if len(w) >= 4]
    if len(wanted) >= 3 and has_author:
        if sum(w in hay for w in wanted) / len(wanted) >= 0.85:
            return 1.0
    return 0.0


_PAGE_CACHE: dict[str, list[str]] = {}
_DISK = {"enabled": True, "dir": None}


def configure_cache(enabled: bool = True, directory: Path | None = None) -> None:
    """Extracted page text is cached on disk, keyed by path, size, and mtime."""
    _DISK["enabled"] = enabled
    _DISK["dir"] = directory


def _cache_key(path: Path) -> str:
    import hashlib

    try:
        import pypdf

        version = pypdf.__version__
    except Exception:
        version = "?"
    stat = path.stat()
    raw = f"{path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}|{MAX_PAGES}|{version}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _disk_path(key: str) -> Path:
    from claimcite.fetch import default_cache_dir

    base = _DISK["dir"] or default_cache_dir()
    return Path(base) / "pdftext" / key[:2] / f"{key}.json"


def _load(key: str) -> list[str] | None:
    if key in _PAGE_CACHE:
        return _PAGE_CACHE[key]
    if not _DISK["enabled"]:
        return None
    import json

    try:
        texts = json.loads(_disk_path(key).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(texts, list):
        _PAGE_CACHE[key] = texts
        return texts
    return None


def _store(key: str, texts: list[str]) -> None:
    _PAGE_CACHE[key] = texts
    if not _DISK["enabled"]:
        return
    import json

    path = _disk_path(key)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(texts), encoding="utf-8")
    except OSError:
        pass


def _extract(path_str: str, limit: int | None = None) -> list[str]:
    import logging

    from pypdf import PdfReader

    logging.getLogger("pypdf").setLevel(logging.ERROR)
    reader = PdfReader(path_str)
    total = min(len(reader.pages), MAX_PAGES)
    stop = total if limit is None else min(total, limit)
    texts = []
    for page in reader.pages[:stop]:
        try:
            texts.append(page.extract_text() or "")
        except Exception:
            texts.append("")
    return texts


def page_texts(path: Path, limit: int | None = None) -> list[str]:
    """Text of each page (up to MAX_PAGES). A full read is cached in memory
    and on disk, so a PDF cited many times, or on a rerun, is read once."""
    key = _cache_key(path)
    texts = _load(key)
    if texts is not None:
        return texts[:limit] if limit else texts
    texts = _extract(str(path), limit)
    if limit is None or len(texts) < limit:
        _store(key, texts)
    return texts


def prefetch(paths: list[Path], workers: int | None = None) -> None:
    """Read every PDF in full, in parallel, so later lookups hit the cache."""
    import os

    todo = []
    for path in dict.fromkeys(paths):
        key = _cache_key(path)
        if _load(key) is None:
            todo.append((path, key))
    if not todo:
        return
    workers = workers or min(8, os.cpu_count() or 1)
    if len(todo) < 3 or workers < 2:
        for path, key in todo:
            try:
                _store(key, _extract(str(path)))
            except Exception:
                pass
        return
    from concurrent.futures import ProcessPoolExecutor

    try:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_extract, str(path)): key for path, key in todo}
            for future, key in futures.items():
                try:
                    _store(key, future.result())
                except Exception:
                    pass
    except Exception:
        for path, key in todo:
            if _load(key) is None:
                try:
                    _store(key, _extract(str(path)))
                except Exception:
                    pass


def pdf_pages(path: Path, limit: int = 2) -> str:
    return "\n".join(page_texts(path, limit=limit))


def pdf_meta_title(path: Path) -> str:
    try:
        from pypdf import PdfReader

        meta = PdfReader(str(path)).metadata
        return (meta.title or "") if meta else ""
    except Exception:
        return ""


# Passage retrieval -------------------------------------------------------

_REFS_HEADING = re.compile(
    r"(?m)^\s*(?:\d+\.?\s*)?(?:References|REFERENCES|Bibliography|BIBLIOGRAPHY|Literature Cited|Works Cited)\s*$"
)
_APPENDIX_HEADING = re.compile(
    r"(?m)^\s*(?:Appendix|APPENDIX|Appendices|APPENDICES|Supplementary Material|Supplementary material|SUPPLEMENTARY MATERIAL)\b"
)


def _clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"(\w)-\s*\n\s*([a-z])", r"\1\2", text)
    return " ".join(text.split())


def _drop_reference_list(pages: list[str]) -> list[str]:
    """Blank the reference list so its titles do not outrank the body.

    The list starts at the last References heading in the back part of the
    document and runs to an Appendix heading, or to the end.
    """
    if not pages:
        return pages
    start_page = max(1, int(len(pages) * 0.3)) if len(pages) > 2 else 0
    found = None
    for index in range(len(pages) - 1, start_page - 1, -1):
        matches = list(_REFS_HEADING.finditer(pages[index]))
        if matches:
            found = (index, matches[-1].start())
            break
    if found is None:
        return pages
    out = list(pages)
    index, offset = found
    rest = out[index][offset:]
    appendix = _APPENDIX_HEADING.search(rest)
    if appendix:
        out[index] = out[index][:offset] + rest[appendix.start():]
        return out
    out[index] = out[index][:offset]
    for later in range(index + 1, len(out)):
        appendix = _APPENDIX_HEADING.search(out[later])
        if appendix:
            out[later] = out[later][appendix.start():]
            break
        out[later] = ""
    return out


def stem(word: str) -> str:
    for suffix, repl in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("ly", ""), ("s", "")):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)] + repl
    return word


@dataclass
class Passage:
    page: int
    text: str
    score: float
    terms: list[str]

    def as_dict(self) -> dict:
        return {"page": self.page, "text": self.text, "score": round(self.score, 2), "terms": self.terms}


def _windows(pages: list[str], size: int = 3, stride: int = 2, max_chars: int = 900):
    for number, raw in enumerate(pages, start=1):
        text = _clean(raw)
        if not text:
            continue
        sentences = [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\[])", text) if s]
        for index in range(0, max(1, len(sentences) - size + stride), stride):
            chunk = " ".join(sentences[index : index + size])
            if len(chunk) > max_chars:
                chunk = chunk[:max_chars].rsplit(" ", 1)[0] + " ..."
            if len(chunk) >= 40:
                yield number, index, chunk


def _document_windows(pages: list[str]) -> list[tuple]:
    windows = []
    for page, index, chunk in _windows(_drop_reference_list(pages)):
        tokens = [stem(w) for w in content_words(chunk)]
        windows.append((page, index, chunk, tokens))
    return windows


_WINDOW_CACHE: dict[int, tuple[list[str], list[tuple]]] = {}


def rank_passages(pages: list[str], query: str, top: int = 3) -> list[Passage]:
    """Score sentence windows across the whole document with BM25.

    Returns the best few, non-overlapping, each with its page number.
    """
    terms = {stem(w) for w in content_words(query)}
    if not terms or top <= 0:
        return []
    cached = _WINDOW_CACHE.get(id(pages))
    if cached is not None and cached[0] is pages:
        windows = cached[1]
    else:
        windows = _document_windows(pages)
        _WINDOW_CACHE[id(pages)] = (pages, windows)
    if not windows:
        return []
    count = len(windows)
    avg = sum(len(w[3]) for w in windows) / count or 1.0
    df = {t: sum(1 for w in windows if t in w[3]) for t in terms}
    scored = []
    for page, index, chunk, tokens in windows:
        score = 0.0
        hits = []
        for term in terms:
            tf = tokens.count(term)
            if not tf:
                continue
            hits.append(term)
            idf = math.log(1 + (count - df[term] + 0.5) / (df[term] + 0.5))
            score += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * len(tokens) / avg))
        if len(hits) >= 2:
            scored.append(Passage(page, chunk, score, sorted(hits)))
            scored[-1]._index = index  # type: ignore[attr-defined]
    scored.sort(key=lambda p: -p.score)
    chosen: list[Passage] = []
    for passage in scored:
        if any(p.page == passage.page and abs(p._index - passage._index) < 3 for p in chosen):  # type: ignore[attr-defined]
            continue
        chosen.append(passage)
        if len(chosen) == top:
            break
    return chosen


def pdf_evidence(path: Path, claim: str, top: int = 3, opening_chars: int = 1000) -> tuple[str, list[Passage]]:
    """The opening of page 1 and the best passages for the claim."""
    pages = page_texts(path)
    opening = _clean(pages[0])[:opening_chars] if pages else ""
    return opening, rank_passages(pages, claim, top=top)


def pdf_excerpt(path: Path, hint: str, top: int = 3) -> str:
    opening, passages = pdf_evidence(path, hint, top=top)
    parts = [f"[page 1, opening]\n{opening}"]
    for passage in passages:
        parts.append(f"[page {passage.page}]\n{passage.text}")
    return "\n\n".join(parts)
