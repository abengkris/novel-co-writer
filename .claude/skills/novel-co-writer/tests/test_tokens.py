import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
import context  # noqa: E402
import novel  # noqa: E402
import tokens  # noqa: E402


class TokenEstimateTest(unittest.TestCase):
    """tokens: label, rentang, unicode, kosong, tokenizer tak tersedia."""

    def test_kosong_nol(self):
        self.assertEqual(tokens.count(""), 0)
        self.assertEqual(tokens.count(None), 0)
        d = tokens.detail("")
        self.assertEqual(d["tokens"], 0)
        self.assertEqual(d["label"], "estimated")

    def test_label_dan_rentang_tidak_presisi_palsu(self):
        d = tokens.detail("Hujan turun tipis sepanjang pagi di Jakarta.")
        self.assertEqual(d["label"], "estimated")
        self.assertLess(d["low"], d["tokens"])
        self.assertGreater(d["high"], d["tokens"])
        self.assertIn(d["method"], ("heuristic", "tokenizer"))

    def test_unicode_cjk_dihitung_per_karakter(self):
        latin = tokens.heuristic("a" * 400)
        cjk = tokens.heuristic("你好世界" * 20)
        self.assertEqual(latin, 100)
        self.assertGreaterEqual(cjk, 80)

    def test_indonesia_dan_inggris_sama_keluarga(self):
        id_ = tokens.detail("Hujan turun di Jakarta pagi ini.")
        en = tokens.detail("Rain falls in Jakarta this morning.")
        self.assertAlmostEqual(id_["tokens"], en["tokens"], delta=3)

    def test_konteks_panjang_tetap_terukur(self):
        teks = "Kalimat panjang. " * 5000
        d = tokens.detail(teks)
        self.assertGreater(d["tokens"], 1000)
        self.assertEqual(d["chars"], len(teks))

    def test_tokenizer_tidak_tersedia_pakai_heuristik(self):
        with mock.patch.dict(sys.modules, {"tiktoken": None}):
            d = tokens.detail("Hujan turun.")
            self.assertEqual(d["method"], "heuristic")
            self.assertEqual(d["label"], "estimated")

    def test_actual_usage_terpisah(self):
        self.assertIsNone(tokens.actual(None))
        self.assertIsNone(tokens.actual({}))
        a = tokens.actual({"prompt_tokens": 12, "completion_tokens": 4,
                           "total_tokens": 16})
        self.assertEqual(a["label"], "actual")
        self.assertEqual(a["total_tokens"], 16)

    def test_provider_dari_nama_model(self):
        self.assertEqual(tokens.provider_of("gpt-4.1-mini"), "openai")
        self.assertEqual(tokens.provider_of("claude-sonnet-4"), "anthropic")
        self.assertEqual(tokens.provider_of("gemini-flash"), "google")
        self.assertEqual(tokens.provider_of("deepseek-v4.1-flash"), "deepseek")
        self.assertEqual(tokens.provider_of("model-lokal"), "default")

    def test_cli_tokens_json(self):
        kode, keluar, galat = novel.run(["tokens", "Hujan turun.", "--json"])
        self.assertEqual(kode, 0, keluar + galat)
        data = json.loads(keluar)
        self.assertEqual(data["label"], "estimated")
        self.assertIn("low", data)
        self.assertIn("high", data)


class TokenBudgetTest(unittest.TestCase):
    """Anggaran konteks dihormati: bagian dihitung dengan batas atas estimasi."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-tok-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "T",
                          "--author", "A"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Uji\n\n" + ("Arum menutup warung. " * 40), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_budget_dihormati_dengan_batas_atas(self):
        doc = context.build(self.proyek, novel.load(self.proyek), "bab-01", budget=60)
        self.assertLessEqual(doc["used_tokens"], 60)
        self.assertEqual(doc["token_label"], "estimated")
        self.assertIn(doc["token_method"], ("heuristic", "tokenizer"))
        for s in doc["sections"]:
            self.assertLessEqual(s["tokens"], s["token_high"])

    def test_konteks_menyertakan_rentang_per_bagian(self):
        doc = context.build(self.proyek, novel.load(self.proyek), "bab-01")
        for s in doc["sections"]:
            self.assertIn("token_low", s)
            self.assertIn("token_high", s)
            self.assertLessEqual(s["token_low"], s["tokens"])
            self.assertGreaterEqual(s["token_high"], s["tokens"])


if __name__ == "__main__":
    unittest.main()
