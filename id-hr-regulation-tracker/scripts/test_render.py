"""Offline tests for render_pdf.py. Never touches the network or a browser."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from render_pdf import digest_to_html, find_browser  # noqa: E402

DIGEST = """🔖 ENGLISH VERSION

📋 Indonesian HR Regulation Digest — 9 Dec 2026

⚠️ This is the initial backfill. Every regulation ever published counts as
new — 381 in scope, of which one is not yet in force.

🔴 NOT YET IN FORCE — action required
   Peraturan Menteri Keuangan 81/2026 · "Perubahan atas PMK 190/PMK.04/2022"
   Effective 17 Dec 2026 (8 days left) · — · INFORMATIONAL
   Summary: Amends PMK 190/PMK.04/2022.
   Impact: No payroll impact.
   Link: https://peraturan.bpk.go.id/Details/361051/pmk-no-81-tahun-2026

⚪ Informational only
   Peraturan Menteri Ketenagakerjaan 13/2026 · "Pedoman Penyaluran Bantuan"

🔖 VERSI BAHASA INDONESIA

📋 Ringkasan Regulasi SDM Indonesia — 9 Des 2026

🔴 BELUM BERLAKU — perlu tindakan
   Peraturan Menteri Keuangan 81/2026 · "Perubahan atas PMK 190/PMK.04/2022"
   Berlaku 17 Des 2026 (8 hari lagi) · — · INFORMATIONAL
   Ringkasan: Mengubah PMK 190/PMK.04/2022.
   Dampak: Tidak ada dampak pada payroll.
   Link: https://peraturan.bpk.go.id/Details/361051/pmk-no-81-tahun-2026

⚪ Informasi saja
   Peraturan Menteri Ketenagakerjaan 13/2026 · "Pedoman Penyaluran Bantuan"
"""


class TestDigestToHtml(unittest.TestCase):
    def test_english_section_header_becomes_a_heading(self):
        html = digest_to_html(DIGEST)
        self.assertIn('<h2 class="action">🔴 NOT YET IN FORCE', html)

    def test_bahasa_section_header_becomes_a_heading(self):
        html = digest_to_html(DIGEST)
        self.assertIn('<h2 class="action">🔴 BELUM BERLAKU', html)

    def test_both_language_sections_are_present(self):
        html = digest_to_html(DIGEST)
        self.assertIn('<h1 class="title">📋 Indonesian HR Regulation Digest', html)
        self.assertIn('<h1 class="title">📋 Ringkasan Regulasi SDM Indonesia', html)

    def test_a_language_cover_takes_a_page_of_its_own(self):
        html = digest_to_html(DIGEST)
        self.assertIn('<div class="cover"><h1>ENGLISH VERSION</h1>', html)
        self.assertIn('<div class="cover"><h1>VERSI BAHASA INDONESIA</h1>', html)

    def test_the_two_sections_are_not_interleaved(self):
        """No entry carries both an English and an Indonesian summary."""
        html = digest_to_html(DIGEST)
        self.assertNotIn("Summary:", html.split("BELUM BERLAKU")[1])

    def test_prose_starting_with_a_marker_stays_prose(self):
        """The backfill note opens with an emoji but is not a section."""
        html = digest_to_html(DIGEST)
        self.assertNotIn("<h2", html.split("initial backfill")[0])
        self.assertIn("initial backfill", html)

    def test_informational_section_gets_its_own_class(self):
        html = digest_to_html(DIGEST)
        self.assertIn('<h2 class="info">⚪ Informational only', html)
        self.assertIn('<h2 class="info">⚪ Informasi saja', html)

    def test_url_chunk_becomes_a_link(self):
        html = digest_to_html(DIGEST)
        self.assertIn('<a class="pdf-link" href="https://peraturan.bpk.go.id', html)

    def test_the_link_carries_its_label(self):
        html = digest_to_html(DIGEST)
        self.assertIn('<span class="link-label">Link: </span>', html)

    def test_every_band_gets_its_own_heading(self):
        """The one-month band carries a variation selector on its marker."""
        html = digest_to_html(DIGEST + "\n⚠️ ≤ 1 month\n   No entries.\n")
        self.assertIn('<h2 class="action">⚠️ ≤ 1 month</h2>', html)

    def test_the_widest_band_covers_the_end_of_the_reporting_window(self):
        html = digest_to_html("🟡 3–6 months (0)\n   No entries.\n")
        self.assertIn('<h2 class="action">🟡 3–6 months (0)</h2>', html)

    def test_a_band_heading_keeps_its_count(self):
        html = digest_to_html("🔴 ALREADY IN FORCE — action required (2)\n   No entries.\n")
        self.assertIn(
            '<h2 class="action">🔴 ALREADY IN FORCE — action required (2)</h2>', html
        )

    def test_a_numbered_entry_keeps_its_number(self):
        html = digest_to_html(
            "🔴 ALREADY IN FORCE — action required (1)\n"
            '   1. Peraturan Menteri Ketenagakerjaan 18/2026 · "X"\n'
            "   In force since 04 Dec 2026 · Payroll & Tax · MATERIAL\n"
        )
        self.assertIn(
            '<div class="blk lead">1. Peraturan Menteri Ketenagakerjaan 18/2026', html
        )

    def test_entry_body_is_kept_verbatim(self):
        html = digest_to_html(DIGEST)
        self.assertIn("Effective 17 Dec 2026 (8 days left) · — · INFORMATIONAL", html)
        self.assertIn("Berlaku 17 Des 2026 (8 hari lagi) · — · INFORMATIONAL", html)

    def test_hard_wrapped_text_is_reflowed_to_fill_the_width(self):
        """The source wraps at 75 characters; the rendering must not keep the
        breaks, or the page ends short of the margin."""
        html = digest_to_html(DIGEST)
        self.assertIn('<div class="blk lead">Summary: Amends PMK 190/PMK.04/2022.', html)
        self.assertNotIn('<pre class="body">', html)

    def test_entry_lines_are_indented_by_a_hanging_indent(self):
        html = digest_to_html(DIGEST)
        self.assertIn('<div class="blk lead">Peraturan Menteri Keuangan 81/2026', html)

    def test_html_in_the_source_is_escaped(self):
        html = digest_to_html("Summary: <script>alert(1)</script>\n")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_crlf_input_renders_the_same(self):
        self.assertEqual(
            digest_to_html(DIGEST.replace("\n", "\r\n")),
            digest_to_html(DIGEST),
        )


class TestMarkdownNotes(unittest.TestCase):
    def test_markdown_headings_are_rendered(self):
        html = digest_to_html("# Title\n\n## Section\n")
        self.assertIn("<h1>Title</h1>", html)
        self.assertIn('<h2 class="title">Section</h2>', html)

    def test_fenced_code_becomes_a_code_block(self):
        html = digest_to_html('```bash\nsurf aimode --timeout 300 "x"\n```\n')
        self.assertIn('<pre class="code">', html)
        self.assertIn("surf aimode", html)

    def test_horizontal_rule_is_rendered(self):
        self.assertIn("<hr>", digest_to_html("a\n\n---\n\nb\n"))


class TestBrowser(unittest.TestCase):
    def test_a_browser_is_available_on_this_machine(self):
        self.assertIsNotNone(find_browser())


if __name__ == "__main__":
    unittest.main()
