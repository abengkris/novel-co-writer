#!/usr/bin/env python3
"""U-003: one predictable language for every user-facing output.

Four situations are covered: Indonesian, English, a project without a
`language` field, and an unsupported locale. The output must not be a mix of
both languages.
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

import _fixtures  # noqa: E402
import novel  # noqa: E402

# Words that only exist in the Indonesian catalog: a leak of them into an
# English terminal output (or a document) is the bug U-003 is about.
INDONESIA = ("tinjau:", "masalah.", "kalimat 30+ kata", "ejaan belum EYD",
             "kata dilarang", "rata-rata ", "pembuka unik", "dialog pendek",
             "tidak ada di bible", "nomor judul tidak cocok",
             "judul tidak sesuai format", "## Metrik", "## Temuan",
             "## Checklist", "## Konteks", "anggaran ", "dipotong:")


class BahasaTerpaduTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-lang-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "Bahasa",
                          "--author", "Uji", "--lang", "en"])[0] == 0
        self.bab = self.proyek / "chapters" / "bab-01.md"
        self.bab.write_text(
            "# Bab 1 — Hujan\n\nHujan turun tipis. Diatas meja ada 1.234 buku.\n\n"
            "\"Pergi,\" katanya. \"Sekarang.\"\n", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _jalan(self, *argv):
        return novel.run(["--dir", str(self.proyek)] + list(argv))

    def _set_language(self, kode):
        data = _fixtures.baca_project(self.proyek)
        if kode is None:
            data.pop("language", None)
        else:
            data["language"] = kode
        _fixtures.tulis_project(self.proyek, data)

    def test_inggris_tidak_bocor_indonesia_di_check(self):
        kode, keluar, galat = self._jalan("check")
        self.assertEqual(kode, 0, keluar + galat)
        for kata in INDONESIA:
            self.assertNotIn(kata, keluar, kata)
        self.assertIn("problems.", keluar)
        self.assertIn("review: spelling not EYD", keluar)

    def test_indonesia_tetap_indonesia(self):
        self._set_language("id")
        kode, keluar, galat = self._jalan("check")
        self.assertIn("masalah.", keluar)
        self.assertIn("tinjau:", keluar)

    def test_dokumen_review_dan_context_ikut_bahasa_naskah(self):
        self._jalan("review", "1")
        review = (self.proyek / "output" / "review" / "bab-01.md").read_text(encoding="utf-8")
        self.assertIn("## Metrics", review)
        self.assertIn("## Findings", review)
        for kata in INDONESIA:
            self.assertNotIn(kata, review, kata)

        self._jalan("context", "1")
        konteks = (self.proyek / "output" / "konteks" / "bab-01.md").read_text(encoding="utf-8")
        self.assertIn("# Chapter 1 Context", konteks)
        self.assertNotIn("## Konteks", konteks)

        self._jalan("retrieve", "1")
        _, keluar, _ = self._jalan("retrieve", "1")
        self.assertIn("context (budget", keluar)

    def test_tanpa_language_jatuh_ke_indonesia(self):
        self._set_language(None)
        kode, keluar, galat = self._jalan("check")
        self.assertIn("masalah.", keluar)
        self.assertNotIn("problems.", keluar)

    def test_locale_tidak_didukung_jatuh_ke_indonesia(self):
        kode, keluar, galat = self._jalan("--lang", "fr", "check")
        self.assertIn("masalah.", keluar)
        self.assertNotIn("problems.", keluar)

    def test_locale_tidak_didukung_lewat_env(self):
        import os
        os.environ["NOVEL_LANG"] = "fr"
        try:
            kode, keluar, galat = self._jalan("check")
        finally:
            os.environ.pop("NOVEL_LANG", None)
        self.assertIn("masalah.", keluar)


if __name__ == "__main__":
    unittest.main()
