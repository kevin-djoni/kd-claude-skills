"""Offline tests for collect.py. Never touches the network."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from collect import Reg, dedupe, parse_kind_number_year, parse_list_page  # noqa: E402
from collect import parse_detail_page, parse_indonesian_date  # noqa: E402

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


class TestIndonesianDate(unittest.TestCase):
    def test_parses_full_month_name(self):
        self.assertEqual(parse_indonesian_date("27 Agustus 2026"), "2026-08-27")

    def test_parses_short_month_names(self):
        self.assertEqual(parse_indonesian_date("3 Mei 2026"), "2026-05-03")

    def test_returns_none_for_unparseable_text(self):
        self.assertIsNone(parse_indonesian_date("tidak ada tanggal"))


class TestParseDetailPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        doc = (FIXTURES / "bpk_detail_page.html").read_text(encoding="utf-8", errors="replace")
        cls.dates = parse_detail_page(doc)

    def test_extracts_all_three_dates(self):
        self.assertIsNotNone(self.dates.enacted)
        self.assertIsNotNone(self.dates.promulgated)
        self.assertIsNotNone(self.dates.effective)

    def test_dates_are_iso_formatted(self):
        for value in (self.dates.enacted, self.dates.promulgated, self.dates.effective):
            self.assertRegex(value, r"^\d{4}-\d{2}-\d{2}$")

    def test_missing_date_is_none_not_an_exception(self):
        self.assertIsNone(parse_detail_page("<html><body>nothing here</body></html>").effective)

    def test_maps_each_label_to_its_own_date(self):
        self.assertEqual(self.dates.enacted, "2026-08-24")
        self.assertEqual(self.dates.promulgated, "2026-08-27")
        self.assertEqual(self.dates.effective, "2026-08-27")

    def test_rejects_impossible_calendar_dates(self):
        self.assertIsNone(parse_indonesian_date("45 Agustus 2026"))
        self.assertIsNone(parse_indonesian_date("31 Februari 2026"))


from collect import Reg, in_scope  # noqa: E402


def _reg(kind: str) -> Reg:
    return Reg(
        bpk_id="1", url="https://example.test/1", kind=kind, number="1", year="2026",
        title="t", abstract="", status_text="", category="", status_reg="",
    )


class TestScopeFilter(unittest.TestCase):
    def test_central_private_sector_rules_are_in_scope(self):
        self.assertTrue(in_scope(_reg("Peraturan Menteri Ketenagakerjaan")))
        self.assertTrue(in_scope(_reg("Peraturan Menteri Keuangan")))
        self.assertTrue(in_scope(_reg("Peraturan Pemerintah (PP)")))
        self.assertTrue(in_scope(_reg("Peraturan BPJS Ketenagakerjaan")))

    def test_regional_rules_are_out_of_scope(self):
        self.assertFalse(in_scope(_reg("Peraturan Daerah (Perda)")))
        self.assertFalse(in_scope(_reg("Peraturan Gubernur (Pergub)")))
        self.assertFalse(in_scope(_reg("Peraturan Bupati (Perbup)")))
        self.assertFalse(in_scope(_reg("Peraturan Walikota (Perwali)")))

    def test_asn_rules_are_out_of_scope(self):
        self.assertFalse(in_scope(_reg("Peraturan Badan Kepegawaian Negara")))
        self.assertFalse(in_scope(_reg("Keputusan Badan Kepegawaian Negara")))

    def test_regional_legislation_category_is_out_of_scope(self):
        self.assertFalse(in_scope(_reg("Peraturan Perundang-undangan Daerah")))

    def test_central_rule_sharing_a_regional_prefix_is_in_scope(self):
        self.assertTrue(in_scope(_reg("Peraturan Gubernur Lembaga Ketahanan Nasional")))


class TestScopeFilterAgainstRealMarkup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        doc = (FIXTURES / "bpk_regional_page.html").read_text(encoding="utf-8", errors="replace")
        cls.regs = parse_list_page(doc)

    def test_regional_rows_are_parsed_and_all_out_of_scope(self):
        self.assertGreaterEqual(len(self.regs), 1)
        for reg in self.regs:
            self.assertFalse(in_scope(reg), f"{reg.kind} should be out of scope")


from collect import (  # noqa: E402
    JENIS_QUERIES,
    TEMA_QUERIES,
    Query,
    build_queries,
    fetch_all,
)


class TestBuildQueries(unittest.TestCase):
    def test_covers_every_filter_for_every_year(self):
        queries = build_queries([2025, 2026])
        self.assertEqual(len(queries), 2 * (len(JENIS_QUERIES) + len(TEMA_QUERIES)))

    def test_tema_queries_carry_a_domain_hint(self):
        queries = build_queries([2026])
        tema = [q for q in queries if q.filter == "tema"]
        self.assertTrue(tema)
        self.assertTrue(all(q.domain_hint for q in tema))


class TestFetchAll(unittest.TestCase):
    def test_unreachable_source_is_reported_not_raised(self):
        def boom(url):
            raise OSError("connection reset")

        results, errors = fetch_all([Query(filter="jenis", filter_id=105, year=2026)], fetch=boom)
        self.assertEqual(results, [])
        self.assertTrue(any(e.reason == "unreachable" for e in errors))

    def test_all_empty_is_flagged_as_empty_result(self):
        def blank(url):
            return "<html><body></body></html>"

        results, errors = fetch_all([Query(filter="jenis", filter_id=105, year=2026)], fetch=blank)
        self.assertEqual(results, [])
        self.assertTrue(any(e.reason == "empty_result" for e in errors))

    def test_successful_fetch_parses_rows(self):
        doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        results, errors = fetch_all(
            [Query(filter="jenis", filter_id=105, year=2026)], fetch=lambda url: doc
        )
        self.assertGreaterEqual(len(results), 5)
        self.assertEqual(errors, [])

    def test_follows_pagination_to_the_last_page(self):
        doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        requested = []

        def fake_fetch(url):
            requested.append(url)
            return doc

        fetch_all([Query(filter="jenis", filter_id=105, year=2026)], fetch=fake_fetch)
        self.assertEqual(len(requested), 2)
        self.assertTrue(any("p=2" in url for url in requested))

    def test_a_failing_page_keeps_the_rows_already_parsed(self):
        page_one = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")

        def fake_fetch(url):
            if "p=2" in url:
                raise OSError("connection reset")
            return page_one

        results, errors = fetch_all(
            [Query(filter="jenis", filter_id=105, year=2026)], fetch=fake_fetch
        )
        page_one_ids = {r.bpk_id for r in parse_list_page(page_one)}
        self.assertTrue(page_one_ids & {r.bpk_id for r in results})
        self.assertTrue(any(e.reason == "unreachable" and "p=2" in e.source for e in errors))

    def test_a_result_set_deeper_than_the_cap_is_reported_as_truncated(self):
        page_one = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        deep = page_one.replace("&amp;p=2", "&amp;p=63")

        _, errors = fetch_all(
            [Query(filter="jenis", filter_id=105, year=2026)],
            fetch=lambda url: deep,
        )
        self.assertTrue(any(e.reason == "truncated" for e in errors))

    def test_accumulates_rows_across_pages(self):
        page_one = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        page_two = (FIXTURES / "bpk_regional_page.html").read_text(encoding="utf-8", errors="replace")

        def fake_fetch(url):
            return page_two if "p=2" in url else page_one

        results, _ = fetch_all(
            [Query(filter="jenis", filter_id=105, year=2026)], fetch=fake_fetch
        )
        page_one_ids = {r.bpk_id for r in parse_list_page(page_one)}
        page_two_ids = {r.bpk_id for r in parse_list_page(page_two)}
        self.assertTrue(page_one_ids & {r.bpk_id for r in results})
        self.assertTrue(page_two_ids & {r.bpk_id for r in results})

    def test_unreachable_is_not_also_reported_as_empty_result(self):
        def boom(url):
            raise OSError("connection reset")

        _, errors = fetch_all([Query(filter="jenis", filter_id=105, year=2026)], fetch=boom)
        self.assertFalse(any(e.reason == "empty_result" for e in errors))


if __name__ == "__main__":
    unittest.main()
