"""Pull the sentence attached to each \\cite from LaTeX sources."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


CITE_RE = re.compile(
    r"\\cite[a-zA-Z*]*\s*(?:\[[^\]]*\]\s*)?\{([^}]+)\}"
)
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
    text = re.sub(r"\\cite[a-zA-Z*]*\s*(?:\[[^\]]*\]\s*)?\{[^}]+\}", "[CITE]", text)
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
    for match in CITE_RE.finditer(text):
        left, right = _sentence_bounds(text, match.start(), match.end())
        sentence = _detex(text[left:right])
        clause = sentence
        for part in re.split(r";\s+", sentence):
            if "[CITE]" in part or match.group(1).split(",")[0] in part:
                clause = part
                break
        # The clause that contains this cite: re-detex only the slice around the cite
        # if several cites share a sentence. Use the semicolon segment that
        # overlaps the cite span.
        rel = match.start() - left
        cursor = 0
        for part in re.split(r"(;\s+)", text[left:right]):
            if cursor <= rel < cursor + len(part):
                clause = _detex(part)
                break
            cursor += len(part)
        line = line_at[match.start()]
        paragraph = _paragraph_at(line, paragraphs)
        for key in match.group(1).split(","):
            key = key.strip()
            if key:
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
