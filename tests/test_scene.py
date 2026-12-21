import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
import novel  # noqa: E402
import scene  # noqa: E402


def kartu(*adegan):
    baris = ["# Rencana Adegan — Bab 1 — Hujan", "", "Status: rencana", ""]
    for i, isi in enumerate(adegan, 1):
        baris += ["## Adegan %d" % i, ""] + list(isi) + [""]
    return "\n".join(baris)


class EfektivitasAdeganTest(unittest.TestCase):
    """novel scene: tujuan, konflik, perubahan, dan adegan tenang yang disengaja."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-scene-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "Adegan",
                          "--author", "Uji"])[0] == 0

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _tulis(self, teks, bab="bab-01"):
        p = self.proyek / "scenes" / (bab + ".md")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(teks, encoding="utf-8")
        return p

    def _analisis(self, bab="bab-01"):
        return scene.analyse(self.proyek, None, bab)

    def test_adegan_berdampak_tinggi_tanpa_temuan(self):
        self._tulis(kartu([
            "- POV: Arum", "- Keinginan: Menjual semua ayam",
            "- Konflik: Pelanggan menawar terlalu rendah",
            "- Hasil: Ya, tapi ia kehilangan keranjang"]))
        self.assertEqual(self._analisis()["findings"], [])

    def test_adegan_tenang_reflektif_bukan_cacat(self):
        self._tulis(kartu([
            "- POV: Arum", "- Keinginan: Mengingat ibunya",
            "- Konflik: Tidak ada yang menghalangi",
            "- Hasil: Ia memutuskan berhenti berjualan"]))
        data = self._analisis()
        self.assertEqual(data["findings"], [])
        self.assertEqual(data["chapters"][0]["scenes"][0]["pov"], "Arum")

    def test_adegan_tanpa_tujuan_konflik_dan_perubahan(self):
        self._tulis(kartu(["- POV: Arum"]))
        kinds = [f["kind"] for f in self._analisis()["findings"]]
        self.assertIn("scene-goal-missing", kinds)
        self.assertIn("scene-conflict-missing", kinds)
        self.assertIn("scene-no-change", kinds)

    def test_adegan_berulang(self):
        self._tulis(kartu([
            "- POV: Arum", "- Keinginan: Menjual semua ayam",
            "- Konflik: Pelanggan menawar terlalu rendah", "- Hasil: Ya"],
            ["- POV: Arum", "- Keinginan: Menjual semua ayam",
             "- Konflik: Pelanggan menawar terlalu rendah", "- Hasil: Tidak"]))
        temuan = self._analisis()["findings"]
        kinds = [f["kind"] for f in temuan]
        self.assertIn("scene-repetition", kinds)
        self.assertEqual(len(temuan), 1)  # satu adegan, satu temuan (dedupe)

    def test_adegan_setup_dan_payoff_dikenali_sebagai_berfungsi(self):
        self._tulis(kartu([
            "- POV: Arum", "- Keinginan: Mengetahui isi kaleng",
            "- Konflik: Kaleng terkunci", "- Hasil: Ia menemukan kunci"],
            ["- POV: Arum", "- Keinginan: Membuka kaleng",
             "- Konflik: Tidak ada yang mengingat kuncinya",
             "- Hasil: Kunci lama muncul di kaleng"]))
        self.assertEqual(self._analisis()["findings"], [])

    def test_tempo_lambat_disengaja_tidak_dinilai(self):
        self._tulis(kartu([
            "- POV: Arum", "- Keinginan: Menikmati pagi",
            "- Konflik: Tidak ada", "- Hasil: Suasana pasar terbangun"]))
        data = self._analisis()
        self.assertTrue(all(f["severity"] == "info" for f in data["findings"]))
        self.assertTrue(all(f["subjective"] for f in data["findings"]))

    def test_cli_json_dan_dismiss(self):
        self._tulis(kartu(["- POV: Arum"]))
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "scene", "1",
                                         "--json"])
        self.assertEqual(kode, 0, keluar + galat)
        data = json.loads(keluar)
        self.assertEqual(data["schema"], scene.SCHEMA)
        fid = data["findings"][0]["id"]
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "scene", "1",
                                         "--dismiss", fid])
        self.assertEqual(kode, 0, keluar + galat)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "scene", "1",
                                         "--json"])
        self.assertEqual(json.loads(keluar)["findings"][0]["disposition"], "dismissed")

    def test_parse_cards_sama_dengan_webui(self):
        import webui
        self.assertEqual(scene.parse_cards, webui.parse_scene_cards)
        self._tulis(kartu(["- POV: Arum", "- Keinginan: Pulang"]))
        data = self._analisis()
        self.assertEqual(data["chapters"][0]["scenes"][0]["goal"], "Pulang")


if __name__ == "__main__":
    unittest.main()
