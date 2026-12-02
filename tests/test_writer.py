#!/usr/bin/env python3
"""Tes `novel write` dengan server LLM tiruan (tanpa API berbayar)."""

import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

_ENV = getattr(os, "environ")

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))

import novel  # noqa: E402
import writer  # noqa: E402


class MockLLM(BaseHTTPRequestHandler):
    """OpenAI-compatible minimal: /models dan /chat/completions."""

    terakhir_ua = None

    def log_message(self, *a):
        pass

    def _kirim(self, obj, kode=200):
        b = json.dumps(obj).encode("utf-8")
        self.send_response(kode)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        MockLLM.terakhir_ua = self.headers.get("User-Agent", "")
        if self.path.rstrip("/").endswith("/models"):
            self._kirim({"data": [{"id": "model-a"}, {"id": "model-b"}]})
        else:
            self._kirim({"error": "not found"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(n) or b"{}")
        teks = "\n".join(m.get("content", "") for m in data.get("messages", []))
        penanda = "OK-KONTEKS" if "Konteks Bab 1" in teks else "TANPA-KONTEKS"
        self._kirim({"choices": [{"message": {
            "content": f"{penanda}\n\nHujan berhenti. Karim membuka terpal."}}]})


class MockPenalaran(MockLLM):
    """Model penalaran: seluruh max_tokens habis untuk reasoning, content null.

    Ini bentuk balasan deepseek-v4.1-flash lewat sebagian proxy: `finish_reason`
    `length`, `message.content` null, dan seluruh naskah tertahan di
    `reasoning_content`.
    """

    maks_terakhir = None
    jumlah_panggilan = 0

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(n) or b"{}")
        MockPenalaran.jumlah_panggilan += 1
        MockPenalaran.maks_terakhir = data.get("max_tokens")
        maks = data.get("max_tokens") or 0
        self._kirim({"choices": [{
            "finish_reason": "length",
            "message": {"role": "assistant", "content": None,
                        "reasoning_content": "Hujan, warung, Karim. " * 40},
        }],
            "usage": {"completion_tokens": maks,
                      "completion_tokens_details": {"reasoning_tokens": maks}}})


class MockPenalaranSekali(MockLLM):
    """Percobaan pertama kosong, percobaan kedua berisi naskah."""

    jumlah_panggilan = 0

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        MockPenalaranSekali.jumlah_panggilan += 1
        if MockPenalaranSekali.jumlah_panggilan == 1:
            self._kirim({"choices": [{
                "finish_reason": "length",
                "message": {"role": "assistant", "content": None,
                            "reasoning_content": "berpikir " * 30},
            }], "usage": {"completion_tokens": 600,
                          "completion_tokens_details": {"reasoning_tokens": 600}}})
        else:
            self._kirim({"choices": [{"finish_reason": "stop", "message": {
                "role": "assistant", "content": "Hujan berhenti. Karim membuka terpal."}}]})


class MockKosong(MockLLM):
    """content berupa string kosong, tanpa reasoning."""

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        self._kirim({"choices": [{"finish_reason": "stop",
                                  "message": {"role": "assistant", "content": "   "}}]})


def mulai_mock(handler=MockLLM):
    srv = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/v1"


class WriterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-writer-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "W", "--author", "A"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Awal\n\nHujan berhenti pukul delapan.\n", encoding="utf-8")
        self.cfg = self.tmp / "cfg"
        self._env = {k: _ENV.get(k) for k in
                     ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "NOVEL_CONFIG_DIR")}
        _ENV["NOVEL_CONFIG_DIR"] = str(self.cfg)
        for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
            _ENV.pop(k, None)

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                _ENV.pop(k, None)
            else:
                _ENV[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _tulis_env(self, base, kunci="dummy-key-123"):
        self.cfg.mkdir(parents=True, exist_ok=True)
        (self.cfg / "env").write_text(
            f"LLM_API_KEY={kunci}\nLLM_BASE_URL={base}\nLLM_MODEL=model-a\n",
            encoding="utf-8")

    def test_tanpa_kunci_gagal_dengan_pesan(self):
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "write", "1"])
        self.assertEqual(kode, 1)
        self.assertIn("LLM_API_KEY", galat)

    def test_dry_run_tanpa_panggilan_api(self):
        self._tulis_env("http://127.0.0.1:9/tidak-dipakai")
        kode, keluar, galat = novel.run(
            ["--dir", str(self.proyek), "write", "1", "--dry-run"])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertIn("Mode kering", keluar)
        self.assertFalse((self.proyek / "drafts" / "bab-01.md").exists())

    def test_menulis_draf_dari_konteks(self):
        srv, base = mulai_mock()
        try:
            self._tulis_env(base)
            kode, keluar, galat = novel.run(["--dir", str(self.proyek), "write", "1"])
            self.assertEqual(kode, 0, keluar + galat)
            draf = (self.proyek / "drafts" / "bab-01.md").read_text(encoding="utf-8")
            self.assertIn("OK-KONTEKS", draf)      # prompt memuat paket konteks
            self.assertTrue(draf.startswith("# Bab 1"))
            self.assertIn("Karim membuka terpal", draf)
        finally:
            srv.shutdown(); srv.server_close()

    def test_tidak_menimpa_chapters(self):
        srv, base = mulai_mock()
        try:
            self._tulis_env(base)
            asli = (self.proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8")
            novel.run(["--dir", str(self.proyek), "write", "1"])
            self.assertEqual(
                (self.proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8"), asli)
        finally:
            srv.shutdown(); srv.server_close()

    def test_daftar_model(self):
        srv, base = mulai_mock()
        try:
            self._tulis_env(base)
            model = writer.daftar_model(writer.konfigurasi(str(self.proyek)))
            self.assertEqual(model, ["model-a", "model-b"])
        finally:
            srv.shutdown(); srv.server_close()


class PenalaranTest(unittest.TestCase):
    """`content: null` dari model penalaran harus jadi galat jelas, bukan AttributeError."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-penalaran-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "W", "--author", "A"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Awal\n\nHujan berhenti pukul delapan.\n", encoding="utf-8")
        self.cfg = self.tmp / "cfg"
        self._env = {k: _ENV.get(k) for k in
                     ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "NOVEL_CONFIG_DIR")}
        _ENV["NOVEL_CONFIG_DIR"] = str(self.cfg)
        for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
            _ENV.pop(k, None)
        self.cfg.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                _ENV.pop(k, None)
            else:
                _ENV[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _env_untuk(self, base):
        (self.cfg / "env").write_text(
            f"LLM_API_KEY=dummy-key-123\nLLM_BASE_URL={base}\nLLM_MODEL=model-a\n",
            encoding="utf-8")

    def test_content_null_jadi_galat_jelas_bukan_attributeerror(self):
        srv, base = mulai_mock(MockPenalaran)
        try:
            self._env_untuk(base)
            kode, keluar, galat = novel.run(["--dir", str(self.proyek), "write", "1"])
            self.assertEqual(kode, 1, keluar)
            self.assertNotIn("Traceback", galat)
            self.assertNotIn("NoneType", galat)
            self.assertIn("finish_reason: length", galat)
            self.assertIn("penalaran", galat)
            self.assertIn("--maks-token", galat)
            self.assertFalse((self.proyek / "drafts" / "bab-01.md").exists())
        finally:
            srv.shutdown(); srv.server_close()

    def test_balasan_kosong_dicoba_lagi_lalu_berhasil(self):
        srv, base = mulai_mock(MockPenalaranSekali)
        try:
            self._env_untuk(base)
            kode, keluar, galat = novel.run(["--dir", str(self.proyek), "write", "1"])
            self.assertEqual(kode, 0, keluar + galat)
            self.assertEqual(MockPenalaranSekali.jumlah_panggilan, 2)
            self.assertIn("percobaan 1/3", keluar)
            self.assertTrue((self.proyek / "drafts" / "bab-01.md").exists())
        finally:
            srv.shutdown(); srv.server_close()

    def test_coba_satu_tidak_mengulang(self):
        srv, base = mulai_mock(MockPenalaran)
        try:
            self._env_untuk(base)
            MockPenalaran.jumlah_panggilan = 0
            kode, _, _ = novel.run(["--dir", str(self.proyek), "write", "1", "--coba", "1"])
            self.assertEqual(kode, 1)
            self.assertEqual(MockPenalaran.jumlah_panggilan, 1)
        finally:
            srv.shutdown(); srv.server_close()

    def test_content_kosong_jadi_galat_jelas(self):
        srv, base = mulai_mock(MockKosong)
        try:
            self._env_untuk(base)
            kode, _, galat = novel.run(["--dir", str(self.proyek), "write", "1"])
            self.assertEqual(kode, 1)
            self.assertNotIn("Traceback", galat)
            self.assertIn("tidak mengembalikan naskah", galat)
            self.assertFalse((self.proyek / "drafts" / "bab-01.md").exists())
        finally:
            srv.shutdown(); srv.server_close()

    def test_maks_token_mengganti_anggaran_bawaan(self):
        srv, base = mulai_mock(MockPenalaran)
        try:
            self._env_untuk(base)
            novel.run(["--dir", str(self.proyek), "write", "1", "--maks-token", "8000"])
            self.assertEqual(MockPenalaran.maks_terakhir, 8000)
        finally:
            srv.shutdown(); srv.server_close()

    def test_anggaran_bawaan_masih_dua_koma_dua_kali_target(self):
        srv, base = mulai_mock(MockPenalaran)
        try:
            self._env_untuk(base)
            novel.run(["--dir", str(self.proyek), "write", "1", "--target", "1000"])
            self.assertEqual(MockPenalaran.maks_terakhir, 2200)
        finally:
            srv.shutdown(); srv.server_close()

    def test_dry_run_menyebut_anggaran_token(self):
        srv, base = mulai_mock(MockPenalaran)
        try:
            self._env_untuk(base)
            kode, keluar, galat = novel.run(
                ["--dir", str(self.proyek), "write", "1", "--dry-run",
                 "--maks-token", "9000"])
            self.assertEqual(kode, 0, keluar + galat)
            self.assertIn("max_tokens 9000", keluar)
        finally:
            srv.shutdown(); srv.server_close()


class MockTolakModels(MockLLM):
    """403 untuk /models, 200 untuk chat: penyedia tanpa daftar model."""

    def do_GET(self):
        MockLLM.terakhir_ua = self.headers.get("User-Agent", "")
        self._kirim({"error": {"message": "models endpoint disabled"}}, 403)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        self._kirim({"choices": [{"message": {"content": "ok"}}]})


class MockTolakSemua(MockLLM):
    def do_GET(self):
        self._kirim({"error": {"message": "blocked by waf"}}, 403)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        self._kirim({"error": {"message": "blocked by waf"}}, 403)


class Mock401(MockLLM):
    def do_GET(self):
        self._kirim({"error": {"message": "invalid api key"}}, 401)


class KoneksiTest(unittest.TestCase):
    """Galat HTTP dari penyedia harus terbaca, bukan "HTTP Error 403" saja."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-koneksi-"))
        self._env = {k: _ENV.get(k) for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL")}
        for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
            _ENV.pop(k, None)

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                _ENV.pop(k, None)
            else:
                _ENV[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _konf(self, handler):
        srv = HTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        self.addCleanup(srv.server_close)
        return {"base": f"http://127.0.0.1:{srv.server_address[1]}/v1",
                "key": "kunci-uji-1234", "model": "model-a", "timeout": 10}

    def test_403_models_tapi_chat_berhasil(self):
        konf = self._konf(MockTolakModels)
        self.assertEqual(writer.daftar_model(konf), [])

    def test_403_semua_menyebut_status_isi_dan_uji_chat(self):
        konf = self._konf(MockTolakSemua)
        with self.assertRaises(RuntimeError) as ctx:
            writer.daftar_model(konf)
        pesan = str(ctx.exception)
        self.assertIn("HTTP 403", pesan)
        self.assertIn("blocked by waf", pesan)
        self.assertIn("uji chat juga gagal", pesan)
        self.assertIn("ditolak penyedia", pesan)

    def test_401_menyarankan_periksa_kunci(self):
        konf = self._konf(Mock401)
        with self.assertRaises(RuntimeError) as ctx:
            writer.daftar_model(konf)
        pesan = str(ctx.exception)
        self.assertIn("HTTP 401", pesan)
        self.assertIn("invalid api key", pesan)
        self.assertIn("periksa API key", pesan)

    def test_user_agent_dikirim(self):
        konf = self._konf(MockLLM)
        writer.daftar_model(konf)
        self.assertTrue((MockLLM.terakhir_ua or "").startswith("novel-co-writer"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
