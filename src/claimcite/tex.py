"""Pull the sentence attached to each \\cite from LaTeX sources."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


# Any command with "cite" in its name: \\cite, \\citep, \\citet, \\citeauthor,
# \\parencite, \\textcite, \\autocite, \\footcite, \\cites, and so on.
CITE_CMD = re.compile(r"\\([A-Za-z]*cite[A-Za-z]*)\*?")
NOT_A_CITATION = {
    "nocite", "citestyle", "setcitestyle", "defcitealias", "citeindextrue",
    "citeindexfalse", "bibliographystyle", "citeoption",
}


def _skip_ws(text: str, i: int) -> int:
    while i < len(text) and text[i] in " \t\n~":
        if text[i] == "\n" and text[i + 1 : i + 2] == "\n":
            break
        i += 1
    return i


def _close(text: str, i: int, opener: str, closer: str) -> int:
    """Index after the bracket that closes the one at i, honouring braces."""
    if opener == "{":
        depth = 0
        while i < len(text):
            c = text[i]
            if c == "\\":
                i += 2
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return i + 1
            i += 1
        return len(text)
    depth = 0
    brace = 0
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "{":
            brace += 1
        elif c == "}":
            brace = max(0, brace - 1)
        elif brace == 0 and c == opener:
            depth += 1
        elif brace == 0 and c == closer:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return len(text)


def iter_cites(text: str):
    """Yield (start, end, keys) for every citation command.

    Handles natbib's two optional arguments (``\\citep[see][p.~3]{key}``) and
    biblatex multicites (``\\cites[a]{one}[b]{two}``).
    """
    for match in CITE_CMD.finditer(text):
        name = match.group(1)
        if name.lower() in NOT_A_CITATION:
            continue
        multi = name.lower().endswith("cites")
        i = match.end()
        keys: list[str] = []
        while True:
            i = _skip_ws(text, i)
            if i >= len(text):
                break
            c = text[i]
            if c == "(" and multi:
                i = _close(text, i, "(", ")")
            elif c == "[":
                i = _close(text, i, "[", "]")
            elif c == "{":
                end = _close(text, i, "{", "}")
                keys.extend(k.strip() for k in text[i + 1 : end - 1].split(",") if k.strip())
                i = end
                if not multi:
                    break
            else:
                break
        if keys:
            yield match.start(), i, keys


def _replace_cites(text: str, mark: str = "[CITE]") -> str:
    out = []
    last = 0
    for start, end, _ in iter_cites(text):
        out.append(text[last:start])
        out.append(mark)
        last = end
    out.append(text[last:])
    return "".join(out)


SKIP_BREAK = re.compile(
    r"(?:Fig|Eq|Sec|Tab|Dr|Mr|Mrs|Prof|vs|e\.g|i\.e|al|No|pp|Vol)\.$",
    re.IGNORECASE,
)


@dataclass
class Claim:
    key: str
    path: str
    line: int
    sentence: str
    clause: str
    paragraph: int = 0


def _strip_comments(text: str) -> str:
    out = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\\" and i + 1 < n:
            out.append(text[i : i + 2])
            i += 2
            continue
        if c == "%":
            nl = text.find("\n", i)
            i = n if nl < 0 else nl
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _detex(text: str) -> str:
    text = text.replace("~", " ")
    text = re.sub(r"\\(?:nocite|setcitestyle|citestyle)\s*\{[^}]*\}", "", text)
    text = _replace_cites(text)
    text = re.sub(r"\\(?:ref|eqref|pageref|label)\s*\{[^}]+\}", "", text)
    text = re.sub(
        r"\\(?:textbf|textit|emph|textrm|mathrm|text)\{([^{}]*)\}",
        r"\1",
        text,
    )
    text = re.sub(r"\\[a-zA-Z]+\*?", "", text)
    text = text.replace("{", "").replace("}", "")
    text = text.replace("--", "-")
    return " ".join(text.split())


def _sentence_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    left = start
    while left > 0:
        if text[left - 1] == "\n" and left > 1 and text[left - 2] == "\n":
            break
        # A heading on the line above (\section{...}\label{...}) is not part
        # of the sentence, even without a blank line after it.
        if text[left - 1] == "\n" and _structural_block(text[text.rfind("\n", 0, left - 1) + 1 : left - 1]):
            break
        if text[left - 1] in ".!?":
            window = text[max(0, left - 8) : left]
            if SKIP_BREAK.search(window):
                left -= 1
                continue
            break
        left -= 1
    right = end
    n = len(text)
    while right < n:
        if text[right] == "\n" and right + 1 < n and text[right + 1] == "\n":
            break
        if text[right] in ".!?":
            window = text[max(0, right - 7) : right + 1]
            if SKIP_BREAK.search(window):
                right += 1
                continue
            right += 1
            break
        right += 1
    return left, right


_STRUCTURAL_CMD = re.compile(
    r"\\(?:(?:sub)*section|chapter|part|paragraph|label|caption|ref|eqref|"
    r"centering|bibliography|bibliographystyle|item|toprule|midrule|bottomrule|"
    r"hline|begin|end|input|include|usepackage|documentclass)\*?"
    r"(?:\s*\[[^\]]*\])?(?:\s*\{[^{}]*\})?"
)


def _structural_block(block: str) -> bool:
    """A heading or environment with no prose of its own."""
    cleaned = _STRUCTURAL_CMD.sub(" ", block)
    cleaned = re.sub(r"\\[a-zA-Z@]+", " ", cleaned)
    words = re.findall(r"[A-Za-z]{3,}", cleaned)
    return not words


def prose_paragraph_ranges(text: str) -> list[tuple[int, int]]:
    """Inclusive 1-based line ranges of prose paragraphs.

    Blank lines separate paragraphs. A block that is only a heading or
    another structural command does not count.
    """
    lines = text.splitlines()
    ranges: list[tuple[int, int]] = []
    start: int | None = None
    buf: list[str] = []

    def flush(end_line: int) -> None:
        nonlocal start, buf
        if start is None:
            return
        body = "\n".join(buf).strip()
        if body and not _structural_block(body):
            ranges.append((start, end_line))
        start = None
        buf = []

    for index, line in enumerate(lines, start=1):
        if not line.strip():
            flush(index - 1)
            continue
        if start is None:
            start = index
        buf.append(line)
    flush(len(lines))
    return ranges


def _paragraph_at(line: int, ranges: list[tuple[int, int]]) -> int:
    for number, (start, end) in enumerate(ranges, start=1):
        if start <= line <= end:
            return number
    return 0


def extract_claims(path: Path) -> list[Claim]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    text = _strip_comments(raw)
    # Line numbers follow the comment-stripped text, which is close enough
    # for the agent to find the sentence.
    line_at = [1]
    for ch in text:
        line_at.append(line_at[-1] + (ch == "\n"))
    paragraphs = prose_paragraph_ranges(text)
    claims = []
    for cite_start, cite_end, keys in iter_cites(text):
        left, right = _sentence_bounds(text, cite_start, cite_end)
        sentence = _detex(text[left:right])
        clause = sentence
        # The clause that contains this cite is the semicolon segment that
        # overlaps the cite span.
        rel = cite_start - left
        cursor = 0
        for part in re.split(r"(;\s+)", text[left:right]):
            if cursor <= rel < cursor + len(part):
                clause = _detex(part)
                break
            cursor += len(part)
        line = line_at[cite_start]
        paragraph = _paragraph_at(line, paragraphs)
        for key in keys:
            claims.append(
                Claim(key, str(path), line, sentence, clause.strip(" ;"), paragraph)
            )
    return claims


def extract_dir(root: Path) -> list[Claim]:
    claims = []
    for path in sorted(root.rglob("*.tex")):
        if any(part.startswith(".") for part in path.parts):
            continue
        claims.extend(extract_claims(path))
    return claims
