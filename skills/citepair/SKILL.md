---
name: citepair
description: >-
  Judges whether a cited source supports the sentence it is attached to,
  checks that bibliography fields are complete, checks whether a reference
  exists or is hallucinated, and checks whether a cited paper was retracted.
  Use for a quick question ("does [12] support this sentence?", "is this
  reference real?", "was this paper retracted?") or a full check of a LaTeX
  paper's citations. Looks references up on Crossref, OpenAlex, Semantic
  Scholar, and arXiv, and reads local PDFs. A matching record or PDF means
  the reference exists. No record is not enough to call it hallucinated. A
  DOI or arXiv id that resolves to a different work is.
license: MIT
compatibility: >-
  Any agent that can read files and run shell commands. Needs Python 3.9+
  with pypdf, or uv. Online checks need network access.
---

# CitePair

Check whether a source supports the sentence it is attached to, whether a reference exists or is hallucinated, and whether a cited work was retracted.

## Never edit the paper

This skill reads the paper. It never writes to it. Do not change the `.tex` files, the `.bib`, the `.aux` or `.bbl`, or the PDFs, and do not move, rename, or delete anything in the paper directory or its `references/` folder.

- When something should change, put it in the reply as old → new wording, with the file and line, and let the user apply it.
- If the user pastes fixes from a report, or says "fix these" or "apply these", answer with the old → new wording. That is still not a request to edit the file.
- Write to the manuscript only when the user says in plain words to edit that file. If you are unsure, ask first.
- Reports and worksheets go outside the paper directory, for example in `reports/` in the working directory.

## Fix the sentence, not the citation

This skill checks what the author already cited. It never looks for a new source to prop up a claim.

- **partial**: suggest rewording the sentence so it claims only what the source says. Name the part the source does not cover, and say it needs a source the author has read, or should be cut.
- **not supported**: suggest removing the citation, or rewording the sentence to what the source does say, if that still fits the paper.
- **hallucinated** or **retracted**: suggest removing the citation. Do not offer the nearest search hit or any other paper as the replacement.
- Do not search for, suggest, or add another paper to support a claim. If the user asks for one, say that any replacement should be a paper they have read and that states the claim, and that they can rerun this check after adding it.

## Pick the mode

- **Quick answer**: the user asks about one citation, one sentence, one paragraph, or whether one reference is real or retracted. Run the tool on just that and answer in the conversation. Do not write a report file.
- **Full check**: the user asks to check the whole paper, a section, or "all citations", or asks for a report. Write the worksheet and the judged report to files and give the user the report path.

When unsure, give a quick answer and offer the full check.

## Run the tool

The tool gathers evidence: the citing sentence, the matching PDF, the best passages with page numbers, and online records. It does not decide support; you do. Use the first of these that works, and call it `CC` below:

1. `citepair` on the PATH (check with `citepair --help`).
2. `python3 <skill-dir>/scripts/run.py`, where `<skill-dir>` is this skill's base directory. The code ships inside the skill. It needs `pypdf`; if `run.py` says pypdf is missing, use the next option.
3. `uv run --no-project --with pypdf python3 <skill-dir>/scripts/run.py`, which fetches pypdf for that run and installs nothing.

If none works (no Python 3.9+, no pypdf, and no uv), use **Without the tool** below. Do not install packages into the user's Python without asking.

The paper directory needs the `.tex` sources, the bibliography, and the `.aux` or `.bbl` from the last compile, which give the printed numbers. The tool finds them itself. PDFs live in `references/` inside the paper unless `--pdf-dir` says otherwise. File names do not matter: each reference is matched to a file named after its bib key, then to a PDF whose first pages carry its title, then to a file named after its printed number (used only when its first page shows the same title).

Options:

- `--ref 12` or `--ref mills2009defect`: only that reference (printed number or bib key; repeat or comma-separate for several). It also works for a reference that is in the `.bib` but not cited.
- `--file 1_intro.tex` with `--paragraphs 2` (the first two prose paragraphs; a heading alone does not count), `--paragraphs 3-5` (a range), or `--lines 12-40`.
- `--online`: look the reference up online and check for retractions. Use it whenever the question is about existence, correct fields, or retraction. Lookups are cached; `--refresh` fetches again. If the tool prints a hint about `CITEPAIR_MAILTO`, pass it on to the user once and do not set it yourself.
- `-o -`: print the worksheet to the conversation instead of writing files.
- `--bib` (repeatable), `--aux`, `--bbl`, `--pdf-dir`: override what the tool finds.
- `--config file.json`: the same settings as JSON (`paper`, `pdf_dir`, `bib`, `aux`, `bbl`, `output`, `report`, `online`, `ref`, and `scope`, a list such as `[{"file": "1_intro.tex", "paragraphs": [3, 5]}]`). Command-line options override it.

## Quick answer

Run only what the question needs, printed to the conversation:

```bash
CC PAPER_DIR --ref 12 -o -                                   # does [12] support the sentences it is cited in?
CC PAPER_DIR --file 1_intro.tex --lines 30-34 --ref 12 -o -  # [12] in one sentence or paragraph
CC PAPER_DIR --ref mills2009defect --online -o -             # is this reference real, correct, not retracted?
CC PAPER_DIR --file 2_methodology.tex --paragraphs 1 -o -    # every citation in one paragraph
```

Reply in the conversation. For each appearance: the location, the sentence, and the verdict with its quote and page, in the shape under **Report**. For an existence question, give the existence verdict, the record that shows it (source, title, year, DOI or arXiv id), any field that disagrees with the record and its correct value, and any retraction. Keep it short; do not add a reference-record table for the whole paper.

## Full check

```bash
CC PAPER_DIR --online -o reports/whole-paper.md --report reports/whole-paper.report.md
```

Add `--file` and `--paragraphs` or `--lines` when the user names a section. Do not overwrite an earlier judged report: pick a new name if the file exists. The worksheet can be large; read it in parts. Judge every appearance, write the judged report to the `--report` path in the shape under **Report**, and tell the user that path and the verdict counts.

Order of the report: retractions and notices first, then reference-format problems, then the support verdicts in paper order, then the reference-record table.

## Without the tool

Use this only when the tool cannot run. Start the answer with: "Checked without the CitePair tool, so PDF matching, passage search, and online lookups were done by hand and are less thorough."

1. Find the citing sentence: search the `.tex` files for the bib key inside `\cite...{...}` and read the whole sentence. Find the printed number in the `.aux` (`\bibcite{key}{12}`) or the order of the `.bbl` if the user gave a number.
2. Find the PDF: a file named after the bib key, else a PDF whose first page carries the reference's title. Read that first page to confirm it is the cited work before using it. A file named after the number is not enough: numbers shift when citations are added or removed.
3. Read the parts of the PDF that could hold the claim (abstract, results, the section the claim is about), not only page 1, and note page numbers.
4. For existence, query Crossref (`https://api.crossref.org/works/<doi>` or `https://api.crossref.org/works?query.bibliographic=<title>&rows=5`) and OpenAlex, or arXiv for preprints, if you can fetch URLs. Accept a hit only when the title agrees and an author surname matches. Check the Crossref record's `updated-by` field for a retraction. If you cannot fetch, say existence was not checked.
5. Apply the same verdicts and report shape below.

## Judge each appearance on its own

Each worksheet section is one appearance: one reference key in one sentence. It shows the opening of page 1 and up to three passages ranked by the words they share with the clause, each with its page number. The ranking is a search aid, not a verdict: a top passage can share words and still say something else. If another section for the same reference shows a passage that settles this claim, you may use it.

Give every appearance its own verdict. A reference that is supported in one sentence can be partial or not supported in another. When one sentence cites several sources, keep the sentence once and give each source its own verdict for the clause it is attached to. Judge only appearances in the scope that was run.

Verdicts:

- **supported**: quote a sentence from the source that states this appearance's claim, with its page number. The same topic is not enough.
- **partial**: the source is about the topic, but this sentence says more than the source does. Say what the source covers and what it does not.
- **not supported**: the source states something else, or the work is retracted.
- **no data found**: `pdf_status` is `no_pdf`, `wrong_pdf`, `unreadable`, or `missing_bib`, or the passages do not reach the part of the source the claim needs. Do not guess from the title. For `wrong_pdf`, say which file holds a different work, so the user can fix the folder. A misfiled PDF is not evidence that the reference is hallucinated.

A citation that only names a dataset, model, or software is supported when the PDF is that work and the fact stated in this sentence (name, size, year, or role) is in it.

A retracted, withdrawn, or removed work does not support any sentence; report it before everything else. An expression of concern is reported, and support is judged as usual. Reference-format problems (a missing year or booktitle) are reported on their own, never as a support verdict.

The worksheet's format section also lists two housekeeping findings. Report them with the format problems:

- **The same work printed more than once**, under different bib keys (same DOI or same title). Suggest keeping one key and citing it everywhere.
- **Links that came through a chat tool**: a `utm_source=chatgpt.com` style tag, or a link to a chat page. Suggest removing the tag or the link before submitting. A real paper found through a chat tool carries the same tag, so this says nothing about whether the reference is right or how the paper was written. Never present it as evidence of fabrication or AI use, and do not change any verdict because of it.

## Report

Use this shape, in paper order. Quote the sentence. State the verdict for that appearance only.

```
`file.tex:line`
> The sentence as printed, with the citation in it.

- [N] key — supported. The PDF says (p. 3) "...".
- [M] key — partial. The PDF covers X. This sentence also says Y.
```

Do not replace this list with a count of supported references. When suggesting a fix, give the replacement wording for the sentence in the reply, as described under **Fix the sentence, not the citation**; do not edit the paper.

In a full check, after the support verdicts, add a reference-record section for every printed reference: a plain markdown table, no HTML, no colours, one row per printed reference in citation order, with columns Reference, Verdict, and What to fix. When the verdict is correct, What to fix is `-`; otherwise say what disagrees and give the record's value.

- **correct**: the fields agree with the online record (Crossref, OpenAlex, Semantic Scholar, or arXiv).
- **close**: the same work, with a year off by one, another edition, or a second DOI.
- **not correct**: a field disagrees, a required field is missing, the work is retracted, or the reference is hallucinated.
- **not confirmed**: no trusted record and no matching PDF, or a lookup failed (rate limit, network error).

Existence is separate from support and from field correctness:

- **exists**: an online record is this work (same DOI or arXiv id, or the title agrees and an author surname matches), or the local PDF is this work. An arXiv-only preprint that arXiv returns exists.
- **not confirmed**: no record was found by the routes tried, or the nearest hit is a different work. Say "no record found on Crossref, OpenAlex, Semantic Scholar, or arXiv" and list the routes that were tried. Software, standards, datasets, books, theses, very recent papers, and the authors' own releases often have no record. Not finding a record is never evidence that a reference was made up.
- **hallucinated**: only when the online record is marked **mismatch**: the reference's own DOI or arXiv id resolves to a different work. Quote both titles, the one in the bib and the one the identifier points to, so the reader can see the disagreement. Do not offer that work as a correction. Never use this verdict, or words like "fake" or "fabricated", for a reference that simply has no record.

A reference can exist and still fail to support the sentence. Count the verdicts for the paper being checked; do not copy counts from an earlier report.

```
## Reference record

2 correct, 2 not correct, 1 not confirmed.

| Reference | Verdict | What to fix |
| --- | --- | --- |
| [1] key | correct | - |
| [2] key | not correct | Missing booktitle. Correct booktitle: the record venue. |
| [3] key | not correct | Hallucinated. The DOI resolves to a different paper (its title). That hit is not used as a correction. |
| [4] key | not confirmed | No matching record on Crossref, OpenAlex, Semantic Scholar, or arXiv, and no local PDF. |
| [5] key | not correct | Retracted (2010, notice doi ...). Remove this citation. |
```
