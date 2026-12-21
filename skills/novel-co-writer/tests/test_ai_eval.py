import json
import subprocess
import sys
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR / "scripts"))
sys.path.insert(0, str(AKAR))
import ai_eval  # noqa: E402

KORPUS = AKAR / "benchmark" / "v1" / "cases.json"
SKRIP = AKAR / "scripts" / "ai_eval.py"
DASAR = AKAR / "benchmark" / "v1" / "ai_eval_baseline.json"


class AiEvalTest(unittest.TestCase):
    """ai_eval: akurasi bukti, kutipan karangan, actionability, voice, mock vs live."""

    def setUp(self):
        self.korpus = json.loads(KORPUS.read_text(encoding="utf-8"))
        self.cases = ai_eval.model_cases(self.korpus)

    def test_ada_sepuluh_kasus_model(self):
        self.assertEqual(len(self.cases), 10)
        self.assertTrue(all(c["needs"] == "model" for c in self.cases))

    def test_skor_menghitung_kutipan_terverifikasi_dan_karangan(self):
        text = "# Bab 1 — Hujan\n\nArum menutup warung.\n"
        findings = [
            {"quote": "Arum menutup warung.", "action": "x"},
            {"quote": "tidak ada di naskah", "action": ""},
        ]
        s = ai_eval.score(findings, text)
        self.assertEqual(s["findings"], 2)
        self.assertEqual(s["evidence_accuracy"], 0.5)
        self.assertEqual(s["hallucination_rate"], 0.5)
        self.assertEqual(s["actionability"], 0.5)

    def test_kosong_tanpa_temuan_nol(self):
        s = ai_eval.score([], "apa saja")
        self.assertEqual(s["findings"], 0)
        self.assertEqual(s["evidence_accuracy"], 0.0)

    def test_voice_preservation_identik_satu(self):
        t = "# Bab 1 — Hujan\n\nArum menutup warung. Hujan turun tipis.\n"
        self.assertEqual(ai_eval.voice_preservation(t, t), 1.0)
        self.assertTrue(ai_eval.is_chapter_like(t))
        self.assertFalse(ai_eval.is_chapter_like('{"findings": []}'))

    def test_evaluasi_mock_tidak_divalidasi(self):
        replies = ai_eval.canned_replies(self.korpus)
        r = ai_eval.evaluate(self.korpus, lambda c: replies[c["id"]])
        self.assertEqual(r["mode"], "mock")
        self.assertFalse(r["validated"])
        self.assertEqual(r["metrics"]["cases"], 10)
        self.assertGreater(r["metrics"]["hallucination_rate"], 0)

    def test_live_butuh_anggaran_eksplisit(self):
        ok, _ = ai_eval.check_live_budget("")
        self.assertFalse(ok)
        ok, _ = ai_eval.check_live_budget("0")
        self.assertFalse(ok)
        ok, _ = ai_eval.check_live_budget("0.05")
        self.assertTrue(ok)
        hasil = subprocess.run([sys.executable, str(SKRIP), "--live"],
                               capture_output=True, text=True)
        self.assertEqual(hasil.returncode, 2)
        self.assertIn("budget", hasil.stdout)

    def test_baseline_dan_regresi(self):
        self.assertTrue(DASAR.is_file())
        hasil = subprocess.run([sys.executable, str(SKRIP), "--baseline"],
                               capture_output=True, text=True)
        self.assertEqual(hasil.returncode, 0, hasil.stdout + hasil.stderr)
        now = json.loads(DASAR.read_text(encoding="utf-8"))["metrics"]
        buruk = dict(now, evidence_accuracy=0.0)
        reg = ai_eval.baseline_compare(buruk, now)
        self.assertTrue(any(r["metric"] == "evidence_accuracy" for r in reg))

    def test_cli_json(self):
        hasil = subprocess.run([sys.executable, str(SKRIP), "--json"],
                               capture_output=True, text=True)
        self.assertEqual(hasil.returncode, 0, hasil.stderr)
        data = json.loads(hasil.stdout)
        self.assertEqual(data["schema"], ai_eval.SCHEMA)
        self.assertFalse(data["validated"])


if __name__ == "__main__":
    unittest.main()
