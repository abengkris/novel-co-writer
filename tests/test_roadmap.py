"""The product roadmap stays intact: phases, done criteria, and status.

The roadmap (`docs/roadmap.md`) is the step-by-step plan up to 3.0. This test
guards the three things that break most easily without anyone noticing: the
phase titles that other documents cite, the status table that must keep matching
those titles, and the audit findings that justify them.
"""

import re
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
ROADMAP = AKAR / "docs" / "roadmap.md"


class RoadmapProdukTest(unittest.TestCase):
    def setUp(self):
        self.teks = ROADMAP.read_text(encoding="utf-8")

    def test_berkas_ada_dan_menyebut_seri_versi(self):
        self.assertIn("Novel Co-Writer 3.0", self.teks)
        for versi in ("2.31.0", "2.32.0", "2.33.0", "2.34.0", "2.35.0",
                      "2.36.0", "3.0.0"):
            self.assertIn(versi, self.teks)

    def test_tujuh_fase_dengan_kriteria_selesai(self):
        fase = re.findall(r"^## Phase (\d) — (.+?)$", self.teks, re.M)
        self.assertEqual([n for n, _ in fase], [str(i) for i in range(1, 8)])
        self.assertEqual(self.teks.count("**Done criteria F"), 7)

    def test_status_cocok_dengan_judul_fase(self):
        judul = {n: nama for n, nama in
                 re.findall(r"^## Phase (\d) — (.+?) \(v[\d.]+\)$", self.teks, re.M)}
        status = re.findall(
            r"^\| F(\d) — (.+?) \| ([\d.]+) \| (not started|in progress|done) \|",
            self.teks, re.M)
        self.assertEqual(len(status), 7, "the status table must list seven phases")
        for n, nama, _, keadaan in status:
            self.assertEqual(nama, judul[n], f"phase {n} name differs between tables")
            self.assertIn(keadaan, {"not started", "in progress", "done"})

    def test_catatan_temuan_audit_ada(self):
        # This table keeps the roadmap from repeating a wrong audit conclusion.
        for kode in ("A1", "A2", "A3", "A4", "A5", "A6"):
            self.assertIn(f"| {kode} |", self.teks)

    def test_dokumen_bukti_audit_ada(self):
        for nama in ("audit-validasi.md", "audit-keluaran.md"):
            self.assertTrue((AKAR / "docs" / nama).is_file(), nama)
            self.assertIn(nama, self.teks, "the roadmap must cite the evidence files")
            isi = (AKAR / "docs" / nama).read_text(encoding="utf-8")
            self.assertRegex(isi, r"`[\w./-]+\.(py|md|css):\d+",
                             f"{nama} must cite file:line evidence")

    def test_keputusan_bahasa_dan_perangkat_tercatat(self):
        # The English-code convention and the two device targets must not vanish.
        for kunci in ("K-1 decision", "K-2 decision", "K-3 decision"):
            self.assertIn(kunci, self.teks)
        self.assertIn("NOVEL_LANG", self.teks)
        self.assertIn("laptop and phone, both are official targets", self.teks)
        self.assertIn("tests/test_bahasa.py", self.teks)
        self.assertNotIn("D1 decision point (before F2)", self.teks,
                         "D1 is decided, do not ask it again in the roadmap")

    def test_tidak_mengklaim_shadcn(self):
        # Rejected positions must stay recorded, not quietly reopened.
        self.assertIn("Rejected positions", self.teks)
        self.assertIn("shadcn", self.teks)


if __name__ == "__main__":
    unittest.main()