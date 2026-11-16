"""Build a worksheet of claims and the PDF that should support each one."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from claimcite.bib import parse_aux_numbers, parse_bib
from claimcite.pdftext import author_in_text, pdf_excerpt, pdf_pages, title_in_text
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


def build(root: Path, pdf_dir: Path | None) -> dict:
    bib_path = _find(root, "cas-refs.bib", ".bib")
    aux_path = root / "main.aux"
    if bib_path is None:
        raise SystemExit(f"No .bib file in {root}")
    entries = parse_bib(bib_path.read_text(encoding="utf-8", errors="replace"))
    numbers = {}
    if aux_path.exists():
        numbers = parse_aux_numbers(aux_path.read_text(encoding="utf-8", errors="replace"))
    claims = extract_dir(root)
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
    return {"bib": str(bib_path), "claims": items}


def to_markdown(payload: dict) -> str:
    lines = [
        "# ClaimCite worksheet",
        "",
        "This file is evidence, not a verdict. A claim is supported only when",
        "a passage in the source states it. The same topic is not support.",
        "Do not edit the paper while judging.",
        "",
    ]
    counts: dict[str, int] = {}
    for item in payload["claims"]:
        counts[item["pdf_status"]] = counts.get(item["pdf_status"], 0) + 1
    lines.append("## PDF check")
    lines.append("")
    for status, count in sorted(counts.items()):
        lines.append(f"- {status}: {count}")
    lines.append("")
    for index, item in enumerate(payload["claims"], start=1):
        lines.append(f"## C{index} [{item['number']}] `{item['key']}`")
        lines.append("")
        lines.append(f"- Source file: `{item['file']}` line {item['line']}")
        lines.append(f"- PDF status: {item['pdf_status']}")
        if item["title"]:
            lines.append(f"- Reference: {item['author']} ({item['year']}). {item['title']}")
        lines.append(f"- Claim: {item['clause']}")
        if item["excerpt"]:
            lines.append("")
            lines.append("```")
            lines.append(item["excerpt"].strip())
            lines.append("```")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pair citation claims with local reference PDFs.")
    parser.add_argument("paper", type=Path, help="LaTeX project directory")
    parser.add_argument("--pdf-dir", type=Path, default=None, help="Folder of N.pdf files, N = printed reference number")
    parser.add_argument("-o", "--output", type=Path, default=Path("claimcite_worksheet.md"))
    args = parser.parse_args(argv)
    root = args.paper.resolve()
    pdf_dir = args.pdf_dir.resolve() if args.pdf_dir else None
    payload = build(root, pdf_dir)
    args.output.write_text(to_markdown(payload), encoding="utf-8")
    json_path = args.output.with_suffix(".json")
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {args.output} ({len(payload['claims'])} claims)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
