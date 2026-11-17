# CitePair

An [Agent Skill](https://agentskills.io) that checks whether each citation in a LaTeX paper is backed by the source it cites. It works with any AI agent that supports skills, such as Claude Code, Codex, and Cursor.

For every sentence with a citation, it opens the cited PDF and quotes the passage that supports the claim, with its page number, or says that it found none. It also flags references that are missing fields, that look made up, or that were retracted.

It never edits your paper. When something should change, it suggests the wording and you apply it.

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

## Verdicts

Each sentence gets its own verdict, because one source can support one sentence and not another.

- **supported**: the source states the claim (quoted, with its page number)
- **partial**: the source covers the topic, but the sentence says more than the source does
- **not supported**: the source says something else, or the work was retracted
- **no data found**: no PDF, or the PDF is a different work

References are looked up on Crossref, OpenAlex, Semantic Scholar, and arXiv. A reference counts as hallucinated only when its DOI or arXiv id points to a different paper, or when nothing close to it exists.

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

MIT. See [LICENSE](LICENSE).
