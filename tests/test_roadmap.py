"""Roadmap produk tetap utuh: fase, kriteria selesai, dan statusnya.

Roadmap (`docs/roadmap.md`) adalah acuan kerja bertahap ke 3.0. Tes ini menjaga
tiga hal yang paling mudah rusak tanpa ketahuan: judul fase yang disebut di
beberapa dokumen, tabel status yang harus terus cocok dengan judul fase, dan
catatan temuan audit yang menjadi alasannya.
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
        fase = re.findall(r"^## Fase (\d) — (.+?)$", self.teks, re.M)
        self.assertEqual([n for n, _ in fase], [str(i) for i in range(1, 8)])
        self.assertEqual(self.teks.count("**Kriteria selesai F"), 7)

    def test_status_cocok_dengan_judul_fase(self):
        judul = {n: nama for n, nama in
                 re.findall(r"^## Fase (\d) — (.+?) \(v[\d.]+\)$", self.teks, re.M)}
        status = re.findall(r"^\| F(\d) — (.+?) \| ([\d.]+) \| (\w+) \|", self.teks, re.M)
        self.assertEqual(len(status), 7, "tabel status harus memuat tujuh fase")
        for n, nama, _, keadaan in status:
            self.assertEqual(nama, judul[n], f"nama fase {n} berbeda antar tabel")
            self.assertIn(keadaan, {"belum", "jalan", "selesai"})

    def test_catatan_temuan_audit_ada(self):
        # Tabel ini mencegah roadmap mengulang kesimpulan audit yang keliru.
        for kode in ("A1", "A2", "A3", "A4", "A5", "A6"):
            self.assertIn(f"| {kode} |", self.teks)

    def test_dokumen_bukti_audit_ada(self):
        for nama in ("audit-validasi.md", "audit-keluaran.md"):
            self.assertTrue((AKAR / "docs" / nama).is_file(), nama)
            self.assertIn(nama, self.teks, "roadmap harus menunjuk dokumen bukti")
            isi = (AKAR / "docs" / nama).read_text(encoding="utf-8")
            self.assertRegex(isi, r"`[\w./-]+\.(py|md|css):\d+",
                             f"{nama} harus menyebut bukti berkas:baris")

    def test_keputusan_bahasa_dan_perangkat_tercatat(self):
        # Konvensi kode Inggris dan dua target perangkat tidak boleh hilang diam-diam.
        for kunci in ("keputusan K-1", "Keputusan K-2", "Keputusan K-3"):
            self.assertIn(kunci, self.teks)
        self.assertIn("NOVEL_LANG", self.teks)
        self.assertIn("laptop dan HP, keduanya", self.teks)
        self.assertIn("tests/test_bahasa.py", self.teks)
        self.assertNotIn("Titik keputusan D1 (sebelum F2)", self.teks,
                         "D1 sudah diputuskan, jangan ditanyakan ulang di roadmap")

    def test_tidak_mengklaim_shadcn(self):
        # Posisi yang ditolak harus tercatat, bukan diam-diam dibuka lagi.
        self.assertIn("Posisi yang ditolak", self.teks)
        self.assertIn("shadcn", self.teks)


if __name__ == "__main__":
    unittest.main()
