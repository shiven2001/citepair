# CitePair

CitePair checks a LaTeX paper against the reference PDFs you already have. Each citation appearance is kept separately: the sentence it sits in, the PDF of the cited work, and the passages of that PDF most likely to back the sentence, with page numbers. The same reference can be supported in one sentence and unsupported in another, so appearances are not merged.

It does not decide whether the source supports the claim. That judgment is for the agent reading the worksheet, because a shared keyword is not support.

CitePair is two things in one folder, `skills/citepair/`:

- `SKILL.md`, the instructions Claude Code or Cursor follow to judge citations and answer questions
- `scripts/`, the Python code that gathers the evidence (`scripts/run.py` runs it with no install)

## Use

```bash
uv tool install --editable .         # or: python3 -m pip install -e .  (needs a recent pip)
cp config.example.json config.json   # then edit the paths
citepair --config config.json
```

`config.json` is ignored by git, as is `reports/`, so your paper paths and judged reports stay local. It says which paper, where the PDFs are, where to write the worksheet, and which part of the paper to read. This checks the first two prose paragraphs of the introduction:

```json
{
  "paper": "/path/to/your-paper",
  "pdf_dir": "/path/to/your-paper/references",
  "output": "reports/intro-two-paragraphs.md",
  "report": "reports/intro-two-paragraphs.report.md",
  "scope": [
    {"file": "1_intro.tex", "paragraphs": 2}
  ]
}
```

`"paragraphs": 2` means the first two prose paragraphs. A heading on its own line does not count. `"paragraphs": [3, 5]` is an inclusive range. `"lines": [12, 40]` limits by source line instead. Leave `scope` out to read the whole paper. Several entries are allowed, and a citation is kept when it matches any of them.

The same limit can be passed on the command line, which overrides `scope` in the config:

```bash
citepair /path/to/paper \
  --pdf-dir /path/to/paper/references \
  --file 1_intro.tex --paragraphs 2 \
  -o reports/intro-two-paragraphs.md
```

The command writes the worksheet (the evidence) to `output`. The judged report is written to `report` (`--report` on the command line).

## Paper and PDFs

The paper directory needs the `.tex` sources, the bibliography, and the `.aux` or `.bbl` from the last compile, which give the printed numbers. CitePair finds them itself:

- the bibliography from `\bibliography{a,b}` or `\addbibresource{x.bib}` in the sources, else every `.bib` in the directory; a biblatex `.bbl` stands in for a missing `.bib`
- the `.aux` and `.bbl` beside the file with `\documentclass`

Override any of them with `--bib` (repeatable), `--aux`, and `--bbl`, or the `bib`, `aux`, and `bbl` config keys. natbib (numeric or author-year), plain BibTeX, and biblatex are supported, including `\citep[see][p.~3]{key}`, `\parencite`, `\textcite`, and `\cites`.

PDFs can have any names. The default folder is `references/` inside the paper. Each cited reference is matched to:

1. a file named after its bib key, such as `mills2009defect.pdf`
2. otherwise, a PDF whose first two pages carry its title (line breaks, hyphenation, ligatures, and line-numbered preprints are handled)
3. otherwise, a file named after its printed number, such as `3.pdf`, but only when its first page shows the same title

So adding or removing a citation, which shifts every later number, no longer pairs a sentence with the wrong paper. A numbered file that holds a different work is reported as `wrong_pdf`, and PDFs no reference uses are listed.

For each appearance the worksheet shows the opening of page 1 and the three passages from the whole PDF that share the most words with the citing clause (BM25 over sentence windows, with the reference list left out), each with its page number. Extracted text is cached on disk, so a rerun with a different scope takes seconds.

## Reference format

Every run checks the printed bibliography. An article needs a journal, a conference paper needs a booktitle, and a year has to be one four-digit year. A range such as `2023--2025` is reported. Entries in the bib file that are not printed are listed separately.

## Online lookup

```bash
citepair --config config.json --online
```

or set `"online": true` in the config. For each cited work, CitePair tries:

1. the DOI on Crossref, then OpenAlex (for DataCite DOIs such as Zenodo)
2. the arXiv id, from `eprint`, the DOI (`10.48550/arXiv...`), the URL, or a "arXiv preprint arXiv:..." journal field, on arXiv
3. a title search on Crossref, OpenAlex, Semantic Scholar, and arXiv

It keeps a result only when the title agrees with the bibliography entry, so the first search hit is not treated as the paper. A DOI or arXiv id that points at a different title is reported as a mismatch.

### Retractions

Every work found is checked for a retraction, withdrawal, removal, or expression of concern, using Crossref's `updated-by` field (which carries the Retraction Watch database) and OpenAlex's `is_retracted`. Flagged works are listed at the top of the worksheet.

### Being a good API citizen

```bash
export CITEPAIR_MAILTO=you@example.org      # Crossref and OpenAlex "polite pool": faster, more reliable
export SEMANTIC_SCHOLAR_API_KEY=...          # optional; without it Semantic Scholar often rate-limits
```

`--mailto` or a `mailto` config key does the same as the variable. Responses are cached for 30 days under `~/.cache/citepair` (or `$CITEPAIR_CACHE`), so a rerun does not query the APIs again. `--refresh` ignores the cache, and `--no-cache` turns it off. Requests are paced per host (arXiv asks for three seconds between calls), and a host that keeps returning 429 is skipped for the rest of the run.

This is the open-source path. SciSpace does not offer an open API for the check. An online record shows that the reference exists and can include an open-access link. It does not decide whether the reference supports the sentence. Local PDFs are still what the support judgment reads, unless the record gives an open-access PDF and no local file is present.

## Claude and Cursor

Link the skill folder once. The code ships inside it, so nothing else has to be installed if `pypdf` is available or `uv` is on the PATH:

```bash
ln -sfn "$PWD/skills/citepair" ~/.claude/skills/citepair
ln -sfn "$PWD/skills/citepair" ~/.cursor/skills/citepair
```

Then ask in plain words. A question about one citation gets a short answer in the conversation, and no file is written:

- "Does [12] support the sentences it's cited in?"
- "Check the citations in the second paragraph of the introduction."
- "Is `mills2009defect` a real reference? Was it retracted?"

A request to check the whole paper, or for a report, writes the worksheet and a judged report to `reports/`. Either way the agent quotes the source with a page number for each verdict, and suggests wording for fixes rather than editing your paper.

The agent uses the `citepair` command if it is installed, else `python3 skills/citepair/scripts/run.py`, else `uv run --no-project --with pypdf python3 skills/citepair/scripts/run.py`. If none of these can run, it reads the PDFs itself under the same rules and says that the check was less thorough.

For a single question from the command line:

```bash
citepair PAPER_DIR --ref 12 -o -                          # one reference, printed instead of saved
citepair PAPER_DIR --file 1_intro.tex --paragraphs 3-5 -o -
citepair PAPER_DIR --ref mills2009defect --online -o -    # existence, fields, retraction
```

## Verdicts

Each verdict belongs to one sentence, not to the reference as a whole.

- **supported**: a passage in the source states what this sentence says
- **partial**: same topic, but this sentence says more than the source
- **not supported**: the source does not say this, or the work is retracted
- **no data found**: that appearance has no PDF, or only a file that holds a different work

## Tests

```bash
PYTHONPATH=skills/citepair/scripts python3 -m unittest discover -s tests
```

## License

MIT. See [LICENSE](LICENSE).
