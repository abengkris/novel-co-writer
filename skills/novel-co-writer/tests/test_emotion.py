import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
import emotion  # noqa: E402
import novel  # noqa: E402

TABEL = """# Busur Emosi

| Bab | Tokoh | Emosi | Tingkat | Peristiwa |
|---|---|---|---|---|
| 1 | Arum | cemas | rendah | membuka warung |
| 2 | Arum | marah | tinggi | penawaran pembeli |
| 3 | Arum | marah | tinggi | |
| 4 | Arum | marah | tinggi | |
| 5 | Arum | lega | sedang | utang lunas |
"""


class BusurEmosiTest(unittest.TestCase):
    """novel emotion: lintasan per tokoh, transisi tanpa dukungan, stagnasi."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-emo-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "Emosi",
                          "--author", "Uji"])[0] == 0
        for n, teks in ((1, "Arum membuka warung."),
                        (2, "Arum menolak penawaran pembeli."),
                        (5, "Arum melunasi utang.")):
            (self.proyek / "chapters" / ("bab-%02d.md" % n)).write_text(
                "# Bab %d — Uji\n\n%s\n" % (n, teks), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _tabel(self, teks=TABEL):
        p = self.proyek / "bible" / "emotional-arc.md"
        p.write_text(teks, encoding="utf-8")

    def test_parse_tabel_dan_lintasan(self):
        self._tabel()
        data = emotion.analyse(self.proyek)
        self.assertEqual(data["schema"], emotion.SCHEMA)
        items = data["characters"]["Arum"]
        self.assertEqual([r["chapter"] for r in items], [1, 2, 3, 4, 5])
        self.assertEqual(items[0]["level"], "low")
        self.assertEqual(items[1]["level"], "high")
        self.assertTrue(items[0]["evidence"])
        self.assertEqual(data["story"][0]["chapter"], 1)

    def test_transisi_tanpa_peristiwa(self):
        self._tabel(TABEL.replace("| 5 | Arum | lega | sedang | utang lunas |",
                                  "| 5 | Arum | lega | sedang | |"))
        kinds = [f["kind"] for f in emotion.analyse(self.proyek)["findings"]]
        self.assertIn("emotion-transition-unsupported", kinds)

    def test_stagnasi_berkepanjangan(self):
        self._tabel()
        kinds = [f["kind"] for f in emotion.analyse(self.proyek)["findings"]]
        self.assertIn("emotion-stagnation", kinds)

    def test_progresi_bertahap_tanpa_temuan(self):
        self._tabel("""# Busur Emosi

| Bab | Tokoh | Emosi | Tingkat | Peristiwa |
|---|---|---|---|---|
| 1 | Arum | cemas | rendah | membuka warung |
| 2 | Arum | waspada | sedang | penawaran pembeli |
| 5 | Arum | lega | sedang | utang lunas |
""")
        self.assertEqual(emotion.analyse(self.proyek)["findings"], [])

    def test_beberapa_tokoh_terpisah(self):
        self._tabel(TABEL + "| 2 | Karim | bingung | sedang | melihat Arum |\n")
        data = emotion.analyse(self.proyek)
        self.assertEqual(set(data["characters"]), {"Arum", "Karim"})
        self.assertEqual(len(data["characters"]["Karim"]), 1)

    def test_bagian_datar_disengaja_tidak_dihukum(self):
        self._tabel("""# Busur Emosi

| Bab | Tokoh | Emosi | Tingkat | Peristiwa |
|---|---|---|---|---|
| 1 | Arum | tenang | rendah | membuka warung |
| 2 | Arum | tenang | rendah | menutup warung |
""")
        self.assertEqual(emotion.analyse(self.proyek)["findings"], [])

    def test_tanpa_anotasi_dan_cli_json(self):
        data = emotion.analyse(self.proyek)
        self.assertEqual(data["characters"], {})
        self.assertEqual(data["findings"], [])
        self._tabel()
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "emotion", "--json"])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertEqual(json.loads(keluar)["schema"], emotion.SCHEMA)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "emotion"])
        self.assertIn("Arum", keluar)

    def test_tingkat_bukan_ukuran_objektif(self):
        self._tabel()
        data = emotion.analyse(self.proyek)
        for row in data["characters"]["Arum"]:
            self.assertIn(row["level"], ("low", "medium", "high", None))
        self.assertIn("label", emotion.__doc__.lower())


if __name__ == "__main__":
    unittest.main()
