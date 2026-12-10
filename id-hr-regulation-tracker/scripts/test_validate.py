"""Offline tests for validate_digest.py. Never touches the network."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import validate_digest  # noqa: E402


def _entry(**overrides):
    """One entry as the triage writes it."""
    entry = {
        "bpk_id": "360782",
        "instrument": "Peraturan Menteri Ketenagakerjaan",
        "number": "17",
        "year": "2026",
        "title": "Pencabutan Peraturan Menteri Ketenagakerjaan Nomor 4 Tahun 2023",
        "url": "https://peraturan.bpk.go.id/Details/360782/permenaker-no-17",
        "status_reg": "Mencabut",
        "status": "berlaku",
        "effective_date": "2026-11-17",
        "domain": "Core HR",
        "materiality": "MATERIAL",
        "summary_en": "Revokes Permenaker 4/2023.",
        "summary_id": "Mencabut Permenaker 4/2023.",
        "impact": "The social-security basis for migrant workers moves to BP2MI.",
        "deltas": [
            {"label": "Wage subsidy amount", "from": "Rp900,000.00", "to": "Rp600,000.00"}
        ],
    }
    entry.update(overrides)
    return entry


def _payload(**overrides):
    payload = {
        "run_date": "2026-12-10",
        "window_start": "2026-11-01",
        "window_end": "2027-06-30",
        "sources_ok": True,
        "error_count": 0,
        "errors": [],
        "entries": [_entry()],
    }
    payload.update(overrides)
    return payload


class TestCheck(unittest.TestCase):
    def test_a_well_formed_sidecar_passes(self):
        self.assertEqual(validate_digest.check(_payload()), [])

    def test_a_missing_top_level_field_is_reported(self):
        payload = _payload()
        del payload["window_end"]
        self.assertIn("missing window_end", validate_digest.check(payload))

    def test_entries_must_be_a_list(self):
        self.assertTrue(validate_digest.check(_payload(entries={})))

    def test_a_missing_entry_field_is_reported(self):
        payload = _payload(entries=[_entry()])
        del payload["entries"][0]["materiality"]
        self.assertIn("entry 0 is missing materiality", validate_digest.check(payload))

    def test_deltas_are_optional(self):
        payload = _payload(entries=[_entry(deltas=[])])
        self.assertEqual(validate_digest.check(payload), [])

    def test_a_delta_must_carry_the_three_fields(self):
        payload = _payload(entries=[_entry(deltas=[{"label": "x", "from": "1"}])])
        self.assertIn("entry 0 delta 0 is missing to", validate_digest.check(payload))

    def test_a_file_that_is_not_an_object_is_rejected(self):
        self.assertTrue(validate_digest.check([]))


class TestMain(unittest.TestCase):
    def _write(self, text):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                            encoding="utf-8")
        handle.write(text)
        handle.close()
        return handle.name

    def test_a_good_file_exits_zero(self):
        path = self._write(json.dumps(_payload()))
        self.assertEqual(validate_digest.main([path]), 0)

    def test_a_broken_file_exits_one(self):
        path = self._write("{ not json")
        self.assertEqual(validate_digest.main([path]), 1)

    def test_a_missing_file_exits_one(self):
        self.assertEqual(validate_digest.main(["/nonexistent/digest.json"]), 1)

    def test_no_argument_exits_two(self):
        self.assertEqual(validate_digest.main([]), 2)


if __name__ == "__main__":
    unittest.main()
