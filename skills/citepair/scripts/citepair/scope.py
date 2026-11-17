"""Choose which citation appearances a run includes."""

from __future__ import annotations

import json
from pathlib import Path

from citepair.tex import Claim


def load_config(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"{path}: {exc}") from exc
    if not isinstance(data, dict):
        raise SystemExit(f"{path} must be a JSON object")
    return data


def parse_lines(spec: str) -> tuple[int, int]:
    if "-" not in spec:
        number = int(spec)
        return number, number
    start, end = spec.split("-", 1)
    return int(start), int(end)


def scope_from_cli(file: str | None, paragraphs: int | str | None, lines: str | None) -> list[dict]:
    if file is None and paragraphs is None and lines is None:
        return []
    if not file:
        raise SystemExit("Pass --file with --paragraphs or --lines")
    entry: dict = {"file": file}
    if paragraphs is not None:
        if isinstance(paragraphs, str):
            try:
                start, end = parse_lines(paragraphs)
            except ValueError:
                raise SystemExit("--paragraphs takes N (the first N) or a range such as 3-5")
            paragraphs = end if "-" not in paragraphs else [start, end]
        entry["paragraphs"] = paragraphs
    if lines is not None:
        entry["lines"] = lines
    return [entry]


def normalize(entry: dict) -> dict:
    if "file" not in entry:
        raise SystemExit("Each scope entry needs \"file\"")
    out: dict = {"file": entry["file"]}
    paragraphs = entry.get("paragraphs")
    if isinstance(paragraphs, int):
        if paragraphs < 1:
            raise SystemExit("paragraphs must be at least 1")
        out["paragraph_start"] = 1
        out["paragraph_end"] = paragraphs
    elif isinstance(paragraphs, list) and len(paragraphs) == 2:
        out["paragraph_start"] = int(paragraphs[0])
        out["paragraph_end"] = int(paragraphs[1])
    elif paragraphs is not None:
        raise SystemExit("paragraphs must be an integer (the first N) or [start, end]")
    if "lines" in entry:
        lines = entry["lines"]
        if isinstance(lines, str):
            start, end = parse_lines(lines)
        elif isinstance(lines, list) and len(lines) == 2:
            start, end = int(lines[0]), int(lines[1])
        else:
            raise SystemExit('lines must be "12-40" or [12, 40]')
        out["line_start"] = start
        out["line_end"] = end
    if "paragraph_end" not in out and "line_start" not in out:
        raise SystemExit(f"Scope for {entry['file']} needs \"paragraphs\" or \"lines\"")
    return out


def normalize_all(scopes: list[dict]) -> list[dict]:
    return [normalize(entry) for entry in scopes]


def _file_match(claim_path: str, spec: str) -> bool:
    path = Path(claim_path)
    want = Path(spec)
    if path.name != want.name:
        return False
    return len(want.parts) == 1 or str(path).endswith(str(want))


def claim_in_scope(claim: Claim, scopes: list[dict]) -> bool:
    if not scopes:
        return True
    for scope in scopes:
        if not _file_match(claim.path, scope["file"]):
            continue
        if "paragraph_end" in scope and not (
            scope["paragraph_start"] <= claim.paragraph <= scope["paragraph_end"]
        ):
            continue
        if "line_end" in scope and not (
            scope["line_start"] <= claim.line <= scope["line_end"]
        ):
            continue
        return True
    return False


def describe(scopes: list[dict]) -> list[str]:
    if not scopes:
        return ["whole paper"]
    lines = []
    for scope in scopes:
        parts = [scope["file"]]
        if "paragraph_end" in scope:
            start, end = scope["paragraph_start"], scope["paragraph_end"]
            if start == 1:
                parts.append(f"first {end} paragraph" + ("s" if end != 1 else ""))
            else:
                parts.append(f"paragraphs {start}-{end}")
        if "line_end" in scope:
            parts.append(f"lines {scope['line_start']}-{scope['line_end']}")
        lines.append(", ".join(parts))
    return lines
