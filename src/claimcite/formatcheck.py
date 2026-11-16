"""Check that a BibTeX entry has the fields its type requires."""

from __future__ import annotations

import re

from claimcite.bib import BibEntry

_DOI = re.compile(r"^10\.\d{4,9}/\S+$", re.IGNORECASE)
_YEAR = re.compile(r"^(19|20)\d{2}$")
_YEAR_RANGE = re.compile(r"^(19|20)\d{2}\s*[-–—]{1,2}\s*(19|20)\d{2}$")


def _doi(value: str) -> str:
    value = value.strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if value.lower().startswith(prefix):
            value = value[len(prefix) :]
    return value.strip()


def check_entry(entry: BibEntry, max_year: int = 2027) -> list[str]:
    """Return format problems. An empty list means the entry has the required fields."""
    issues = []
    typ = entry.entry_type.lower()
    title = entry.get("title")
    author = entry.get("author")
    editor = entry.get("editor")
    year = entry.get("year")
    if not title:
        issues.append("missing title")
    if typ in {"proceedings", "book"} and editor and not author:
        pass
    elif not author:
        issues.append("missing author")
    if not year:
        issues.append("missing year")
    elif _YEAR_RANGE.match(year):
        issues.append(f"year is a range ({year}), not a single year")
    elif not _YEAR.match(year):
        issues.append(f"year is not a four-digit year ({year})")
    else:
        number = int(year)
        if number < 1900 or number > max_year:
            issues.append(f"year {year} is outside 1900-{max_year}")
    if typ == "article" and not entry.get("journal"):
        issues.append("article missing journal")
    if typ in {"inproceedings", "conference", "incollection"} and not entry.get("booktitle"):
        issues.append(f"{typ} missing booktitle")
    if typ == "book" and not (entry.get("publisher") or entry.get("booktitle")):
        issues.append("book missing publisher")
    doi = _doi(entry.get("doi"))
    if entry.get("doi") and not _DOI.match(doi):
        issues.append(f"doi is not a DOI ({entry.get('doi')})")
    return issues
