"""Check that a BibTeX entry has the fields its type requires."""

from __future__ import annotations

import re

from citepair.bib import BibEntry

_DOI = re.compile(r"^10\.\d{4,9}/\S+$", re.IGNORECASE)
_YEAR = re.compile(r"^(19|20)\d{2}$")
_YEAR_RANGE = re.compile(r"^(19|20)\d{2}\s*[-–—]{1,2}\s*(19|20)\d{2}$")


def _doi(value: str) -> str:
    value = value.strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if value.lower().startswith(prefix):
            value = value[len(prefix) :]
    return value.strip()


_CHAT_TOOLS = r"chatgpt|openai|claude|anthropic|perplexity|copilot|gemini|bard|poe|deepseek|mistral|grok"
_CHAT_PARAM = re.compile(rf"utm_source=([^&#\s{{}}]*(?:{_CHAT_TOOLS})[^&#\s{{}}]*)", re.IGNORECASE)
_CHAT_HOST = re.compile(
    r"https?://(?:www\.)?(chat\.openai\.com|chatgpt\.com|claude\.ai|perplexity\.ai|poe\.com"
    r"|gemini\.google\.com|copilot\.microsoft\.com|chat\.deepseek\.com|grok\.com)\b",
    re.IGNORECASE,
)
_LINK_FIELDS = ("url", "doi", "howpublished", "note", "eprint")


def chat_links(entry: BibEntry) -> list[str]:
    """Links in the entry that carry a chat tool's tracking tag or point at a chat page."""
    found = []
    for name in _LINK_FIELDS:
        value = entry.get(name)
        if not value:
            continue
        for match in _CHAT_PARAM.finditer(value):
            found.append(f"{name} carries utm_source={match.group(1)}")
        for match in _CHAT_HOST.finditer(value):
            found.append(f"{name} links to {match.group(1)}")
    return found


def _title_words(title: str) -> str:
    text = re.sub(r"\\[a-zA-Z]+", " ", title)
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def duplicate_groups(entries: dict, keys: list[str]) -> list[dict]:
    """Printed references that are the same work under different keys:
    the same DOI, or the same title (at least four words)."""
    by_doi: dict[str, list[str]] = {}
    by_title: dict[str, list[str]] = {}
    for key in keys:
        entry = entries.get(key)
        if entry is None:
            continue
        doi = _doi(entry.get("doi")).lower()
        if doi:
            by_doi.setdefault(doi, []).append(key)
        title = _title_words(entry.get("title"))
        if len(title.split()) >= 4:
            by_title.setdefault(title, []).append(key)
    groups = []
    seen: set[frozenset] = set()
    for reason, table in (("same DOI", by_doi), ("same title", by_title)):
        for value, group in table.items():
            ids = frozenset(group)
            if len(group) > 1 and ids not in seen:
                seen.add(ids)
                groups.append({"keys": group, "by": f"{reason} ({value})" if reason == "same DOI" else reason})
    return groups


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
