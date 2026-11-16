"""Look up a reference online and check whether it has been retracted.

The order is: the DOI on Crossref (then OpenAlex, for DataCite DOIs such as
Zenodo), the arXiv identifier on arXiv, then a title search on Crossref,
OpenAlex, Semantic Scholar, and arXiv. A hit counts only when its title
agrees with the bibliography title; the first search result is not accepted
on its own. SciSpace is not used: it has no open API for this check.

Retractions come from Crossref's ``updated-by`` field (which carries the
Retraction Watch data) and OpenAlex's ``is_retracted``.
"""

from __future__ import annotations

import re
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from claimcite.bib import BibEntry, arxiv_id
from claimcite.fetch import Fetcher
from claimcite.formatcheck import _doi
from claimcite.pdftext import clean_title, content_words, squash

TITLE_MIN = 0.75
NOTICE_TYPES = {
    "retraction": "retracted",
    "withdrawal": "withdrawn",
    "removal": "removed",
    "expression_of_concern": "expression of concern",
}
ATOM = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


@dataclass
class Record:
    found: bool = False
    source: str = ""
    title: str = ""
    year: str = ""
    doi: str = ""
    arxiv: str = ""
    venue: str = ""
    authors: str = ""
    abstract: str = ""
    open_url: str = ""
    score: float = 0.0
    mismatch: bool = False
    notices: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def retracted(self) -> bool:
        return any(n["type"] in ("retracted", "withdrawn", "removed") for n in self.notices)

    def as_dict(self) -> dict:
        return {
            "found": self.found,
            "source": self.source,
            "title": self.title,
            "year": self.year,
            "doi": self.doi,
            "arxiv": self.arxiv,
            "venue": self.venue,
            "authors": self.authors,
            "abstract": self.abstract,
            "open_url": self.open_url,
            "score": round(self.score, 3),
            "mismatch": self.mismatch,
            "retracted": self.retracted,
            "notices": self.notices,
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


def _agrees(query: str, found: str) -> tuple[bool, float]:
    """For a DOI or arXiv id lookup: does the record's title agree with the bib?

    A full match agrees. A partial one agrees only when at least three title
    words are shared, so one common word ("buildings") is not enough.
    """
    if not query:
        return True, 1.0
    score = title_score(query, found)
    if score >= TITLE_MIN:
        return True, score
    hay = set(content_words(found))
    shared = sum(w in hay for w in content_words(query) if len(w) > 3)
    return score >= 0.5 and shared >= 3, score


def bib_surnames(author: str) -> list[str]:
    """Squashed surnames from a BibTeX author field."""
    names = []
    for person in re.split(r"\s+and\s+", author or ""):
        person = person.strip()
        if not person or person.lower() == "others":
            continue
        surname = person.split(",")[0] if "," in person else (person.split() or [""])[-1]
        surname = squash(surname)
        if len(surname) >= 2:
            names.append(surname)
    return names


def authors_agree(bib_author: str, record_names: list[str]) -> bool | None:
    """True when a surname is shared, False when not, None when either side has no names."""
    wanted = bib_surnames(bib_author)
    have = [squash(name) for name in record_names if name]
    if not wanted or not have:
        return None
    return any(surname in name for surname in wanted for name in have)


def _short_title(query: str) -> bool:
    return len(content_words(query)) < 3


def choose(query: str, candidates: list[tuple], bib_author: str = "") -> tuple[dict | None, float]:
    """Pick the search hit whose title agrees with the bib title.

    A candidate is (title, item) or (title, item, author names). When both
    sides have authors, a surname must be shared. A short title ("Isaac
    Sim", "Unreal Engine") names many works, so it also needs that shared
    surname; without author names on both sides it is not accepted.
    """
    best = None
    best_score = 0.0
    short = _short_title(query)
    for candidate in candidates:
        title, item = candidate[0], candidate[1]
        names = candidate[2] if len(candidate) > 2 else None
        score = title_score(query, title)
        if short and score > 0:
            # Every word of a short title, and few extra words in the hit.
            words = content_words(query)
            hay = content_words(title)
            if not all(w in hay for w in words) or len(hay) > len(words) + 2:
                score = min(score, TITLE_MIN - 0.01)
        if names is not None:
            agree = authors_agree(bib_author, names)
            if agree is False or (agree is None and short and bib_author):
                continue
        if score > best_score:
            best, best_score = item, score
    if best is None or best_score < TITLE_MIN:
        return None, best_score
    return best, best_score


def _year_note(bib_year: str, found_year: str) -> str:
    if not bib_year or not found_year or bib_year == found_year:
        return ""
    if bib_year.isdigit() and found_year.isdigit() and abs(int(bib_year) - int(found_year)) == 1:
        return f"year differs by one (bib {bib_year}, record {found_year})"
    return f"year mismatch (bib {bib_year}, record {found_year})"


def _with_year(record: Record, bib_year: str) -> Record:
    note = _year_note(bib_year, record.year)
    if note:
        record.notes.append(note)
    return record


def _uninvert(index: dict | None) -> str:
    if not index:
        return ""
    pairs = []
    for word, positions in index.items():
        for position in positions:
            pairs.append((position, word))
    pairs.sort()
    return " ".join(word for _, word in pairs)[:1500]


def _strip_tags(text: str) -> str:
    return " ".join(re.sub(r"</?jats:[^>]*>", " ", text).split())


def _date(parts) -> str:
    parts = (parts or {}).get("date-parts") or [[]]
    return "-".join(f"{p:02d}" if i else str(p) for i, p in enumerate(parts[0] if parts else []) if p)


def crossref_notices(item: dict) -> list[dict]:
    """Retraction, withdrawal, removal, or expression of concern on a Crossref work."""
    notices = []
    for update in item.get("updated-by") or []:
        kind = (update.get("type") or "").lower().replace("-", "_")
        if kind in NOTICE_TYPES:
            notices.append({
                "type": NOTICE_TYPES[kind],
                "notice_doi": update.get("DOI", ""),
                "date": _date(update.get("updated")),
                "source": update.get("source", ""),
            })
    title = (item.get("title") or [""])[0]
    if not notices and re.match(r"\s*(RETRACTED|WITHDRAWN)\b", title or ""):
        notices.append({"type": "retracted" if title.strip().upper().startswith("RETRACTED") else "withdrawn",
                        "notice_doi": "", "date": "", "source": "title"})
    return notices


def _from_crossref(item: dict, score: float, bib_year: str) -> Record:
    published = item.get("published-print") or item.get("published-online") or item.get("issued") or {}
    parts = (published.get("date-parts") or [[""]])[0]
    authors = item.get("author") or []
    record = Record(
        found=True,
        source="Crossref",
        title=(item.get("title") or [""])[0],
        year=str(parts[0]) if parts and parts[0] else "",
        doi=item.get("DOI", ""),
        venue=(item.get("container-title") or [""])[0],
        authors=", ".join(
            " ".join(part for part in (p.get("given", ""), p.get("family", "")) if part)
            for p in authors[:6]
        ),
        abstract=_strip_tags(item.get("abstract") or "")[:1500],
        open_url=item.get("URL", ""),
        score=score,
        notices=crossref_notices(item),
    )
    return _with_year(record, bib_year)


def _from_openalex(item: dict, score: float, bib_year: str) -> Record:
    location = item.get("primary_location") or {}
    record = Record(
        found=True,
        source="OpenAlex",
        title=item.get("display_name") or "",
        year=str(item.get("publication_year") or ""),
        doi=(item.get("doi") or "").replace("https://doi.org/", ""),
        venue=(location.get("source") or {}).get("display_name") or "",
        authors=", ".join(
            ((p.get("author") or {}).get("display_name") or "") for p in (item.get("authorships") or [])[:6]
        ),
        abstract=_uninvert(item.get("abstract_inverted_index")),
        open_url=(item.get("open_access") or {}).get("oa_url") or "",
        score=score,
    )
    if item.get("is_retracted"):
        record.notices.append({"type": "retracted", "notice_doi": "", "date": "", "source": "OpenAlex"})
    return _with_year(record, bib_year)


def _from_s2(item: dict, score: float, bib_year: str) -> Record:
    ids = item.get("externalIds") or {}
    record = Record(
        found=True,
        source="Semantic Scholar",
        title=item.get("title") or "",
        year=str(item.get("year") or ""),
        doi=ids.get("DOI") or "",
        arxiv=ids.get("ArXiv") or "",
        venue=item.get("venue") or "",
        authors=", ".join((a.get("name") or "") for a in (item.get("authors") or [])[:6]),
        abstract=(item.get("abstract") or "")[:1500],
        open_url=(item.get("openAccessPdf") or {}).get("url") or "",
        score=score,
    )
    return _with_year(record, bib_year)


def parse_arxiv_feed(xml_text: str) -> list[dict]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    items = []
    for entry in root.findall("a:entry", ATOM):
        ident = (entry.findtext("a:id", "", ATOM) or "").strip()
        if "/api/errors" in ident or not ident:
            continue
        pdf = ""
        for link in entry.findall("a:link", ATOM):
            if link.get("title") == "pdf":
                pdf = link.get("href", "")
        items.append({
            "id": re.sub(r"v\d+$", "", ident.rsplit("/abs/", 1)[-1]),
            "title": " ".join((entry.findtext("a:title", "", ATOM) or "").split()),
            "year": (entry.findtext("a:published", "", ATOM) or "")[:4],
            "summary": " ".join((entry.findtext("a:summary", "", ATOM) or "").split())[:1500],
            "authors": [a.findtext("a:name", "", ATOM) for a in entry.findall("a:author", ATOM)],
            "doi": entry.findtext("arxiv:doi", "", ATOM) or "",
            "venue": entry.findtext("arxiv:journal_ref", "", ATOM) or "",
            "comment": entry.findtext("arxiv:comment", "", ATOM) or "",
            "pdf": pdf,
        })
    return items


def _from_arxiv(item: dict, score: float, bib_year: str) -> Record:
    record = Record(
        found=True,
        source="arXiv",
        title=item["title"],
        year=item["year"],
        doi=item["doi"],
        arxiv=item["id"],
        venue=item["venue"] or "arXiv",
        authors=", ".join(item["authors"][:6]),
        abstract=item["summary"],
        open_url=item["pdf"] or f"https://arxiv.org/abs/{item['id']}",
        score=score,
    )
    if re.search(r"\b(?:paper|article|submission) (?:has been |is )?withdrawn\b", item.get("comment", ""), re.I):
        record.notices.append({"type": "withdrawn", "notice_doi": "", "date": "", "source": "arXiv comment"})
    if bib_year and item["year"] and bib_year != item["year"]:
        # arXiv gives the first-version date; a later venue year is normal.
        record.notes.append(f"arXiv first version {item['year']}, bib says {bib_year}")
    return record


# Lookups ------------------------------------------------------------------

def _crossref_doi(doi: str, title: str, bib_year: str, fetcher: Fetcher, notes: list[str]) -> Record | None:
    status, data, error = fetcher.json("https://api.crossref.org/works/" + urllib.parse.quote(doi))
    if data and data.get("message"):
        item = data["message"]
        found_title = (item.get("title") or [""])[0]
        agrees, score = _agrees(title, found_title)
        if agrees:
            record = _from_crossref(item, score, bib_year)
            if title and score < TITLE_MIN:
                record.notes.append("DOI resolves, but the title only partly agrees")
            return record
        return Record(source="Crossref", title=found_title, doi=item.get("DOI", ""), score=score,
                      mismatch=True, notes=["DOI resolves to a different paper"])
    notes.append("DOI not found on Crossref" if status == 404 else f"Crossref DOI lookup failed: {error}")
    return None


def _openalex_doi(doi: str, title: str, bib_year: str, fetcher: Fetcher, notes: list[str]) -> Record | None:
    status, data, error = fetcher.json("https://api.openalex.org/works/doi:" + urllib.parse.quote(doi))
    if data and data.get("display_name"):
        agrees, score = _agrees(title, data["display_name"])
        if agrees:
            return _from_openalex(data, score, bib_year)
        return Record(source="OpenAlex", title=data["display_name"], doi=doi, score=score,
                      mismatch=True, notes=["DOI resolves to a different paper"])
    if status != 404:
        notes.append(f"OpenAlex DOI lookup failed: {error}")
    return None


def _arxiv_by_id(ident: str, title: str, bib_year: str, fetcher: Fetcher, notes: list[str]) -> Record | None:
    status, body = fetcher.get(
        "https://export.arxiv.org/api/query?id_list=" + urllib.parse.quote(ident), accept="application/atom+xml"
    )
    if status != 200:
        notes.append(f"arXiv lookup failed: {body or status}")
        return None
    items = parse_arxiv_feed(body)
    if not items:
        notes.append(f"arXiv has no paper {ident}")
        return None
    item = items[0]
    agrees, score = _agrees(title, item["title"])
    if agrees:
        return _from_arxiv(item, score, bib_year)
    return Record(source="arXiv", title=item["title"], arxiv=item["id"], score=score, mismatch=True,
                  notes=[f"arXiv {ident} is a different paper"])


def _search_crossref(title, bib_year, fetcher, notes, author=""):
    q = urllib.parse.quote(title)
    _, data, error = fetcher.json(f"https://api.crossref.org/works?query.bibliographic={q}&rows=5")
    if data is None:
        notes.append(f"Crossref search failed: {error}")
        return None
    items = (data.get("message") or {}).get("items") or []
    chosen, score = choose(title, [(
        (i.get("title") or [""])[0], i,
        # Organisation authors ("D01 Committee") have no surname to compare.
        [" ".join(filter(None, (p.get("given", ""), p.get("family", "")))) for p in i.get("author") or []
         if p.get("family")],
    ) for i in items], author)
    return _from_crossref(chosen, score, bib_year) if chosen else None


def _search_openalex(title, bib_year, fetcher, notes, author=""):
    q = urllib.parse.quote(title)
    _, data, error = fetcher.json(f"https://api.openalex.org/works?search={q}&per-page=5")
    if data is None:
        notes.append(f"OpenAlex search failed: {error}")
        return None
    items = data.get("results") or []
    chosen, score = choose(title, [(
        i.get("display_name") or "", i,
        [((p.get("author") or {}).get("display_name") or "") for p in i.get("authorships") or []],
    ) for i in items], author)
    return _from_openalex(chosen, score, bib_year) if chosen else None


def _search_s2(title, bib_year, fetcher, notes, author=""):
    q = urllib.parse.quote(title)
    fields = "title,year,externalIds,venue,authors,abstract,openAccessPdf"
    status, data, error = fetcher.json(
        f"https://api.semanticscholar.org/graph/v1/paper/search?query={q}&limit=5&fields={fields}"
    )
    if data is None:
        hint = "; set SEMANTIC_SCHOLAR_API_KEY" if status == 429 and not fetcher.s2_key else ""
        notes.append(f"Semantic Scholar search failed: {error}{hint}")
        return None
    items = data.get("data") or []
    chosen, score = choose(title, [(
        i.get("title") or "", i, [(a.get("name") or "") for a in i.get("authors") or []],
    ) for i in items], author)
    return _from_s2(chosen, score, bib_year) if chosen else None


def _search_arxiv(title, bib_year, fetcher, notes, author=""):
    words = [w for w in content_words(title) if len(w) > 3][:8] or content_words(title)[:8]
    if not words:
        return None
    query = urllib.parse.quote(" AND ".join(f"ti:{w}" for w in words))
    status, body = fetcher.get(
        f"https://export.arxiv.org/api/query?search_query={query}&max_results=5", accept="application/atom+xml"
    )
    if status != 200:
        notes.append(f"arXiv search failed: {body or status}")
        return None
    items = parse_arxiv_feed(body)
    chosen, score = choose(title, [(i["title"], i, i["authors"]) for i in items], author)
    return _from_arxiv(chosen, score, bib_year) if chosen else None


SEARCHES = (_search_crossref, _search_openalex, _search_s2, _search_arxiv)


def _check_retraction(record: Record, fetcher: Fetcher) -> None:
    """A work found outside Crossref still has its notices checked there."""
    if record.source == "Crossref" or not record.doi or record.doi.lower().startswith("10.48550/"):
        return
    _, data, _ = fetcher.json("https://api.crossref.org/works/" + urllib.parse.quote(record.doi))
    if data and data.get("message"):
        seen = {n["type"] for n in record.notices}
        for notice in crossref_notices(data["message"]):
            if notice["type"] not in seen:
                record.notices.append(notice)


def _finish(record: Record, notes: list[str], fetcher: Fetcher) -> Record:
    record.notes = notes + record.notes
    if record.found:
        _check_retraction(record, fetcher)
    return record


def lookup_entry(entry: BibEntry, fetcher: Fetcher | None = None) -> Record:
    """Find the bibliography entry online. A different title is not a match."""
    fetcher = fetcher or Fetcher()
    title = clean_title(entry.get("title"))
    bib_year = entry.get("year")
    doi = _doi(entry.get("doi"))
    arx = arxiv_id(entry)
    notes: list[str] = []
    if doi.lower().startswith("10.48550/"):
        doi = ""  # an arXiv DOI is registered with DataCite, not Crossref
    if doi:
        record = _crossref_doi(doi, title, bib_year, fetcher, notes)
        if record is None:
            record = _openalex_doi(doi, title, bib_year, fetcher, notes)
        if record is not None:
            return _finish(record, notes, fetcher)
    if arx:
        record = _arxiv_by_id(arx, title, bib_year, fetcher, notes)
        if record is not None:
            return _finish(record, notes, fetcher)
    if not title:
        return Record(notes=notes or ["no title to search"])
    for search in SEARCHES:
        record = search(title, bib_year, fetcher, notes, entry.get("author"))
        if record is not None:
            return _finish(record, notes, fetcher)
    notes.append("no title match on Crossref, OpenAlex, Semantic Scholar, or arXiv")
    return Record(notes=notes)
