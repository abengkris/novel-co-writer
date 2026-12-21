import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
import novel  # noqa: E402
import voice  # noqa: E402

SAMPEL = ("Arum membuka warung pagi-pagi lalu menyapu halaman depan yang basah oleh "
          "embun sebelum pembeli pertama datang dengan keranjang kuning. Ia menata "
          "dagangan dan menunggu pembeli dengan sabar. " * 30)


class ProfilSuaraTest(unittest.TestCase):
    """novel voice: profil dari sampel, drift, allow, dan sampel pendek."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-voice-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "Suara",
                          "--author", "Uji"])[0] == 0
        self.sampel = self.tmp / "sampel.txt"
        self.sampel.write_text(SAMPEL, encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _bab(self, teks, nomor=1):
        p = self.proyek / "chapters" / ("bab-%02d.md" % nomor)
        p.write_text("# Bab %d — Uji\n\n%s\n" % (nomor, teks), encoding="utf-8")
        return p

    def _build(self):
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "voice", "--build",
                                         "--sample", str(self.sampel)])
        return kode, keluar + galat

    def test_profil_dari_sampel_dan_drift_kosong(self):
        kode, out = self._build()
        self.assertEqual(kode, 0, out)
        self.assertTrue((self.proyek / "bible" / "voice-profile.json").is_file())
        self._bab(SAMPEL)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "voice", "1", "--json"])
        self.assertEqual(kode, 0, keluar + galat)
        data = json.loads(keluar)
        self.assertEqual(data["schema"], voice.SCHEMA)
        self.assertEqual(data["chapters"][0]["findings"], [])

    def test_drift_ritme_dan_pov(self):
        self._build()
        self._bab("Aku pergi. Aku pulang. Aku tidur. Aku bangun. " * 40)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "voice", "1", "--json"])
        kinds = [f["kind"] for f in json.loads(keluar)["chapters"][0]["findings"]]
        self.assertIn("voice-drift-rhythm", kinds)
        self.assertIn("voice-drift-pov", kinds)

    def test_allow_menandai_perubahan_disengaja(self):
        self._build()
        self._bab("Aku pergi. Aku pulang. " * 40)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "voice", "1",
                                         "--allow", "bab-01"])
        self.assertEqual(kode, 0, keluar + galat)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "voice", "1", "--json"])
        data = json.loads(keluar)
        self.assertTrue(data["chapters"][0]["drift"]["allowed"])
        self.assertEqual(data["chapters"][0]["findings"], [])
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "voice", "1",
                                         "--unallow", "bab-01"])
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "voice", "1", "--json"])
        self.assertTrue(json.loads(keluar)["chapters"][0]["findings"])

    def test_sampel_pendek_uncertain_tanpa_temuan(self):
        pendek = self.tmp / "pendek.txt"
        pendek.write_text("Arum membuka warung pagi-pagi. " * 5, encoding="utf-8")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "voice", "--build",
                                         "--sample", str(pendek)])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertTrue(json.loads(
            (self.proyek / "bible" / "voice-profile.json").read_text(encoding="utf-8")
        )["uncertain"])
        self._bab("Aku pergi. " * 200)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "voice", "1", "--json"])
        data = json.loads(keluar)
        self.assertTrue(data["profile"]["uncertain"])
        self.assertEqual(data["chapters"][0]["findings"], [])

    def test_tanpa_profil_dan_sampel_hilang(self):
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "voice", "1"])
        self.assertEqual(kode, 1)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "voice", "--build",
                                         "--sample", str(self.tmp / "tidak-ada.txt")])
        self.assertNotEqual(kode, 0)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "voice", "--build"])
        self.assertNotEqual(kode, 0)

    def test_pov_ketiga_konsisten_tanpa_drift_pov(self):
        self._build()
        self._bab("Ia membuka warung lalu menyapu halaman depan yang basah oleh embun "
                  "sebelum pembeli pertama datang dengan keranjang kuning. " * 30)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "voice", "1", "--json"])
        kinds = [f["kind"] for f in json.loads(keluar)["chapters"][0]["findings"]]
        self.assertNotIn("voice-drift-pov", kinds)

    def test_dialog_bukan_bagian_narasi(self):
        m = voice.metrics('"Aku pergi sekarang juga," kata Arum. Ia menutup pintu.')
        self.assertGreater(m["dialogue_share"], 0)
        self.assertLess(m["first_person_per_1000"], m["third_person_per_1000"])


if __name__ == "__main__":
    unittest.main()
