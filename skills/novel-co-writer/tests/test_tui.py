#!/usr/bin/env python3
"""The terminal UI shows real numbers and runs commands in the writer's language."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))

import novel  # noqa: E402
import tui  # noqa: E402


class TuiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-tui-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.proyek = self.tmp / "buku"
        kode, _, galat = novel.run(["init", str(self.proyek), "--title", "Uji TUI",
                                    "--author", "Penulis", "--lang", "id"])
        self.assertEqual(kode, 0, galat)

    def test_dashboard_membaca_naskah(self):
        data = tui.dashboard(self.proyek)
        self.assertEqual(data["title"], "Uji TUI")
        self.assertEqual(data["author"], "Penulis")
        self.assertEqual(len(data["chapters"]), 1)
        self.assertGreater(data["words"], 0)
        self.assertEqual(data["words"], sum(w for _, w in data["chapters"]))
        self.assertTrue(data["ncw"])

    def test_dashboard_menghitung_tambahan_bab(self):
        (self.proyek / "chapters" / "bab-02.md").write_text(
            "# Bab 2 — Lanjut\n\n" + "kata " * 40, encoding="utf-8")
        data = tui.dashboard(self.proyek)
        self.assertEqual(len(data["chapters"]), 2)
        self.assertEqual([nama for nama, _ in data["chapters"]], ["bab-01", "bab-02"])

    def test_plain_menampilkan_bab_dan_aksi(self):
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "tui", "--plain"])
        self.assertEqual(kode, 0, galat)
        self.assertIn("Uji TUI", keluar)
        self.assertIn("bab-01", keluar)
        for command, _ in tui.ACTIONS:
            self.assertIn(command, keluar.lower() if command == "check" else keluar)
        self.assertIn("Aksi", keluar)

    def test_plain_ikut_bahasa(self):
        _, id_teks, _ = novel.run(["--dir", str(self.proyek), "tui", "--plain"])
        _, en_teks, _ = novel.run(["--lang", "en", "--dir", str(self.proyek), "tui", "--plain"])
        self.assertIn("Aksi", id_teks)
        self.assertIn("Actions", en_teks)
        self.assertNotEqual(id_teks, en_teks)

    def test_run_menjalankan_perintah_dan_mengembalikan_keluaran(self):
        teks = tui.run(self.proyek, ["doctor"])
        self.assertTrue(teks.strip())
        teks_gagal = tui.run(self.proyek, ["build", "--tidak-ada"])
        self.assertIn("Kode keluar", teks_gagal)


if __name__ == "__main__":
    unittest.main()
