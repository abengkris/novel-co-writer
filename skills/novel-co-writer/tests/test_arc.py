import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
import arc  # noqa: E402
import novel  # noqa: E402

BUSUR = """
## Busur
- Keinginan: membuka cabang warung
- Kebutuhan: diterima tetangga
- Keadaan awal: penjual kecil
- Keadaan akhir: pemilik dua warung
- Titik balik: Bab %s
%s
"""


class BusurTokohTest(unittest.TestCase):
    """novel arc: busur terdeklarasi, bukti bab, tokoh statis, dan banyak tokoh."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-arc-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "Busur",
                          "--author", "Uji"])[0] == 0

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _kartu(self, nama, isi=None):
        p = self.proyek / "bible" / "characters" / (nama.lower() + ".md")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# %s\n\n- Peran: tokoh utama\n%s"
                     % (nama, isi or ""), encoding="utf-8")
        return p

    def _bab(self, nomor, teks):
        p = self.proyek / "chapters" / ("bab-%02d.md" % nomor)
        p.write_text("# Bab %d — Uji\n\n%s\n" % (nomor, teks), encoding="utf-8")
        return p

    def _analisis(self, nama=None):
        return arc.summary(arc.analyse(self.proyek), nama)

    def test_busur_positif_tanpa_temuan(self):
        self._kartu("Arum", BUSUR % (1, "- Statis: tidak"))
        self._bab(1, "Arum membuka warung pagi-pagi.")
        item = self._analisis()["characters"][0]
        self.assertTrue(item["declared"])
        self.assertEqual(item["turning_points"], [1])
        self.assertEqual(item["chapters"], ["bab-01"])
        self.assertEqual(item["findings"], [])

    def test_transformasi_tanpa_dukungan(self):
        self._kartu("Arum", """
## Busur
- Keinginan: membuka cabang
- Keadaan akhir: pemilik dua warung
- Statis: tidak
""")
        self._bab(1, "Arum menutup warung lebih awal.")
        kinds = [f["kind"] for f in self._analisis()["characters"][0]["findings"]]
        self.assertIn("arc-unsupported", kinds)
        self.assertIn("arc-stagnation", kinds)

    def test_tokoh_statis_dikecualikan(self):
        self._kartu("Arum", """
## Busur
- Keinginan: membuka cabang
- Keadaan akhir: tetap penjual kecil
- Statis: ya
""")
        self._bab(1, "Arum menutup warung lebih awal.")
        item = self._analisis()["characters"][0]
        self.assertTrue(item["static"])
        self.assertEqual(item["findings"], [])

    def test_titik_balik_tanpa_bukti(self):
        self._kartu("Arum", BUSUR % (3, "- Statis: tidak"))
        self._bab(1, "Arum membuka warung.")
        self._bab(3, "Karim menutup pintu belakang.")
        temuan = self._analisis()["characters"][0]["findings"]
        self.assertEqual([f["kind"] for f in temuan], ["arc-evidence"])
        self.assertEqual(temuan[0]["location"]["chapter"], "bab-03")
        self.assertEqual(temuan[0]["severity"], "warning")

    def test_titik_balik_ke_bab_tidak_ada(self):
        self._kartu("Arum", BUSUR % (7, "- Statis: tidak"))
        self._bab(1, "Arum membuka warung.")
        temuan = self._analisis()["characters"][0]["findings"]
        self.assertEqual([f["kind"] for f in temuan], ["arc-evidence"])
        self.assertIn("does not exist", temuan[0]["evidence"])

    def test_kartu_tanpa_bagian_busur_bukan_cacat(self):
        self._kartu("Arum")
        self._bab(1, "Arum membuka warung.")
        item = self._analisis()["characters"][0]
        self.assertFalse(item["declared"])
        self.assertEqual(item["findings"], [])

    def test_banyak_tokoh_dianalisis_terpisah(self):
        self._kartu("Arum", BUSUR % (1, "- Statis: tidak"))
        self._kartu("Karim")
        self._bab(1, "Arum membuka warung.")
        data = self._analisis()
        nama = {c["name"]: c for c in data["characters"]}
        self.assertEqual(set(nama), {"Arum", "Karim"})
        self.assertTrue(nama["Arum"]["declared"])
        self.assertFalse(nama["Karim"]["declared"])
        self.assertEqual(len(data["findings"]), 0)
        self.assertIn("character:arum", [c["id"] for c in data["characters"]])

    def test_cli_json_dan_tokoh_tidak_dikenal(self):
        self._kartu("Arum", BUSUR % (1, "- Statis: tidak"))
        self._bab(1, "Arum membuka warung.")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "arc", "--json"])
        self.assertEqual(kode, 0, keluar + galat)
        data = json.loads(keluar)
        self.assertEqual(data["schema"], "novel-co-writer/arc@1")
        self.assertEqual(data["findings"], [])
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "arc",
                                         "--character", "Tidak Ada"])
        self.assertEqual(kode, 1)

    def test_proyek_lama_tetap_jalan(self):
        lama = self.tmp / "lama"
        (lama / "chapters").mkdir(parents=True)
        (lama / "bible" / "characters").mkdir(parents=True)
        (lama / "novel.json").write_text(json.dumps({"title": "Lama", "author": "A"}),
                                         encoding="utf-8")
        (lama / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Lama\n\nRaka membuka pintu.\n", encoding="utf-8")
        (lama / "bible" / "characters" / "raka.md").write_text(
            "# Raka\n\n## Busur\n- Keinginan: pulang\n- Titik balik: Bab 1\n",
            encoding="utf-8")
        data = arc.summary(arc.analyse(lama))
        self.assertEqual([c["name"] for c in data["characters"]], ["Raka"])
        self.assertTrue(data["characters"][0]["declared"])
        self.assertEqual(data["characters"][0]["chapters"], ["bab-01"])


if __name__ == "__main__":
    unittest.main()
