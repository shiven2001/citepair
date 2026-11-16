---
name: claimcite
description: >-
  Judges whether each cited source supports the sentence it is attached to,
  checks that the bibliography fields are complete, and checks whether each
  reference exists or is hallucinated. Use when the user asks to check
  citation support, verify that a reference backs a claim, check reference
  format, ask whether a citation is real, or ask whether a cited paper was
  retracted. Look the reference up on Crossref, OpenAlex, Semantic Scholar,
  and arXiv, and use a local PDF when one is present. A matching record or
  PDF means the reference exists. No record is not enough to call it
  hallucinated. A DOI or arXiv id that resolves to a different work is.
---

# ClaimCite

Check whether the source supports the sentence it is attached to, whether each reference exists or is hallucinated, and whether any cited work was retracted. Do not edit the paper unless the user asks.

## Run

Check that the command is installed with `claimcite --help`. If it is not found, tell the user to install ClaimCite (`uv tool install --editable .` or `python3 -m pip install -e .` from a clone of the ClaimCite repository) and stop. Do not reimplement the tool.

Use a config file when the user names a part of the paper, such as the first two paragraphs of the introduction. If the user has no config, write one (for example `claimcite.json` beside the paper, unless they name another place) with the fields below. Edit `scope` to match what they asked, then run only that:

```bash
claimcite --config claimcite.json
```

Relative `output` and `report` paths are resolved from the current directory.

Config fields:

- `paper`: the LaTeX project directory
- `pdf_dir`: the folder of reference PDFs (default: `references/` inside the paper). File names do not matter. Each reference is matched to a file named after its bib key (`mills2009defect.pdf`), then to a PDF whose first pages carry its title, then to a file named after its printed number (`3.pdf`), which is used only when its first page shows the same title.
- `bib`, `aux`, `bbl`: optional paths. By default the bibliography comes from `\bibliography{...}` or `\addbibresource{...}` in the sources, and the `.aux` and `.bbl` files sit beside the main `.tex`. natbib, plain BibTeX, and biblatex all work. Compile the paper first so the `.aux` or `.bbl` exists; without them there are no printed numbers.
- `output`: worksheet path (evidence only)
- `report`: where the judged report is written
- `online`: `true` to look references up online (same as `--online`)
- `scope`: list of limits. `{"file": "1_intro.tex", "paragraphs": 2}` is the first two prose paragraphs. A heading alone does not count as a paragraph. `{"file": "1_intro.tex", "paragraphs": [3, 5]}` or `{"file": "2_methodology.tex", "lines": [1, 40]}` selects a range. Omit `scope` for the whole paper.

A command-line limit overrides the config scope:

```bash
claimcite PAPER_DIR --file 1_intro.tex --paragraphs 2 -o reports/intro-two-paragraphs.md --report reports/intro-two-paragraphs.report.md
```

Other flags: `--pdf-dir`, `--bib` (repeatable), `--aux`, `--bbl`. The command gathers evidence. It does not decide support.

Run with `--online` when checking whether a reference exists or was retracted. The lookup tries the DOI on Crossref (then OpenAlex, for DataCite DOIs such as Zenodo), the arXiv id on arXiv, then a title search on Crossref, OpenAlex, Semantic Scholar, and arXiv. A hit is kept only when its title agrees with the bibliography title. SciSpace is not a source: it has no open API for this. Lookups are cached on disk, so reruns are fast; `--refresh` fetches again. If the command prints a hint about `CLAIMCITE_MAILTO`, pass it on to the user once. Do not set it yourself. An open-access URL in the online record may be read when the local PDF is missing. An online hit shows that the reference exists. It does not show that the reference supports the sentence.

If the worksheet has a "Retractions and notices" section, report it first, before everything else. A retracted, withdrawn, or removed work does not support any sentence. An expression of concern is reported, and the support verdict is judged as usual.

The worksheet always has a "Reference format" section. Report those problems on their own, ahead of the support verdicts. A missing year or booktitle is not a support verdict.

Judge only the appearances in the worksheet. Do not judge citations outside the scope. Each worksheet section is one appearance: one reference key in one sentence. The same reference number can appear in several sections.

Write the judged report to the `report` path printed by the command, and tell the user that path.

## Judge each appearance on its own

Each section shows the opening of page 1 and up to three passages ranked by the words they share with the clause, each with its page number. The ranking is a search aid, not a verdict: a top passage can share words and still say something else. Read them and decide.

Walk the worksheet in order. Give every section its own verdict. A reference that is supported in one sentence can be partial or not supported in a later sentence. Do not merge those into one verdict, and do not open the report with one line per reference number.

When one sentence cites several sources, keep the sentence once and give each source its own verdict for the clause that source is attached to.

Verdicts:

- **supported**: quote a sentence from the excerpt that states this appearance's claim, with its page number. The same topic is not enough.
- **partial**: the source is about the topic, but this sentence says more than the source does.
- **not supported**: the source states something else, or the work is retracted.
- **no data found**: `pdf_status` is `no_pdf`, `wrong_pdf`, `unreadable`, or `missing_bib`, or the excerpt does not reach the part of the source the claim needs. Do not guess from the title. For `wrong_pdf`, say which file holds a different work, so the user can fix the folder. A misfiled PDF is not evidence that the reference is hallucinated.

A citation that only names a dataset, model, or software is supported when the PDF is that work and the fact stated in this sentence (name, size, year, or role) is in it.

## Report

Use this shape, in paper order. Quote the sentence. State the verdict for that appearance only.

```
`file.tex:line`
> The sentence as printed, with the citation in it.

- [N] key — supported. The PDF says (p. 3) "...".
- [M] key — partial. The PDF covers X. This sentence also says Y.
```

Do not replace this list with a count of supported references. Do not change the manuscript.

After the support verdicts, add a reference-record section for every printed reference. Write it as a plain markdown table. Do not use HTML, and do not color the verdicts. One row per printed reference, in citation order. Columns are Reference, Verdict, and What to fix. When the verdict is correct, What to fix is `-`. Otherwise say what disagrees and give the record's value. correct means the fields agree with the online record (Crossref, OpenAlex, Semantic Scholar, or arXiv). not correct means a field does not. A hallucinated reference is not correct: the What to fix cell says it is hallucinated and names the different work. Do not use that hit as a correction. close means the same work, with a year off by one or a second DOI. This section does not change the support verdicts.

Existence is separate from support and from field correctness:

- **exists**: an online record is this work (same DOI or arXiv id, or the title agrees and the author surnames overlap), or the local PDF is this work. An arXiv-only preprint that arXiv returns exists.
- **not confirmed**: there is no trusted record and no matching PDF, or a lookup failed (rate limit, network error). Software, standards, datasets, and the authors' own releases often have no Crossref row. Say not confirmed. Do not call these hallucinated.
- **hallucinated**, reported under not correct: the entry is not a real work. Use this when the online record is marked **mismatch** (the DOI or arXiv id resolves to a different title), or the title, authors, and year match no record and the nearest hit is a different work. Name that hit and say it is not this reference. Do not offer it as a correction.

A reference can exist and still fail to support the sentence.

Count the verdicts for the paper being checked. Do not copy counts from an earlier report.

```
## Reference record

2 correct, 2 not correct, 1 not confirmed.

| Reference | Verdict | What to fix |
| --- | --- | --- |
| [1] key | correct | - |
| [2] key | not correct | Missing booktitle. Correct booktitle: the record venue. |
| [3] key | not correct | Hallucinated. The DOI resolves to a different paper (its title). That hit is not used as a correction. |
| [4] key | not confirmed | No matching record on Crossref, OpenAlex, Semantic Scholar, or arXiv, and no local PDF. |
| [5] key | not correct | Retracted (2010, notice doi ...). Replace or remove this citation. |
```
