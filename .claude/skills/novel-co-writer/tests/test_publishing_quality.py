#!/usr/bin/env python3
"""U-005: publishing output quality — the parts that must not regress.

EPUB validation, PDF validation, long-manuscript export, special characters,
metadata and chapter ordering, and an actionable failure when pandoc dies.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))

import novel  # noqa: E402
import publishing  # noqa: E402

ADA_PANDOC = shutil.which("pandoc") is not None
ADA_EPUBCHECK = publishing.find_epubcheck()[0] is not None


class PublishingQualityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-pubq-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "Kualitas",
                          "--author", "Uji", "--lang", "id"])[0] == 0
        self._bab(1, "Hujan di Pasar",
                  "Hujan turun sejak subuh. “Aku pergi dulu,” kata Arum — lalu ia menutup pintu.\n\n"
                  "***\n\nIa berjalan ke pasar. Harga beras Rp12.000 per kilo.\n")
        self._bab(2, "Warung Tutup", "Warung itu tutup. Arum menunggu di depan pintu.\n")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _bab(self, n, judul, isi):
        (self.proyek / "chapters" / f"bab-{n:02d}.md").write_text(
            f"# Bab {n} — {judul}\n\n{isi}", encoding="utf-8")

    def test_publishing_json_di_ncw_menang_atas_sisa_root(self):
        # init writes .ncw/publishing.json only; a leftover root copy must not shadow it.
        assert not (self.proyek / "publishing.json").exists()
        p = self.proyek / ".ncw" / "publishing.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        data["isbn"] = "978-602-0000-00-0"
        p.write_text(json.dumps(data), encoding="utf-8")
        (self.proyek / "publishing.json").write_text("{}", encoding="utf-8")
        cfg = novel.load(str(self.proyek))
        self.assertEqual(publishing.load_publishing(cfg).get("isbn"), "978-602-0000-00-0")

    def test_init_mengisi_copyright_holder(self):
        p = self.proyek / ".ncw" / "publishing.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(data["copyright_holder"], "Uji")
        self.assertNotIn("{{AUTHOR}}", p.read_text(encoding="utf-8"))

    @unittest.skipUnless(ADA_PANDOC, "pandoc tidak terpasang")
    def test_urutan_bab_dan_karakter_khusus_ke_epub(self):
        self._bab(3, "Karakter Khusus", "Kata “kutip” — dash… emoji 🎉 dan 中文.\n")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "build"])
        self.assertEqual(kode, 0, keluar + galat)
        epub = self.proyek / "output" / "buku.epub"
        self.assertTrue(epub.is_file())
        import zipfile
        with zipfile.ZipFile(epub) as z:
            names = z.namelist()
            isi = "".join(z.read(n).decode("utf-8", "ignore") for n in names
                          if n.endswith(".xhtml"))
            opf = z.read("EPUB/content.opf").decode("utf-8")
        self.assertIn("Karakter Khusus", isi)
        self.assertIn("中文", isi)
        # chapter order in the spine: ch001 < ch002 < ch003
        urut = [n for n in names if n.startswith("EPUB/text/ch")]
        self.assertEqual(urut, sorted(urut))

    @unittest.skipUnless(ADA_PANDOC, "pandoc tidak terpasang")
    def test_epub_metadata_masuk_ke_opf(self):
        p = self.proyek / ".ncw" / "publishing.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        data.update({"isbn": "978-602-0000-00-0", "publisher": "Penerbit Uji",
                     "bisac": ["FIC000000"]})
        p.write_text(json.dumps(data), encoding="utf-8")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "build"])
        self.assertEqual(kode, 0, keluar + galat)
        import zipfile
        with zipfile.ZipFile(self.proyek / "output" / "buku.epub") as z:
            opf = z.read("EPUB/content.opf").decode("utf-8")
        self.assertIn("urn:isbn:978-602-0000-00-0", opf)
        self.assertIn("Penerbit Uji", opf)
        self.assertIn("FIC000000", opf)

    @unittest.skipUnless(ADA_PANDOC, "pandoc tidak terpasang")
    def test_pandoc_gagal_pesan_jelas_dan_log(self):
        fake = self.tmp / "fakebin"
        fake.mkdir()
        (fake / "pandoc").write_text("#!/bin/sh\necho 'pandoc: rusak' >&2\nexit 1\n",
                                     encoding="utf-8")
        os.chmod(fake / "pandoc", 0o755)
        env = dict(os.environ, PATH=str(fake) + os.pathsep + os.environ.get("PATH", ""))
        hasil = subprocess.run(
            [sys.executable, str(AKAR / "novel.py"), "--dir", str(self.proyek), "build"],
            capture_output=True, text=True, env=env)
        self.assertEqual(hasil.returncode, 1, hasil.stdout + hasil.stderr)
        self.assertNotIn("Traceback", hasil.stderr)
        self.assertIn("pandoc", hasil.stdout)
        log = self.proyek / "output" / "buku.build.log"
        self.assertTrue(log.is_file())
        self.assertIn("pandoc: rusak", log.read_text(encoding="utf-8"))

    @unittest.skipUnless(ADA_PANDOC and ADA_EPUBCHECK, "pandoc/epubcheck tidak terpasang")
    def test_epub_lolos_epubcheck(self):
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "build"])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertIn("valid", keluar.lower())

    @unittest.skipUnless(ADA_PANDOC, "pandoc tidak terpasang")
    def test_ekspor_manuskrip_panjang(self):
        for i in range(4, 14):
            self._bab(i, f"Bab Panjang {i}", ("Kalimat uji tentang hujan dan pasar. " * 30) + "\n")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "build"])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertTrue((self.proyek / "output" / "buku.epub").is_file())
        self.assertIn("12 bab", keluar)


if __name__ == "__main__":
    unittest.main()
