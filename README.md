# ClaimCite

ClaimCite checks a LaTeX paper against the reference PDFs you already have. Each citation appearance is kept separately: the sentence it sits in, and the text of `N.pdf`, where `N` is the reference number printed in the paper. The same reference can be supported in one sentence and unsupported in another, so appearances are not merged.

It does not decide whether the source supports the claim. That judgment is for the agent reading the worksheet, because a shared keyword is not support.

## Use

```bash
pip install -e .
cp config.example.json config.json   # then edit the paths
claimcite --config config.json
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
claimcite /path/to/paper \
  --pdf-dir /path/to/paper/references \
  --file 1_intro.tex --paragraphs 2 \
  -o reports/intro-two-paragraphs.md
```

The paper directory needs the `.tex` files, the `.bib` file, and `main.aux` from the last compile. PDFs are named `1.pdf`, `2.pdf`, and so on. The command writes the worksheet (the evidence) to `output`. The judged report is written to `report`.

## Reference format

Every run checks the printed bibliography. An article needs a journal, a conference paper needs a booktitle, and a year has to be one four-digit year. A range such as `2023--2025` is reported. Entries in the bib file that are not printed are listed separately.

## Online lookup

```bash
claimcite --config config.json --online
```

or set `"online": true` in the config. For each cited work, ClaimCite asks Crossref and then OpenAlex. It keeps a result only when the title agrees with the bibliography entry, so the first search hit is not treated as the paper. A DOI that points at a different title is reported as a mismatch.

This is the open-source path. SciSpace does not offer an open API for the check. An online record shows that the reference exists and can include an open-access link. It does not decide whether the reference supports the sentence. Local PDFs are still what the support judgment reads, unless the record gives an open-access PDF and no local file is present.

## Claude and Cursor

The skill is `skills/claimcite`. It calls the `claimcite` command, so install the package first (`pip install -e .` above). Then link the skill once:

```bash
ln -sfn "$PWD/skills/claimcite" ~/.claude/skills/claimcite
ln -sfn "$PWD/skills/claimcite" ~/.cursor/skills/claimcite
```

Then ask either agent to check whether the citations support the sentences. The agent runs the command above and judges each appearance from the PDF excerpt. It does not give one verdict per reference number.

## Verdicts

Each verdict belongs to one sentence, not to the reference as a whole.

- **supported**: a passage in the source states what this sentence says
- **partial**: same topic, but this sentence says more than the source
- **not supported**: the source does not say this, or the PDF is a different work
- **no data found**: that appearance has no PDF

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
```

## License

MIT. See [LICENSE](LICENSE).
