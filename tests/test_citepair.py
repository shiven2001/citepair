import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pdfutil import write_pdf  # noqa: E402

from citepair.bib import BibEntry, arxiv_id, parse_aux, parse_aux_numbers, parse_bbl, parse_bib  # noqa: E402
from citepair.cli import build, to_markdown  # noqa: E402
from citepair.fetch import Fetcher  # noqa: E402
from citepair.formatcheck import chat_links, check_entry, duplicate_groups  # noqa: E402
from citepair.online import choose, lookup_entry, title_score  # noqa: E402
from citepair.pdfmatch import index_pdfs, match_all  # noqa: E402
from citepair.pdftext import configure_cache, rank_passages, title_in_text, title_strength  # noqa: E402
from citepair.project import aux_file, bbl_file, bib_files, main_tex  # noqa: E402
from citepair.scope import claim_in_scope, normalize_all  # noqa: E402
from citepair.tex import extract_claims, iter_cites  # noqa: E402

configure_cache(enabled=False)


BIB = r"""
@comment{
@ARTICLE{samplekey,
  title = {Sample article title}
}
}

@ARTICLE{mills2009defect,
  author  = {Mills, Anthony and Williams, Peter},
  title   = {Defect Costs in Residential Construction},
  year    = {2009},
  doi     = {10.1061/(ASCE)0733-9364(2009)135:1(12)}
}
"""

TEX = r"""
Cracks can mark movement. If they remain undetected, they can lead to
expensive warranty claims~\cite{mills2009defect}. Next sentence.

Pavement models transfer poorly to buildings~\cite{crackseg9k}.

Spencer reviews inspection~\cite{spencer}.
Pixel labels are scarce~\cite{spencer}.
Robots carry cameras~\cite{quicabot,panasonic}.
"""


class ParseTests(unittest.TestCase):
    def test_comment_is_not_an_entry(self):
        entries = parse_bib(BIB)
        self.assertNotIn("samplekey", entries)
        self.assertEqual(entries["mills2009defect"].get("year"), "2009")
        self.assertIn("ASCE", entries["mills2009defect"].get("doi"))

    def test_aux_numbers(self):
        numbers = parse_aux_numbers(r"\bibcite{mills2009defect}{{3}{2009}{{Mills}}{{}}}")
        self.assertEqual(numbers["mills2009defect"], 3)

    def test_claim_sentence(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "intro.tex"
            path.write_text(TEX, encoding="utf-8")
            claims = extract_claims(path)
        self.assertEqual(claims[0].key, "mills2009defect")
        self.assertIn("warranty claims", claims[0].clause)
        self.assertNotIn("Next sentence", claims[0].sentence)
        self.assertEqual(claims[1].key, "crackseg9k")

    def test_each_appearance_stays_separate(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "intro.tex"
            path.write_text(TEX, encoding="utf-8")
            claims = extract_claims(path)
        spencer = [c for c in claims if c.key == "spencer"]
        self.assertEqual(len(spencer), 2)
        self.assertIn("reviews inspection", spencer[0].sentence)
        self.assertIn("Pixel labels", spencer[1].sentence)
        self.assertNotEqual(spencer[0].sentence, spencer[1].sentence)
        shared = [c for c in claims if c.key in {"quicabot", "panasonic"}]
        self.assertEqual(len(shared), 2)
        self.assertEqual(shared[0].sentence, shared[1].sentence)

    def test_paragraphs_skip_a_heading_and_can_limit_the_run(self):
        text = (
            "\\section{Introduction}\n\n"
            "First paragraph cites~\\cite{a}.\n\n"
            "Second paragraph cites~\\cite{b}.\n\n"
            "Third paragraph cites~\\cite{c}.\n"
        )
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "1_intro.tex"
            path.write_text(text, encoding="utf-8")
            claims = extract_claims(path)
        self.assertEqual([c.key for c in claims], ["a", "b", "c"])
        self.assertEqual([c.paragraph for c in claims], [1, 2, 3])
        scope = normalize_all([{"file": "1_intro.tex", "paragraphs": 2}])
        kept = [c.key for c in claims if claim_in_scope(c, scope)]
        self.assertEqual(kept, ["a", "b"])
        from citepair.scope import scope_from_cli
        ranged = normalize_all(scope_from_cli("1_intro.tex", "2-3", None))
        self.assertEqual([c.key for c in claims if claim_in_scope(c, ranged)], ["b", "c"])
        first = normalize_all(scope_from_cli("1_intro.tex", "1", None))
        self.assertEqual([c.key for c in claims if claim_in_scope(c, first)], ["a"])

    def test_format_flags_a_missing_year_and_booktitle(self):
        clean = BibEntry("mills", "article", {
            "title": "Defect Costs in Residential Construction",
            "author": "Mills, Anthony",
            "year": "2009",
            "journal": "Journal of Construction Engineering and Management",
            "doi": "10.1061/(ASCE)0733-9364(2009)135:1(12)",
        })
        self.assertEqual(check_entry(clean), [])
        missing = BibEntry("isaac", "misc", {"author": "NVIDIA", "title": "Isaac Sim"})
        self.assertIn("missing year", check_entry(missing))
        ranged = BibEntry("ui", "misc", {"author": "A", "title": "Tool", "year": "2023--2025"})
        self.assertTrue(any("range" in issue for issue in check_entry(ranged)))
        synthia = BibEntry("SYNTHIA", "inproceedings", {
            "author": "Ros, German",
            "title": "The SYNTHIA Dataset",
            "year": "2016",
            "doi": "10.1109/CVPR.2016.352",
        })
        self.assertIn("inproceedings missing booktitle", check_entry(synthia))

    def test_online_match_rejects_a_different_title(self):
        items = [
            ("Why Do Buildings Matter? A review of housing policy.", {"id": "wrong"}),
            ("Why do buildings crack?", {"id": "right"}),
        ]
        chosen, score = choose("Why do buildings crack?", items)
        self.assertEqual(chosen["id"], "right")
        self.assertGreaterEqual(score, 0.75)
        rejected, low = choose(
            "SegFormer: Simple and Efficient Design for Semantic Segmentation with Transformers",
            [("Dynamically Pruning Segformer for Efficient Semantic Segmentation", {"id": "other"})],
        )
        self.assertIsNone(rejected)
        self.assertLess(low, 0.75)
        self.assertLess(
            title_score("Blender", "BlenderProc: a procedural pipeline for photorealistic rendering"),
            0.75,
        )

    def test_search_hit_needs_a_shared_author(self):
        # Real false hits from a title search: a short title names many works.
        self.assertIsNone(choose("Isaac Sim", [("Isaac Newton as a Probabilist", {}, ["Stephen M. Stigler"])],
                                 "{NVIDIA}")[0])
        self.assertIsNone(choose("Unreal Engine", [("Unreal Engine 5 - Endless Runner", {}, [])], "{Epic Games}")[0])
        self.assertIsNone(choose(
            "Segmentation Models Pytorch",
            [("Automated Fracture Detection Using the Segmentation-Models-PyTorch Framework", {}, ["A. Someone"])],
            "Iakubovskii, Pavel")[0])
        self.assertIsNotNone(choose(
            "Defect Costs in Residential Construction",
            [("Defect Costs in Residential Construction", {}, ["Anthony Mills", "Peter Williams"])],
            "Mills, Anthony and Williams, Peter")[0])

    def test_title_match_rejects_a_different_paper(self):
        self.assertTrue(title_in_text(
            "Defect Costs in Residential Construction",
            "Defect Costs in Residential Construction. Anthony Mills.",
        ))
        self.assertFalse(title_in_text(
            "Why do buildings crack?",
            "Why Do Buildings Matter? A review of housing policy.",
        ))
        self.assertFalse(title_in_text(
            "SegFormer: Simple and Efficient Design for Semantic Segmentation with Transformers",
            "Dynamically Pruning Segformer for Efficient Semantic Segmentation",
        ))


class CitationCommandTests(unittest.TestCase):
    def test_natbib_and_biblatex_commands(self):
        text = (
            r"As shown \citep[see][p.~3]{a,b}, and \parencite{c}. \textcite{d} said "
            r"\cites[x]{e}[y]{f,g}. \nocite{z} \citeauthor*{h} \setcitestyle{numbers}"
        )
        self.assertEqual([keys for _, _, keys in iter_cites(text)],
                         [["a", "b"], ["c"], ["d"], ["e", "f", "g"], ["h"]])

    def test_author_year_sentence(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "intro.tex"
            path.write_text("Defects are costly \\citep[e.g.][]{mills}. \\citet{cha} train a CNN.\n")
            claims = extract_claims(path)
        self.assertEqual([c.key for c in claims], ["mills", "cha"])
        self.assertIn("Defects are costly", claims[0].sentence)
        self.assertIn("train a CNN", claims[1].sentence)


    def test_heading_on_the_line_above_is_not_in_the_sentence(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "intro.tex"
            path.write_text(
                "\\section{Introduction}\\label{sec:introduction}\n"
                "Quality assessment matters~\\cite{a}. Cracks are\nsigns of movement~\\cite{b}.\n"
            )
            claims = extract_claims(path)
        self.assertEqual(claims[0].sentence, "Quality assessment matters [CITE].")
        self.assertEqual(claims[1].sentence, "Cracks are signs of movement [CITE].")


class BibliographyTests(unittest.TestCase):
    def test_aux_label_styles(self):
        labels = parse_aux(
            r"\bibcite{nat}{{3}{2009}{{Mills and Williams}}{{}}}"
            r"\bibcite{plain}{7}"
            r"\bibcite{alpha}{Mil09}"
        )
        self.assertEqual(labels["nat"].number, 3)
        self.assertEqual(labels["nat"].cite_as, "Mills and Williams 2009")
        self.assertEqual(labels["plain"].label, "7")
        self.assertEqual(labels["alpha"].label, "Mil09")
        self.assertEqual(list(labels), ["nat", "plain", "alpha"])

    def test_bibtex_bbl_order(self):
        order, entries = parse_bbl(
            "\\begin{thebibliography}{2}\n\\bibitem[{Mills and Williams(2009)}]{mills} A.\n\\bibitem{cha} B.\n"
        )
        self.assertEqual(order, ["mills", "cha"])
        self.assertEqual(entries, {})

    def test_biblatex_bbl_gives_entries(self):
        bbl = r"""
\entry{mills2009defect}{article}{}
  \name{author}{2}{}{%
    {{hash=1}{%
       family={Mills},
       familyi={M\bibinitperiod},
       given={Anthony},
       giveni={A\bibinitperiod}}}%
    {{hash=2}{%
       family={Williams},
       given={Peter}}}%
  }
  \field{title}{Defect Costs in Residential Construction}
  \field{journaltitle}{Journal of Construction Engineering and Management}
  \field{year}{2009}
  \verb{doi}
  \verb 10.1061/(ASCE)0733-9364(2009)135:1(12)
  \endverb
\endentry
"""
        order, entries = parse_bbl(bbl)
        self.assertEqual(order, ["mills2009defect"])
        entry = entries["mills2009defect"]
        self.assertEqual(entry.get("author"), "Mills and Williams")
        self.assertEqual(entry.get("journal"), "Journal of Construction Engineering and Management")
        self.assertEqual(entry.get("year"), "2009")
        self.assertTrue(entry.get("doi").startswith("10.1061/"))
        self.assertEqual(check_entry(entry), [])

    def test_biblatex_bib_fields_pass_the_format_check(self):
        entry = BibEntry("x", "article", {
            "title": "A Title", "author": "Doe, Jane", "date": "2021-05-01", "journaltitle": "Some Journal",
        })
        self.assertEqual(entry.get("year"), "2021")
        self.assertEqual(check_entry(entry), [])

    def test_arxiv_ids(self):
        self.assertEqual(arxiv_id(BibEntry("a", "article", {"journal": "arXiv preprint arXiv:2101.12345"})), "2101.12345")
        self.assertEqual(arxiv_id(BibEntry("b", "misc", {"doi": "10.48550/arXiv.1706.03762"})), "1706.03762")
        self.assertEqual(arxiv_id(BibEntry("c", "misc", {"eprint": "hep-th/9901001", "archiveprefix": "arXiv"})),
                         "hep-th/9901001")
        self.assertEqual(arxiv_id(BibEntry("d", "misc", {"url": "https://arxiv.org/abs/2203.00001v2"})), "2203.00001")
        self.assertEqual(arxiv_id(BibEntry("e", "article", {"journal": "Nature"})), "")

    def test_project_files_are_found_from_the_sources(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "paper.tex").write_text(
                "\\documentclass{article}\\begin{document}\\bibliography{refs,extra}\\end{document}"
            )
            (root / "refs.bib").write_text("@misc{a, title={A}}")
            (root / "extra.bib").write_text("@misc{b, title={B}}")
            (root / "unused.bib").write_text("@misc{c, title={C}}")
            (root / "paper.aux").write_text("\\bibcite{a}{1}")
            (root / "paper.bbl").write_text("\\bibitem{a}")
            main = main_tex(root)
            self.assertEqual(main.name, "paper.tex")
            self.assertEqual([p.name for p in bib_files(root)], ["refs.bib", "extra.bib"])
            self.assertEqual(aux_file(root, main).name, "paper.aux")
            self.assertEqual(bbl_file(root, main).name, "paper.bbl")
            self.assertEqual([p.name for p in bib_files(root, ["unused.bib"])], ["unused.bib"])
            with self.assertRaises(SystemExit):
                bib_files(root, ["missing.bib"])

    def test_addbibresource(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.tex").write_text("\\documentclass{article}\n\\addbibresource[label=x]{lib.bib}\n")
            (root / "lib.bib").write_text("@misc{a, title={A}}")
            self.assertEqual([p.name for p in bib_files(root)], ["lib.bib"])


MILLS = BibEntry("mills", "article", {
    "title": "Defect Costs in Residential Construction", "author": "Mills, Anthony and Williams, Peter",
    "year": "2009", "journal": "J. Constr. Eng. Manag.",
})
CHA = BibEntry("cha", "article", {
    "title": "Deep Learning-Based Crack Damage Detection Using Convolutional Neural Networks",
    "author": "Cha, Young-Jin", "year": "2017", "journal": "CACAIE",
})
UNREAL = BibEntry("unreal", "misc", {"title": "Unreal Engine [software]", "author": "{Epic Games}", "year": "2024"})


def _mills_pages():
    return [
        ["Defect Costs in Residential", "Construction", "Anthony Mills and Peter Williams",
         "Abstract. We study defects in housing built under a guarantee fund."],
        ["Method. Data came from the housing guarantee fund records.", "Each claim was coded by trade."],
        ["Results. Defects account for about 4% of the contract price.",
         "This includes the direct cost of rectification and the cost of examining each warranty claim.",
         "Disputes that reached the tribunal added legal costs."],
        ["References", "Smith J. Rectification cost of warranty claims and legal disputes. 2001."],
    ]


class PdfMatchTests(unittest.TestCase):
    def test_title_survives_line_numbers_and_notes(self):
        page = "1\n2Pavement Crack Segmentation Based on Synthetic Datasets \n3and Unsupervised Domain Adaptation\n5 Huan Zhang"
        self.assertGreater(title_strength(
            "Pavement Crack Segmentation Based on Synthetic Data Sets and Unsupervised Domain Adaptation",
            "Zhang, Huan", page), 0)
        self.assertGreater(title_strength("BlenderProc [software]", "Denninger, Maximilian",
                                          "BlenderProc\nhttps://github.com\nMaximilian Denninger"), 0)

    def test_a_product_named_in_another_paper_is_not_a_match(self):
        page = "Infinigen Indoors\nAlex Raistrick\n" + "x " * 600 + "scenes export to Unreal Engine and other games."
        self.assertEqual(title_strength("Unreal Engine [software]", "{Epic Games}", page), 0)

    def test_pdfs_are_matched_by_title_when_numbers_shift(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            # Numbers shifted: mills is printed [1] but sits in 2.pdf; 1.pdf is cha.
            write_pdf(folder / "2.pdf", _mills_pages())
            write_pdf(folder / "1.pdf", [["Deep Learning-Based Crack Damage Detection Using",
                                          "Convolutional Neural Networks", "Young-Jin Cha"]])
            write_pdf(folder / "stray.pdf", [["An Unrelated Paper About Bridges", "Somebody Else"]])
            entries = {"mills": MILLS, "cha": CHA, "unreal": UNREAL}
            labels = {"mills": "1", "cha": "2", "unreal": "3"}
            matches, unused = match_all(["mills", "cha", "unreal"], entries, labels, index_pdfs(folder))
        self.assertEqual((matches["mills"].path.name, matches["mills"].how), ("2.pdf", "title"))
        self.assertEqual((matches["cha"].path.name, matches["cha"].how), ("1.pdf", "title"))
        self.assertEqual(matches["unreal"].status, "no_pdf")
        self.assertEqual([item.path.name for item in unused], ["stray.pdf"])

    def test_bibkey_file_name_and_wrong_numbered_file(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            write_pdf(folder / "mills.pdf", _mills_pages())
            write_pdf(folder / "2.pdf", [["An Unrelated Paper About Bridges", "Somebody Else"]])
            entries = {"mills": MILLS, "cha": CHA}
            matches, _ = match_all(["mills", "cha"], entries, {"mills": "1", "cha": "2"}, index_pdfs(folder))
        self.assertEqual(matches["mills"].how, "bibkey")
        self.assertEqual(matches["cha"].status, "wrong_pdf")
        self.assertIn("different work", matches["cha"].notes[0])


class PassageTests(unittest.TestCase):
    def test_a_later_page_wins_and_the_reference_list_is_skipped(self):
        pages = [
            "Defect Costs in Residential Construction\nAbstract. We study housing defects.",
            "Method. Data came from guarantee fund records. Each case was coded.",
            "Results. Defects account for about 4% of the contract price. "
            "This includes the cost of rectification and of examining each warranty claim. "
            "Disputes at the tribunal added legal costs.",
            "Discussion. Builders should inspect work.",
            "References\nSmith J. Rectification costs, warranty claims, and legal disputes in construction. 2001.\n"
            "Jones K. Warranty claims and legal disputes over rectification. 2003.",
        ]
        best = rank_passages(pages, "they can lead to expensive warranty claims and legal disputes, "
                                    "increasing the cost of rectification", top=2)
        self.assertEqual(best[0].page, 3)
        self.assertTrue(all(p.page != 5 for p in best))
        self.assertIn("warranty", best[0].terms)


class FakeResponse(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class FakeWeb:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, request, timeout=0):
        url = request.full_url
        self.calls.append((url, dict(request.header_items())))
        for fragment, (status, body) in self.routes.items():
            if fragment in url:
                if status != 200:
                    raise urllib.error.HTTPError(url, status, "err", {}, None)
                text = body if isinstance(body, str) else json.dumps(body)
                return FakeResponse(text.encode())
        raise urllib.error.HTTPError(url, 404, "not found", {}, None)


def _fetcher(web, tmp, **kw):
    return Fetcher(cache_dir=Path(tmp), opener=web, sleep=lambda s: None, mailto=kw.pop("mailto", ""),
                   s2_key="", **kw)


ARXIV_FEED = """<?xml version='1.0' encoding='UTF-8'?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/1706.03762v7</id>
    <title>Attention Is All You
      Need</title>
    <published>2017-06-12T17:57:34Z</published>
    <summary>The dominant sequence transduction models...</summary>
    <author><name>Ashish Vaswani</name></author>
    <link href="https://arxiv.org/pdf/1706.03762v7" rel="related" type="application/pdf" title="pdf"/>
  </entry>
</feed>"""


class OnlineTests(unittest.TestCase):
    def test_retraction_is_flagged_from_crossref(self):
        item = {"title": ["RETRACTED: Ileal-lymphoid-nodular hyperplasia"], "DOI": "10.1016/x",
                "issued": {"date-parts": [[1998]]},
                "updated-by": [{"type": "retraction", "DOI": "10.1016/notice", "source": "retraction-watch",
                                "updated": {"date-parts": [[2010, 2, 6]]}}]}
        web = FakeWeb({"api.crossref.org/works/10.1016": (200, {"message": item})})
        with TemporaryDirectory() as tmp:
            record = lookup_entry(BibEntry("w", "article", {
                "title": "Ileal-lymphoid-nodular hyperplasia", "doi": "10.1016/x", "year": "1998"}),
                _fetcher(web, tmp))
        self.assertTrue(record.found)
        self.assertTrue(record.retracted)
        self.assertEqual(record.notices[0]["notice_doi"], "10.1016/notice")
        self.assertEqual(record.notices[0]["date"], "2010-02-06")

    def test_doi_of_a_different_paper_is_a_mismatch(self):
        web = FakeWeb({"api.crossref.org/works/10.1/abc": (200, {"message": {
            "title": ["Why Do Buildings Matter? A review of housing policy"], "DOI": "10.1/abc"}})})
        with TemporaryDirectory() as tmp:
            record = lookup_entry(BibEntry("x", "article", {"title": "Why do buildings crack?", "doi": "10.1/abc"}),
                                  _fetcher(web, tmp))
        self.assertFalse(record.found)
        self.assertTrue(record.mismatch)

    def test_arxiv_doi_goes_to_arxiv_not_crossref(self):
        web = FakeWeb({"export.arxiv.org/api/query?id_list=1706.03762": (200, ARXIV_FEED)})
        with TemporaryDirectory() as tmp:
            record = lookup_entry(BibEntry("v", "misc", {
                "title": "Attention Is All You Need", "doi": "10.48550/arXiv.1706.03762", "year": "2017"}),
                _fetcher(web, tmp))
        self.assertEqual((record.found, record.source, record.arxiv), (True, "arXiv", "1706.03762"))
        self.assertFalse(any("crossref" in url for url, _ in web.calls))

    def test_semantic_scholar_then_arxiv_after_crossref_and_openalex_miss(self):
        web = FakeWeb({
            "api.crossref.org/works?": (200, {"message": {"items": []}}),
            "api.openalex.org/works?": (200, {"results": []}),
            "api.semanticscholar.org": (429, ""),
            "export.arxiv.org/api/query?search_query": (200, ARXIV_FEED),
        })
        with TemporaryDirectory() as tmp:
            fetcher = _fetcher(web, tmp)
            record = lookup_entry(BibEntry("v", "misc", {"title": "Attention Is All You Need"}), fetcher)
            self.assertEqual(record.source, "arXiv")
            self.assertTrue(any("SEMANTIC_SCHOLAR_API_KEY" in note for note in record.notes))
            s2_calls = sum("semanticscholar" in url for url, _ in web.calls)
            lookup_entry(BibEntry("w", "misc", {"title": "Attention Is All You Need Again"}), fetcher)
            # After a host keeps refusing, the run stops asking it.
            self.assertEqual(sum("semanticscholar" in url for url, _ in web.calls), s2_calls)

    def test_cache_and_mailto(self):
        item = {"title": ["Defect Costs in Residential Construction"], "DOI": "10.1061/x",
                "issued": {"date-parts": [[2009]]}}
        web = FakeWeb({"api.crossref.org/works/10.1061": (200, {"message": item})})
        entry = BibEntry("m", "article", {"title": "Defect Costs in Residential Construction", "doi": "10.1061/x"})
        with TemporaryDirectory() as tmp:
            first = _fetcher(web, tmp, mailto="someone@example.org")
            lookup_entry(entry, first)
            url, headers = web.calls[0]
            self.assertIn("mailto=someone%40example.org", url)
            self.assertIn("mailto:someone@example.org", headers.get("User-agent", ""))
            second = _fetcher(web, tmp, mailto="other@example.org")
            lookup_entry(entry, second)
            self.assertEqual(len(web.calls), 1)
            self.assertEqual(second.cache_hits, 1)
            third = _fetcher(web, tmp, refresh=True)
            lookup_entry(entry, third)
            self.assertEqual(len(web.calls), 2)


class EndToEndTests(unittest.TestCase):
    def test_build_with_natbib_aux_and_shifted_pdfs(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.tex").write_text(
                "\\documentclass{article}\n\\begin{document}\n\\input{intro}\n"
                "\\bibliographystyle{plainnat}\n\\bibliography{refs}\n\\end{document}\n"
            )
            (root / "intro.tex").write_text(
                "Undetected defects lead to warranty claims and legal disputes, "
                "increasing the cost of rectification \\citep{mills}.\n"
            )
            (root / "refs.bib").write_text(
                "@article{mills, title={Defect Costs in Residential Construction}, "
                "author={Mills, Anthony and Williams, Peter}, year={2009}, journal={J. Constr. Eng. Manag.}}\n"
            )
            (root / "main.aux").write_text("\\bibcite{mills}{{1}{2009}{{Mills and Williams}}{{}}}\n")
            refs = root / "references"
            refs.mkdir()
            write_pdf(refs / "7.pdf", _mills_pages())
            payload = build(root, refs)
        claim = payload["claims"][0]
        self.assertEqual(claim["pdf_status"], "matches")
        self.assertEqual(claim["pdf_matched_by"], "title")
        self.assertEqual(claim["passages"][0]["page"], 3)
        text = to_markdown(payload)
        self.assertIn("[page 3]", text)
        self.assertIn("matched by title", text)

    def test_one_reference_by_number_or_key_printed_to_stdout(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.tex").write_text("\\documentclass{article}\\begin{document}\\bibliography{refs}\\end{document}")
            (root / "intro.tex").write_text(
                "Defects cost money~\\cite{mills}. CNNs find cracks~\\cite{cha}. Again~\\cite{mills}.\n"
            )
            (root / "refs.bib").write_text(
                "@article{mills, title={Defect Costs in Residential Construction}, author={Mills, A}, year={2009}, journal={J}}\n"
                "@article{cha, title={Deep Learning-Based Crack Damage Detection}, author={Cha, Y}, year={2017}}\n"
                "@article{unused, title={Never Cited}, author={Doe, J}}\n"
            )
            (root / "main.aux").write_text("\\bibcite{mills}{1}\\bibcite{cha}{2}")
            by_number = build(root, None, refs=["1"])
            self.assertEqual([c["key"] for c in by_number["claims"]], ["mills", "mills"])
            by_key = build(root, None, refs=["cha"])
            self.assertEqual([c["key"] for c in by_key["claims"]], ["cha"])
            # Only the asked-for reference's format problems are reported (cha lacks a journal).
            self.assertEqual([i["key"] for i in by_key["format_issues"]], ["cha"])
            self.assertEqual(build(root, None, refs=["mills"])["format_issues"], [])
            self.assertEqual(build(root, None, refs=["unused"])["claims"], [])
            with self.assertRaises(SystemExit):
                build(root, None, refs=["99"])
            out = io.StringIO()
            real = sys.stdout
            sys.stdout = out
            try:
                from citepair.cli import main
                main([str(root), "--ref", "2", "-o", "-", "--no-cache"])
            finally:
                sys.stdout = real
            self.assertIn("[2] `cha`", out.getvalue())
            self.assertFalse((Path.cwd() / "-").exists())


class HousekeepingTests(unittest.TestCase):
    def test_chat_tool_links_are_found(self):
        tagged = BibEntry("a", "article", {"url": "https://doi.org/10.1/x?utm_source=chatgpt.com"})
        self.assertEqual(chat_links(tagged), ["url carries utm_source=chatgpt.com"])
        chat = BibEntry("b", "misc", {"howpublished": r"\url{https://chatgpt.com/share/abc}"})
        self.assertEqual(chat_links(chat), ["howpublished links to chatgpt.com"])
        # Other tracking tags and ordinary links are left alone.
        plain = BibEntry("c", "article", {"url": "https://example.org/p?utm_source=newsletter", "doi": "10.1/x"})
        self.assertEqual(chat_links(plain), [])

    def test_same_work_under_two_keys(self):
        entries = {
            "a": BibEntry("a", "article", {"title": "Deep Residual Learning for Image Recognition", "doi": "10.1109/CVPR.2016.90"}),
            "b": BibEntry("b", "inproceedings", {"title": "Deep residual learning for {Image} recognition", "doi": "https://doi.org/10.1109/cvpr.2016.90"}),
            "c": BibEntry("c", "article", {"title": "Introduction"}),
            "d": BibEntry("d", "article", {"title": "Introduction"}),
        }
        groups = duplicate_groups(entries, ["a", "b", "c", "d"])
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["keys"], ["a", "b"])
        self.assertIn("same DOI", groups[0]["by"])
        # A reference that is not printed is not a duplicate of a printed one.
        self.assertEqual(duplicate_groups(entries, ["a", "c"]), [])

    def test_worksheet_lists_duplicates_and_chat_links(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.tex").write_text("\\documentclass{article}\\begin{document}\\bibliography{refs}\\end{document}")
            (root / "intro.tex").write_text("Residual nets train well~\\cite{he1}. Again~\\cite{he2}. Adam~\\cite{adam}.\n")
            (root / "refs.bib").write_text(
                "@article{he1, title={Deep Residual Learning for Image Recognition}, author={He, K}, year={2016}, journal={CVPR}}\n"
                "@article{he2, title={Deep residual learning for image recognition}, author={He, K}, year={2016}, journal={CVPR}}\n"
                "@article{adam, title={Adam: A Method for Stochastic Optimization}, author={Kingma, D}, year={2015}, "
                "journal={ICLR}, url={https://arxiv.org/abs/1412.6980?utm_source=chatgpt.com}}\n"
            )
            (root / "main.aux").write_text("\\bibcite{he1}{1}\\bibcite{he2}{2}\\bibcite{adam}{3}")
            payload = build(root, None)
            self.assertEqual(payload["duplicate_entries"][0]["keys"], ["he1", "he2"])
            self.assertEqual(payload["duplicate_entries"][0]["numbers"], ["1", "2"])
            self.assertEqual(payload["chat_links"][0]["key"], "adam")
            text = to_markdown(payload)
            self.assertIn("[1] `he1`, [2] `he2` — same title", text)
            self.assertIn("[3] `adam` — url carries utm_source=chatgpt.com", text)
            only_adam = build(root, None, refs=["adam"])
            self.assertEqual(only_adam["duplicate_entries"], [])
            self.assertEqual(len(only_adam["chat_links"]), 1)


if __name__ == "__main__":
    unittest.main()
