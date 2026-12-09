"""Offline tests for collect.py. Never touches the network."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from collect import dedupe, parse_kind_number_year, parse_list_page  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


class TestKindNumberYear(unittest.TestCase):
    def test_parses_nomor_tahun_form(self):
        kind, number, year = parse_kind_number_year(
            "Peraturan Menteri Ketenagakerjaan Nomor 12 Tahun 2026"
        )
        self.assertEqual(kind, "Peraturan Menteri Ketenagakerjaan")
        self.assertEqual(number, "12")
        self.assertEqual(year, "2026")

    def test_parses_no_dot_citation_form(self):
        kind, number, year = parse_kind_number_year(
            "Peraturan Menteri Ketenagakerjaan NO. 12, BN 2026 (598); 4 hlm"
        )
        self.assertEqual(kind, "Peraturan Menteri Ketenagakerjaan")
        self.assertEqual(number, "12")
        self.assertEqual(year, "2026")

    def test_unparseable_text_is_returned_verbatim(self):
        kind, number, year = parse_kind_number_year("Peraturan Khusus")
        self.assertEqual(kind, "Peraturan Khusus")
        self.assertIsNone(number)
        self.assertIsNone(year)


class TestParseListPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        cls.regs = parse_list_page(doc)

    def test_finds_every_result_row(self):
        self.assertGreaterEqual(len(self.regs), 5)

    def test_row_fields_are_populated(self):
        reg = self.regs[0]
        self.assertTrue(reg.bpk_id.isdigit())
        self.assertTrue(reg.url.startswith("https://peraturan.bpk.go.id/Details/"))
        self.assertIn("Ketenagakerjaan", reg.kind)
        self.assertEqual(reg.number, "12")
        self.assertEqual(reg.year, "2026")
        self.assertTrue(len(reg.title) > 20)
        self.assertTrue(reg.abstract)

    def test_status_text_is_captured_without_the_bullet(self):
        reg = self.regs[0]
        self.assertFalse(reg.status_text.startswith("•"))
        self.assertTrue(reg.status_text)

    def test_abstract_is_read_from_the_modal(self):
        abstracts = [r.abstract for r in self.regs if r.abstract]
        self.assertGreaterEqual(len(abstracts), 1)
        self.assertTrue(any(len(a) > 80 for a in abstracts))

    def test_dedupe_keeps_one_entry_per_bpk_id(self):
        self.assertEqual(len(dedupe(self.regs + self.regs)), len(self.regs))


if __name__ == "__main__":
    unittest.main()
