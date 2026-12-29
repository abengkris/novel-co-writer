import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
import novel  # noqa: E402
import timeline  # noqa: E402


class TimelineKontinuitasTest(unittest.TestCase):
    """novel timeline: kontradiksi deterministik, unknowns, dan bukti."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-tl-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "Waktu",
                          "--author", "Uji"])[0] == 0

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _tulis(self, rel, teks):
        p = self.proyek / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(teks, encoding="utf-8")

    def _bab(self, nomor, teks):
        self._tulis("chapters/bab-%02d.md" % nomor, "# Bab %d — Uji\n\n%s\n" % (nomor, teks))

    def _analisis(self, bab=None):
        return timeline.analyse(self.proyek, None, bab)

    def test_kontradiksi_hari(self):
        self._tulis("bible/timeline.md",
                    "# Timeline\n\n- Bab 1 — Senin pagi.\n- Bab 2 — Selasa malam.\n")
        self._bab(1, "Senin pagi Arum membuka warung.")
        self._bab(2, "Rabu malam Arum pulang.")
        temuan = self._analisis()["findings"]
        self.assertEqual(len(temuan), 1)
        self.assertEqual(temuan[0]["kind"], "timeline-date")
        self.assertEqual(temuan[0]["location"]["chapter"], "bab-02")
        self.assertIn("rabu", temuan[0]["evidence"])

    def test_hari_di_dialog_bukan_tanggal_bab(self):
        # "Kamu punya waktu sampai Rabu" is a deadline, not the day the chapter is set.
        self._tulis("bible/timeline.md", "# Timeline\n\n- Bab 1 — Senin pagi.\n")
        self._bab(1, 'Senin pagi Arum membuka warung. "Kamu punya waktu sampai Rabu," kata Nur.')
        self.assertEqual(self._analisis()["findings"], [])

    def test_kontradiksi_usia(self):
        self._tulis("bible/characters/arum.md", "# Arum\n\n- Usia: 30\n")
        self._bab(1, "Arum berusia 45 tahun dan membuka warung.")
        kinds = [f["kind"] for f in self._analisis()["findings"]]
        self.assertIn("timeline-age", kinds)

    def test_urutan_peristiwa(self):
        self._tulis("bible/timeline.md",
                    "# Timeline\n\n- Bab 1 — 5 Mei 2024, pasar buka.\n"
                    "- Bab 2 — 1 Maret 2024, hujan deras.\n")
        self._bab(1, "Pasar buka.")
        self._bab(2, "Hujan deras.")
        kinds = [f["kind"] for f in self._analisis()["findings"]]
        self.assertIn("timeline-order", kinds)

    def test_pengetahuan_tokoh_benang_plot(self):
        self._tulis("bible/plot-threads.md",
                    "# Plot\n\n| Benang | Dibuka | Harus ditutup | Status |\n"
                    "|---|---|---|---|\n| Utang ayah | Bab 2 | Bab 4 | terbuka |\n")
        self._bab(1, "Arum mengingat utang ayah lalu terdiam.")
        self._bab(2, "Ia membuka buku catatan.")
        kinds = [f["kind"] for f in self._analisis()["findings"]]
        self.assertIn("timeline-knowledge", kinds)

    def test_tanggal_hilang_jadi_unknown_bukan_temuan(self):
        self._tulis("bible/timeline.md", "# Timeline\n\n- Bab 1 — [hari, tanggal].\n")
        self._bab(1, "Arum membuka warung.")
        data = self._analisis()
        self.assertEqual(data["findings"], [])
        self.assertTrue(any("no date" in u["reason"] for u in data["unknowns"]))

    def test_waktu_relatif_jadi_unknown(self):
        self._tulis("bible/timeline.md", "# Timeline\n\n- Bab 1 — Senin pagi.\n")
        self._bab(1, "Kemarin Arum pulang larut.")
        data = self._analisis()
        self.assertTrue(any("relative" in u["reason"] for u in data["unknowns"]))

    def test_waktu_relatif_jauh_bukan_unknown(self):
        # "Tiga tahun lalu" is backstory, not a claim about this chapter's date.
        self._tulis("bible/timeline.md", "# Timeline\n\n- Bab 1 — Senin pagi.\n")
        self._bab(1, "Senin pagi Arum membuka warung yang tinggal tiga tahun lalu.")
        data = self._analisis()
        self.assertFalse(any("relative" in u["reason"] for u in data["unknowns"]),
                         data["unknowns"])

    def test_hari_ambigu_jadi_unknown(self):
        self._tulis("bible/timeline.md", "# Timeline\n\n- Bab 1 — Senin pagi.\n")
        self._bab(1, "Senin pagi ia berangkat, Selasa malam ia pulang.")
        data = self._analisis()
        self.assertTrue(any("ambiguous" in u["reason"] for u in data["unknowns"]))
        self.assertEqual(data["findings"], [])

    def test_lokasi_rencana_adegan_tidak_disebut(self):
        self._tulis("scenes/bab-01.md",
                    "# Rencana Adegan — Bab 1 — Uji\n\n## Adegan 1\n\n- Lokasi: Pasar Sari\n")
        self._bab(1, "Arum membuka warung di gang sempit.")
        kinds = [f["kind"] for f in self._analisis()["findings"]]
        self.assertIn("timeline-location", kinds)

    def test_cli_json_dan_tanpa_data(self):
        self._tulis("bible/timeline.md", "# Timeline\n")
        self._bab(1, "Arum membuka warung.")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "timeline", "--json"])
        self.assertEqual(kode, 0, keluar + galat)
        data = json.loads(keluar)
        self.assertEqual(data["schema"], timeline.SCHEMA)
        self.assertEqual(data["entries"], [])


if __name__ == "__main__":
    unittest.main()
