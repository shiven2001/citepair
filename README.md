# ClaimCite

ClaimCite checks a LaTeX paper against the reference PDFs you already have. For each citation it keeps the sentence the citation is attached to and the text of `N.pdf`, where `N` is the reference number printed in the paper.

It does not decide whether the source supports the claim. That judgment is for the agent reading the worksheet, because a shared keyword is not support.

## Use

```bash
pip install -e .
python3 -m claimcite /path/to/paper --pdf-dir /path/to/paper/references -o /tmp/claimcite_worksheet.md
```

The paper directory needs the `.tex` files, the `.bib` file, and `main.aux` from the last compile. PDFs are named `1.pdf`, `2.pdf`, and so on.

## Claude and Cursor

The skill is `skills/claimcite`. Install it once:

```bash
ln -sfn "$PWD/skills/claimcite" ~/.claude/skills/claimcite
ln -sfn "$PWD/skills/claimcite" ~/.cursor/skills/claimcite
```

Then ask either agent to check whether the citations support the sentences. The agent runs the command above and judges each claim from the PDF excerpt.

## Verdicts

- **supported**: a passage in the source states the claim
- **partial**: same topic, but the sentence says more than the source
- **not supported**: the source does not say this, or the PDF is a different work
- **uncertain**: the PDF is missing, or the excerpt does not reach the relevant part

## Tests

```bash
python3 -m unittest tests/test_claimcite.py
```
