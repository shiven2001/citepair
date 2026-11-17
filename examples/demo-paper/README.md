# Demo paper

A five-sentence paper for trying CitePair. It cites three real arXiv papers and one reference that was made up on purpose.

```bash
./fetch-pdfs.sh     # downloads the three arXiv PDFs into references/
```

Then ask your agent: "Check the citations in examples/demo-paper." You should get:

| Line | Reference | Verdict |
| --- | --- | --- |
| `main.tex:11` | [1] Attention Is All You Need | supported (p. 1) |
| `main.tex:12` | [2] Deep Residual Learning | partial: the paper explores over 1000 layers on CIFAR-10, but never calls them a standard |
| `main.tex:14` | [3] Adam | supported (p. 1) |
| `main.tex:15` | [3] Adam | not supported: an optimizer paper says nothing about pre-training encoders |
| `main.tex:16` | [4] smith2021citecheck | hallucinated: its DOI resolves to a different paper |

`main.aux` and `main.bbl` are included, so you do not need to compile. To rebuild them, run `latexmk -pdf main.tex`.
