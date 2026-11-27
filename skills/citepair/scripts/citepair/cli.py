"""Build a worksheet of claims and the PDF that should support each one."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from citepair.bib import BibEntry, parse_aux, parse_bbl, parse_bib
from citepair.fetch import Fetcher
from citepair.formatcheck import chat_links, check_entry, duplicate_groups
from citepair.online import lookup_entry
from citepair.pdfmatch import index_pdfs, match_all
from citepair.pdftext import configure_cache, pdf_evidence, prefetch
from citepair.project import aux_file, bbl_file, bib_files, main_tex
from citepair.scope import (
    claim_in_scope,
    describe,
    load_config,
    normalize_all,
    scope_from_cli,
)
from citepair.tex import extract_dir


def _format_rows(entries, order: list[str], claim_keys: set[str]) -> tuple[list[dict], list[dict]]:
    cited_keys = list(order) if order else sorted(claim_keys)
    seen = set(cited_keys)
    for key in sorted(claim_keys):
        if key not in seen:
            cited_keys.append(key)
            seen.add(key)
    cited = []
    for key in cited_keys:
        entry = entries.get(key)
        if entry is None:
            issues = ["missing from the bib file"]
        else:
            issues = check_entry(entry)
        if issues:
            cited.append({"key": key, "issues": issues})
    uncited = []
    for key, entry in entries.items():
        if key in seen:
            continue
        issues = check_entry(entry)
        if issues:
            uncited.append({"key": key, "issues": issues})
    return cited, uncited


def load_bibliography(root: Path, bib: list | None = None, aux: str | None = None, bbl: str | None = None):
    """Entries, printed order, and printed labels for the paper."""
    main = main_tex(root)
    bib_paths = bib_files(root, bib)
    entries: dict[str, BibEntry] = {}
    for path in bib_paths:
        for key, entry in parse_bib(path.read_text(encoding="utf-8", errors="replace")).items():
            entries.setdefault(key, entry)
    aux_path = aux_file(root, main, aux)
    bbl_path = bbl_file(root, main, bbl)
    cite_labels = parse_aux(aux_path.read_text(encoding="utf-8", errors="replace")) if aux_path else {}
    bbl_order: list[str] = []
    if bbl_path:
        bbl_order, bbl_entries = parse_bbl(bbl_path.read_text(encoding="utf-8", errors="replace"))
        for key, entry in bbl_entries.items():
            entries.setdefault(key, entry)
    if not entries:
        raise SystemExit(f"No bibliography found in {root}. Pass --bib, or compile so a .bbl exists.")
    if cite_labels:
        order = list(cite_labels)
        numbers = {key: item.number for key, item in cite_labels.items()}
        labels = {key: item.label for key, item in cite_labels.items()}
    else:
        order = bbl_order
        numbers = {key: index for index, key in enumerate(bbl_order, start=1)}
        labels = {key: str(index) for key, index in numbers.items()}
    sources = {
        "bib": [str(path) for path in bib_paths],
        "aux": str(aux_path) if aux_path else "",
        "bbl": str(bbl_path) if bbl_path else "",
    }
    return entries, order, numbers, labels, sources


def resolve_refs(refs: list[str], entries: dict, labels: dict[str, str]) -> set[str]:
    """Bib keys for references named by key or by printed label."""
    by_label = {label: key for key, label in labels.items()}
    keys = set()
    missing = []
    for ref in refs:
        for part in str(ref).split(","):
            part = part.strip().strip("[]")
            if not part:
                continue
            if part in entries or part in labels:
                keys.add(part)
            elif part in by_label:
                keys.add(by_label[part])
            else:
                missing.append(part)
    if missing:
        raise SystemExit("No reference matches: " + ", ".join(missing)
                         + ". Use a bib key or the number printed in the paper.")
    return keys


def build(
    root: Path,
    pdf_dir: Path | None,
    scopes: list[dict] | None = None,
    online: bool = False,
    bib: list | None = None,
    aux: str | None = None,
    bbl: str | None = None,
    fetcher: Fetcher | None = None,
    refs: list[str] | None = None,
) -> dict:
    """Gather the evidence. ``refs`` limits the run to these references,
    named by bib key or by printed label ("12")."""
    entries, order, numbers, labels, sources = load_bibliography(root, bib, aux, bbl)
    scopes = scopes or []
    wanted = resolve_refs(refs, entries, labels) if refs else None
    claims = [
        claim for claim in extract_dir(root)
        if claim_in_scope(claim, scopes) and (wanted is None or claim.key in wanted)
    ]
    claim_keys = {claim.key for claim in claims}
    cited_issues, uncited_issues = _format_rows(entries, order, claim_keys)
    if wanted is not None:
        cited_issues = [item for item in cited_issues if item["key"] in wanted]
        uncited_issues = [item for item in uncited_issues if item["key"] in wanted]
    for item in cited_issues:
        item["number"] = labels.get(item["key"])
    printed = list(order) + sorted(key for key in claim_keys if key not in set(order))
    duplicates = duplicate_groups(entries, printed)
    links = [
        {"key": key, "number": labels.get(key), "issues": chat_links(entries[key])}
        for key in printed if key in entries and chat_links(entries[key])
    ]
    if wanted is not None:
        duplicates = [group for group in duplicates if wanted & set(group["keys"])]
        links = [item for item in links if item["key"] in wanted]
    for group in duplicates:
        group["numbers"] = [labels.get(key) for key in group["keys"]]

    keys_in_order = [key for key in order if key in claim_keys] + sorted(claim_keys - set(order))
    # A reference asked for by name is looked up even where it is not cited.
    lookup_keys = keys_in_order + sorted(k for k in (wanted or ()) if k not in claim_keys and k in entries)
    pdfs = index_pdfs(pdf_dir)
    matches, unused = match_all(keys_in_order, entries, labels, pdfs)

    prefetch([m.path for m in matches.values() if m.path and m.status == "matches"])

    online_records = {}
    if online:
        fetcher = fetcher or Fetcher()
        for key in keys_in_order:
            entry = entries.get(key)
            if entry is not None:
                online_records[key] = lookup_entry(entry, fetcher).as_dict()
        for key in lookup_keys[len(keys_in_order):]:
            online_records[key] = lookup_entry(entries[key], fetcher).as_dict()

    items = []
    for claim in claims:
        entry = entries.get(claim.key)
        match = matches.get(claim.key)
        record = {
            "key": claim.key,
            "number": labels.get(claim.key),
            "file": claim.path,
            "line": claim.line,
            "paragraph": claim.paragraph,
            "clause": claim.clause,
            "sentence": claim.sentence,
            "title": entry.get("title") if entry else "",
            "author": entry.get("author") if entry else "",
            "year": entry.get("year") if entry else "",
            "doi": entry.get("doi") if entry else "",
            "pdf": str(match.path) if match and match.path else "",
            "pdf_matched_by": match.how if match else "",
            "pdf_notes": list(match.notes) if match else [],
            "pdf_status": match.status if match else "no_pdf",
            "opening": "",
            "passages": [],
            "excerpt": "",
        }
        if entry is None:
            record["pdf_status"] = "missing_bib"
        elif match and match.path and match.status == "matches":
            try:
                opening, passages = pdf_evidence(match.path, claim.clause)
            except Exception as exc:
                record["pdf_status"] = f"unreadable: {exc}"
            else:
                record["opening"] = opening
                record["passages"] = [p.as_dict() for p in passages]
                if not passages:
                    record["pdf_notes"].append("no passage shares two or more content words with the clause")
        elif match and match.path and match.status == "wrong_pdf":
            try:
                opening, _ = pdf_evidence(match.path, "", top=0, opening_chars=1200)
                record["opening"] = opening
            except Exception:
                pass
        items.append(record)
    return {
        "sources": sources,
        "pdf_dir": str(pdf_dir) if pdf_dir else "",
        "scope": (describe(scopes) if scopes else ([] if wanted is not None else describe(scopes)))
        + ([f"only {'references' if len(wanted) > 1 else 'reference'} {', '.join(f'[{labels[k]}] {k}' if k in labels else k for k in sorted(wanted))}"]
           if wanted is not None else []),
        "format_issues": cited_issues,
        "uncited_format_issues": uncited_issues,
        "duplicate_entries": duplicates,
        "chat_links": links,
        "online": online_records,
        # Only a whole-paper run can say a PDF is unused.
        "unused_pdfs": [] if (scopes or wanted is not None) else [
            {"pdf": str(item.path), "readable": item.readable, "error": item.error} for item in unused
        ],
        "claims": items,
    }


def _pdf_line(item: dict) -> str:
    if not item["pdf"]:
        return ""
    how = {"bibkey": "file named after the bib key", "title": "title on its first pages",
           "number": "printed number, title confirmed"}.get(item.get("pdf_matched_by", ""), "")
    if item["pdf_status"] == "wrong_pdf":
        how = "printed number" if item.get("pdf_matched_by") == "number" else "file name"
    line = f"- PDF: `{Path(item['pdf']).name}`"
    return line + (f" (matched by {how})" if how else "")


def to_markdown(payload: dict) -> str:
    lines = [
        "# CitePair worksheet",
        "",
        "Each section below is one appearance of one citation in one sentence.",
        "Judge every section on its own. The same reference number may be",
        "supported in one sentence and unsupported in another. Do not merge",
        "sections that share a number into a single verdict.",
        "A claim is supported only when a passage in the source states it.",
        "The same topic is not support. If the PDF status is no_pdf, the",
        "verdict is no data found. Do not edit the paper while judging.",
        "Passages are ranked by shared words with the clause; a high rank is",
        "not support. Quote the passage and its page number when it is.",
        "",
        "## Scope",
        "",
    ]
    for scope in payload.get("scope") or ["whole paper"]:
        lines.append(f"- {scope}")
    sources = payload.get("sources") or {}
    if sources:
        lines.append("")
        lines.append("Read from: " + ", ".join(
            f"`{Path(p).name}`" for p in (sources.get("bib") or []) + [sources.get("aux"), sources.get("bbl")] if p
        ))
    if payload.get("report"):
        lines.append("")
        lines.append(f"Write the judged report to `{payload['report']}`.")
    lines.append("")
    lines.extend(_retraction_markdown(payload))
    lines.extend(_format_markdown(payload))
    lines.extend(_online_markdown(payload))
    lines.extend(_pdf_markdown(payload))
    for index, item in enumerate(payload["claims"], start=1):
        name = Path(item["file"]).name
        lines.append(f"## {index}. `{name}:{item['line']}` — [{item['number']}] `{item['key']}`")
        lines.append("")
        lines.append(f"- Paragraph: {item.get('paragraph') or 'outside a prose paragraph'}")
        lines.append(f"- PDF status: {item['pdf_status']}")
        pdf_line = _pdf_line(item)
        if pdf_line:
            lines.append(pdf_line)
        for note in item.get("pdf_notes") or []:
            lines.append(f"- PDF note: {note}")
        if item["title"]:
            lines.append(f"- Reference: {item['author']} ({item['year']}). {item['title']}")
        lines.append(f"- Sentence: {item['sentence']}")
        if item["clause"] and item["clause"] != item["sentence"]:
            lines.append(f"- Attached clause: {item['clause']}")
        if item.get("opening"):
            lines.append("")
            label = "First page (this is the PDF that is there)" if item["pdf_status"] == "wrong_pdf" else "Opening, page 1"
            lines.append(f"{label}:")
            lines.append("")
            lines.append("```")
            lines.append(item["opening"].strip())
            lines.append("```")
        if item.get("passages"):
            lines.append("")
            lines.append("Best-matching passages:")
            for passage in item["passages"]:
                lines.append("")
                lines.append(f"[page {passage['page']}] matched: {', '.join(passage['terms'])}")
                lines.append("```")
                lines.append(passage["text"].strip())
                lines.append("```")
        lines.append("")
    return "\n".join(lines)


def _retraction_markdown(payload: dict) -> list[str]:
    flagged = [(key, rec) for key, rec in (payload.get("online") or {}).items() if rec.get("notices")]
    if not flagged:
        return []
    numbers = {c["key"]: c.get("number") for c in payload.get("claims") or []}
    lines = ["## Retractions and notices", "",
             "Report these first. A retracted source does not support a claim, whatever its text says.", ""]
    for key, rec in flagged:
        label = f"[{numbers.get(key)}] " if numbers.get(key) else ""
        for notice in rec["notices"]:
            bits = [notice["type"]]
            if notice.get("date"):
                bits.append(notice["date"])
            if notice.get("notice_doi"):
                bits.append("notice doi " + notice["notice_doi"])
            if notice.get("source"):
                bits.append("via " + notice["source"])
            lines.append(f"- {label}`{key}` — **{bits[0]}**" + (" (" + ", ".join(bits[1:]) + ")" if bits[1:] else ""))
    lines.append("")
    return lines


def _pdf_markdown(payload: dict) -> list[str]:
    claims = payload["claims"]
    counts: dict[str, int] = {}
    how: dict[str, int] = {}
    for item in claims:
        counts[item["pdf_status"]] = counts.get(item["pdf_status"], 0) + 1
        if item["pdf_status"] == "matches" and item.get("pdf_matched_by"):
            how[item["pdf_matched_by"]] = how.get(item["pdf_matched_by"], 0) + 1
    lines = ["## PDF check", "", f"- appearances: {len(claims)}"]
    for status, count in sorted(counts.items()):
        lines.append(f"- {status}: {count}")
    if how:
        lines.append("- matched by: " + ", ".join(f"{k} {v}" for k, v in sorted(how.items())))
    unused = payload.get("unused_pdfs") or []
    if unused:
        lines.append("")
        lines.append("PDFs in the folder that no reference in scope uses:")
        lines.append("")
        for item in unused:
            note = "" if item.get("readable") else " (no readable text)"
            lines.append(f"- `{Path(item['pdf']).name}`{note}")
    lines.append("")
    return lines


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
    duplicates = payload.get("duplicate_entries") or []
    if duplicates:
        lines.append("")
        lines.append("The same work printed more than once. Keep one key and cite it everywhere:")
        lines.append("")
        for group in duplicates:
            names = ", ".join(
                f"[{number}] `{key}`" if number else f"`{key}`"
                for key, number in zip(group["keys"], group.get("numbers") or [None] * len(group["keys"]))
            )
            lines.append(f"- {names} — {group['by']}")
    links = payload.get("chat_links") or []
    if links:
        lines.append("")
        lines.append("Links that came through a chat tool. A real paper found through a chat tool")
        lines.append("carries the same tag, so this says nothing about whether the reference is")
        lines.append("right. Remove the tracking part or the chat link before submitting:")
        lines.append("")
        for item in links:
            number = item.get("number")
            label = f"[{number}] " if number else ""
            lines.append(f"- {label}`{item['key']}` — {'; '.join(item['issues'])}")
    lines.append("")
    return lines


def _online_markdown(payload: dict) -> list[str]:
    records = payload.get("online") or {}
    if not records:
        return []
    lines = [
        "## Online record",
        "",
        "DOI first, then the arXiv id, then a title search on Crossref, OpenAlex,",
        "Semantic Scholar, and arXiv. A result is kept only when its title agrees",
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
            if record.get("arxiv"):
                bits.append("arXiv " + record["arxiv"])
            line = f"- {label}`{key}` — " + ". ".join(bit for bit in bits if bit)
            if record.get("retracted"):
                line += ". **RETRACTED**"
            if record.get("open_url"):
                line += f". Open access: {record['open_url']}"
            if record.get("notes"):
                line += " (" + "; ".join(record["notes"]) + ")"
        elif record.get("mismatch"):
            line = (f"- {label}`{key}` — **mismatch**. {'; '.join(record.get('notes') or [])}: "
                    f"{record.get('source')} has \"{record.get('title')}\"")
        else:
            note = "; ".join(record.get("notes") or []) or "not found"
            line = f"- {label}`{key}` — not found. {note}"
        lines.append(line)
    lines.append("")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="citepair", description="Pair each citation with the passages of its source PDF."
    )
    parser.add_argument("paper", nargs="?", type=Path, help="LaTeX project directory")
    parser.add_argument("--config", type=Path, default=None, help="JSON config with paper, pdf_dir, output, report, and scope")
    parser.add_argument("--pdf-dir", type=Path, default=None,
                        help="Folder of reference PDFs (default: PAPER/references). Any file names: "
                             "PDFs are matched by bib key, then by title, then by printed number")
    parser.add_argument("--bib", action="append", default=None,
                        help="Bibliography file; repeat for several (default: read \\bibliography / \\addbibresource)")
    parser.add_argument("--aux", default=None, help="The .aux file with the printed numbers (default: beside the main .tex)")
    parser.add_argument("--bbl", default=None, help="The .bbl file (default: beside the main .tex)")
    parser.add_argument("-o", "--output", type=Path, default=None,
                        help="Worksheet path; '-' prints it instead and writes no files")
    parser.add_argument("--ref", action="append", default=None,
                        help="Only this reference: a bib key or the printed number, such as 12. Repeat or comma-separate for several")
    parser.add_argument("--report", type=Path, default=None, help="Where the agent writes the judged report")
    parser.add_argument("--file", default=None, help="Limit the run to this .tex file")
    parser.add_argument("--paragraphs", default=None,
                        help="With --file, keep the first N prose paragraphs, or a range such as 3-5")
    parser.add_argument("--lines", default=None, help="With --file, keep this inclusive line range, such as 12-40")
    parser.add_argument("--online", action="store_true",
                        help="Look up each cited work (Crossref, OpenAlex, Semantic Scholar, arXiv) and check retractions")
    parser.add_argument("--mailto", default=None,
                        help="Contact address for Crossref and OpenAlex's polite pool (default: $CITEPAIR_MAILTO)")
    parser.add_argument("--no-cache", action="store_true", help="Do not read or write the lookup cache")
    parser.add_argument("--refresh", action="store_true", help="Ignore cached lookups and fetch again")
    args = parser.parse_args(argv)
    config = load_config(args.config.resolve()) if args.config else {}
    paper = args.paper or (Path(config["paper"]).expanduser() if config.get("paper") else None)
    if paper is None:
        raise SystemExit("Give a paper directory, or a config file with \"paper\"")
    root = paper.resolve()
    if not root.is_dir():
        raise SystemExit(f"Not a directory: {root}")
    pdf_value = args.pdf_dir or (Path(config["pdf_dir"]).expanduser() if config.get("pdf_dir") else None)
    if pdf_value is None and (root / "references").is_dir():
        pdf_value = root / "references"
    pdf_dir = pdf_value.resolve() if pdf_value else None
    output = args.output or (Path(config["output"]) if config.get("output") else Path("citepair_worksheet.md"))
    cli_scope = scope_from_cli(args.file, args.paragraphs, args.lines)
    scopes = normalize_all(cli_scope or config.get("scope") or [])
    online = args.online or bool(config.get("online"))
    bib = args.bib or config.get("bib")
    if isinstance(bib, str):
        bib = [bib]
    configure_cache(enabled=not args.no_cache)
    fetcher = None
    if online:
        fetcher = Fetcher(
            mailto=args.mailto or config.get("mailto") or os.environ.get("CITEPAIR_MAILTO", ""),
            use_cache=not args.no_cache,
            refresh=args.refresh,
        )
    payload = build(
        root, pdf_dir, scopes, online=online, bib=bib,
        aux=args.aux or config.get("aux"), bbl=args.bbl or config.get("bbl"), fetcher=fetcher,
        refs=args.ref or config.get("ref"),
    )
    report = args.report or (Path(config["report"]) if config.get("report") else None)
    if report:
        payload["report"] = str(report)
    if str(output) == "-":
        sys.stdout.write(to_markdown(payload) + "\n")
        if fetcher is not None and not fetcher.mailto:
            sys.stderr.write("Set CITEPAIR_MAILTO for Crossref's polite pool.\n")
        return 0
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(to_markdown(payload), encoding="utf-8")
    json_path = output.with_suffix(".json")
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {output} ({len(payload['claims'])} appearances)")
    if fetcher is not None:
        print(f"Online lookups: {fetcher.network_calls} requests, {fetcher.cache_hits} from cache"
              + ("" if fetcher.mailto else " (set CITEPAIR_MAILTO for Crossref's polite pool)"))
    if payload.get("report"):
        print(f"Judged report path: {payload['report']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
