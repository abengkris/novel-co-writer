import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
import dialogue  # noqa: E402
import novel  # noqa: E402


class DialogSubteksTest(unittest.TestCase):
    """novel dialogue: kandidat heuristik, subjektif, bisa di-dismiss."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-dlg-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "Dialog",
                          "--author", "Uji"])[0] == 0

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _bab(self, teks, nomor=1):
        p = self.proyek / "chapters" / ("bab-%02d.md" % nomor)
        p.write_text("# Bab %d — Uji\n\n%s\n" % (nomor, teks), encoding="utf-8")
        return p

    def _analisis(self, nomor=1):
        return dialogue.analyse(self.proyek, None, "bab-%02d" % nomor)

    def test_dialog_wajar_tanpa_temuan(self):
        self._bab('"Aku sudah menghitung uang di laci dua kali," kata Arum pelan.\n'
                  'Karim mengangguk lalu mengunci pintu belakang tanpa menjawab.')
        data = self._analisis()
        self.assertEqual(data["schema"], dialogue.SCHEMA)
        self.assertEqual(data["chapters"][0]["lines"], 1)
        self.assertEqual(data["findings"], [])

    def test_dialog_eksposisi_ditandai_subjektif(self):
        self._bab('"Seperti yang sudah kamu tahu, warung ini warisan kakek kita, '
                  'dan seperti yang kita sepakati kemarin kita buka tiap hari," kata Arum.')
        f = self._analisis()["findings"][0]
        self.assertEqual(f["kind"], "dialogue-exposition")
        self.assertTrue(f["subjective"])
        self.assertEqual(f["source"], "dialogue")
        self.assertLessEqual(f["confidence"], 0.5)
        self.assertIn("seperti yang", f["quote"].lower())

    def test_pidato_panjang_dan_kutipan_tanpa_penutur(self):
        self._bab('"Aku berangkat pagi-pagi sekali sebelum pasar buka dan tidak akan '
                  'pulang sebelum semua dagangan habis terjual di lapak ini, lalu aku '
                  'akan menghitung uang receh di kaleng bekas sampai lampu jalan '
                  'menyala dan baru berhenti setelah tidak ada pembeli yang tersisa '
                  'di depan warung tua ini."')
        kinds = [f["kind"] for f in self._analisis()["findings"]]
        self.assertIn("dialogue-long-speech", kinds)
        self.assertIn("dialogue-unattributed", kinds)

    def test_baris_berulang_dan_suara_seragam(self):
        baris = []
        for i in range(3):
            baris.append('"Ya," kata Arum.')
            baris.append('"Ya," kata Karim.')
        self._bab("\n".join(baris))
        kinds = [f["kind"] for f in self._analisis()["findings"]]
        self.assertIn("dialogue-repetition", kinds)
        self.assertIn("dialogue-voice-flat", kinds)

    def test_statistik_penutur_angka_bukan_penilaian(self):
        self._bab('"Aku pergi dulu," kata Arum.\n"Tunggu," kata Karim.\n'
                  '"Aku harus pulang sekarang juga," kata Arum.\n"Ya," kata Karim.')
        stats = self._analisis()["speakers"]
        self.assertEqual(set(stats), {"Arum", "Karim"})
        self.assertEqual(stats["Arum"]["lines"], 2)
        self.assertIn("avg_words", self._analisis()["chapters"][0]["speakers"]["Arum"])

    def test_dismiss_dan_undismiss_lewat_cli(self):
        self._bab('"Seperti yang sudah kamu tahu, warung ini warisan kakek kita, '
                  'dan seperti yang kita sepakati kemarin kita buka tiap hari," kata Arum.')
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "dialogue", "1",
                                         "--json"])
        self.assertEqual(kode, 0, keluar + galat)
        fid = json.loads(keluar)["findings"][0]["id"]
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "dialogue", "1",
                                         "--dismiss", fid])
        self.assertEqual(kode, 0, keluar + galat)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "dialogue", "1",
                                         "--json"])
        self.assertEqual(json.loads(keluar)["findings"][0]["disposition"], "dismissed")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "dialogue", "1",
                                         "--undismiss", fid])
        self.assertEqual(kode, 0, keluar + galat)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "dialogue", "1",
                                         "--json"])
        self.assertEqual(json.loads(keluar)["findings"][0]["disposition"], "open")

    def test_bab_tidak_ada_dan_nama_tidak_dikenal(self):
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "dialogue", "9"])
        self.assertNotEqual(kode, 0)
        self._bab('"Ya," kata Arum.')
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "dialogue", "1",
                                         "--dismiss", "dialogue:apa:0"])
        self.assertEqual(kode, 1)


if __name__ == "__main__":
    unittest.main()
