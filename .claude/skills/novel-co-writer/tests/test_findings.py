import json
import sys
import tempfile
import shutil
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
import findings as contract  # noqa: E402
import novel  # noqa: E402
import writer  # noqa: E402

TEKS = "# Bab 1 — Hujan\n\nHujan turun tipis sepanjang pagi.\nArum menutup warung.\n"


class KontrakTemuanTest(unittest.TestCase):
    """Kontrak temuan: bentuk kanonik, verifikasi kutipan, dan dedupe."""

    def test_bentuk_kanonik_lengkap(self):
        item = contract.normalise({"kind": "spelling", "severity": "high",
                                   "quote": "Hujan turun tipis sepanjang pagi.",
                                   "evidence": "ejaan", "action": "ganti"},
                                  TEKS, "bab-01")
        self.assertEqual(set(contract.KEYS) - set(item), set())
        self.assertIn(item["severity"], contract.SEVERITY)
        self.assertEqual(item["severity"], "error")
        self.assertEqual(item["location"], {"chapter": "bab-01", "line": 3})
        self.assertFalse(item["uncertain"])
        self.assertEqual(item["disposition"], "open")
        self.assertEqual(item["source"], "deterministic")
        json.dumps(item)  # serialisasi tidak boleh gagal

    def test_verifikasi_kutipan_dan_kutipan_karangan(self):
        self.assertTrue(contract.verify("Arum menutup warung.", TEKS))
        self.assertFalse(contract.verify("Arum membuka pintu.", TEKS))
        self.assertFalse(contract.verify("Arum menutup warung.", TEKS, line=3))
        item = contract.normalise({"kind": "ai", "quote": "Arum membuka pintu.",
                                   "severity": "high"}, TEKS, "bab-01", source="ai")
        self.assertTrue(item["uncertain"])
        self.assertIsNone(item["location"]["line"])
        self.assertEqual(item["source"], "ai")

    def test_lokasi_tidak_valid_dinormalkan(self):
        item = contract.normalise({"kind": "spelling", "severity": "error",
                                   "quote": "Arum menutup warung.",
                                   "location": {"chapter": "bab-01", "line": 99}}, TEKS)
        self.assertEqual(item["location"]["line"], 4)
        item = contract.normalise({"kind": "rhythm", "quote": "",
                                   "location": {"chapter": "bab-01", "line": 99}}, TEKS)
        self.assertIsNone(item["location"]["line"])

    def test_severity_lain_dipetakan(self):
        for masuk, keluar in (("high", "error"), ("medium", "warning"),
                              ("low", "info"), ("rendah", "info"),
                              ("aneh", "warning")):
            item = contract.normalise({"kind": "x", "severity": masuk})
            self.assertEqual(item["severity"], keluar, masuk)
        self.assertEqual(contract.rank("error"), 0)
        self.assertEqual(contract.rank("info"), 2)

    def test_temuan_ganda_dibuang(self):
        satu = {"kind": "spelling", "quote": "Hujan turun tipis sepanjang pagi.",
                "location": {"chapter": "bab-01", "line": 3}}
        dua = dict(satu)
        beda = {"kind": "spelling", "quote": "Arum menutup warung.",
                "location": {"chapter": "bab-01", "line": 4}}
        hasil = contract.dedupe([contract.normalise(satu, TEKS),
                                 contract.normalise(dua, TEKS),
                                 contract.normalise(beda, TEKS)])
        self.assertEqual(len(hasil), 2)

    def test_review_dan_kontinuitas_satu_bentuk(self):
        tmp = Path(tempfile.mkdtemp(prefix="ncw-find-"))
        try:
            proyek = tmp / "buku"
            assert novel.run(["init", str(proyek), "--title", "T",
                              "--author", "A"])[0] == 0
            (proyek / "chapters" / "bab-01.md").write_text(TEKS, encoding="utf-8")
            cfg = novel.load(proyek)
            review = [contract.normalise(f, TEKS, "bab-01")
                      for f in novel.review_findings(cfg, proyek / "chapters" / "bab-01.md", 1)]
            self.assertTrue(review)
            for item in review:
                self.assertEqual(set(contract.KEYS) - set(item), set())
            kontinuitas = [contract.normalise(item, TEKS, "bab-01", source="continuity")
                           for item in writer.parse_temuan(
                               json.dumps({"findings": [
                                   {"category": "plot", "severity": "high",
                                    "quote": "Hujan turun tipis sepanjang pagi.",
                                    "issue": "benang terbuka", "reference": "plot-threads.md"}]}),
                               TEKS)]
            self.assertEqual(len(kontinuitas), 1)
            self.assertEqual(set(contract.KEYS) - set(kontinuitas[0]), set())
            self.assertEqual(kontinuitas[0]["severity"], "error")
            self.assertEqual(kontinuitas[0]["action"], "plot-threads.md")
            self.assertEqual(kontinuitas[0]["location"]["line"], 3)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
