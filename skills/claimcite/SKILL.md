---
name: claimcite
description: >-
  Judges whether each cited source supports the sentence it is attached to.
  Use when the user asks to check citation support, verify that a reference
  backs a claim, or run ClaimCite on a LaTeX paper with local reference PDFs.
---

# ClaimCite

Check whether the source supports the sentence. Do not edit the paper unless the user asks.

## Run

From the tool repository:

```bash
python3 -m claimcite PAPER_DIR --pdf-dir PAPER_DIR/references -o /tmp/claimcite_worksheet.md
```

`N.pdf` is the printed reference number `N` from `main.aux`. The command only gathers evidence. It does not decide support.

## Judge

Read the worksheet. For each claim assign one verdict:

- **supported**: quote a sentence from the PDF excerpt that states the claim. The same topic is not enough.
- **partial**: the source is about the topic, but it does not state the claim as written.
- **not supported**: the source states something else, or the PDF is a different work (`wrong_pdf`).
- **uncertain**: there is no PDF, or the excerpt does not contain the part of the paper the claim depends on. Read more of that PDF before using this verdict.

A citation that only names a dataset, model, or software is supported when the PDF is that work and the described fact (name, size, year, or role) is in it.

Write the report as a list of problems first. Group the supported citations in one count. Do not change the manuscript.
