"""Offline tests for collect.py. Never touches the network."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from collect import Reg, dedupe, parse_kind_number_year, parse_list_page  # noqa: E402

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
        self.assertEqual(len(self.regs), 10)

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

    def test_category_and_status_are_captured(self):
        reg = self.regs[0]
        self.assertTrue(reg.category)
        self.assertTrue(reg.status_reg)

    def test_dedupe_prefers_the_tema_domain_hint(self):
        plain = Reg(
            bpk_id="999", url="u", kind="k", number="1", year="2026", title="t",
            abstract="", status_text="", category="", status_reg="", domain_hint=None,
        )
        hinted = Reg(
            bpk_id="999", url="u", kind="k", number="1", year="2026", title="t",
            abstract="", status_text="", category="", status_reg="",
            domain_hint="core-hr",
        )
        for merged in (dedupe([plain, hinted]), dedupe([hinted, plain])):
            self.assertEqual(len(merged), 1)
            self.assertEqual(merged[0].domain_hint, "core-hr")


if __name__ == "__main__":
    unittest.main()
