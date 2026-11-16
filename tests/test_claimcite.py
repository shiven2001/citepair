import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from claimcite.bib import BibEntry, parse_aux_numbers, parse_bib
from claimcite.formatcheck import check_entry
from claimcite.online import choose, title_score
from claimcite.pdftext import title_in_text
from claimcite.scope import claim_in_scope, normalize_all
from claimcite.tex import extract_claims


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


if __name__ == "__main__":
    unittest.main()
