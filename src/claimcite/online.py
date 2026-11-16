"""Look up a reference on Crossref, then OpenAlex.

A hit counts only when its title agrees with the bibliography title.
The first search result is not accepted on its own. SciSpace is not
used: it has no open API for this check.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

from claimcite.bib import BibEntry
from claimcite.formatcheck import _doi
from claimcite.pdftext import content_words

UA = "ClaimCite/0.1 (bibliography check; mailto:claimcite@localhost)"
TITLE_MIN = 0.75


@dataclass
class Record:
    found: bool = False
    source: str = ""
    title: str = ""
    year: str = ""
    doi: str = ""
    venue: str = ""
    authors: str = ""
    abstract: str = ""
    open_url: str = ""
    score: float = 0.0
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "found": self.found,
            "source": self.source,
            "title": self.title,
            "year": self.year,
            "doi": self.doi,
            "venue": self.venue,
            "authors": self.authors,
            "abstract": self.abstract,
            "open_url": self.open_url,
            "score": round(self.score, 3),
            "notes": self.notes,
        }


def title_score(query: str, candidate: str) -> float:
    wanted = [word for word in content_words(query) if len(word) > 3]
    if not wanted:
        wanted = content_words(query)
    if not wanted or not candidate:
        return 0.0
    hay = set(content_words(candidate))
    score = sum(word in hay for word in wanted) / len(wanted)
    if len(wanted) < 3 and len(content_words(candidate)) > len(wanted) + 4:
        return 0.0
    return score


def choose(query: str, candidates: list[tuple[str, dict]]) -> tuple[dict | None, float]:
    best = None
    best_score = 0.0
    for title, item in candidates:
        score = title_score(query, title)
        if score > best_score:
            best, best_score = item, score
    if best is None or best_score < TITLE_MIN:
        return None, best_score
    return best, best_score


def _get_json(url: str, opener, timeout: int) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with opener(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8", errors="replace"))


def _year_note(bib_year: str, found_year: str) -> str:
    if not bib_year or not found_year or bib_year == found_year:
        return ""
    if bib_year.isdigit() and found_year.isdigit() and abs(int(bib_year) - int(found_year)) == 1:
        return f"year differs by one (bib {bib_year}, record {found_year})"
    return f"year mismatch (bib {bib_year}, record {found_year})"


def _uninvert(index: dict | None) -> str:
    if not index:
        return ""
    pairs = []
    for word, positions in index.items():
        for position in positions:
            pairs.append((position, word))
    pairs.sort()
    return " ".join(word for _, word in pairs)[:1500]


def _from_crossref_item(item: dict, score: float, bib_year: str) -> Record:
    published = item.get("published-print") or item.get("published-online") or item.get("issued") or {}
    parts = (published.get("date-parts") or [[""]])[0]
    year = str(parts[0]) if parts else ""
    authors = item.get("author") or []
    names = ", ".join(
        " ".join(part for part in (person.get("given", ""), person.get("family", "")) if part)
        for person in authors[:6]
    )
    record = Record(
        found=True,
        source="Crossref",
        title=(item.get("title") or [""])[0],
        year=year,
        doi=item.get("DOI", ""),
        venue=(item.get("container-title") or [""])[0],
        authors=names,
        abstract=_strip_tags(item.get("abstract") or "")[:1500],
        open_url=item.get("URL", ""),
        score=score,
    )
    note = _year_note(bib_year, year)
    if note:
        record.notes.append(note)
    return record


def _strip_tags(text: str) -> str:
    return " ".join(text.replace("<jats:p>", " ").replace("</jats:p>", " ").split())


def _from_openalex(item: dict, score: float, bib_year: str) -> Record:
    authorships = item.get("authorships") or []
    names = ", ".join(
        ((person.get("author") or {}).get("display_name") or "")
        for person in authorships[:6]
    )
    location = item.get("primary_location") or {}
    source = (location.get("source") or {}).get("display_name") or ""
    access = item.get("open_access") or {}
    record = Record(
        found=True,
        source="OpenAlex",
        title=item.get("display_name") or "",
        year=str(item.get("publication_year") or ""),
        doi=(item.get("doi") or "").replace("https://doi.org/", ""),
        venue=source,
        authors=names,
        abstract=_uninvert(item.get("abstract_inverted_index")),
        open_url=access.get("oa_url") or "",
        score=score,
    )
    note = _year_note(bib_year, record.year)
    if note:
        record.notes.append(note)
    return record


def lookup_entry(entry: BibEntry, opener=urllib.request.urlopen, timeout: int = 20) -> Record:
    """Find the bibliography entry online. A different title is not a match."""
    title = entry.get("title")
    bib_year = entry.get("year")
    doi = _doi(entry.get("doi"))
    if doi:
        url = "https://api.crossref.org/works/" + urllib.parse.quote(doi)
        try:
            payload = _get_json(url, opener, timeout)
        except Exception as exc:
            payload = None
            doi_error = str(exc)
        else:
            doi_error = ""
        if payload and payload.get("message"):
            item = payload["message"]
            found_title = (item.get("title") or [""])[0]
            score = title_score(title, found_title) if title else 1.0
            if not title or score >= 0.5:
                record = _from_crossref_item(item, score, bib_year)
                if title and score < TITLE_MIN:
                    record.notes.append("DOI resolves, but the title only partly agrees")
                return record
            return Record(
                source="Crossref",
                title=found_title,
                doi=item.get("DOI", ""),
                score=score,
                notes=["DOI resolves to a different paper"],
            )
        if doi_error:
            fallback = Record(source="Crossref", notes=[f"DOI lookup failed: {doi_error}"])
        else:
            fallback = Record(source="Crossref", notes=["DOI not found"])
    else:
        fallback = Record()
    if not title:
        if not fallback.notes:
            fallback.notes.append("no title to search")
        return fallback
    query = urllib.parse.quote(title)
    try:
        data = _get_json(
            f"https://api.crossref.org/works?query.bibliographic={query}&rows=5",
            opener,
            timeout,
        )
        items = (data.get("message") or {}).get("items") or []
        chosen, score = choose(title, [((item.get("title") or [""])[0], item) for item in items])
        if chosen:
            return _from_crossref_item(chosen, score, bib_year)
    except Exception as exc:
        fallback.notes.append(f"Crossref search failed: {exc}")
    try:
        data = _get_json(
            "https://api.openalex.org/works?search=" + query + "&per-page=5",
            opener,
            timeout,
        )
        items = data.get("results") or []
        chosen, score = choose(title, [(item.get("display_name") or "", item) for item in items])
        if chosen:
            return _from_openalex(chosen, score, bib_year)
        fallback.notes.append("no title match on Crossref or OpenAlex")
        fallback.score = score
    except Exception as exc:
        fallback.notes.append(f"OpenAlex search failed: {exc}")
    return fallback
