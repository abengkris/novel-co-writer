import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
import context  # noqa: E402
import novel  # noqa: E402


class KonteksRetrievalTest(unittest.TestCase):
    """novel retrieve: relevansi, sumber terlacak, konflik, dan anggaran token."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-ctx-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "Konteks",
                          "--author", "Uji"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Hujan\n\nArum menutup warung.\n", encoding="utf-8")
        (self.proyek / "chapters" / "bab-02.md").write_text(
            "# Bab 2 — Pasar\n\nArum membuka warung lagi.\n", encoding="utf-8")
        (self.proyek / "bible" / "timeline.md").write_text(
            "# Timeline\n\n- Bab 1 — Senin pagi.\n- Bab 2 — Selasa pagi.\n"
            "- Bab 3 — Rabu pagi.\n", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _cfg(self):
        return novel.load(self.proyek)

    def test_relevansi_entitas_disebut_lebih_dulu(self):
        cfg = self._cfg()
        cfg["codex"] = [
            {"id": "a", "name": "Arum", "type": "character", "summary": "tokoh utama"},
            {"id": "b", "name": "Zainal", "type": "character", "summary": "tak disebut"},
        ]
        doc = context.build(self.proyek, cfg, "bab-01")
        names = [s["name"] for s in doc["sections"]]
        self.assertIn("entity:character:arum", names)
        idx_arum = names.index("entity:character:arum")
        idx_zainal = names.index("entity:character:zainal")
        self.assertLess(idx_arum, idx_zainal)
        self.assertEqual(doc["sections"][idx_arum]["relevance"], "direct")
        self.assertEqual(doc["sections"][idx_zainal]["relevance"], "background")

    def test_sumber_terlacak_dan_timeline_sampai_bab(self):
        doc = context.build(self.proyek, self._cfg(), "bab-01")
        sources = {s["name"]: s["source"] for s in doc["sections"]}
        self.assertEqual(sources["chapter"], "chapters/bab-01.md")
        self.assertEqual(sources["timeline"], "bible/timeline.md")
        tl = next(s for s in doc["sections"] if s["name"] == "timeline")["text"]
        self.assertIn("Bab 1", tl)
        self.assertNotIn("Bab 3", tl)
        self.assertIn("bible/timeline.md", doc["sources"])

    def test_konflik_tidak_dilebur(self):
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Hujan\n\nRabu pagi Arum menutup warung.\n", encoding="utf-8")
        doc = context.build(self.proyek, self._cfg(), "bab-01")
        self.assertTrue(doc["conflicts"])
        self.assertEqual(doc["conflicts"][0]["kind"], "timeline-date")
        self.assertIn("bible/timeline.md", doc["conflicts"][0]["sources"])

    def test_anggaran_token_dipotong_transparan(self):
        doc = context.build(self.proyek, self._cfg(), "bab-01", budget=8)
        self.assertTrue(doc["truncated"])
        self.assertTrue(doc["dropped"])
        self.assertLessEqual(doc["used_tokens"], 8)
        for item in doc["dropped"]:
            self.assertIn("name", item)
            self.assertIn("tokens", item)

    def test_novel_panjang_anggaran_kecil(self):
        for i in range(3, 40):
            (self.proyek / "chapters" / ("bab-%02d.md" % i)).write_text(
                "# Bab %d — Uji\n\nArum berjalan.\n" % i, encoding="utf-8")
        doc = context.build(self.proyek, self._cfg(), "bab-39", budget=200)
        self.assertLessEqual(doc["used_tokens"], 200)
        self.assertTrue(doc["sections"])

    def test_tanpa_konteks_tidak_error(self):
        kosong = self.tmp / "kosong"
        assert novel.run(["init", str(kosong), "--title", "K", "--author", "A"])[0] == 0
        doc = context.build(kosong, novel.load(kosong), "bab-01")
        self.assertEqual(doc["schema"], context.SCHEMA)
        self.assertIsInstance(doc["sections"], list)

    def test_cli_json_dan_render(self):
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "retrieve", "1",
                                         "--json"])
        self.assertEqual(kode, 0, keluar + galat)
        data = json.loads(keluar)
        self.assertEqual(data["schema"], context.SCHEMA)
        self.assertIn("sections", data)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "retrieve", "1"])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertIn("chapters/bab-01.md", keluar)


if __name__ == "__main__":
    unittest.main()
