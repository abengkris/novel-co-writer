#!/usr/bin/env python3
"""Tes handler Web UI (Fase 1): server di port acak, tanpa jaringan luar.

Jalankan dari akar repo:  python3 tests/test_webui.py
"""

import contextlib
import http.client
import io
import json
import os
import shutil
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

_ENV = getattr(os, "environ")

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


    def get_json(self, jalur):
        status, badan, _ = self.get(jalur)
        try:
            return status, json.loads(badan), ""
        except json.JSONDecodeError:
            return status, {}, ""

    def kirim(self, metode, jalur, obj=None, token=None, asal=None):
        data = json.dumps(obj).encode("utf-8") if obj is not None else None
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{jalur}", data=data, method=metode)
        req.add_header("Content-Type", "application/json")
        pakai = token if token is not None else self.token
        if pakai:
            req.add_header("Authorization", f"Bearer {pakai}")
        if asal:
            req.add_header("Origin", asal)
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.status, json.loads(r.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8") or "{}")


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


class EditorTest(unittest.TestCase):
    """Fase 2: tulis dengan If-Match, riwayat, pratinjau, snapshot."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-edit-"))
        cls.proyek = cls.tmp / "buku"
        assert novel.run(["init", str(cls.proyek), "--title", "Warung", "--author", "Uji"])[0] == 0
        cls.server = ServerUji(cls.proyek)

    @classmethod
    def tearDownClass(cls):
        cls.server.tutup()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _baca(self, rel):
        status, data, _ = self.server.get_json("/api/file?path=" + rel)
        self.assertEqual(status, 200, data)
        return data

    def test_tulis_berkas_baru(self):
        status, data = self.server.kirim("PUT", "/api/file", {
            "path": "scenes/bab-02.md", "isi": "# Rencana\n\n- POV: Karim\n", "if_match": ""})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["path"], "scenes/bab-02.md")
        self.assertTrue(data["hash"])
        self.assertEqual(self._baca("scenes/bab-02.md")["isi"], "# Rencana\n\n- POV: Karim\n")

    def test_tulis_menghasilkan_hash_baru_dan_riwayat(self):
        rel = "chapters/bab-01.md"
        awal = self._baca(rel)
        status, data = self.server.kirim("PUT", "/api/file", {
            "path": rel, "isi": awal["isi"] + "\nParagraf tambahan.\n", "if_match": awal["hash"]})
        self.assertEqual(status, 200, data)
        self.assertNotEqual(data["hash"], awal["hash"])
        status, hist, _ = self.server.get_json("/api/history?path=" + rel)
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(hist["versi"]), 1)
        versi = hist["versi"][0]["versi"]
        status, isi, _ = self.server.get_json(f"/api/history?path={rel}&versi={versi}")
        self.assertEqual(status, 200)
        self.assertEqual(isi["isi"], awal["isi"])

    def test_konflik_if_match(self):
        rel = "chapters/bab-01.md"
        sekarang = self._baca(rel)
        status, data = self.server.kirim("PUT", "/api/file", {
            "path": rel, "isi": "isi dari tab lain\n", "if_match": "hash-basi"})
        self.assertEqual(status, 409)
        self.assertEqual(data["sekarang"]["hash"], sekarang["hash"])
        self.assertIn("isi", data["sekarang"])

    def test_tulis_runtime_ditolak(self):
        for rel in ("novel.py", "data/kbbi-wordlist.json", "templates/bible/index.md"):
            status, data = self.server.kirim("PUT", "/api/file", {
                "path": rel, "isi": "x", "if_match": ""})
            self.assertIn(status, (400, 403), f"{rel} seharusnya ditolak, dapat {status}")

    def test_tulis_traversal_ditolak(self):
        status, _ = self.server.kirim("PUT", "/api/file", {
            "path": "../keluar.md", "isi": "x", "if_match": ""})
        self.assertEqual(status, 400)

    def test_origin_lain_ditolak(self):
        status, _ = self.server.kirim("PUT", "/api/file", {
            "path": "chapters/bab-01.md", "isi": "x", "if_match": ""},
            asal="http://penyerang.example")
        self.assertEqual(status, 403)

    def test_pratinjau_html(self):
        status, data, _ = self.server.get_json("/api/preview?path=chapters/bab-01.md")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["mode"], "html")
        self.assertIn("<h1", data["html"])

    def test_check_memberi_rinci_per_bab(self):
        status, data, _ = self.server.get_json("/api/check")
        self.assertEqual(status, 200)
        self.assertIn("rinci", data)
        self.assertIsInstance(data["rinci"]["bab"], list)
        if data["rinci"]["bab"]:
            self.assertIn("berkas", data["rinci"]["bab"][0])

    def test_snapshot_dibuat(self):
        status, data = self.server.kirim("POST", "/api/snapshot", {"label": "uji"})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["kode"], 0)
        self.assertTrue((self.proyek / "revisions").exists())

    def test_pulihkan_versi(self):
        rel = "bible/timeline.md"
        awal = self._baca(rel)
        isi_baru = awal["isi"] + "\n- Baris tambahan.\n"
        status, d1 = self.server.kirim("PUT", "/api/file", {
            "path": rel, "isi": isi_baru, "if_match": awal["hash"]})
        self.assertEqual(status, 200, d1)
        _, hist, _ = self.server.get_json("/api/history?path=" + rel)
        versi = hist["versi"][0]["versi"]
        status, d2 = self.server.kirim("POST", "/api/history/restore", {
            "path": rel, "versi": versi, "if_match": d1["hash"]})
        self.assertEqual(status, 200, d2)
        self.assertEqual(self._baca(rel)["isi"], awal["isi"])
        self.assertIn("snapshot", d2)


class JobTest(unittest.TestCase):
    """Fase 3: job pipeline (run, polling, cancel, validasi argumen)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-job-"))
        cls.proyek = cls.tmp / "buku"
        assert novel.run(["init", str(cls.proyek), "--title", "J", "--author", "A"])[0] == 0
        (cls.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Uji\n\nHujan turun. Karim membuka warung.\n", encoding="utf-8")
        cls.server = ServerUji(cls.proyek)

    @classmethod
    def tearDownClass(cls):
        cls.server.tutup()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _tunggu(self, jid, batas=90):
        akhir = time.time() + batas
        while time.time() < akhir:
            status, data = self.server.kirim("GET", "/api/jobs/" + jid)
            self.assertEqual(status, 200, data)
            if data["status"] not in ("antre", "jalan"):
                return data
            time.sleep(0.4)
        self.fail(f"job {jid} tidak selesai dalam {batas} detik")

    def test_build_sebagai_job(self):
        status, mulai = self.server.kirim("POST", "/api/run", {"cmd": "build", "args": []})
        self.assertEqual(status, 202, mulai)
        selesai = self._tunggu(mulai["id"])
        self.assertEqual(selesai["kode"], 0, selesai)
        self.assertEqual(selesai["status"], "selesai")
        gabung = "\n".join(selesai["log"])
        self.assertIn("epub", gabung.lower())
        self.assertTrue((self.proyek / "output" / "buku.epub").exists())

    def test_perintah_berbahaya_ditolak(self):
        for isi in ({"cmd": "init", "args": []},
                    {"cmd": "detect", "args": ["--all"]},
                    {"cmd": "build", "args": ["--shell"]},
                    {"cmd": "build", "args": ["x\ny"]},
                    {"cmd": "", "args": []}):
            status, data = self.server.kirim("POST", "/api/run", isi)
            self.assertEqual(status, 400, f"{isi} seharusnya ditolak: {data}")

    def test_daftar_job(self):
        status, data = self.server.kirim("GET", "/api/jobs")
        self.assertEqual(status, 200)
        self.assertIn("jobs", data)
        self.assertIsInstance(data["jobs"], list)

    def test_job_tidak_ada(self):
        status, _ = self.server.kirim("GET", "/api/jobs/9999")
        self.assertEqual(status, 404)

    def test_batal_job(self):
        status, mulai = self.server.kirim("POST", "/api/run", {"cmd": "build", "args": []})
        self.assertEqual(status, 202)
        status, _ = self.server.kirim("POST", f"/api/jobs/{mulai['id']}/cancel", {})
        self.assertEqual(status, 200)
        selesai = self._tunggu(mulai["id"], batas=90)
        self.assertIn(selesai["status"], ("dibatalkan", "selesai", "gagal"))


class SerialTest(unittest.TestCase):
    """Perintah `serial` menghasilkan HTML bersih tanpa penanda kerja."""

    def test_html_bersih(self):
        tmp = Path(tempfile.mkdtemp(prefix="ncw-serial-"))
        try:
            proyek = tmp / "buku"
            assert novel.run(["init", str(proyek), "--title", "S", "--author", "A"])[0] == 0
            (proyek / "chapters" / "bab-01.md").write_text(
                "# Bab 1 — Warung Tutup\n\nHujan berhenti. Karim membuka terpal.\n\n***\n\n"
                "Nur datang membawa tas.\n", encoding="utf-8")
            kode, keluar, galat = novel.run(["--dir", str(proyek), "serial", "1"])
            self.assertEqual(kode, 0, keluar + galat)
            html = (proyek / "output" / "serial" / "bab-01.html").read_text(encoding="utf-8")
            self.assertIn("<p>", html)
            self.assertNotIn("<h1", html)          # judul internal dibuang
            self.assertIn("Warung Tutup", html)     # tetap ada di <title>
            self.assertNotIn("***", html)           # pemisah adegan diganti
            self.assertIn("⁂", html)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class SettingsPromoteTest(unittest.TestCase):
    """Fase 4: pengaturan kredensial server dan promosi draf."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-set-"))
        cls.proyek = cls.tmp / "buku"
        assert novel.run(["init", str(cls.proyek), "--title", "S", "--author", "A"])[0] == 0
        (cls.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Awal\n\nHujan berhenti.\n", encoding="utf-8")
        cls._cfg_lama = _ENV.get("NOVEL_CONFIG_DIR")
        _ENV["NOVEL_CONFIG_DIR"] = str(cls.tmp / "cfg")
        cls._env_lama = {k: _ENV.get(k) for k in
                         ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL")}
        for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
            _ENV.pop(k, None)
        cls.mock, cls.base = _mock_llm()
        cls.server = ServerUji(cls.proyek)

    @classmethod
    def tearDownClass(cls):
        cls.server.tutup()
        cls.mock.shutdown()
        cls.mock.server_close()
        if cls._cfg_lama is None:
            _ENV.pop("NOVEL_CONFIG_DIR", None)
        else:
            _ENV["NOVEL_CONFIG_DIR"] = cls._cfg_lama
        for k, v in cls._env_lama.items():
            if v is None:
                _ENV.pop(k, None)
            else:
                _ENV[k] = v
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_awal_kunci_kosong(self):
        status, data, _ = self.server.get_json("/api/settings")
        self.assertEqual(status, 200)
        self.assertFalse(data["llm"]["key_set"])

    def test_simpan_kunci_tidak_mengembalikan_nilai(self):
        status, data = self.server.kirim("POST", "/api/settings/llm", {
            "base_url": self.base, "model": "model-a", "api_key": "sk-rahasia-panjang-1234"})
        self.assertEqual(status, 200, data)
        self.assertTrue(data["key_set"])
        self.assertNotIn("sk-rahasia", json.dumps(data))
        env = (self.tmp / "cfg" / "env")
        self.assertTrue(env.exists())
        self.assertEqual(env.stat().st_mode & 0o777, 0o600)
        self.assertIn("sk-rahasia-panjang-1234", env.read_text(encoding="utf-8"))
        _, s, _ = self.server.get_json("/api/settings")
        self.assertTrue(s["llm"]["key_set"])
        self.assertEqual(s["llm"]["key_tail"], "1234")
        self.assertNotIn("rahasia", json.dumps(s))

    def test_base_url_tidak_valid(self):
        status, _ = self.server.kirim("POST", "/api/settings/llm", {"base_url": "ftp://x"})
        self.assertEqual(status, 400)

    def test_kunci_terlalu_pendek(self):
        status, _ = self.server.kirim("POST", "/api/settings/llm", {"api_key": "abc"})
        self.assertEqual(status, 400)

    def test_tes_koneksi_ke_mock(self):
        self.server.kirim("POST", "/api/settings/llm", {
            "base_url": self.base, "model": "model-a", "api_key": "sk-uji-12345678"})
        _ENV["LLM_BASE_URL"] = self.base
        try:
            status, data = self.server.kirim("POST", "/api/settings/test", {})
            self.assertEqual(status, 200, data)
            self.assertTrue(data["ok"], data)
            self.assertEqual(data["jumlah"], 2)
        finally:
            _ENV.pop("LLM_BASE_URL", None)

    def test_tes_koneksi_meneruskan_pesan_galat(self):
        self.server.kirim("POST", "/api/settings/llm", {
            "base_url": "https://contoh.invalid/v1", "model": "m",
            "api_key": "kunci-uji-1234"})
        pesan = ("HTTP 403 Forbidden dari https://contoh.invalid/v1/models — "
                 + "x" * 260 + " | ditolak penyedia")
        with mock.patch.object(webui.writer, "daftar_model",
                               side_effect=RuntimeError(pesan)):
            status, data = self.server.kirim("POST", "/api/settings/test", {})
        self.assertEqual(status, 200)
        self.assertFalse(data["ok"])
        self.assertIn("HTTP 403", data["pesan"])
        self.assertGreater(len(data["pesan"]), 200)

    def test_promote_draf_ke_chapters(self):
        isi_draf = (
            "# Bab 1 — Awal\n\n"
            "Hujan berhenti pukul delapan. Karim membuka lagi terpal warungnya dengan tangan yang masih gemetar karena udara dingin di gang sempit itu. "
            "Lampu neon di depan kedai berkedip dua kali, lalu menyala penuh dan memantulkan cahaya kuning ke genangan kecil di jalan. "
            "Meja plastik masih basah. Ia mengelapnya dengan kain kering.\n\n"
            "Karim menyalakan kompor. Air mulai mendidih pelan di panci kecil. "
            "Ia menata cangkir bersih di rak kayu sambil mendengarkan suara motor yang lewat jauh di jalan raya, lalu memeriksa persediaan gula di toples kaca. "
            "Di luar, angin membawa bau tanah basah.\n\n"
            "Seorang laki-laki tua datang dan duduk dekat pintu. "
            "Ia meletakkan topi di meja, lalu memesan kopi panas dengan suara pelan yang hampir tenggelam oleh bunyi hujan rintik-rintik di atap seng. "
            "Karim menyajikan kopi itu dengan tenang. Mereka tidak banyak bicara.\n\n"
            "Ketika jam menunjukkan pukul sepuluh, Karim mematikan kompor dan menutup warungnya. "
            "Ia pulang dengan langkah pelan di bawah langit yang mulai jernih.\n"
        )
        status, d = self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md", "isi": isi_draf, "if_match": ""})
        self.assertEqual(status, 200, d)
        _, bab, _ = self.server.get_json("/api/file?path=chapters/bab-01.md")
        status, data = self.server.kirim("POST", "/api/promote", {
            "bab": 1, "if_match": bab["hash"]})
        self.assertEqual(status, 200, data)
        self.assertTrue(data["validasi"]["ok"])
        _, baru, _ = self.server.get_json("/api/file?path=chapters/bab-01.md")
        self.assertEqual(baru["isi"], isi_draf)
        self.assertTrue((self.proyek / "revisions").exists())

    def test_promote_konflik(self):
        self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md", "isi": "# Bab 1 — Awal\n\nDraf.\n", "if_match": ""})
        status, _ = self.server.kirim("POST", "/api/promote", {"bab": 1, "if_match": "hash-basi"})
        self.assertEqual(status, 409)

    def test_promote_tanpa_draf(self):
        status, _ = self.server.kirim("POST", "/api/promote", {"bab": 7, "if_match": ""})
        self.assertEqual(status, 404)


def _mock_llm():
    """Server OpenAI-compatible kecil untuk /models."""
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            b = json.dumps({"data": [{"id": "model-a"}, {"id": "model-b"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/v1"


class MultiProyekTest(unittest.TestCase):
    """Fase 5: daftar proyek dan pergantian proyek aktif."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-multi-"))
        self.root = self.tmp / "novel"
        self.root.mkdir()
        for nama, judul in (("a", "Novel A"), ("b", "Novel B")):
            proyek = self.root / nama
            assert novel.run(["init", str(proyek), "--title", judul, "--author", "U"])[0] == 0
        (self.root / "bukan-proyek").mkdir()
        self.server = ServerUji(self.root / "a")

    def tearDown(self):
        self.server.tutup()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_daftar_proyek(self):
        status, data, _ = self.server.get_json("/api/projects")
        self.assertEqual(status, 200)
        judul = sorted(p["judul"] for p in data["proyek"])
        self.assertEqual(judul, ["Novel A", "Novel B"])

    def test_buka_proyek_lain(self):
        status, data = self.server.kirim("POST", "/api/open",
                                         {"path": str(self.root / "b")})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["proyek"]["judul"], "Novel B")
        _, sekarang, _ = self.server.get_json("/api/project")
        self.assertEqual(sekarang["judul"], "Novel B")

    def test_tolak_proyek_di_luar_izin(self):
        luar = self.tmp / "luar"
        assert novel.run(["init", str(luar), "--title", "Luar", "--author", "U"])[0] == 0
        status, data = self.server.kirim("POST", "/api/open", {"path": str(luar)})
        self.assertEqual(status, 403, data)

    def test_tolak_folder_bukan_proyek(self):
        status, _ = self.server.kirim("POST", "/api/open",
                                      {"path": str(self.root / "bukan-proyek")})
        self.assertEqual(status, 403)

    def test_path_kosong(self):
        status, _ = self.server.kirim("POST", "/api/open", {"path": ""})
        self.assertEqual(status, 400)


class PaletTertutupTest(unittest.TestCase):
    """Atribut hidden harus benar-benar menyembunyikan palet perintah."""

    def test_rule_hidden_menimpa_display_flex(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        padat = "".join(html.split())
        self.assertIn(".palet[hidden]{display:none}", padat)

    def test_palet_mulai_dalam_keadaan_hidden(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        i = html.index('id="palette"')
        self.assertIn("hidden", html[i:i + 90])


class KoneksiDilepasTest(unittest.TestCase):
    """Peramban yang memutus koneksi tidak boleh menghasilkan traceback."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-rst-"))
        self.proyek = self.tmp / "p"
        kode = novel.run(["init", str(self.proyek), "--title", "T", "--author", "A"])[0]
        self.assertEqual(kode, 0)
        self.server = ServerUji(self.proyek)

    def tearDown(self):
        self.server.tutup()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_reset_saat_membaca_tidak_mencetak_traceback(self):
        buf = io.StringIO()
        s = socket.create_connection(("127.0.0.1", self.server.port), timeout=5)
        s.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        with contextlib.redirect_stderr(buf):
            s.close()
            time.sleep(0.5)
        self.assertNotIn("Traceback", buf.getvalue())
        status, _, _ = self.server.get_json("/api/project")[:3]
        self.assertEqual(status, 200)

    def test_galat_lain_tetap_dilaporkan(self):
        buf = io.StringIO()
        try:
            raise ValueError("contoh")
        except ValueError:
            with contextlib.redirect_stderr(buf):
                self.server.server.handle_error(None, ("127.0.0.1", 1))
        self.assertIn("ValueError", buf.getvalue())


class TataLetakPonselTest(unittest.TestCase):
    """Tata letak ponsel: tiga layar, bar bawah, tanpa overflow."""

    def setUp(self):
        self.html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")

    def test_ada_bar_layar_ponsel(self):
        self.assertIn('id="layar-ponsel"', self.html)
        self.assertIn("@media (max-width:880px)", self.html)
        self.assertIn('data-layar="berkas"', self.html)

    def test_tiga_layar_didefinisikan(self):
        self.assertIn('const LAYAR_PONSEL = ["berkas", "tulis", "panel"]', self.html)

    def test_selektor_layar_menyembunyikan_pohon_bukan_bar_bawah(self):
        # Panel kiri (kotak Saring + pohon Bab/Bible/Keluaran/Akar) adalah
        # .pohon-wadah, bukan <nav> langsung di bawah <main>. Selektor lama
        # `main > nav` tidak cocok apa pun, sehingga panel kiri tetap tampil di
        # layar Tulis/Alat. Bar bawah <nav id=layar-ponsel> harus tetap tampil.
        self.assertIn('body[data-layar="tulis"] .pohon-wadah', self.html)
        self.assertIn('body[data-layar="panel"] .pohon-wadah', self.html)
        self.assertNotIn('body[data-layar="tulis"] main > nav', self.html)
        self.assertNotIn('body[data-layar="tulis"] nav,', self.html)

    def test_hidden_global_mengalahkan_display(self):
        # `.publish{display:flex}` mengalahkan [hidden] bawaan: panel Publish dan
        # AI tampil bersamaan. Aturan global ini menutup semua kasus serupa.
        padat = "".join(self.html.split())
        self.assertIn("[hidden]{display:none!important}", padat)

    def test_bar_bawah_punya_safe_area(self):
        self.assertIn("env(safe-area-inset-bottom", self.html)


class HeaderTest(unittest.TestCase):
    """Header ringkas: monogram, menu ⋯, tombol tidak melebar."""

    def setUp(self):
        self.html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        self.padat = "".join(self.html.split())

    def test_monogram_dan_identitas(self):
        self.assertIn('class="merek"', self.html)
        self.assertIn('class="identitas"', self.html)

    def test_menu_lain_berisi_aksi_teknis(self):
        self.assertIn('id="menu-lain"', self.html)
        for teks in ("Ekspor naskah", "Cadangkan versi", "Palet perintah"):
            self.assertIn(teks, self.html)

    def test_menu_tertutup_tidak_menampilkan_isi(self):
        # .lain-isi{display:flex} mengalahkan aturan bawaan <details> tertutup.
        self.assertIn("details.lain:not([open])>.lain-isi{display:none}", self.padat)

    def test_tombol_ponsel_tidak_melebar(self):
        self.assertIn("flex:00auto;min-height:40px", self.padat)

    def test_meta_tanpa_path_panjang(self):
        self.assertIn('el("btn-proyek").title = "Ganti proyek · " + p.akar', self.html)


class PerbaikanReviewWebTest(unittest.TestCase):
    """Kunci JSON pohon dan penutupan pipe job."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-reviewweb-"))
        self.proyek = self.tmp / "buku"
        kode = novel.run(["init", str(self.proyek), "--title", "R", "--author", "A"])[0]
        self.assertEqual(kode, 0)
        self.server = ServerUji(self.proyek)

    def tearDown(self):
        self.server.tutup()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_tree_punya_kunci_akar(self):
        status, data, _ = self.server.get_json("/api/tree")
        self.assertEqual(status, 200)
        self.assertIn("akar", data)
        self.assertNotIn("self.akar", data)
        self.assertIn("pohon", data)

    def test_pipe_job_ditutup_saat_dibatalkan(self):
        job = {"id": "uji", "cmd": "check", "args": [], "status": "antre",
               "log": [], "kode": None, "mulai": time.time(), "selesai": None,
               "diminta_batal": False, "pid": None}

        class Aliran:
            def __init__(self, job):
                self.job = job
                self.closed = False
                self.n = 0

            def __iter__(self):
                return self

            def __next__(self):
                self.n += 1
                if self.n == 1:
                    self.job["diminta_batal"] = True
                    return "mulai\n"
                raise StopIteration

            def close(self):
                self.closed = True

        class Palsu:
            pid = 4242

            def __init__(self, job):
                self.stdout = Aliran(job)
                self.kode = None
                self.dihentikan = False

            def poll(self):
                return self.kode

            def terminate(self):
                self.dihentikan = True
                self.kode = -15

            def wait(self, timeout=None):
                self.kode = self.kode if self.kode is not None else 0
                return self.kode

        palsu = Palsu(job)
        webui.JOBS["uji"] = job
        try:
            with mock.patch.object(webui.subprocess, "Popen", return_value=palsu):
                webui._jalankan_job(self.proyek, "uji")
        finally:
            webui.JOBS.pop("uji", None)
        self.assertTrue(palsu.stdout.closed)
        self.assertTrue(palsu.dihentikan)
        self.assertEqual(job["status"], "dibatalkan")


class MesinPdfWebTest(unittest.TestCase):
    """Endpoint status mesin PDF hanya memberi saran teks, tanpa eksekusi."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-pdf-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "P", "--author", "A"])[0] == 0
        self.server = ServerUji(self.proyek)

    def tearDown(self):
        self.server.tutup()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_status_dan_saran_perintah(self):
        status, data, _ = self.server.get_json("/api/pdf/engine")
        self.assertEqual(status, 200)
        self.assertIsInstance(data["ada"], bool)
        self.assertGreaterEqual(len(data["perintah"]), 3)
        for p in data["perintah"]:
            self.assertTrue(p["teks"])
            self.assertIn("label", p)
            self.assertIn("cocok", p)
        apt = [p for p in data["perintah"] if "apt-get" in p["teks"]]
        self.assertTrue(apt, "saran apt wajib ada")
        # apt memakai tanda hubung; "texlive-fontsrecommended" hanya untuk pkg.
        self.assertIn("texlive-fonts-recommended", apt[0]["teks"])
        self.assertNotIn("texlive-fontsrecommended", apt[0]["teks"])

    def test_tanpa_mesin_tetap_200(self):
        with mock.patch.object(webui.publishing, "mesin_pdf", return_value=""):
            status, data, _ = self.server.get_json("/api/pdf/engine")
        self.assertEqual(status, 200)
        self.assertFalse(data["ada"])
        self.assertEqual(data["mesin"], "")

    def test_tidak_ada_endpoint_pemasangan(self):
        # Tidak boleh ada jalur yang menjalankan apt/pkg dari server.
        for jalur in ("/api/pdf/install", "/api/install", "/api/pdf/pasang"):
            status, _, _ = self.server.get(jalur)
            self.assertEqual(status, 404, jalur)

    def test_ui_punya_bantuan_mesin_pdf(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        for tanda in ('id="pdf-bantuan"', 'id="btn-pdf-cek"', "cekMesinPdf", "/api/pdf/engine"):
            self.assertIn(tanda, html)


class UnduhPdfTest(unittest.TestCase):
    """Berkas PDF di output/ bisa dilihat dan diunduh lewat UI."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-unduh-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "U", "--author", "A"])[0] == 0
        self.pdf = self.proyek / "output" / "serial" / "bab-01.pdf"
        self.pdf.parent.mkdir(parents=True, exist_ok=True)
        self.pdf.write_bytes(b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n")
        self.server = ServerUji(self.proyek)

    def tearDown(self):
        self.server.tutup()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _ambil(self, jalur):
        url = f"http://127.0.0.1:{self.server.port}{jalur}"
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def test_pdf_ditampilkan_inline(self):
        status, badan, kepala = self._ambil("/api/unduh?path=output/serial/bab-01.pdf")
        self.assertEqual(status, 200)
        self.assertTrue(badan.startswith(b"%PDF"))
        self.assertEqual(kepala["Content-Type"], "application/pdf")
        self.assertIn("inline", kepala["Content-Disposition"])

    def test_pdf_bisa_diunduh(self):
        status, badan, kepala = self._ambil("/api/unduh?path=output/serial/bab-01.pdf&unduh=1")
        self.assertEqual(status, 200)
        self.assertIn("attachment", kepala["Content-Disposition"])
        self.assertIn("bab-01.pdf", kepala["Content-Disposition"])

    def test_tolak_berkas_di_luar_output(self):
        status, _, _ = self._ambil("/api/unduh?path=novel.json")
        self.assertEqual(status, 403)

    def test_tolak_traversal(self):
        status, _, _ = self._ambil("/api/unduh?path=output/../novel.json")
        self.assertIn(status, (400, 403))

    def test_tolak_tipe_tidak_didukung(self):
        (self.proyek / "output" / "gambar.png").write_bytes(b"\x89PNG\r\n")
        status, _, _ = self._ambil("/api/unduh?path=output/gambar.png")
        self.assertEqual(status, 415)

    def test_berkas_tidak_ada(self):
        status, _, _ = self._ambil("/api/unduh?path=output/serial/bab-99.pdf")
        self.assertEqual(status, 404)

    def test_ui_punya_tombol_buka_dan_unduh(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        for tanda in ('id="btn-pdf-lihat"', 'id="btn-pdf-unduh"', 'id="serial-aksi"',
                      "bukaBerkasUnduh", "unduhBerkasUnduh", "/api/unduh"):
            self.assertIn(tanda, html)


class KeluaranTest(unittest.TestCase):
    """Semua berkas output/ muncul di sidebar dengan jenis yang benar."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-keluaran-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "K", "--author", "A"])[0] == 0
        out = self.proyek / "output"
        (out / "serial").mkdir(parents=True, exist_ok=True)
        (out / "buku.md").write_text("# Buku\n\nIsi.\n", encoding="utf-8")
        (out / "serial" / "bab-01.html").write_text("<p>halo</p>", encoding="utf-8")
        (out / "serial" / "bab-01.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
        (out / "buku.docx").write_bytes(b"PK\x03\x04docx")
        (out / "buku.epub").write_bytes(b"PK\x03\x04epub")
        self.server = ServerUji(self.proyek)

    def tearDown(self):
        self.server.tutup()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _ambil(self, jalur):
        url = f"http://127.0.0.1:{self.server.port}{jalur}"
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def test_semua_jenis_muncul_di_keluaran(self):
        status, data, _ = self.server.get_json("/api/tree")
        self.assertEqual(status, 200)
        nama = {b["path"]: b for b in data["pohon"]["output"]}
        for path in ("output/buku.md", "output/buku.docx", "output/buku.epub",
                     "output/serial/bab-01.pdf", "output/serial/bab-01.html"):
            self.assertIn(path, nama)
        self.assertTrue(nama["output/buku.md"]["teks"])
        self.assertFalse(nama["output/buku.docx"]["teks"])
        self.assertEqual(nama["output/buku.docx"]["jenis"], "docx")
        self.assertGreater(nama["output/buku.md"]["kata"], 0)
        self.assertEqual(nama["output/buku.epub"]["kata"], 0)

    def test_berkas_biner_tidak_dibuka_sebagai_teks(self):
        status, badan, _ = self._ambil("/api/file?path=output/buku.docx")
        self.assertEqual(status, 415)
        self.assertIn("biner", badan.decode("utf-8"))

    def test_html_dan_json_tetap_teks(self):
        status, data, _ = self.server.get_json("/api/file?path=output/serial/bab-01.html")
        self.assertEqual(status, 200)
        self.assertIn("halo", data["isi"])

    def test_unduh_docx_dan_epub(self):
        for path, tipe in (("output/buku.docx", "wordprocessingml.document"),
                           ("output/buku.epub", "application/epub+zip")):
            status, badan, kepala = self._ambil(f"/api/unduh?path={path}&unduh=1")
            self.assertEqual(status, 200, path)
            self.assertIn(tipe, kepala["Content-Type"])
            self.assertIn("attachment", kepala["Content-Disposition"])
            self.assertTrue(badan.startswith(b"PK"))

    def test_ui_punya_panel_biner(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        for tanda in ('id="biner"', "bukaBiner", 'id="btn-biner-unduh"'):
            self.assertIn(tanda, html)


class RincianCekTest(unittest.TestCase):
    """/api/check meneruskan nomor baris dan UI bisa melompat ke sana."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-rinci-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "R", "--author", "A"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Uji\n\nHujan berhenti pukul delapan. Karim membuka terpal.\n\n"
            '"Pulang," Kata Sari sambil menutup pintu kayu.\n',
            encoding="utf-8")
        self.server = ServerUji(self.proyek)

    def tearDown(self):
        self.server.tutup()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_api_menyertakan_baris(self):
        status, data, _ = self.server.get_json("/api/check")
        self.assertEqual(status, 200)
        masalah = data["rinci"]["bab"][0]["masalah"]
        kapital = [m for m in masalah if "kapital" in m["pesan"]]
        self.assertTrue(kapital, masalah)
        self.assertEqual(kapital[0]["baris"], 5)
        self.assertIn("baris 5", kapital[0]["pesan"])
        self.assertIn("Kata Sari", kapital[0]["pesan"])

    def test_ui_bisa_lompat_lintas_berkas(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        for tanda in ("lompatKe", "Klik untuk lompat ke baris", 'class="ket"'):
            self.assertIn(tanda, html)


class PohonBertingkatTest(unittest.TestCase):
    """Sidebar: grup accordion, subfolder, dan saringan."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-pohon-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "P", "--author", "A"])[0] == 0
        (self.proyek / "output" / "serial").mkdir(parents=True, exist_ok=True)
        (self.proyek / "output" / "serial" / "bab-01.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
        self.server = ServerUji(self.proyek)

    def tearDown(self):
        self.server.tutup()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_rel_subfolder_dikirim(self):
        _, data, _ = self.server.get_json("/api/tree")
        pohon = data["pohon"]
        serial = [b for b in pohon["output"] if b["path"].endswith("bab-01.pdf")][0]
        self.assertEqual(serial["rel"], "serial/bab-01.pdf")
        bab = pohon["chapters"][0]
        self.assertEqual(bab["rel"], bab["nama"])
        akar = {b["nama"]: b for b in pohon["akar"]}
        self.assertIn("novel.json", akar)
        self.assertEqual(akar["novel.json"]["rel"], "novel.json")

    def test_bible_punya_subfolder(self):
        _, data, _ = self.server.get_json("/api/tree")
        rel = [b["rel"] for b in data["pohon"]["bible"]]
        self.assertTrue(any("/" in r for r in rel), rel)

    def test_layar_berkas_ponsel_punya_tinggi_tetap(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        self.assertIn("aturTinggiBerkas", html)
        self.assertIn('body[data-layar="berkas"]{overflow:hidden', html.replace(" ", ""))
        self.assertIn("window.addEventListener(\"resize\", aturTinggiBerkas)", html)

    def test_ui_memakai_tree_dan_saring(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        for tanda in ('className = "grup"', 'className = "folder"', "dataset.kunci",
                      "ncw-pohon", 'id="saring"', "terapkanSaring", "tandaiAktif"):
            self.assertIn(tanda, html)


class SnapshotWebIntegrityTest(unittest.TestCase):
    """Fail-closed pada /api/snapshot, /api/promote, dan /api/history/restore."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-websnap-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "WS", "--author", "A"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Asli\n\nKalimat asli bab satu yang tidak boleh tertimpa.\n",
            encoding="utf-8",
        )
        self.server = ServerUji(self.proyek)

    def tearDown(self):
        self.server.tutup()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _baca(self, rel):
        status, data, _ = self.server.get_json("/api/file?path=" + rel)
        self.assertEqual(status, 200, data)
        return data

    def test_endpoint_snapshot_gagal_mengembalikan_500(self):
        with mock.patch.object(webui.novel, "buat_snapshot", side_effect=OSError("disk penuh")):
            status, data = self.server.kirim("POST", "/api/snapshot", {"label": "gagal"})
        self.assertEqual(status, 500, data)
        self.assertEqual(data["error"]["kode"], "snapshot_gagal")
        self.assertIn("disk penuh", data["error"]["pesan"])

    def test_promote_dibatalkan_bila_snapshot_gagal(self):
        awal = self._baca("chapters/bab-01.md")
        self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md",
            "isi": (
                "# Bab 1 — Draf Baru\n\n"
                "Hujan berhenti pukul delapan. Karim membuka lagi terpal warungnya dengan tangan yang masih gemetar karena udara dingin di gang sempit itu. "
                "Lampu neon di depan kedai berkedip dua kali, lalu menyala penuh dan memantulkan cahaya kuning ke genangan kecil di jalan. "
                "Meja plastik masih basah. Ia mengelapnya dengan kain kering.\n\n"
                "Karim menyalakan kompor. Air mulai mendidih pelan di panci kecil. "
                "Ia menata cangkir bersih di rak kayu sambil mendengarkan suara motor yang lewat jauh di jalan raya, lalu memeriksa persediaan gula di toples kaca. "
                "Di luar, angin membawa bau tanah basah.\n\n"
                "Seorang laki-laki tua datang dan duduk dekat pintu. "
                "Ia meletakkan topi di meja, lalu memesan kopi panas dengan suara pelan yang hampir tenggelam oleh bunyi hujan rintik-rintik di atap seng. "
                "Karim menyajikan kopi itu dengan tenang. Mereka tidak banyak bicara.\n\n"
                "Ketika jam menunjukkan pukul sepuluh, Karim mematikan kompor dan menutup warungnya. "
                "Ia pulang dengan langkah pelan di bawah langit yang mulai jernih.\n"
            ),
            "if_match": "",
        })
        with mock.patch.object(webui.novel, "buat_snapshot", side_effect=OSError("izin ditolak")):
            status, data = self.server.kirim("POST", "/api/promote", {
                "bab": 1, "if_match": awal["hash"],
            })
        self.assertEqual(status, 500, data)
        self.assertEqual(data["error"]["kode"], "snapshot_gagal")
        sekarang = self._baca("chapters/bab-01.md")
        self.assertEqual(sekarang["isi"], awal["isi"])
        self.assertEqual(sekarang["hash"], awal["hash"])

    def test_promote_dibatalkan_bila_verifikasi_snapshot_gagal(self):
        awal = self._baca("chapters/bab-01.md")
        self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md",
            "isi": (
                "# Bab 1 — Draf Baru\n\n"
                "Hujan berhenti pukul delapan. Karim membuka lagi terpal warungnya dengan tangan yang masih gemetar karena udara dingin di gang sempit itu. "
                "Lampu neon di depan kedai berkedip dua kali, lalu menyala penuh dan memantulkan cahaya kuning ke genangan kecil di jalan. "
                "Meja plastik masih basah. Ia mengelapnya dengan kain kering.\n\n"
                "Karim menyalakan kompor. Air mulai mendidih pelan di panci kecil. "
                "Ia menata cangkir bersih di rak kayu sambil mendengarkan suara motor yang lewat jauh di jalan raya, lalu memeriksa persediaan gula di toples kaca. "
                "Di luar, angin membawa bau tanah basah.\n\n"
                "Seorang laki-laki tua datang dan duduk dekat pintu. "
                "Ia meletakkan topi di meja, lalu memesan kopi panas dengan suara pelan yang hampir tenggelam oleh bunyi hujan rintik-rintik di atap seng. "
                "Karim menyajikan kopi itu dengan tenang. Mereka tidak banyak bicara.\n\n"
                "Ketika jam menunjukkan pukul sepuluh, Karim mematikan kompor dan menutup warungnya. "
                "Ia pulang dengan langkah pelan di bawah langit yang mulai jernih.\n"
            ),
            "if_match": "",
        })
        with mock.patch.object(webui.novel, "verifikasi_snapshot",
                               side_effect=RuntimeError("Snapshot tidak lengkap; berkas hilang: chapters/bab-01.md")):
            status, data = self.server.kirim("POST", "/api/promote", {
                "bab": 1, "if_match": awal["hash"],
            })
        self.assertEqual(status, 500, data)
        self.assertIn(data["error"]["kode"], ("snapshot_gagal", "snapshot_tidak_valid"))
        sekarang = self._baca("chapters/bab-01.md")
        self.assertEqual(sekarang["isi"], awal["isi"])
        self.assertEqual(sekarang["hash"], awal["hash"])

    def test_history_restore_dibatalkan_bila_snapshot_gagal(self):
        rel = "bible/timeline.md"
        v1 = self._baca(rel)
        isi_v2 = v1["isi"] + "\n- Peristiwa kedua yang penting.\n"
        status, d_put = self.server.kirim("PUT", "/api/file", {
            "path": rel, "isi": isi_v2, "if_match": v1["hash"],
        })
        self.assertEqual(status, 200, d_put)
        _, hist, _ = self.server.get_json("/api/history?path=" + rel)
        versi = hist["versi"][0]["versi"]

        with mock.patch.object(webui.novel, "buat_snapshot", side_effect=OSError("gagal tulis disk")):
            status, data = self.server.kirim("POST", "/api/history/restore", {
                "path": rel, "versi": versi, "if_match": d_put["hash"],
            })
        self.assertEqual(status, 500, data)
        self.assertEqual(data["error"]["kode"], "snapshot_gagal")
        sekarang = self._baca(rel)
        self.assertEqual(sekarang["isi"], isi_v2)
        self.assertEqual(sekarang["hash"], d_put["hash"])

    def test_history_restore_dibatalkan_bila_verifikasi_snapshot_gagal(self):
        rel = "bible/timeline.md"
        v1 = self._baca(rel)
        isi_v2 = v1["isi"] + "\n- Peristiwa ketiga.\n"
        status, d_put = self.server.kirim("PUT", "/api/file", {
            "path": rel, "isi": isi_v2, "if_match": v1["hash"],
        })
        self.assertEqual(status, 200, d_put)
        _, hist, _ = self.server.get_json("/api/history?path=" + rel)
        versi = hist["versi"][0]["versi"]

        with mock.patch.object(webui.novel, "verifikasi_snapshot",
                               side_effect=RuntimeError("Snapshot rusak atau tidak cocok")):
            status, data = self.server.kirim("POST", "/api/history/restore", {
                "path": rel, "versi": versi, "if_match": d_put["hash"],
            })
        self.assertEqual(status, 500, data)
        self.assertIn(data["error"]["kode"], ("snapshot_gagal", "snapshot_tidak_valid"))
        sekarang = self._baca(rel)
        self.assertEqual(sekarang["isi"], isi_v2)
        self.assertEqual(sekarang["hash"], d_put["hash"])

    def test_history_restore_dibatalkan_bila_keluaran_snapshot_tanpa_path_valid(self):
        rel = "bible/timeline.md"
        v1 = self._baca(rel)
        isi_v2 = v1["isi"] + "\n- Peristiwa keempat.\n"
        status, d_put = self.server.kirim("PUT", "/api/file", {
            "path": rel, "isi": isi_v2, "if_match": v1["hash"],
        })
        self.assertEqual(status, 200, d_put)
        _, hist, _ = self.server.get_json("/api/history?path=" + rel)
        versi = hist["versi"][0]["versi"]

        with mock.patch.object(webui, "_jalankan", return_value={"kode": 0, "keluaran": "Snapshot: /tidak/ada"}):
            status, data = self.server.kirim("POST", "/api/history/restore", {
                "path": rel, "versi": versi, "if_match": d_put["hash"],
            })
        self.assertEqual(status, 500, data)
        self.assertEqual(data["error"]["kode"], "snapshot_tidak_valid")
        sekarang = self._baca(rel)
        self.assertEqual(sekarang["isi"], isi_v2)


TEKS_WEB_BERSIH = (
    "# Bab 1 — Warung Tutup Pukul Sepuluh\n\n"
    "Hujan berhenti pukul delapan. Karim membuka lagi terpal warungnya dengan tangan yang masih gemetar karena udara dingin di gang sempit itu. "
    "Lampu neon di depan kedai berkedip dua kali, lalu menyala penuh dan memantulkan cahaya kuning ke genangan kecil di jalan. "
    "Meja plastik masih basah. Ia mengelapnya dengan kain kering.\n\n"
    "Karim menyalakan kompor. Air mulai mendidih pelan di panci kecil. "
    "Ia menata cangkir bersih di rak kayu sambil mendengarkan suara motor yang lewat jauh di jalan raya, lalu memeriksa persediaan gula di toples kaca. "
    "Di luar, angin membawa bau tanah basah.\n\n"
    "Seorang laki-laki tua datang dan duduk dekat pintu. "
    "Ia meletakkan topi di meja, lalu memesan kopi panas dengan suara pelan yang hampir tenggelam oleh bunyi hujan rintik-rintik di atap seng. "
    "Karim menyajikan kopi itu dengan tenang. Mereka tidak banyak bicara.\n\n"
    "Ketika jam menunjukkan pukul sepuluh, Karim mematikan kompor dan menutup warungnya. "
    "Ia pulang dengan langkah pelan di bawah langit yang mulai jernih.\n"
)


class PromoteValidationWebTest(unittest.TestCase):
    """Validasi check sebelum promote melalui Web UI (/api/promote)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-promweb-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "PW", "--author", "A"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Asli\n\nKalimat asli bab satu yang tidak boleh tertimpa.\n",
            encoding="utf-8",
        )
        self.server = ServerUji(self.proyek)

    def tearDown(self):
        self.server.tutup()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _baca(self, rel):
        status, data, _ = self.server.get_json("/api/file?path=" + rel)
        self.assertEqual(status, 200, data)
        return data

    def test_promote_konten_tanpa_masalah_berhasil(self):
        awal = self._baca("chapters/bab-01.md")
        _, d_draf = self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md", "isi": TEKS_WEB_BERSIH, "if_match": "",
        })
        status, data = self.server.kirim("POST", "/api/promote", {
            "bab": 1, "if_match": awal["hash"], "if_match_draf": d_draf["hash"],
        })
        self.assertEqual(status, 200, data)
        self.assertTrue(data["validasi"]["ok"])
        self.assertEqual(data["validasi"]["masalah"], [])
        sekarang = self._baca("chapters/bab-01.md")
        self.assertEqual(sekarang["isi"], TEKS_WEB_BERSIH)

    def test_promote_diblokir_bila_ada_error_kontinuitas(self):
        awal = self._baca("chapters/bab-01.md")
        self.server.kirim("PUT", "/api/file", {
            "path": "bible/canon-glossary.md",
            "isi": '# Glosarium\n\n- Karim — bukan "Kareem"\n',
            "if_match": self._baca("bible/canon-glossary.md")["hash"],
        })
        isi_konflik = TEKS_WEB_BERSIH.replace("Karim membuka", "Kareem membuka", 1)
        self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md", "isi": isi_konflik, "if_match": "",
        })
        status, data = self.server.kirim("POST", "/api/promote", {
            "bab": 1, "if_match": awal["hash"],
        })
        self.assertEqual(status, 422, data)
        self.assertEqual(data["error"]["kode"], "validasi_gagal")
        self.assertFalse(data["validasi"]["ok"])
        self.assertTrue(any("kareem" in m for m in data["validasi"]["masalah"]))
        sekarang = self._baca("chapters/bab-01.md")
        self.assertEqual(sekarang["isi"], awal["isi"])
        self.assertFalse((self.proyek / "revisions").exists())

    def test_promote_dengan_warning_berhasil_dan_mengembalikan_tinjau(self):
        awal = self._baca("chapters/bab-01.md")
        isi_warning = TEKS_WEB_BERSIH.replace(
            "Di luar, angin membawa bau tanah basah.",
            "Di luar, angin membawa bau tanah basah, dan ia menghitung uang 25.000 rupiah di laci.",
        )
        self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md", "isi": isi_warning, "if_match": "",
        })
        status, data = self.server.kirim("POST", "/api/promote", {
            "bab": 1, "if_match": awal["hash"],
        })
        self.assertEqual(status, 200, data)
        self.assertTrue(data["validasi"]["ok"])
        self.assertIn("angka 25.000 tidak ada di bible", data["validasi"]["tinjau"])
        sekarang = self._baca("chapters/bab-01.md")
        self.assertEqual(sekarang["isi"], isi_warning)

    def test_promote_ditolak_bila_draf_gagal_dibaca(self):
        awal = self._baca("chapters/bab-01.md")
        draf = self.proyek / "drafts" / "bab-01.md"
        draf.parent.mkdir(parents=True, exist_ok=True)
        draf.write_bytes(b"\xff\xfe\x00\x00rusak")
        status, data = self.server.kirim("POST", "/api/promote", {
            "bab": 1, "if_match": awal["hash"],
        })
        self.assertEqual(status, 422, data)
        self.assertEqual(data["error"]["kode"], "draf_tidak_terbaca")
        sekarang = self._baca("chapters/bab-01.md")
        self.assertEqual(sekarang["isi"], awal["isi"])

    def test_promote_ditolak_bila_draf_berubah_setelah_validasi_if_match_draf(self):
        awal = self._baca("chapters/bab-01.md")
        _, d_draf = self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md", "isi": TEKS_WEB_BERSIH, "if_match": "",
        })
        # Draf diubah di disk setelah pengguna memuat/memvalidasinya di UI
        (self.proyek / "drafts" / "bab-01.md").write_text(
            TEKS_WEB_BERSIH + "\nKalimat tambahan tanpa sepengetahuan pengguna.\n",
            encoding="utf-8",
        )
        status, data = self.server.kirim("POST", "/api/promote", {
            "bab": 1, "if_match": awal["hash"], "if_match_draf": d_draf["hash"],
        })
        self.assertEqual(status, 409, data)
        self.assertEqual(data["error"]["kode"], "draf_berubah")
        sekarang = self._baca("chapters/bab-01.md")
        self.assertEqual(sekarang["isi"], awal["isi"])

    def test_promote_ditolak_bila_draf_berubah_di_tengah_proses(self):
        awal = self._baca("chapters/bab-01.md")
        self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md", "isi": TEKS_WEB_BERSIH, "if_match": "",
        })
        asli_snap = webui._wajib_snapshot

        def snap_lalu_ubah(akar, label=None):
            hasil = asli_snap(akar, label)
            (Path(akar) / "drafts" / "bab-01.md").write_text(
                "# Bab 1 — Diubah\n\nBerubah diam-diam.\n", encoding="utf-8"
            )
            return hasil

        with mock.patch.object(webui, "_wajib_snapshot", side_effect=snap_lalu_ubah):
            status, data = self.server.kirim("POST", "/api/promote", {
                "bab": 1, "if_match": awal["hash"],
            })
        self.assertEqual(status, 409, data)
        self.assertEqual(data["error"]["kode"], "draf_berubah")
        sekarang = self._baca("chapters/bab-01.md")
        self.assertEqual(sekarang["isi"], awal["isi"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
