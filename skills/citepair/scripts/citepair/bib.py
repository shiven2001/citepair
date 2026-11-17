"""Brace-aware BibTeX reader, plus the printed order from .aux and .bbl files.

Skips @comment, @string, and @preamble. Reads natbib and plain \\bibcite
lines, bibtex \\bibitem lists, and biblatex \\entry blocks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class BibEntry:
    key: str
    entry_type: str
    fields: dict = field(default_factory=dict)

    def get(self, name: str) -> str:
        """Field value. biblatex names stand in when the BibTeX name is absent."""
        name = name.lower()
        value = self.fields.get(name, "")
        if value:
            return value
        if name == "year":
            match = re.match(r"\s*(\d{4})", self.fields.get("date", ""))
            return match.group(1) if match else ""
        if name == "journal":
            return self.fields.get("journaltitle", "")
        return ""


def _strip_comments(text: str) -> str:
    out = []
    i = 0
    depth = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\\" and i + 1 < n:
            out.append(text[i : i + 2])
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}" and depth:
            depth -= 1
        if c == "%" and depth == 0:
            nl = text.find("\n", i)
            i = n if nl < 0 else nl
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _match_brace(text: str, open_at: int) -> int:
    depth = 0
    i = open_at
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\\" and i + 1 < n:
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return n - 1


def _clean_value(value: str) -> str:
    value = value.replace("~", " ").replace("\n", " ")
    out = []
    depth = 0
    i = 0
    while i < len(value):
        c = value[i]
        if c == "\\" and i + 1 < len(value):
            i += 2
            continue
        if c == "{":
            depth += 1
            i += 1
            continue
        if c == "}":
            depth = max(0, depth - 1)
            i += 1
            continue
        out.append(c)
        i += 1
    return " ".join("".join(out).split())


def _parse_fields(body: str) -> dict:
    fields = {}
    i = 0
    n = len(body)
    while i < n:
        while i < n and body[i] in " \t\r\n,":
            i += 1
        if i >= n:
            break
        start = i
        while i < n and (body[i].isalnum() or body[i] in "_-"):
            i += 1
        name = body[start:i].lower()
        while i < n and body[i] in " \t\r\n":
            i += 1
        if i >= n or body[i] != "=" or not name:
            i += 1
            continue
        i += 1
        while i < n and body[i] in " \t\r\n":
            i += 1
        if i >= n:
            break
        if body[i] == "{":
            end = _match_brace(body, i)
            raw = body[i + 1 : end]
            i = end + 1
        elif body[i] == '"':
            end = i + 1
            while end < n and body[end] != '"':
                if body[end] == "\\" and end + 1 < n:
                    end += 2
                else:
                    end += 1
            raw = body[i + 1 : end]
            i = end + 1
        else:
            end = i
            while end < n and body[end] not in ",}\n":
                end += 1
            raw = body[i:end]
            i = end
        fields[name] = _clean_value(raw)
    return fields


def parse_bib(text: str) -> dict[str, BibEntry]:
    text = _strip_comments(text)
    entries: dict[str, BibEntry] = {}
    i = 0
    n = len(text)
    while i < n:
        if text[i] != "@":
            i += 1
            continue
        j = i + 1
        while j < n and text[j].isalpha():
            j += 1
        typ = text[i + 1 : j].lower()
        if not typ or j >= n or text[j] != "{":
            i = max(j, i + 1)
            continue
        end = _match_brace(text, j)
        body = text[j + 1 : end]
        i = end + 1
        if typ in {"comment", "string", "preamble"}:
            continue
        comma = body.find(",")
        if comma < 0:
            continue
        key = body[:comma].strip()
        if not key:
            continue
        entries[key] = BibEntry(key, typ, _parse_fields(body[comma + 1 :]))
    return entries


@dataclass
class CiteLabel:
    """Where a reference sits in the printed bibliography."""

    number: int
    label: str
    cite_as: str = ""


def _brace_groups(text: str) -> list[str]:
    groups = []
    i = 0
    while i < len(text):
        if text[i] == "{":
            end = _match_brace(text, i)
            groups.append(text[i + 1 : end])
            i = end + 1
        else:
            i += 1
    return groups


def parse_aux(text: str) -> dict[str, CiteLabel]:
    """Map key to printed label, in bibliography order.

    natbib writes ``\\bibcite{key}{{3}{2009}{{Mills}}{{...}}}``; plain BibTeX
    writes ``\\bibcite{key}{3}``; alpha styles write ``\\bibcite{key}{Mil09}``.
    """
    labels: dict[str, CiteLabel] = {}
    for match in re.finditer(r"\\bibcite\{([^}]+)\}\{", text):
        key = match.group(1).strip()
        if key in labels:
            continue
        start = match.end() - 1
        body = text[start + 1 : _match_brace(text, start)]
        groups = _brace_groups(body)
        cite_as = ""
        if groups:
            label = _clean_value(groups[0])
            year = _clean_value(groups[1]) if len(groups) > 1 else ""
            short = _clean_value(groups[2]) if len(groups) > 2 else ""
            cite_as = " ".join(part for part in (short, year) if part)
        else:
            label = _clean_value(body)
        position = len(labels) + 1
        number = int(label) if label.isdigit() else position
        labels[key] = CiteLabel(number, label or str(position), cite_as)
    return labels


def parse_aux_numbers(text: str) -> dict[str, int]:
    """Map bibliography key to the number printed in the paper."""
    return {key: item.number for key, item in parse_aux(text).items()}


_BIBITEM = re.compile(r"\\bibitem\s*(?:\[(?:[^\[\]{}]|\{[^{}]*\})*\])?\s*\{([^}]+)\}")
_BBL_ENTRY = re.compile(r"\\entry\{([^}]+)\}\{([^}]+)\}\{[^}]*\}(.*?)\\endentry", re.S)
_BIBLATEX_FIELDS = {
    "title": "title",
    "year": "year",
    "journaltitle": "journal",
    "booktitle": "booktitle",
    "eprint": "eprint",
    "eprinttype": "eprinttype",
    "publisher": "publisher",
    "volume": "volume",
}


def _biblatex_entry(key: str, typ: str, body: str) -> BibEntry:
    fields: dict[str, str] = {}
    for match in re.finditer(r"\\field\{(\w+)\}\{", body):
        name = match.group(1).lower()
        if name not in _BIBLATEX_FIELDS:
            continue
        start = match.end() - 1
        fields[_BIBLATEX_FIELDS[name]] = _clean_value(body[start + 1 : _match_brace(body, start)])
    for match in re.finditer(r"\\list\{(publisher|institution|organization)\}\{\d+\}\{", body):
        start = match.end() - 1
        groups = _brace_groups(body[start + 1 : _match_brace(body, start)])
        if groups:
            fields.setdefault("publisher", _clean_value(groups[0]))
    for match in re.finditer(r"\\verb\{(doi|url)\}\s*\\verb\s+(\S+)\s*\\endverb", body):
        fields[match.group(1).lower()] = match.group(2).strip()
    name = re.search(r"\\name\{author\}\{\d+\}\{[^}]*\}\{", body)
    if name:
        start = name.end() - 1
        block = body[start + 1 : _match_brace(body, start)]
        families = re.findall(r"family=\{((?:[^{}]|\{[^{}]*\})*)\}", block)
        if families:
            fields["author"] = " and ".join(_clean_value(family) for family in families)
    return BibEntry(key, typ.lower(), fields)


def parse_bbl(text: str) -> tuple[list[str], dict[str, BibEntry]]:
    """Printed order from a .bbl file, and biblatex entries when present.

    A bibtex .bbl lists ``\\bibitem{key}`` in printed order. A biblatex .bbl
    lists ``\\entry{key}{type}{}`` blocks with their fields, which stand in
    for a .bib file that is missing.
    """
    entries: dict[str, BibEntry] = {}
    order: list[str] = []
    for match in _BBL_ENTRY.finditer(text):
        key = match.group(1).strip()
        if key not in entries:
            entries[key] = _biblatex_entry(key, match.group(2), match.group(3))
            order.append(key)
    if order:
        return order, entries
    for match in _BIBITEM.finditer(text):
        key = match.group(1).strip()
        if key not in order:
            order.append(key)
    return order, entries


_ARXIV_NEW = r"(\d{4}\.\d{4,5})(?:v\d+)?"
_ARXIV_OLD = r"([a-z][a-z\-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?"


def arxiv_id(entry: BibEntry) -> str:
    """The arXiv identifier named anywhere in the entry, or an empty string."""
    eprint = entry.get("eprint").strip()
    prefix = (entry.get("archiveprefix") or entry.get("eprinttype")).lower()
    for pattern in (_ARXIV_NEW, _ARXIV_OLD):
        match = re.fullmatch(pattern, eprint)
        if match and (prefix in ("", "arxiv")):
            return match.group(1)
    doi = entry.get("doi")
    match = re.search(r"10\.48550/arxiv\.(\S+)$", doi, re.IGNORECASE)
    if match:
        return re.sub(r"v\d+$", "", match.group(1))
    for name in ("url", "journal", "note", "howpublished", "volume", "number", "publisher"):
        value = entry.get(name)
        if "arxiv" not in value.lower():
            continue
        for pattern in (_ARXIV_NEW, _ARXIV_OLD):
            match = re.search(r"arxiv(?:\.org)?[\s:./]*(?:abs/|pdf/)?" + pattern, value, re.IGNORECASE)
            if match:
                return match.group(1)
    return ""
