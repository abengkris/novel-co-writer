#!/usr/bin/env python3
"""Aset gambar yang dipakai UI dan README harus benar-benar ada dan ikut terpaket.

Jalankan dari akar repo:  python3 tests/test_assets.py

Kegagalan yang dicegah di sini bukan kegagalan logika, melainkan yang baru
ketahuan setelah dirilis: ikon 404 di UI, atau logo yang hilang dari wheel
karena `data-files` tidak menyertakannya. Keduanya terlihat seperti "kadang
muncul", jadi lebih murah dijaga oleh tes.
"""

import re
import unittest
from pathlib import Path

import sys

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))

ASET = AKAR / "webui_assets"
INDEX = ASET / "index.html"

#: Rujukan ke /assets/<nama> di dalam HTML.
POLA_ASET = re.compile(r'(?:src|href)="/assets/([^"?#]+)"')


class UjiAsetWebui(unittest.TestCase):
    def setUp(self):
        self.html = INDEX.read_text(encoding="utf-8")

    def test_semua_aset_yang_dirujuk_ada(self):
        dirujuk = sorted(set(POLA_ASET.findall(self.html)))
        self.assertTrue(dirujuk, "index.html tidak merujuk aset apa pun")
        hilang = [nama for nama in dirujuk if not (ASET / nama).is_file()]
        self.assertEqual(hilang, [], f"aset dirujuk tetapi tidak ada: {hilang}")

    def test_favicon_dan_apple_touch_terpasang(self):
        self.assertIn('rel="icon"', self.html)
        self.assertIn('type="image/svg+xml"', self.html)
        self.assertIn('rel="apple-touch-icon"', self.html)

    def test_brand_memakai_logo_bukan_huruf(self):
        # Huruf "N" diganti logo; kalau kembali, ikonnya hilang tanpa error.
        self.assertNotIn('<span class="brand">N</span>', self.html)
        self.assertIn('<span class="brand"><img', self.html)

    def test_logo_terang_transparan_dan_reverse_putih(self):
        for nama in ("ncw-logo.svg", "favicon.svg"):
            berkas = ASET / nama
            self.assertTrue(berkas.is_file(), f"{nama} tidak ada")
            isi = berkas.read_text(encoding="utf-8")
            self.assertIn("<svg", isi)
            # Versi terang tidak boleh membawa latar putih penuh; latar putih punya
            # berkasnya sendiri (ncw-logo-white-bg.svg) yang memang tidak dipakai UI.
            self.assertNotIn('fill="#ffffff"', isi.lower().replace(" ", ""))
        reverse = (ASET / "ncw-logo-reverse.svg").read_text(encoding="utf-8")
        self.assertIn('fill="#ffffff"', reverse.lower().replace(" ", ""))

    def test_apple_touch_icon_png_tidak_kosong(self):
        berkas = ASET / "apple-touch-icon.png"
        self.assertTrue(berkas.is_file())
        self.assertGreater(berkas.stat().st_size, 1024)
        self.assertTrue(berkas.read_bytes().startswith(b"\x89PNG"))

    def test_head_menjawab_200_bukan_501(self):
        """BaseHTTPRequestHandler menjawab 501 untuk HEAD tanpa do_HEAD.

        Pemeriksa tautan dan `curl -I` memakai HEAD, jadi ikon yang sehat terlihat
        rusak. Uji ini menjalankan server sungguhan dan memeriksa kode statusnya.
        """
        import http.client
        import socket
        import threading
        import time

        import webui  # noqa: F401 - diimpor di dalam uji supaya berkas tetap ringan

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]

        handler = webui.make_handler(
            {"akar": AKAR / "examples" / "demo-novel", "token": "", "boleh_tulis": True}
        )
        server = webui.ServerWeb(("127.0.0.1", port), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            time.sleep(0.3)
            for jalur, tipe in (
                ("/assets/favicon.svg", "image/svg+xml"),
                ("/assets/favicon.ico", "image/x-icon"),
                ("/assets/apple-touch-icon.png", "image/png"),
            ):
                koneksi = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                koneksi.request("HEAD", jalur)
                respons = koneksi.getresponse()
                self.assertEqual(respons.status, 200, f"HEAD {jalur} -> {respons.status}")
                self.assertEqual(respons.getheader("content-type"), tipe)
                # HEAD tidak boleh mengirim badan.
                self.assertEqual(respons.read(), b"")
                koneksi.close()
        finally:
            server.shutdown()
            server.server_close()


class UjiPaketAset(unittest.TestCase):
    def test_data_files_menyertakan_gambar(self):
        # pyproject dibaca sebagai teks, bukan dengan tomllib: tomllib baru ada di
        # Python 3.11, sedangkan paket ini mendukung 3.9.
        teks = (AKAR / "pyproject.toml").read_text(encoding="utf-8")
        baris = [ln for ln in teks.splitlines() if "share/novel-co-writer/webui_assets" in ln]
        self.assertTrue(baris, "data-files untuk webui_assets tidak ditemukan")
        gabung = " ".join(baris)
        for pola in ("webui_assets/index.html", "webui_assets/*.svg", "webui_assets/*.png", "webui_assets/*.ico"):
            self.assertIn(pola, gabung, f"data-files tidak menyertakan {pola}")

    def test_readme_merujuk_logo_yang_ada(self):
        for nama in ("README.md",):
            teks = (AKAR / nama).read_text(encoding="utf-8")
            rujukan = re.findall(r'src="([^"]+\.svg)"', teks)
            self.assertTrue(rujukan, f"{nama} tidak merujuk logo")
            for jalur in rujukan:
                self.assertTrue((AKAR / jalur).is_file(), f"{nama} merujuk {jalur} yang tidak ada")

    def test_tidak_ada_dokumen_dua_bahasa(self):
        """Bilingual text lives only in data/messages and the UI (K-1)."""
        kembar = sorted(p.name for p in AKAR.glob("*.en.md"))
        self.assertEqual(kembar, [], f"dokumen dua bahasa: {kembar}")
        kembar_docs = sorted(p.name for p in (AKAR / "docs").rglob("*.en.md"))
        self.assertEqual(kembar_docs, [], f"dokumen dua bahasa: {kembar_docs}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
