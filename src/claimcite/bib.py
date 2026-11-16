"""Brace-aware BibTeX reader. Skips @comment, @string, and @preamble."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class BibEntry:
    key: str
    entry_type: str
    fields: dict = field(default_factory=dict)

    def get(self, name: str) -> str:
        return self.fields.get(name.lower(), "")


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


def parse_aux_numbers(text: str) -> dict[str, int]:
    """Map bibliography key to the number printed in the paper."""
    import re

    numbers = {}
    for key, num in re.findall(r"\\bibcite\{([^}]+)\}\{\{(\d+)\}", text):
        numbers[key] = int(num)
    return numbers
