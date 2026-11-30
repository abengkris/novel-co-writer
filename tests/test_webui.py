#!/usr/bin/env python3
"""Tes handler Web UI (Fase 1): server di port acak, tanpa jaringan luar.

Jalankan dari akar repo:  python3 tests/test_webui.py
"""

import http.client
import json
import shutil
import socket
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))

import novel  # noqa: E402
import webui  # noqa: E402


class ServerUji:
    """Server di thread latar, port 0 (dipilih OS)."""

    def __init__(self, proyek, token=""):
        self.proyek = Path(proyek)
        self.token = token
        self.server = webui.buat_server(self.proyek, "127.0.0.1", 0, token)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tutup(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def get(self, jalur, token=None, host=None):
        url = f"http://127.0.0.1:{self.port}{jalur}"
        req = urllib.request.Request(url)
        pakai = token if token is not None else self.token
        if pakai:
            req.add_header("Authorization", f"Bearer {pakai}")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read().decode("utf-8"), r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8"), e.headers.get("Content-Type", "")


class WebUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-web-"))
        cls.proyek = cls.tmp / "buku"
        subprocess_init = novel.run([
            "init", str(cls.proyek), "--title", "Warung Uji", "--author", "Penulis",
        ])
        assert subprocess_init[0] == 0, subprocess_init
        (cls.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Hujan\n\nHujan berhenti pukul delapan. Karim membuka terpal.\n",
            encoding="utf-8")
        cls.server = ServerUji(cls.proyek)

    @classmethod
    def tearDownClass(cls):
        cls.server.tutup()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def json_get(self, jalur):
        status, badan, tipe = self.server.get(jalur)
        self.assertIn("application/json", tipe)
        return status, json.loads(badan)

    # ---------------------------------------------------------- halaman & aset
    def test_halaman_utama(self):
        status, badan, tipe = self.server.get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", tipe)
        self.assertIn("Novel Co-Writer", badan)

    def test_aset_tidak_bisa_keluar_folder(self):
        status, _, _ = self.server.get("/assets/../../webui.py")
        self.assertIn(status, (400, 404))

    # ---------------------------------------------------------- API baca
    def test_project(self):
        status, data = self.json_get("/api/project")
        self.assertEqual(status, 200)
        self.assertEqual(data["judul"], "Warung Uji")
        self.assertEqual(data["bab"], 1)

    def test_tree(self):
        status, data = self.json_get("/api/tree")
        self.assertEqual(status, 200)
        nama = [b["path"] for b in data["pohon"]["chapters"]]
        self.assertIn("chapters/bab-01.md", nama)

    def test_file_bab(self):
        status, data = self.json_get("/api/file?path=chapters/bab-01.md")
        self.assertEqual(status, 200)
        self.assertIn("Hujan berhenti", data["isi"])
        self.assertGreater(data["kata"], 0)

    def test_file_akar_diizinkan(self):
        status, data = self.json_get("/api/file?path=novel.json")
        self.assertEqual(status, 200)
        self.assertIn("Warung Uji", data["isi"])

    # ---------------------------------------------------------- penjagaan
    def test_traversal_ditolak(self):
        status, data = self.json_get("/api/file?path=../../etc/passwd")
        self.assertEqual(status, 400)
        self.assertIn("error", data)

    def test_path_tersembunyi_ditolak(self):
        status, data = self.json_get("/api/file?path=.git/config")
        self.assertEqual(status, 400)

    def test_folder_runtime_tidak_dibaca(self):
        status, data = self.json_get("/api/file?path=data/kbbi-wordlist.json")
        self.assertEqual(status, 403)

    def test_endpoint_tidak_dikenal(self):
        status, data = self.json_get("/api/apa-ini")
        self.assertEqual(status, 404)

    def test_host_aneh_ditolak(self):
        koneksi = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        koneksi.putrequest("GET", "/api/project", skip_host=True)
        koneksi.putheader("Host", "penyerang.example")
        koneksi.endheaders()
        resp = koneksi.getresponse()
        self.assertEqual(resp.status, 421)
        koneksi.close()

    # ---------------------------------------------------------- perintah
    def test_check(self):
        status, data = self.json_get("/api/check")
        self.assertEqual(status, 200)
        self.assertIn(data["kode"], (0, 1))
        self.assertIsInstance(data["keluaran"], str)

    def test_context(self):
        status, data = self.json_get("/api/context?bab=1&maks_kata=400")
        self.assertEqual(status, 200)
        self.assertEqual(data["kode"], 0)
        self.assertIn("Konteks Bab 1", data["keluaran"])

    def test_context_bab_tidak_valid(self):
        status, data = self.json_get("/api/context?bab=0")
        self.assertEqual(status, 400)

    def test_context_maks_tidak_valid(self):
        status, _ = self.json_get("/api/context?bab=1&maks_kata=10")
        self.assertEqual(status, 400)


class TokenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-web-token-"))
        cls.proyek = cls.tmp / "buku"
        assert novel.run(["init", str(cls.proyek), "--title", "T", "--author", "A"])[0] == 0
        cls.server = ServerUji(cls.proyek, token="rahasia-panjang-123")

    @classmethod
    def tearDownClass(cls):
        cls.server.tutup()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_tanpa_token_ditolak(self):
        status, data, _ = self.server.get("/api/project", token="")
        self.assertEqual(status, 401)

    def test_token_salah_ditolak(self):
        status, _, _ = self.server.get("/api/project", token="salah")
        self.assertEqual(status, 401)

    def test_token_benar(self):
        status, _, _ = self.server.get("/api/project", token="rahasia-panjang-123")
        self.assertEqual(status, 200)

    def test_halaman_tetap_tanpa_token(self):
        status, badan, _ = self.server.get("/", token="")
        self.assertEqual(status, 200)
        self.assertIn("Novel Co-Writer", badan)


class KonfigurasiTest(unittest.TestCase):
    def test_host_non_localhost_tanpa_token_ditolak(self):
        kode = webui.main(["--host", "0.0.0.0", "--port", "0", "--dir", str(AKAR)])
        self.assertEqual(kode, 2)

    def test_token_terlalu_pendek_ditolak(self):
        kode = webui.main(["--host", "0.0.0.0", "--port", "0", "--dir", str(AKAR),
                           "--token", "pendek"])
        self.assertEqual(kode, 2)

    def test_folder_bukan_proyek_ditolak(self):
        tmp = Path(tempfile.mkdtemp(prefix="ncw-bukan-"))
        try:
            with self.assertRaises(webui.GalatAPI):
                webui.buat_server(tmp, "127.0.0.1", 0)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
