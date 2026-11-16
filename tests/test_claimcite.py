import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from claimcite.bib import parse_aux_numbers, parse_bib
from claimcite.pdftext import title_in_text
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
