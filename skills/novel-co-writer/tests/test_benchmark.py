import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
sys.path.insert(0, str(AKAR / "scripts"))
import benchmark  # noqa: E402

KORPUS = AKAR / "benchmark" / "v1" / "cases.json"
SKRIP = AKAR / "scripts" / "benchmark.py"


class BenchmarkKorpusTest(unittest.TestCase):
    """korpus benchmark sintetis: skema, anotasi, dan reproduksibilitas."""

    def setUp(self):
        self.korpus = json.loads(KORPUS.read_text(encoding="utf-8"))

    def test_skema_dan_cakupan_valid(self):
        self.assertEqual(benchmark.validate(self.korpus), [])
        coverage = set(self.korpus["coverage"])
        self.assertEqual(len(coverage), 10)
        kategori = {c["category"] for c in self.korpus["cases"]}
        self.assertTrue(coverage <= kategori)
        self.assertTrue({"positive", "ambiguous", "subjective"} <=
                        {c["polarity"] for c in self.korpus["cases"]})
        self.assertTrue({"deterministic", "model"} <=
                        {c["needs"] for c in self.korpus["cases"]})

    def test_versi_tercatat(self):
        self.assertTrue(self.korpus["version"].startswith("1."))
        self.assertTrue(KORPUS.is_file())
        self.assertTrue((AKAR / "benchmark" / "README.md").is_file())

    def test_evidence_ada_di_naskah_dan_subjektif_punya_tafsir(self):
        for case in self.korpus["cases"]:
            teks = "\n".join(v for k, v in case["files"].items()
                             if k.startswith("chapters/"))
            for item in case.get("expect") or []:
                self.assertIn(item["evidence"], teks, case["id"])
            if case["polarity"] in ("ambiguous", "subjective"):
                self.assertGreaterEqual(len(case.get("accept") or []), 2, case["id"])
            if case["behaviour"] == "must-not-find":
                self.assertTrue(case.get("false_positives"), case["id"])

    def test_runner_deterministik_dan_lulus(self):
        pertama = benchmark.run(self.korpus)
        kedua = benchmark.run(self.korpus)
        self.assertEqual(json.dumps(pertama, sort_keys=True),
                         json.dumps(kedua, sort_keys=True))
        self.assertEqual(pertama["failed"], 0)
        self.assertEqual(pertama["passed"], 6)
        self.assertEqual(pertama["skipped_model"], 10)

    def test_cli_json_dan_skema_rusak(self):
        hasil = subprocess.run([sys.executable, str(SKRIP), "--json"],
                               capture_output=True, text=True)
        self.assertEqual(hasil.returncode, 0, hasil.stderr)
        data = json.loads(hasil.stdout)
        self.assertEqual(data["cases"], 16)
        self.assertEqual(data["version"], self.korpus["version"])

        rusak = copy.deepcopy(self.korpus)
        rusak["cases"][0]["expect"][0]["evidence"] = "kalimat yang tidak ada"
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "rusak.json"
            p.write_text(json.dumps(rusak), encoding="utf-8")
            hasil = subprocess.run([sys.executable, str(SKRIP), "--corpus", str(p)],
                                   capture_output=True, text=True)
        self.assertEqual(hasil.returncode, 2)
        self.assertIn("invalid", hasil.stdout)

        tertunda = copy.deepcopy(self.korpus)
        tertunda["cases"][0]["expect"].append(
            {"kind": "glossary", "line": 3, "evidence": "apotik"})
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "tertunda.json"
            p.write_text(json.dumps(tertunda), encoding="utf-8")
            hasil = subprocess.run([sys.executable, str(SKRIP), "--corpus", str(p), "--json"],
                                   capture_output=True, text=True)
        self.assertEqual(hasil.returncode, 1)
        self.assertTrue(json.loads(hasil.stdout)["failed"])


if __name__ == "__main__":
    unittest.main()
