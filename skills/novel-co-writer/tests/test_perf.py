#!/usr/bin/env python3
"""U-004: the measurements behind the performance work stay true.

A small synthetic novel is enough: what is asserted is the shape of the
numbers (payload filtered, progress honest, elapsed present), not a timing
gate that would be flaky on a shared machine.
"""

import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))

import novel  # noqa: E402
import webui  # noqa: E402


class BootstrapPayloadTest(unittest.TestCase):
    """The bootstrap only ships the UI strings the page actually calls."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-perf-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "P",
                          "--author", "U"])[0] == 0
        for i in range(1, 4):
            (self.proyek / "chapters" / f"bab-{i:02d}.md").write_text(
                f"# Bab {i} — J\n\nHujan turun. " + "Kalimat uji. " * 40 + "\n",
                encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_translations_hanya_kunci_ui(self):
        boot = webui._bootstrap(self.proyek)
        for kode in ("id", "en"):
            self.assertIn("ui.header.export", boot["translations"][kode])
            self.assertTrue(boot["translations"][kode])
            non_ui = [k for k in boot["translations"][kode] if not k.startswith("ui.")]
            self.assertEqual(non_ui, [], non_ui[:5])

    def test_payload_bootstrap_lebih_kecil(self):
        boot = webui._bootstrap(self.proyek)
        ukuran = len(json.dumps(boot))
        penuh = sum(len(json.dumps(v)) for v in boot["translations"].values())
        self.assertLess(ukuran, 60000, f"bootstrap {ukuran} bytes")
        self.assertLess(penuh, 45000)

    def test_fonts_dicache(self):
        webui._FONTS_CACHE = None
        a = webui._system_fonts()
        self.assertIs(webui._system_fonts(), a)
        webui._FONTS_CACHE = None


class JobProgressTest(unittest.TestCase):
    """Job progress comes from real lines: `check` prints one per chapter."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-jobprog-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "P",
                          "--author", "U"])[0] == 0
        for i in range(1, 4):
            (self.proyek / "chapters" / f"bab-{i:02d}.md").write_text(
                f"# Bab {i} — J\n\nHujan turun. " + "Kalimat uji. " * 40 + "\n",
                encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _tunggu(self, job, batas=60):
        akhir = time.time() + batas
        while time.time() < akhir and job["status"] in ("antre", "jalan"):
            time.sleep(0.05)
        return job

    def test_check_punya_progress_jujur(self):
        job = webui._start_job(self.proyek, "check", [])
        self._tunggu(job)
        ringkas = webui._ringkas_job(job)
        self.assertEqual(ringkas["progress"], {"done": 3, "total": 3})
        self.assertGreaterEqual(ringkas["elapsed"], 0)

    def test_perintah_lain_tanpa_progress(self):
        job = webui._start_job(self.proyek, "report", [])
        self._tunggu(job)
        self.assertIsNone(webui._ringkas_job(job)["progress"])


if __name__ == "__main__":
    unittest.main()
