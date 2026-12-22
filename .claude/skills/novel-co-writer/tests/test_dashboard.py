#!/usr/bin/env python3
"""U-006: the writer dashboard — one read-only overview from stored data.

Empty project, small novel, large novel, missing metadata, data consistency,
and the HTTP endpoint all share the same builder, so the numbers cannot
disagree with the command they summarise.
"""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import dashboard  # noqa: E402
import novel  # noqa: E402
import _fixtures  # noqa: E402


class DashboardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-dash-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "Dasbor",
                          "--author", "Uji"])[0] == 0
        self.bab = self.proyek / "chapters" / "bab-01.md"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _tulis(self, n, isi):
        (self.proyek / "chapters" / f"bab-{n:02d}.md").write_text(isi, encoding="utf-8")

    def test_proyek_kosong_tanpa_angka_palsu(self):
        self.bab.unlink()
        d = dashboard.build(self.proyek)
        self.assertEqual(d["schema"], dashboard.SCHEMA)
        self.assertEqual(d["project"]["chapters"], 0)
        self.assertEqual(d["project"]["words"], 0)
        self.assertEqual(d["findings"]["total"], 0)
        self.assertEqual(d["chapters"], [])

    def test_target_hilang_beda_dari_nol(self):
        d = dashboard.build(self.proyek)
        self.assertIsNone(d["project"]["daily_word_target"])
        self.assertEqual(d["project"]["target_kata"], 0)
        data = _fixtures.baca_project(self.proyek)
        data["daily_word_target"] = 500
        _fixtures.tulis_project(self.proyek, data)
        self.assertEqual(dashboard.build(self.proyek)["project"]["daily_word_target"], 500)

    def test_angka_sama_dengan_perintah_yang_diringkas(self):
        self._tulis(1, "# Bab 1 — Satu\n\nHujan turun. Diatas meja ada 1.234 buku.\n")
        d = dashboard.build(self.proyek)
        cfg = novel.load(str(self.proyek))
        temuan = novel.review_findings(cfg, self.bab, 1)
        self.assertEqual(d["findings"]["total"], len(temuan))
        self.assertEqual(d["chapters"][0]["words"], len(self.bab.read_text(encoding="utf-8").split()))
        idx = novel.story.story_index(self.proyek, cfg)
        self.assertEqual(d["story"]["entities"], len(idx["entities"]))
        self.assertEqual(d["story"]["threads"]["total"], len(idx["threads"]))

    def test_dismissed_dihitung_terpisah(self):
        self._tulis(1, "# Bab 1 — Satu\n\nHujan turun. Diatas meja ada 1.234 buku.\n")
        d = dashboard.build(self.proyek)
        fid = d["findings"]["total"] and novel.review_findings(
            novel.load(str(self.proyek)), self.bab, 1)[0]["id"]
        novel.run(["--dir", str(self.proyek), "review", "1", "--dismiss", fid])
        d2 = dashboard.build(self.proyek)
        self.assertEqual(d2["findings"]["dismissed"], 1)
        self.assertEqual(d2["findings"]["open"], d["findings"]["total"] - 1)

    def test_novel_kecil_dan_besar(self):
        for i in range(1, 4):
            self._tulis(i, f"# Bab {i} — J\n\nHujan turun di pasar. " * 3)
        d = dashboard.build(self.proyek)
        self.assertEqual(d["project"]["chapters"], 3)
        self.assertGreater(d["project"]["words"], 0)
        for i in range(4, 30):
            self._tulis(i, f"# Bab {i} — J\n\nKalimat uji tentang hujan dan pasar.\n")
        d = dashboard.build(self.proyek)
        self.assertEqual(d["project"]["chapters"], 29)
        self.assertEqual(len(d["chapters"]), 29)

    def test_metadata_hilang_ditandai_bukan_dianggap_ada(self):
        data = _fixtures.baca_project(self.proyek)
        data["title"] = ""
        data["author"] = ""
        _fixtures.tulis_project(self.proyek, data)
        d = dashboard.build(self.proyek)
        self.assertIsNone(d["project"]["title"])
        self.assertIsNone(d["project"]["author"])
        self.assertGreater(d["readiness"]["blocking"], 0)

    def test_revisi_dan_kesiapan(self):
        self._tulis(1, "# Bab 1 — Satu\n\nHujan turun pelan di jalan yang basah.\n")
        d = dashboard.build(self.proyek)
        self.assertEqual(d["revisions"]["total"], 0)
        self.assertIsNone(d["revisions"]["latest"])
        self.assertEqual(d["readiness"]["ready"], bool(d["readiness"]["ready"]))
        self.assertIn("blocking", d["readiness"])

    def test_cli_json_dan_render(self):
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "dashboard", "--json"])
        self.assertEqual(kode, 0, keluar + galat)
        data = json.loads(keluar)
        self.assertEqual(data["schema"], dashboard.SCHEMA)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "dashboard"])
        self.assertEqual(kode, 0, keluar + galat)
        isi = (self.proyek / "output" / "dasbor.md").read_text(encoding="utf-8")
        self.assertIn("# Dasbor Penulis", isi)


class DashboardWebTest(unittest.TestCase):
    def test_api_dashboard(self):
        from test_webui import ServerUji

        tmp = Path(tempfile.mkdtemp(prefix="ncw-dashweb-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        proyek = tmp / "buku"
        assert novel.run(["init", str(proyek), "--title", "D", "--author", "A"])[0] == 0
        server = ServerUji(proyek)
        try:
            status, data, _ = server.get_json("/api/dashboard")
            self.assertEqual(status, 200)
            self.assertEqual(data["schema"], dashboard.SCHEMA)
            self.assertIn("project", data)
        finally:
            server.tutup()


if __name__ == "__main__":
    unittest.main()
