"""Build a worksheet of claims and the PDF that should support each one."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from claimcite.bib import parse_aux_numbers, parse_bib
from claimcite.formatcheck import check_entry
from claimcite.online import lookup_entry
from claimcite.pdftext import author_in_text, pdf_excerpt, pdf_pages, title_in_text
from claimcite.scope import (
    claim_in_scope,
    describe,
    load_config,
    normalize_all,
    scope_from_cli,
)
from claimcite.tex import extract_dir


def _find(root: Path, name: str, suffix: str) -> Path | None:
    direct = root / name
    if direct.exists():
        return direct
    matches = sorted(root.glob(f"*{suffix}"))
    return matches[0] if matches else None


def _pdf_for(number: int | None, pdf_dir: Path | None) -> Path | None:
    if number is None or pdf_dir is None:
        return None
    path = pdf_dir / f"{number}.pdf"
    return path if path.exists() else None


def _format_rows(entries, numbers: dict, claim_keys: set[str]) -> tuple[list[dict], list[dict]]:
    cited_keys = list(numbers) if numbers else sorted(claim_keys)
    seen = set(cited_keys)
    for key in sorted(claim_keys):
        if key not in seen:
            cited_keys.append(key)
            seen.add(key)
    cited = []
    for key in cited_keys:
        entry = entries.get(key)
        number = numbers.get(key)
        if entry is None:
            issues = ["missing from the bib file"]
        else:
            issues = check_entry(entry)
        if issues:
            cited.append({"key": key, "number": number, "issues": issues})
    uncited = []
    for key, entry in entries.items():
        if key in seen:
            continue
        issues = check_entry(entry)
        if issues:
            uncited.append({"key": key, "issues": issues})
    return cited, uncited


def build(root: Path, pdf_dir: Path | None, scopes: list[dict] | None = None, online: bool = False) -> dict:
    bib_path = _find(root, "cas-refs.bib", ".bib")
    aux_path = root / "main.aux"
    if bib_path is None:
        raise SystemExit(f"No .bib file in {root}")
    entries = parse_bib(bib_path.read_text(encoding="utf-8", errors="replace"))
    numbers = {}
    if aux_path.exists():
        numbers = parse_aux_numbers(aux_path.read_text(encoding="utf-8", errors="replace"))
    scopes = scopes or []
    claims = [claim for claim in extract_dir(root) if claim_in_scope(claim, scopes)]
    claim_keys = {claim.key for claim in claims}
    cited_issues, uncited_issues = _format_rows(entries, numbers, claim_keys)
    online_records = {}
    if online:
        for key in sorted(claim_keys):
            entry = entries.get(key)
            if entry is None:
                continue
            online_records[key] = lookup_entry(entry).as_dict()
            time.sleep(0.2)
    items = []
    for claim in claims:
        entry = entries.get(claim.key)
        number = numbers.get(claim.key)
        pdf = _pdf_for(number, pdf_dir)
        record = {
            "key": claim.key,
            "number": number,
            "file": claim.path,
            "line": claim.line,
            "paragraph": claim.paragraph,
            "clause": claim.clause,
            "sentence": claim.sentence,
            "title": entry.get("title") if entry else "",
            "author": entry.get("author") if entry else "",
            "year": entry.get("year") if entry else "",
            "doi": entry.get("doi") if entry else "",
            "pdf": str(pdf) if pdf else "",
            "pdf_status": "missing",
            "excerpt": "",
        }
        if entry is None:
            record["pdf_status"] = "missing_bib"
        elif pdf is None:
            record["pdf_status"] = "no_pdf"
        else:
            try:
                first = pdf_pages(pdf, limit=1)
            except Exception as exc:
                record["pdf_status"] = f"unreadable: {exc}"
            else:
                title_ok = title_in_text(record["title"], first)
                author_ok = author_in_text(record["author"], first)
                if title_ok or author_ok:
                    record["pdf_status"] = "matches"
                    record["excerpt"] = pdf_excerpt(pdf, claim.clause)
                else:
                    record["pdf_status"] = "wrong_pdf"
                    record["excerpt"] = first[:1200]
        items.append(record)
    return {
        "bib": str(bib_path),
        "scope": describe(scopes),
        "format_issues": cited_issues,
        "uncited_format_issues": uncited_issues,
        "online": online_records,
        "claims": items,
    }


def to_markdown(payload: dict) -> str:
    lines = [
        "# ClaimCite worksheet",
        "",
        "Each section below is one appearance of one citation in one sentence.",
        "Judge every section on its own. The same reference number may be",
        "supported in one sentence and unsupported in another. Do not merge",
        "sections that share a number into a single verdict.",
        "A claim is supported only when a passage in the source states it.",
        "The same topic is not support. If the PDF status is no_pdf, the",
        "verdict is no data found. Do not edit the paper while judging.",
        "",
        "## Scope",
        "",
    ]
    for scope in payload.get("scope") or ["whole paper"]:
        lines.append(f"- {scope}")
    if payload.get("report"):
        lines.append("")
        lines.append(f"Write the judged report to `{payload['report']}`.")
    lines.append("")
    counts: dict[str, int] = {}
    for item in payload["claims"]:
        counts[item["pdf_status"]] = counts.get(item["pdf_status"], 0) + 1
    lines.extend(_format_markdown(payload))
    lines.extend(_online_markdown(payload))
    lines.append("## PDF check")
    lines.append("")
    lines.append(f"- appearances: {len(payload['claims'])}")
    for status, count in sorted(counts.items()):
        lines.append(f"- {status}: {count}")
    lines.append("")
    for index, item in enumerate(payload["claims"], start=1):
        name = Path(item["file"]).name
        lines.append(f"## {index}. `{name}:{item['line']}` — [{item['number']}] `{item['key']}`")
        lines.append("")
        lines.append(f"- Paragraph: {item.get('paragraph') or 'outside a prose paragraph'}")
        lines.append(f"- PDF status: {item['pdf_status']}")
        if item["title"]:
            lines.append(f"- Reference: {item['author']} ({item['year']}). {item['title']}")
        lines.append(f"- Sentence: {item['sentence']}")
        if item["clause"] and item["clause"] != item["sentence"]:
            lines.append(f"- Attached clause: {item['clause']}")
        if item["excerpt"]:
            lines.append("")
            lines.append("```")
            lines.append(item["excerpt"].strip())
            lines.append("```")
        lines.append("")
    return "\n".join(lines)


def _format_markdown(payload: dict) -> list[str]:
    lines = ["## Reference format", ""]
    cited = payload.get("format_issues") or []
    if not cited:
        lines.append("Every printed reference has the required fields.")
    for item in cited:
        number = item.get("number")
        label = f"[{number}] " if number else ""
        lines.append(f"- {label}`{item['key']}` — {'; '.join(item['issues'])}")
    uncited = payload.get("uncited_format_issues") or []
    if uncited:
        lines.append("")
        lines.append("In the bib file, but not printed:")
        lines.append("")
        for item in uncited:
            lines.append(f"- `{item['key']}` — {'; '.join(item['issues'])}")
    lines.append("")
    return lines


def _online_markdown(payload: dict) -> list[str]:
    records = payload.get("online") or {}
    if not records:
        return []
    lines = [
        "## Online record",
        "",
        "Crossref, then OpenAlex. A result is kept only when its title agrees",
        "with the bibliography. This says the reference exists. It does not say",
        "the reference supports the sentence.",
        "",
    ]
    numbers = {}
    for claim in payload.get("claims") or []:
        numbers.setdefault(claim["key"], claim.get("number"))
    for key, record in records.items():
        number = numbers.get(key)
        label = f"[{number}] " if number else ""
        if record.get("found"):
            bits = [record.get("source") or "online", record.get("title") or ""]
            if record.get("year"):
                bits.append(str(record["year"]))
            if record.get("doi"):
                bits.append("doi " + record["doi"])
            line = f"- {label}`{key}` — " + ". ".join(bit for bit in bits if bit)
            if record.get("open_url"):
                line += f". Open access: {record['open_url']}"
        else:
            note = "; ".join(record.get("notes") or []) or "not found"
            line = f"- {label}`{key}` — not found. {note}"
        if record.get("notes") and record.get("found"):
            line += " (" + "; ".join(record["notes"]) + ")"
        lines.append(line)
    lines.append("")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pair citation claims with local reference PDFs.")
    parser.add_argument("paper", nargs="?", type=Path, help="LaTeX project directory")
    parser.add_argument("--config", type=Path, default=None, help="JSON config with paper, pdf_dir, output, report, and scope")
    parser.add_argument("--pdf-dir", type=Path, default=None, help="Folder of N.pdf files, N = printed reference number")
    parser.add_argument("-o", "--output", type=Path, default=None)
    parser.add_argument("--file", default=None, help="Limit the run to this .tex file")
    parser.add_argument("--paragraphs", type=int, default=None, help="With --file, keep the first N prose paragraphs")
    parser.add_argument("--lines", default=None, help="With --file, keep this inclusive line range, such as 12-40")
    parser.add_argument("--online", action="store_true", help="Look up each cited work on Crossref, then OpenAlex")
    args = parser.parse_args(argv)
    config = load_config(args.config.resolve()) if args.config else {}
    paper = args.paper or (Path(config["paper"]) if config.get("paper") else None)
    if paper is None:
        raise SystemExit("Give a paper directory, or a config file with \"paper\"")
    root = paper.resolve()
    pdf_value = args.pdf_dir or (Path(config["pdf_dir"]) if config.get("pdf_dir") else None)
    pdf_dir = pdf_value.resolve() if pdf_value else None
    output = args.output or (Path(config["output"]) if config.get("output") else Path("claimcite_worksheet.md"))
    cli_scope = scope_from_cli(args.file, args.paragraphs, args.lines)
    scopes = normalize_all(cli_scope or config.get("scope") or [])
    online = args.online or bool(config.get("online"))
    payload = build(root, pdf_dir, scopes, online=online)
    if config.get("report"):
        payload["report"] = str(Path(config["report"]))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(to_markdown(payload), encoding="utf-8")
    json_path = output.with_suffix(".json")
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {output} ({len(payload['claims'])} appearances)")
    if payload.get("report"):
        print(f"Judged report path: {payload['report']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
