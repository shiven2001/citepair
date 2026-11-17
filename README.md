<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/shiven2001/citepair/main/docs/logo-dark.png">
  <img src="https://raw.githubusercontent.com/shiven2001/citepair/main/docs/logo-light.png" width="620" alt="CitePair: Does the cited paper actually say that?">
</picture>

[![PyPI](https://img.shields.io/pypi/v/citepair?color=2f44c8)](https://pypi.org/project/citepair/) ![Python](https://img.shields.io/badge/python-3.9%2B-3776ab) [![License: MIT](https://img.shields.io/badge/license-MIT-0b9c8f)](https://github.com/shiven2001/citepair/blob/main/LICENSE) [![Agent Skill](https://img.shields.io/badge/agent%20skill-Claude%20Code%20%C2%B7%20Codex%20%C2%B7%20Cursor-f59e0b)](https://agentskills.io)

### "A citation is a promise. Check it."

</div>

- CitePair is an open-source [Agent Skill](https://agentskills.io) that checks every citation in a LaTeX paper against the PDF it cites, one sentence at a time.
- For each sentence it quotes the passage that backs the claim, with its page number. If the source says less, says something else, or can't be found, it tells you that instead: **partial**, **not supported**, or **no data found**.
- It looks every reference up on Crossref, OpenAlex, Semantic Scholar, and arXiv, and flags references that look **hallucinated**, are **missing fields**, or were **retracted**.
- It works in Claude Code, Codex, Cursor, and any other agent that reads `SKILL.md` skills. Ask "does [12] support this sentence?" or "check every citation in the paper".
- It never edits your paper. When something should change, it suggests the wording and you decide.
- It is free and MIT licensed, and the evidence-gathering tool is plain Python with one dependency (`pypdf`).

> Note: the verdict is the AI agent's judgment, so it can be wrong. Every verdict comes with the quote and page number, so you can check it in seconds.

<p>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/shiven2001/citepair/main/docs/demo.png">
  <img src="https://raw.githubusercontent.com/shiven2001/citepair/main/docs/demo-light.png" width="760" alt="CitePair checking five citations in the demo paper: two supported with quotes and page numbers, one partial, one not supported, and one hallucinated reference whose DOI points to a different paper.">
</picture>
</p>

The output above comes from the [demo paper](https://github.com/shiven2001/citepair/tree/main/examples/demo-paper), which you can run yourself.

## Set up

```bash
git clone https://github.com/shiven2001/citepair.git
mkdir -p ~/.agents/skills
ln -sfn "$PWD/citepair/skills/citepair" ~/.agents/skills/citepair   # Codex and other agents
```

`~/.agents/skills` is the shared folder many agents read. Some use their own folder instead, so link there too:

```bash
ln -sfn "$PWD/citepair/skills/citepair" ~/.claude/skills/citepair   # Claude Code
ln -sfn "$PWD/citepair/skills/citepair" ~/.cursor/skills/citepair   # Cursor
```

For any other agent, link `skills/citepair` into its skills folder. An agent without skill support can still use it: ask it to read `skills/citepair/SKILL.md` and follow it.

It needs Python 3.9 or later with `pypdf`, or `uv`. Nothing else has to be installed.

## Use

1. Compile the paper once, so the `.aux` or `.bbl` file exists.
2. Put the PDFs of the cited works in a `references/` folder inside the paper. File names do not matter: each PDF is matched by its bib key or its title.
3. Ask in plain words:

- "Does [12] support the sentences it's cited in?"
- "Check the citations in the second paragraph of the introduction."
- "Is mills2009defect a real reference? Was it retracted?"
- "Check every citation in the paper and write a report."

A question about one citation is answered in the conversation. A full check writes a report to `reports/`.

To try it first, run `examples/demo-paper/fetch-pdfs.sh` and ask: "Check the citations in examples/demo-paper."

## Verdicts

Each sentence gets its own verdict, because one source can support one sentence and not another.

- **supported**: the source states the claim (quoted, with its page number)
- **partial**: the source covers the topic, but the sentence says more than the source does
- **not supported**: the source says something else, or the work was retracted
- **no data found**: no PDF, or the PDF is a different work

References are looked up on Crossref, OpenAlex, Semantic Scholar, and arXiv. A reference counts as hallucinated only when its DOI or arXiv id points to a different paper, or when nothing close to it exists.

## Limitations

- **LaTeX only.** Word, Google Docs, and Markdown papers are not supported.
- **You supply the PDFs.** It does not download papers for you, so a reference without a local PDF gets no data found.
- **The agent can be wrong.** The verdict is the AI agent's judgment. It always shows the quote and page number so you can check it in seconds.
- **Text only.** A claim stated only in a figure, table, or equation, or a scanned PDF with no text layer, usually comes back as no data found.
- **Not every real reference has a record.** Software, datasets, and standards often have none. They are marked not confirmed, never hallucinated.
- **What leaves your machine.** Online lookups send only reference titles, DOIs, and arXiv ids, plus your email if you set `CITEPAIR_MAILTO`. Your paper's text is read by whichever AI agent you use.

## Command line (optional)

```bash
pip install citepair
citepair PAPER_DIR --ref 12 -o -                         # one reference, printed
citepair PAPER_DIR --file 1_intro.tex --paragraphs 2 -o -
citepair PAPER_DIR --online -o reports/paper.md          # whole paper, with online lookups
```

The tool collects the evidence. The agent decides the verdict. `citepair --help` lists every option, and `config.example.json` shows the same settings as a config file. For faster online lookups, set `CITEPAIR_MAILTO=you@example.org`.

## Tests

```bash
PYTHONPATH=skills/citepair/scripts python3 -m unittest discover -s tests
```

## License

MIT. See [LICENSE](https://github.com/shiven2001/citepair/blob/main/LICENSE).
