"""Offline tests for collect.py. Never touches the network."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
import unittest.mock
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import collect  # noqa: E402

from collect import Reg, dedupe, parse_kind_number_year, parse_list_page  # noqa: E402
from collect import parse_detail_page, parse_indonesian_date  # noqa: E402
from collect import load_state, save_state  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"

_MONTH_NAMES = (
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
)


def _detail_doc_with_effective(days_ahead: int) -> str:
    """A minimal BPK detail page whose only date is the effective date.

    The date is relative to today so the countdown window stays inside the
    test whatever day the suite runs on.
    """
    target = date.today() + timedelta(days=days_ahead)
    value = f"{target.day} {_MONTH_NAMES[target.month - 1]} {target.year}"
    return (
        '<div class="col-lg-3 fw-bold">Tanggal Berlaku</div>'
        f'<div class="col-lg-9"><span> {value} </span></div>'
    )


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

    def test_composite_number_keeps_its_dot_separated_segments(self):
        kind, number, year = parse_kind_number_year(
            "Peraturan Menteri Keuangan Nomor 168/PMK.05/2015"
        )
        self.assertEqual(kind, "Peraturan Menteri Keuangan")
        self.assertEqual(number, "168/PMK.05")
        self.assertEqual(year, "2015")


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


from collect import in_scope  # noqa: E402


def _reg(kind: str) -> Reg:
    return Reg(
        bpk_id="1", url="https://example.test/1", kind=kind, number="1", year="2026",
        title="t", abstract="", status_text="", category="", status_reg="",
    )


def _subject_reg(kind: str, category: str, title: str) -> Reg:
    return Reg(
        bpk_id="1", url="https://example.test/1", kind=kind, number="1", year="2026",
        title=title, abstract="", status_text="", category=category, status_reg="",
    )


class TestSubjectScope(unittest.TestCase):
    """Only regulations about payroll, HR, time and attendance, or social
    security are reported."""

    def test_a_customs_rule_is_out_of_scope(self):
        reg = _subject_reg(
            "Peraturan Menteri Keuangan",
            "Bea Cukai, Ekspor-Impor, Kepabeanan",
            "Perubahan atas PMK 190/PMK.04/2022 tentang Pengeluaran Barang Impor untuk Dipakai",
        )
        self.assertFalse(in_scope(reg))

    def test_an_urban_transport_tariff_is_out_of_scope(self):
        reg = _subject_reg(
            "Peraturan Menteri Keuangan",
            "PNBP / Penerimaan Negara Bukan Pajak",
            "Jenis dan Tarif atas PNBP atas Layanan Angkutan Perkotaan dengan Buy The Service",
        )
        self.assertFalse(in_scope(reg))

    def test_a_village_fund_rule_is_out_of_scope(self):
        reg = _subject_reg(
            "Peraturan Menteri Keuangan", "Desa",
            "Tata Cara Penundaan dan/atau Pemotongan Dana Alokasi Umum dalam Alokasi Dana Desa",
        )
        self.assertFalse(in_scope(reg))

    def test_a_labour_rule_is_in_scope(self):
        reg = _subject_reg(
            "Peraturan Menteri Ketenagakerjaan", "Ketenagakerjaan",
            "Tata Cara Pengawasan Ketenagakerjaan",
        )
        self.assertTrue(in_scope(reg))

    def test_a_state_allowance_rule_is_out_of_scope(self):
        reg = _subject_reg(
            "Peraturan Menteri Keuangan",
            "Honorarium, Gaji, Penghasilan, Uang Kehormatan, Tunjangan, Penghargaan, Hak Lainnya",
            "Pemberian Tunjangan Kinerja Pegawai di Lingkungan Kementerian Energi",
        )
        self.assertFalse(in_scope(reg))

    def test_a_wage_subsidy_rule_is_in_scope_whatever_its_category(self):
        reg = _subject_reg(
            "Peraturan Ketenagakerjaan", "Standar / Pedoman",
            "Perubahan Ketiga atas PM 8/2025 tentang Pedoman Pemberian Bantuan Pemerintah",
        )
        self.assertTrue(in_scope(reg))

    def test_income_tax_on_crypto_is_out_of_scope(self):
        reg = _subject_reg(
            "Peraturan Menteri Keuangan", "Perpajakan",
            "Pajak Pertambahan Nilai dan Pajak Penghasilan atas Transaksi Perdagangan Aset Kripto",
        )
        self.assertFalse(in_scope(reg))

    def test_income_tax_withholding_is_in_scope(self):
        reg = _subject_reg(
            "Peraturan Menteri Keuangan", "Perpajakan",
            "Pajak Penghasilan Pasal 21 atas Penghasilan yang Diterima Peserta Program Magang",
        )
        self.assertTrue(in_scope(reg))

    def test_a_rule_with_no_category_is_kept(self):
        reg = _subject_reg(
            "Peraturan Menteri Ketenagakerjaan", "",
            "Tata Cara Pengawasan Ketenagakerjaan",
        )
        self.assertTrue(in_scope(reg))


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
    MAX_PAGES_PER_QUERY,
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
        deep = page_one.replace("&amp;p=2", f"&amp;p={MAX_PAGES_PER_QUERY + 1}")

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


from collect import apply_state, days_until, diff, due_windows, reg_payload  # noqa: E402
from collect import in_report_window, report_window  # noqa: E402


def _make_reg(bpk_id: str, effective: str | None = None) -> Reg:
    return Reg(
        bpk_id=bpk_id, url="https://example.test/x", kind="Peraturan Menteri Ketenagakerjaan",
        number="1", year="2026", title="t", abstract="", status_text="",
        category="", status_reg="", effective_date=effective,
    )


class TestCountdown(unittest.TestCase):
    def test_far_future_item_has_no_window(self):
        self.assertEqual(due_windows(200, set()), [])

    def test_the_ladder_reaches_the_end_of_the_reporting_window(self):
        """A rule four months out belongs in the widest band."""
        self.assertEqual(due_windows(120, set()), ["180"])

    def test_ninety_day_window_fires_at_ninety(self):
        self.assertEqual(due_windows(90, set()), ["180", "90"])

    def test_twenty_eight_days_fires_the_thirty_day_window(self):
        self.assertEqual(due_windows(28, set())[-1], "30")

    def test_already_notified_window_does_not_fire_again(self):
        self.assertEqual(due_windows(28, {"30"}), ["180", "90"])

    def test_past_effective_date_never_fires(self):
        self.assertEqual(due_windows(-5, set()), [])

    def test_days_until_handles_missing_and_invalid_dates(self):
        self.assertIsNone(days_until(None, date(2026, 12, 9)))
        self.assertIsNone(days_until("not-a-date", date(2026, 12, 9)))
        self.assertEqual(days_until("2026-12-19", date(2026, 12, 9)), 10)


class TestDiff(unittest.TestCase):
    def test_new_item_is_reported_once_then_remembered(self):
        state = {"version": 1, "last_run": None, "seen": {}}
        results = [_make_reg("111")]
        new_items, due = diff(results, state, date(2026, 12, 9))
        self.assertEqual(len(new_items), 1)
        apply_state(state, results, due, date(2026, 12, 9))
        new_items_again, _ = diff(results, state, date(2026, 12, 10))
        self.assertEqual(new_items_again, [])

    def test_countdown_fires_once_then_goes_quiet(self):
        state = {"version": 1, "last_run": None, "seen": {}}
        results = [_make_reg("222", effective="2026-10-07")]
        _, due = diff(results, state, date(2026, 9, 10))
        self.assertTrue(due)
        apply_state(state, results, due, date(2026, 9, 10))
        _, due_again = diff(results, state, date(2026, 9, 11))
        self.assertEqual(due_again, [])

    def test_a_revised_effective_date_is_persisted(self):
        state = {
            "version": 1, "last_run": None,
            "seen": {"1": {"title": "t", "kind": "k", "status": "",
                           "effective_date": "2026-04-06", "notified_windows": []}},
        }
        apply_state(state, [_make_reg("1", effective="2026-05-16")], [], date(2026, 2, 20))
        self.assertEqual(state["seen"]["1"]["effective_date"], "2026-05-16")
        self.assertEqual(state["seen"]["1"]["notified_windows"], [])

    def test_known_item_absent_from_results_still_gets_its_countdown(self):
        state = {
            "version": 1,
            "last_run": None,
            "seen": {
                "333": {
                    "title": "t", "kind": "k", "status": "",
                    "effective_date": "2026-10-07", "notified_windows": [],
                }
            },
        }
        _, due = diff([], state, date(2026, 9, 10))
        self.assertEqual(len(due), 1)
        self.assertEqual(due[0]["bpk_id"], "333")


class TestDueSoonPayload(unittest.TestCase):
    """A due_soon entry must carry the citation the digest has to print."""

    def _reg(self) -> Reg:
        return Reg(
            bpk_id="404",
            url="https://peraturan.bpk.go.id/Details/404/peraturan-menteri-ketenagakerjaan",
            kind="Peraturan Menteri Ketenagakerjaan",
            number="27", year="2026", title="Contoh Peraturan",
            abstract="Ringkasan abstrak peraturan.",
            status_text="Berlaku mulai 3 bulan yang lalu",
            category="Peraturan Menteri Ketenagakerjaan", status_reg="Mengubah",
            effective_date=(date.today() + timedelta(days=45)).isoformat(),
            domain_hint="core-hr",
        )

    def test_a_due_soon_entry_carries_the_full_citation(self):
        reg = self._reg()
        state = {"version": 1, "last_run": None, "seen": {}}
        _, due = diff([reg], state, date.today())
        self.assertEqual(len(due), 1)
        entry = due[0]
        self.assertEqual(entry["url"], reg.url)
        self.assertEqual(entry["number"], "27")
        self.assertEqual(entry["year"], "2026")
        self.assertEqual(entry["abstract"], reg.abstract)
        self.assertEqual(entry["status"], "belum_berlaku")
        self.assertEqual(entry["domain_hint"], "core-hr")
        self.assertEqual(entry["category"], reg.category)
        self.assertEqual(entry["status_reg"], "Mengubah")

    def test_a_rule_that_dropped_out_of_the_results_keeps_only_what_state_holds(self):
        state = {
            "version": 1, "last_run": None,
            "seen": {
                "555": {
                    "title": "Judul lama", "kind": "Peraturan Pemerintah",
                    "status": "belum_berlaku",
                    "effective_date": (date.today() + timedelta(days=45)).isoformat(),
                    "notified_windows": [],
                }
            },
        }
        _, due = diff([], state, date.today())
        self.assertEqual(len(due), 1)
        entry = due[0]
        self.assertEqual(entry["title"], "Judul lama")
        self.assertEqual(entry["kind"], "Peraturan Pemerintah")
        self.assertEqual(entry["status"], "belum_berlaku")
        self.assertIsNone(entry["url"])
        self.assertIsNone(entry["number"])
        self.assertIsNone(entry["domain_hint"])

    def test_the_payload_carries_the_citation_of_a_due_soon_rule(self):
        list_doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        seed = parse_list_page(list_doc)[0]
        state = {
            "version": 1, "last_run": None,
            "seen": {
                seed.bpk_id: {
                    "first_seen": "2026-01-01", "title": seed.title, "kind": seed.kind,
                    "status": "belum_berlaku",
                    "effective_date": (date.today() + timedelta(days=45)).isoformat(),
                    "notified_windows": [],
                }
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "seen.json"
            state_path.write_text(json.dumps(state), encoding="utf-8")
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                main(
                    ["--state", str(state_path)],
                    fetch=lambda url: list_doc,
                    detail_fetch=lambda url: _detail_doc_with_effective(45),
                )
            payload = json.loads(buffer.getvalue())

        entry = next(e for e in payload["due_soon"] if e["bpk_id"] == seed.bpk_id)
        self.assertEqual(entry["url"], seed.url)
        self.assertEqual(entry["number"], seed.number)
        self.assertEqual(entry["year"], seed.year)
        self.assertEqual(entry["status"], "belum_berlaku")
        self.assertIsNotNone(entry["domain_hint"])
        self.assertTrue(entry["abstract"])
        self.assertEqual(entry["category"], seed.category)
        self.assertEqual(entry["status_reg"], seed.status_reg)


class TestNoDuplicateReporting(unittest.TestCase):
    """A rule that is new must be reported once, not in both lists."""

    def _run(self, state_path):
        list_doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            main(
                ["--state", str(state_path)],
                fetch=lambda url: list_doc,
                detail_fetch=lambda url: _detail_doc_with_effective(45),
            )
        return json.loads(buffer.getvalue())

    def test_a_new_rule_is_not_also_listed_as_due_soon(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = self._run(Path(tmp) / "seen.json")
        new_ids = {item["bpk_id"] for item in payload["new"]}
        due_ids = {item["bpk_id"] for item in payload["due_soon"]}
        self.assertTrue(new_ids)
        self.assertFalse(new_ids & due_ids)

    def test_the_countdown_window_of_a_new_rule_is_still_consumed(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "seen.json"
            self._run(state_path)
            second = self._run(state_path)
        self.assertEqual(second["due_soon"], [])
        self.assertEqual(second["new"], [])


class TestEmptyResultBaseline(unittest.TestCase):
    """A filter that stops returning rows is a markup change, not an empty year."""

    LIST_DOC = None

    def _list_doc(self):
        if self.LIST_DOC is None:
            self.LIST_DOC = (FIXTURES / "bpk_list_page.html").read_text(
                encoding="utf-8", errors="replace"
            )
        return self.LIST_DOC

    def _run(self, state, fetch):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "seen.json"
            state_path.write_text(json.dumps(state), encoding="utf-8")
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                main(
                    ["--state", str(state_path), "--years", "2026"],
                    fetch=fetch,
                    detail_fetch=lambda url: _detail_doc_with_effective(45),
                )
            payload = json.loads(buffer.getvalue())
            saved = json.loads(state_path.read_text(encoding="utf-8"))
        return payload, saved

    def _fetch_with_one_empty_filter(self):
        list_doc = self._list_doc()

        def fake_fetch(url):
            if "jenis=105&tahun=2026" in url:
                return "<html><body>tidak ada hasil</body></html>"
            return list_doc

        return fake_fetch

    def test_a_filter_that_stopped_returning_rows_is_reported(self):
        state = {
            "version": 1, "last_run": None, "seen": {},
            "query_rows": {"jenis=105&tahun=2026": 17},
        }
        payload, _ = self._run(state, self._fetch_with_one_empty_filter())
        self.assertFalse(payload["sources_ok"])
        self.assertTrue(
            any(
                e["reason"] == "empty_result" and e["source"] == "jenis=105&tahun=2026"
                for e in payload["errors"]
            ),
            payload["errors"],
        )

    def test_a_filter_that_never_returned_rows_is_not_an_error(self):
        state = {"version": 1, "last_run": None, "seen": {}, "query_rows": {}}
        payload, _ = self._run(state, self._fetch_with_one_empty_filter())
        self.assertTrue(payload["sources_ok"])
        self.assertFalse(
            [e for e in payload["errors"] if e["reason"] == "empty_result"],
            payload["errors"],
        )

    def test_the_stored_row_counts_are_updated_after_the_run(self):
        state = {
            "version": 1, "last_run": None, "seen": {},
            "query_rows": {"jenis=105&tahun=2026": 17},
        }
        _, saved = self._run(state, self._fetch_with_one_empty_filter())
        rows = saved["query_rows"]
        self.assertEqual(rows["jenis=105&tahun=2026"], 0)
        self.assertGreater(rows["jenis=217&tahun=2026"], 0)


class TestStateStorage(unittest.TestCase):
    """What the state file records about a rule and about the run itself."""

    def test_the_stored_status_is_the_derived_one_not_the_relative_prose(self):
        reg = Reg(
            bpk_id="1", url="https://example.test/1", kind="Peraturan Menteri Ketenagakerjaan",
            number="12", year="2026", title="t", abstract="",
            status_text="Berlaku mulai 3 bulan yang lalu", category="", status_reg="",
            effective_date="2027-01-06",
        )
        state = {"version": 1, "last_run": None, "seen": {}}
        apply_state(state, [reg], [], date(2026, 12, 9))
        self.assertEqual(state["seen"]["1"]["status"], "belum_berlaku")

    def test_a_rule_without_an_effective_date_is_stored_as_unknown(self):
        reg = Reg(
            bpk_id="2", url="https://example.test/2", kind="Peraturan Pemerintah",
            number="3", year="2026", title="t", abstract="",
            status_text="Berlaku", category="", status_reg="",
        )
        state = {"version": 1, "last_run": None, "seen": {}}
        apply_state(state, [reg], [], date(2026, 12, 9))
        self.assertEqual(state["seen"]["2"]["status"], "unknown")

    def test_the_stored_last_run_is_a_timestamp_with_an_offset(self):
        state = {"version": 1, "last_run": None, "seen": {}}
        apply_state(state, [], [], date(2026, 12, 9))
        self.assertRegex(
            state["last_run"],
            r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$",
        )


class TestStatePersistence(unittest.TestCase):
    def test_missing_file_yields_an_empty_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = load_state(Path(tmp) / "nope.json")
        self.assertEqual(state["seen"], {})

    def test_corrupt_file_is_quarantined_not_deleted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seen.json"
            path.write_bytes(b"\xff\xfe not json")
            state = load_state(path)
            self.assertEqual(state["seen"], {})
            self.assertFalse(path.exists())
            self.assertTrue(path.with_name("seen.json.corrupt").exists())

    def test_a_shape_wrong_seen_is_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seen.json"
            path.write_text(json.dumps({"version": 1, "seen": []}), encoding="utf-8")
            state = load_state(path)
        self.assertEqual(state["seen"], {})

    def test_unusable_state_files_are_quarantined(self):
        cases = {
            "undecodable": b"\xff\xfe not json",
            "not_an_object": json.dumps([1, 2]).encode("utf-8"),
            "seen_not_a_mapping": json.dumps({"version": 1, "seen": []}).encode("utf-8"),
        }
        for name, raw in cases.items():
            with self.subTest(case=name):
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "seen.json"
                    path.write_bytes(raw)
                    state = load_state(path)
                    self.assertEqual(state["seen"], {})
                    self.assertFalse(path.exists())
                    self.assertTrue(path.with_name("seen.json.corrupt").exists())

    def test_quarantine_never_overwrites_an_earlier_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seen.json"
            for _ in range(2):
                path.write_text(json.dumps({"version": 1, "seen": []}), encoding="utf-8")
                load_state(path)
            self.assertTrue(path.with_name("seen.json.corrupt").exists())
            self.assertTrue(path.with_name("seen.json.corrupt.1").exists())

    def test_save_then_load_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seen.json"
            state = {"version": 1, "last_run": None, "seen": {"1": {"title": "t"}}}
            save_state(path, state)
            self.assertEqual(load_state(path), state)

    def test_save_state_leaves_no_temp_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seen.json"
            save_state(path, {"version": 1, "last_run": None, "seen": {}})
            self.assertFalse(path.with_name("seen.json.tmp").exists())


import contextlib  # noqa: E402
import io  # noqa: E402

from collect import MAX_ERRORS_REPORTED, main  # noqa: E402


class TestReportWindow(unittest.TestCase):
    """A regulation is reported when it takes effect between one month
    before and six months after the run date."""

    def test_the_window_spans_one_month_back_to_six_months_ahead(self):
        start, end = report_window(date(2026, 12, 9))
        self.assertEqual(start, date(2026, 11, 1))
        self.assertEqual(end, date(2027, 6, 30))

    def test_a_rule_is_placed_by_its_effective_date(self):
        start, end = report_window(date(2026, 12, 9))
        self.assertTrue(in_report_window("2026-12-17", None, start, end))
        self.assertTrue(in_report_window("2027-06-30", None, start, end))
        self.assertFalse(in_report_window("2026-10-28", None, start, end))
        self.assertFalse(in_report_window("2027-07-01", None, start, end))

    def test_a_rule_with_no_effective_date_is_placed_by_its_promulgation_date(self):
        start, end = report_window(date(2026, 12, 9))
        self.assertTrue(in_report_window(None, "2026-11-20", start, end))
        self.assertFalse(in_report_window(None, "2026-09-21", start, end))

    def test_an_undated_rule_is_never_excluded(self):
        start, end = report_window(date(2026, 12, 9))
        self.assertTrue(in_report_window(None, None, start, end))


class TestHeldBackRules(unittest.TestCase):
    """A rule outside the window is remembered but not reported, so it is
    still reported once it enters the window."""

    def test_a_rule_held_back_by_the_window_is_reported_when_it_enters_it(self):
        state = {"version": 1, "last_run": None, "seen": {}}
        reg = _make_reg("555", effective="2026-12-17")
        today = date(2026, 12, 9)

        new_items, _ = diff([reg], state, today)
        self.assertEqual(len(new_items), 1)

        # The digest declines it, so it is remembered as not offered.
        apply_state(state, [reg], [], today, offered_ids=set())
        self.assertFalse(state["seen"]["555"]["offered"])

        new_items_again, _ = diff([reg], state, today)
        self.assertEqual(len(new_items_again), 1)

        # Once the window covers it, it is offered and not repeated.
        apply_state(state, [reg], [], today, offered_ids={"555"})
        self.assertTrue(state["seen"]["555"]["offered"])
        new_items_third, _ = diff([reg], state, today)
        self.assertEqual(new_items_third, [])

    def test_a_rule_in_a_state_written_before_the_window_counts_as_reported(self):
        state = {
            "version": 1, "last_run": None,
            "seen": {
                "666": {"title": "t", "kind": "k", "status": "",
                        "effective_date": "2026-12-17", "notified_windows": []},
            },
        }
        reg = _make_reg("666", effective="2026-12-17")
        new_items, _ = diff([reg], state, date(2026, 12, 9))
        self.assertEqual(new_items, [])


class TestEndToEnd(unittest.TestCase):
    """The whole pipeline, offline.

    The reporting window is opened wide here: the captured fixture pages carry
    fixed 2026 dates, and this test is about the payload, not the window.
    TestReportWindow covers the window itself.
    """

    def setUp(self):
        self._window = collect.report_window
        collect.report_window = lambda today, back=0, forward=0: (
            date(1970, 1, 1),
            date(2100, 1, 1),
        )

    def tearDown(self):
        collect.report_window = self._window

    def test_stdout_is_forced_to_utf8(self):
        list_doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        detail_doc = (FIXTURES / "bpk_detail_page.html").read_text(encoding="utf-8", errors="replace")

        def fake_fetch(url):
            return detail_doc if "/Details/" in url else list_doc

        class Stdout(io.StringIO):
            encoding = "cp1252"

            def reconfigure(self, encoding=None, **kwargs):
                self.encoding = encoding

        stream = Stdout()
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(stream):
                main(["--state", str(Path(tmp) / "seen.json")], fetch=fake_fetch, detail_fetch=fake_fetch)
        self.assertEqual(stream.encoding, "utf-8")

    def test_emits_the_documented_payload(self):
        list_doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        detail_doc = (FIXTURES / "bpk_detail_page.html").read_text(encoding="utf-8", errors="replace")

        def fake_fetch(url):
            return detail_doc if "/Details/" in url else list_doc

        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "seen.json"
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code = main(["--state", str(state_path)], fetch=fake_fetch, detail_fetch=fake_fetch)
            self.assertEqual(code, 0)
            payload = json.loads(buffer.getvalue())
            self.assertTrue(state_path.exists())

        self.assertIn("run_date", payload)
        self.assertIn("sources_ok", payload)
        self.assertIn("errors", payload)
        self.assertIn("new", payload)
        self.assertIn("due_soon", payload)
        self.assertIn("stats", payload)
        self.assertGreater(payload["stats"]["in_scope"], 0)
        self.assertGreater(len(payload["new"]), 0)

    def test_second_run_reports_nothing_new(self):
        list_doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        detail_doc = (FIXTURES / "bpk_detail_page.html").read_text(encoding="utf-8", errors="replace")

        def fake_fetch(url):
            return detail_doc if "/Details/" in url else list_doc

        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "seen.json"
            with contextlib.redirect_stdout(io.StringIO()):
                main(["--state", str(state_path)], fetch=fake_fetch, detail_fetch=fake_fetch)
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                main(["--state", str(state_path)], fetch=fake_fetch, detail_fetch=fake_fetch)
            payload = json.loads(buffer.getvalue())

        self.assertEqual(len(payload["new"]), 0)

    def test_first_run_flag_is_set_only_on_the_first_run(self):
        list_doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        detail_doc = (FIXTURES / "bpk_detail_page.html").read_text(encoding="utf-8", errors="replace")

        def fake_fetch(url):
            return detail_doc if "/Details/" in url else list_doc

        payloads = []
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "seen.json"
            for _ in range(2):
                buffer = io.StringIO()
                with contextlib.redirect_stdout(buffer):
                    main(["--state", str(state_path)], fetch=fake_fetch, detail_fetch=fake_fetch)
                payloads.append(json.loads(buffer.getvalue()))

        self.assertTrue(payloads[0]["first_run"])
        self.assertFalse(payloads[1]["first_run"])

    def test_only_new_items_are_enriched(self):
        list_doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        detail_doc = (FIXTURES / "bpk_detail_page.html").read_text(encoding="utf-8", errors="replace")
        detail_calls = []

        def fake_fetch(url):
            return detail_doc if "/Details/" in url else list_doc

        def counting_detail_fetch(url):
            detail_calls.append(url)
            return detail_doc

        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "seen.json"
            with contextlib.redirect_stdout(io.StringIO()):
                main(
                    ["--state", str(state_path)],
                    fetch=fake_fetch,
                    detail_fetch=counting_detail_fetch,
                )
            first_run_calls = len(detail_calls)
            with contextlib.redirect_stdout(io.StringIO()):
                main(
                    ["--state", str(state_path)],
                    fetch=fake_fetch,
                    detail_fetch=counting_detail_fetch,
                )

        self.assertGreater(first_run_calls, 0)
        self.assertEqual(len(detail_calls), first_run_calls)


class TestDetailParseFailure(unittest.TestCase):
    def test_a_detail_page_without_dates_is_reported_as_a_parse_error(self):
        list_doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")

        with tempfile.TemporaryDirectory() as tmp:
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                main(
                    ["--state", str(Path(tmp) / "seen.json")],
                    fetch=lambda url: list_doc,
                    detail_fetch=lambda url: "<html><body>tidak ada tanggal</body></html>",
                )
            payload = json.loads(buffer.getvalue())

        self.assertFalse(payload["sources_ok"])
        self.assertTrue(payload["errors"])
        self.assertTrue(all(e["reason"] == "parse_error" for e in payload["errors"]))
        self.assertTrue(any("/Details/" in e["source"] for e in payload["errors"]))
        self.assertTrue(all(item["effective_date"] is None for item in payload["new"]))


class TestRegPayloadStatus(unittest.TestCase):
    def _reg(self, effective):
        from collect import Reg
        return Reg(
            bpk_id="1", url="https://example.test/1", kind="Peraturan Menteri Ketenagakerjaan",
            number="12", year="2026", title="t", abstract="", status_text="Berlaku",
            category="", status_reg="", effective_date=effective,
        )

    def test_a_future_date_is_not_yet_in_force(self):
        payload = reg_payload(self._reg("2027-01-06"), date(2026, 12, 9))
        self.assertEqual(payload["status"], "belum_berlaku")

    def test_a_past_date_is_in_force(self):
        payload = reg_payload(self._reg("2026-08-27"), date(2026, 12, 9))
        self.assertEqual(payload["status"], "berlaku")

    def test_a_missing_date_is_unknown(self):
        payload = reg_payload(self._reg(None), date(2026, 12, 9))
        self.assertEqual(payload["status"], "unknown")

    def test_the_payload_carries_the_category_and_the_amendment_flag(self):
        reg = Reg(
            bpk_id="1", url="https://example.test/1", kind="Peraturan Menteri Ketenagakerjaan",
            number="12", year="2026", title="t", abstract="a", status_text="Berlaku",
            category="Peraturan Menteri Ketenagakerjaan", status_reg="Mencabut",
            effective_date="2026-08-27",
        )
        payload = reg_payload(reg, date(2026, 12, 9))
        self.assertEqual(payload["category"], "Peraturan Menteri Ketenagakerjaan")
        self.assertEqual(payload["status_reg"], "Mencabut")


class TestErrorReportingIsBounded(unittest.TestCase):
    def test_the_error_list_is_capped_and_the_true_count_reported(self):
        list_doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")

        def fake_fetch(url):
            return list_doc

        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "seen.json"
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                main(["--state", str(state_path)], fetch=fake_fetch, detail_fetch=fake_fetch)
            payload = json.loads(buffer.getvalue())

        self.assertLessEqual(len(payload["errors"]), MAX_ERRORS_REPORTED)
        self.assertEqual(payload["error_count"], len(payload["errors"]))
        self.assertFalse(payload["sources_ok"])

    def test_the_cap_actually_truncates_a_long_error_list(self):
        list_doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")

        def fake_fetch(url):
            return list_doc

        original = collect.MAX_ERRORS_REPORTED
        collect.MAX_ERRORS_REPORTED = 3
        try:
            with tempfile.TemporaryDirectory() as tmp:
                state_path = Path(tmp) / "seen.json"
                buffer = io.StringIO()
                with contextlib.redirect_stdout(buffer):
                    main(["--state", str(state_path)], fetch=fake_fetch, detail_fetch=fake_fetch)
                payload = json.loads(buffer.getvalue())
        finally:
            collect.MAX_ERRORS_REPORTED = original

        self.assertEqual(len(payload["errors"]), 3)
        self.assertGreater(payload["error_count"], 3)
        self.assertFalse(payload["sources_ok"])


class TestAllowedUrls(unittest.TestCase):
    def test_the_bpk_host_is_allowed(self):
        self.assertTrue(collect.is_allowed_url("https://peraturan.bpk.go.id/Search?jenis=105"))

    def test_the_www_alias_is_allowed(self):
        """A defensive allowance: it is kept even though it does not resolve."""
        self.assertTrue(collect.is_allowed_url("https://www.peraturan.bpk.go.id/Search"))

    def test_plain_http_is_refused(self):
        self.assertFalse(collect.is_allowed_url("http://peraturan.bpk.go.id/Search"))

    def test_another_host_is_refused(self):
        self.assertFalse(collect.is_allowed_url("https://evil.test/Search"))

    def test_a_look_alike_host_is_refused(self):
        """A suffix match would let this through."""
        self.assertFalse(collect.is_allowed_url("https://peraturan.bpk.go.id.evil.test/Search"))

    def test_the_cloud_metadata_address_is_refused(self):
        self.assertFalse(collect.is_allowed_url("https://169.254.169.254/latest/meta-data/"))

    def test_a_non_standard_port_is_refused(self):
        self.assertFalse(collect.is_allowed_url("https://peraturan.bpk.go.id:8443/Search"))

    def test_the_default_https_port_is_allowed(self):
        self.assertTrue(collect.is_allowed_url("https://peraturan.bpk.go.id:443/Search"))

    def test_a_malformed_port_is_refused(self):
        self.assertFalse(collect.is_allowed_url("https://peraturan.bpk.go.id:not-a-port/Search"))


class TestUserAgent(unittest.TestCase):
    def test_the_user_agent_names_the_real_platform(self):
        with unittest.mock.patch.object(collect.platform, "system", lambda: "Darwin"):
            agent = collect.user_agent()
        self.assertNotIn("Windows", agent)
        self.assertIn("kd-claude-skills", agent)

    def test_windows_still_names_windows(self):
        with unittest.mock.patch.object(collect.platform, "system", lambda: "Windows"):
            self.assertIn("Windows NT", collect.user_agent())


class TestRedirectConfinement(unittest.TestCase):
    """A redirect must never reach a host that is not allow-listed."""

    @contextlib.contextmanager
    def _redirect_pair(self):
        """Start a redirector and the internal target it points at.

        The redirector answers `302` with a `Location` pointing at the
        internal server, which records every request it receives.  Yields
        (redirector_port, internal_port, hits).
        """
        import http.server
        import socketserver
        import threading

        hits = []

        class Internal(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"INTERNAL-SECRET")

            def log_message(self, *args):
                pass

        class Redirector(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(302)
                self.send_header("Location", f"http://127.0.0.1:{iport}/latest/meta-data/")
                self.end_headers()

            def log_message(self, *args):
                pass

        with socketserver.TCPServer(("127.0.0.1", 0), Internal) as internal:
            iport = internal.server_address[1]
            threading.Thread(target=internal.serve_forever, daemon=True).start()

            with socketserver.TCPServer(("127.0.0.1", 0), Redirector) as public:
                pport = public.server_address[1]
                threading.Thread(target=public.serve_forever, daemon=True).start()
                try:
                    yield pport, iport, hits
                finally:
                    public.shutdown()
                    internal.shutdown()

    def test_a_redirect_to_an_internal_service_is_refused(self):
        with self._redirect_pair() as (pport, iport, hits):
            opener = urllib.request.build_opener(collect.ConfinedRedirectHandler())
            with self.assertRaises(urllib.error.HTTPError):
                opener.open(f"http://127.0.0.1:{pport}/Search", timeout=5)
            self.assertEqual(hits, [], "the internal service was reached")

    def test_http_get_refuses_a_redirect_to_an_internal_service(self):
        """`http_get` must fetch through the confined opener.

        The redirect target sits on the same host but a different port, so
        it is outside the allow-list while the redirector is inside it.
        """
        with self._redirect_pair() as (pport, iport, hits):
            with unittest.mock.patch.multiple(
                collect,
                ALLOWED_HOSTS=frozenset({"127.0.0.1"}),
                ALLOWED_SCHEMES=frozenset({"http", "https"}),
                ALLOWED_PORTS=frozenset({None, pport}),
            ):
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    collect.http_get(f"http://127.0.0.1:{pport}/Search")
            self.assertIn("redirect refused", str(caught.exception))
            self.assertEqual(hits, [], "the internal service was reached")

    def test_the_refused_redirect_is_a_usable_response(self):
        """The refusal hands back a closed response, not a half-built one."""
        with self._redirect_pair() as (pport, iport, hits):
            with unittest.mock.patch.multiple(
                collect,
                ALLOWED_HOSTS=frozenset({"127.0.0.1"}),
                ALLOWED_SCHEMES=frozenset({"http", "https"}),
                ALLOWED_PORTS=frozenset({None, pport}),
            ):
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    collect.http_get(f"http://127.0.0.1:{pport}/Search")
            error = caught.exception
        self.assertEqual(error.read(), b"")
        self.assertEqual(error.geturl(), f"http://127.0.0.1:{pport}/Search")
        error.close()


class TestTextResponses(unittest.TestCase):
    """The rejection list: an unexpected but harmless type must not stop us."""

    def test_an_unusual_but_harmless_type_is_accepted(self):
        self.assertTrue(collect.is_text_response("application/xhtml+xml"))

    def test_case_and_whitespace_are_ignored(self):
        self.assertTrue(collect.is_text_response("TEXT/HTML ; charset=utf-8"))


class TestResponseLimits(unittest.TestCase):
    def _serve(self, body: bytes, content_type: str):
        import http.server
        import socketserver
        import threading

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = socketserver.TCPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server, f"http://127.0.0.1:{port}/x", port

    def _allow_loopback(self, port: int):
        """Let the collector talk to the loopback server for this test only."""
        return unittest.mock.patch.multiple(
            collect,
            ALLOWED_HOSTS=frozenset({"127.0.0.1"}),
            ALLOWED_SCHEMES=frozenset({"http", "https"}),
            ALLOWED_PORTS=frozenset({None, port}),
        )

    def test_a_body_over_the_cap_is_refused(self):
        server, url, port = self._serve(b"x" * 5000, "text/html")
        try:
            with self._allow_loopback(port), \
                 unittest.mock.patch.object(collect, "MAX_RESPONSE_BYTES", 1000):
                with self.assertRaises(Exception) as caught:
                    collect.http_get(url)
            self.assertIn("exceeds", str(caught.exception))
        finally:
            server.shutdown()
            server.server_close()

    def test_a_binary_content_type_is_refused(self):
        server, url, port = self._serve(b"%PDF-1.4", "application/pdf")
        try:
            with self._allow_loopback(port):
                with self.assertRaises(Exception) as caught:
                    collect.http_get(url)
            self.assertIn("content type", str(caught.exception))
        finally:
            server.shutdown()
            server.server_close()

    def test_a_text_response_is_accepted(self):
        server, url, port = self._serve(b"<html>ok</html>", "text/html; charset=utf-8")
        try:
            with self._allow_loopback(port):
                body = collect.http_get(url)
            self.assertEqual(body, "<html>ok</html>")
        finally:
            server.shutdown()
            server.server_close()

    def test_a_url_outside_the_allow_list_is_refused(self):
        with self.assertRaises(ValueError):
            collect.http_get("http://127.0.0.1:1/x")


class TestTextLength(unittest.TestCase):
    def test_a_huge_title_is_truncated(self):
        doc = (
            '<div class="card-body"><a href="/Details/1/x">x</a>'
            '<div class="col-lg-10 fs-2 fw-bold pe-4">' + "A" * 100_000 + "</div></div>"
        )
        regs = collect.parse_list_page(doc)
        self.assertEqual(len(regs), 1)
        self.assertLessEqual(len(regs[0].title), collect.MAX_TEXT_LENGTH)


class TestHostAllowList(unittest.TestCase):
    """The host note in `references/sources.md` must agree with the code.

    The note is what tells an agent which hosts it may fetch; the
    collector's `ALLOWED_HOSTS` is what the code actually enforces. When
    the two drift apart, the skill reasons from a list the code does not
    honour - which is how a host the collector will not touch ends up
    looking allowed.

    The tier hosts are read out of the tier sections of `sources.md`
    rather than listed here, so a host added to a tier table has to reach
    the note without this file being edited.
    """

    NOTE_MARKER = "**These are the only hosts this skill may fetch.**"
    HOST_LINE = re.compile(r"^> *- `([A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,})`")
    URL_HOST = re.compile(r"https?://([A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,})")
    EXCLUSION = re.compile(
        r"`([A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,})` is "
        r"(?:\*\*not\*\* on this list|not on the allow-list)"
    )
    TIER_START = "## Tier 1"
    TIER_END = "## Tier 3"

    def _sources_text(self):
        path = Path(__file__).parent.parent / "references" / "sources.md"
        return path.read_text(encoding="utf-8")

    def _note_hosts(self):
        """The hosts the note enumerates, read out of the note itself.

        The note is the run of blockquote lines that starts at the marker,
        so a host named anywhere else in the file is not mistaken for one
        the note lists.
        """
        lines = self._sources_text().splitlines()
        hosts = []
        for index, line in enumerate(lines):
            if self.NOTE_MARKER not in line:
                continue
            for follow in lines[index:]:
                if not follow.startswith(">"):
                    break
                match = self.HOST_LINE.match(follow)
                if match:
                    hosts.append(match.group(1))
            break
        return hosts

    def _tier_section(self):
        """The text of the tier sections - tier 1, tier 2 and tier 2b.

        These are the sections that name fetch targets. Tier 3 is the web
        sweep, which is a search tool and not a source of pages.
        """
        text = self._sources_text()
        start = text.find(self.TIER_START)
        end = text.find(self.TIER_END)
        self.assertNotEqual(start, -1, f"sources.md has no {self.TIER_START} section")
        self.assertNotEqual(end, -1, f"sources.md has no {self.TIER_END} section")
        return text[start:end]

    def _excluded_hosts(self):
        """The hosts the file says it does not fetch.

        A host the file excludes is not a fetch target, even when a URL
        for it appears in a tier section - that is the WhatsApp channel
        link, which the file names as excluded in two places.
        """
        return set(self.EXCLUSION.findall(self._sources_text()))

    def _tier_hosts(self):
        """The hosts the tier sections name as fetch targets.

        A fetch target is a URL the tier sections give. Three kinds of
        mention are not fetch targets, and each is left out for the
        reason the file itself gives:

        - the spelling warning names a domain, not a URL, so it carries
          no scheme - `kemenkeu.go.id` and `jdih.kemnakeu.go.id` are not
          fetched;
        - a URL in a blockquote is a note - the DJSN note names a path
          that redirects to a login, not a listing to read;
        - a host the file excludes is excluded on purpose.
        """
        hosts = set()
        for line in self._tier_section().splitlines():
            if line.startswith(">"):
                continue
            hosts.update(self.URL_HOST.findall(line))
        return hosts - self._excluded_hosts()

    def test_the_note_lists_exactly_the_hosts_the_skill_fetches(self):
        hosts = self._note_hosts()
        self.assertTrue(
            hosts,
            "the note enumerates no hosts - it does not list one host per "
            "line, so the allow-list cannot be read off it",
        )
        for host in sorted(collect.ALLOWED_HOSTS):
            self.assertIn(
                host,
                hosts,
                f"{host} is in the collector's ALLOWED_HOSTS but the note does "
                f"not list it as a host this skill may fetch",
            )
        self.assertIn(
            "whatsapp.com",
            self._sources_text(),
            "the note does not name whatsapp.com at all - it has to be "
            "named as excluded, not left unmentioned",
        )
        self.assertIn(
            "whatsapp.com",
            self._excluded_hosts(),
            "the file no longer says it does not fetch whatsapp.com - the "
            "exclusion has to be stated, not implied",
        )
        self.assertNotIn(
            "whatsapp.com",
            hosts,
            "whatsapp.com is listed as fetchable, but it is a channel link "
            "the skill does not fetch",
        )
        known = set(collect.ALLOWED_HOSTS) | self._tier_hosts()
        for host in hosts:
            self.assertIn(
                host,
                known,
                f"{host} is listed as fetchable, but neither the collector "
                f"nor the tier sections fetch it",
            )

    def test_the_note_lists_every_host_the_tier_sections_fetch(self):
        hosts = self._note_hosts()
        for host in sorted(self._tier_hosts()):
            self.assertIn(
                host,
                hosts,
                f"{host} is a host the tier sections fetch but the note does "
                f"not list it as a host this skill may fetch",
            )


if __name__ == "__main__":
    unittest.main()
