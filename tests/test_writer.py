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

class MockAlir(MockLLM):
    """Balasan SSE OpenAI-compatible untuk uji stream_chat."""

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        potongan = ["Pagi ", "itu ", "hujan."]
        badan = "".join(
            "data: " + json.dumps({"choices": [{"delta": {"content": p}}]}) + "\n\n"
            for p in potongan)
        badan += "data: [DONE]\n\n"
        b = badan.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

class Mock401Stream(MockLLM):
    """POST ditolak 401, untuk uji stream_chat."""

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        self._kirim({"error": {"message": "invalid api key rahasia-123"}}, 401)


class StreamChatTest(unittest.TestCase):
    """webui memakai stream_chat untuk SSE; potongan harus berurutan dan utuh."""

    def test_potongan_berurutan(self):
        srv, base = mulai_mock(MockAlir)
        try:
            konf = {"key": "dummy-key-123", "base": base, "model": "model-a",
                    "timeout": 5}
            chat = [{"role": "user", "content": "Halo"}]
            hasil = list(writer.stream_chat(chat, konf))
            self.assertEqual(hasil, ["Pagi ", "itu ", "hujan."])
            self.assertEqual("".join(hasil), "Pagi itu hujan.")
        finally:
            srv.shutdown(); srv.server_close()

    def test_galat_http_menyembunyikan_kunci(self):
        srv, base = mulai_mock(Mock401Stream)
        try:
            konf = {"key": "rahasia-123", "base": base, "model": "model-a",
                    "timeout": 5}
            with self.assertRaises(RuntimeError) as cukup:
                list(writer.stream_chat([{"role": "user", "content": "x"}], konf))
            self.assertNotIn("rahasia-123", str(cukup.exception))
            self.assertIn("401", str(cukup.exception))
        finally:
            srv.shutdown(); srv.server_close()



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


class PrioritasKonfigurasiTest(unittest.TestCase):
    """Tugas 3: prioritas env > pengguna > proyek > default, tanpa cwd .env."""

    KUNCI = ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "LLM_TIMEOUT", "NOVEL_CONFIG_DIR")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-prio-"))
        self.user = self.tmp / "cfg"
        self.proj = self.tmp / "proj"
        self.cwd = self.tmp / "cwd"
        for d in (self.user, self.proj, self.cwd):
            d.mkdir(parents=True, exist_ok=True)
        self._lama = {k: _ENV.get(k) for k in self.KUNCI}
        for k in self.KUNCI:
            _ENV.pop(k, None)
        _ENV["NOVEL_CONFIG_DIR"] = str(self.user)
        self._cwd_lama = os.getcwd()
        os.chdir(self.cwd)

    def tearDown(self):
        os.chdir(self._cwd_lama)
        for k, v in self._lama.items():
            if v is None:
                _ENV.pop(k, None)
            else:
                _ENV[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _tulis(self, path, isi):
        Path(path).write_text(isi, encoding="utf-8")

    def _konf(self, akar=None, **kw):
        return writer.konfigurasi(str(akar) if akar else None, **kw)

    # A. Single source -----------------------------------------------------
    def test_a_hanya_env(self):
        _ENV["LLM_API_KEY"] = "ENV_K"
        _ENV["LLM_BASE_URL"] = "https://env/v1"
        _ENV["LLM_MODEL"] = "env-m"
        k = self._konf()
        self.assertEqual((k["key"], k["base"], k["model"]), ("ENV_K", "https://env/v1", "env-m"))

    def test_a_hanya_pengguna(self):
        self._tulis(self.user / "env",
                    "LLM_API_KEY=USER_K\nLLM_BASE_URL=https://user/v1\nLLM_MODEL=user-m\n")
        k = self._konf()
        self.assertEqual((k["key"], k["base"], k["model"]), ("USER_K", "https://user/v1", "user-m"))

    def test_a_hanya_proyek(self):
        self._tulis(self.proj / ".env",
                    "LLM_API_KEY=PROJ_K\nLLM_BASE_URL=https://proj/v1\nLLM_MODEL=proj-m\n")
        k = self._konf(self.proj)
        self.assertEqual((k["key"], k["base"], k["model"]), ("PROJ_K", "https://proj/v1", "proj-m"))

    def test_a_tanpa_konfigurasi_pakai_default(self):
        k = self._konf()
        self.assertEqual(k["key"], "")
        self.assertEqual(k["base"], writer.BASE_BAWAAN)
        self.assertEqual(k["model"], writer.MODEL_BAWAAN)
        self.assertEqual(k["timeout"], writer.TIMEOUT_BAWAAN)

    # B. Priority conflict -------------------------------------------------
    def test_b_tiga_sumber_env_menang(self):
        self._tulis(self.user / "env",
                    "LLM_API_KEY=USER_K\nLLM_BASE_URL=https://user/v1\nLLM_MODEL=user-m\n")
        self._tulis(self.proj / ".env",
                    "LLM_API_KEY=PROJ_K\nLLM_BASE_URL=https://proj/v1\nLLM_MODEL=proj-m\n")
        _ENV["LLM_API_KEY"] = "ENV_K"
        _ENV["LLM_BASE_URL"] = "https://env/v1"
        _ENV["LLM_MODEL"] = "env-m"
        k = self._konf(self.proj)
        self.assertEqual((k["key"], k["base"], k["model"]), ("ENV_K", "https://env/v1", "env-m"))

    def test_b_pengguna_menang_atas_proyek_tanpa_env(self):
        self._tulis(self.user / "env",
                    "LLM_API_KEY=USER_K\nLLM_BASE_URL=https://user/v1\nLLM_MODEL=user-m\n")
        self._tulis(self.proj / ".env",
                    "LLM_API_KEY=PROJ_K\nLLM_BASE_URL=https://proj/v1\nLLM_MODEL=proj-m\n")
        k = self._konf(self.proj)
        self.assertEqual((k["key"], k["base"], k["model"]), ("USER_K", "https://user/v1", "user-m"))

    def test_b_env_kosong_tidak_menimpa_pengguna(self):
        # env var diset tapi kosong -> dianggap tak disetel, lanjut ke pengguna.
        self._tulis(self.user / "env", "LLM_API_KEY=USER_K\nLLM_MODEL=user-m\n")
        _ENV["LLM_API_KEY"] = ""
        _ENV["LLM_MODEL"] = ""
        k = self._konf()
        self.assertEqual((k["key"], k["model"]), ("USER_K", "user-m"))

    # C. Working-directory .env TIDAK berpengaruh --------------------------
    def test_c_cwd_env_diabaikan(self):
        self._tulis(self.cwd / ".env",
                    "LLM_API_KEY=CWD_K\nLLM_BASE_URL=https://cwd/v1\nLLM_MODEL=cwd-m\n")
        # tanpa sumber lain -> default, CWD_K tidak dipakai
        k = self._konf()
        self.assertEqual(k["key"], "")
        self.assertEqual(k["model"], writer.MODEL_BAWAAN)
        # bila proyek punya .env, ia yang menang (bukan cwd)
        self._tulis(self.proj / ".env", "LLM_API_KEY=PROJ_K\nLLM_MODEL=proj-m\n")
        k2 = self._konf(self.proj)
        self.assertEqual((k2["key"], k2["model"]), ("PROJ_K", "proj-m"))

    # D. Context -----------------------------------------------------------
    def test_d_sertakan_proyek_false_hanya_server(self):
        # CLI (default) membaca .env proyek; Web UI (sertakan_proyek=False) tidak.
        self._tulis(self.user / "env", "LLM_API_KEY=USER_K\nLLM_MODEL=user-m\n")
        self._tulis(self.proj / ".env", "LLM_API_KEY=PROJ_K\nLLM_MODEL=proj-m\n")
        server = writer.konfigurasi(str(self.proj), sertakan_proyek=False)
        self.assertEqual((server["key"], server["model"]), ("USER_K", "user-m"))
        cli = writer.konfigurasi(str(self.proj))
        self.assertEqual((cli["key"], cli["model"]), ("USER_K", "user-m"))  # pengguna tetap menang
        # tanpa konfig pengguna, CLI pakai proyek sedangkan server tidak (default).
        (self.user / "env").unlink()
        cli2 = writer.konfigurasi(str(self.proj))
        server2 = writer.konfigurasi(str(self.proj), sertakan_proyek=False)
        self.assertEqual(cli2["key"], "PROJ_K")
        self.assertEqual(server2["key"], "")

    # E/C. Empty & invalid -------------------------------------------------
    def test_c_timeout_invalid_kembali_ke_default(self):
        for bad in ("abc", "-5", "0", "1.5", ""):
            _ENV["LLM_TIMEOUT"] = bad
            self.assertEqual(writer.konfigurasi()["timeout"], writer.TIMEOUT_BAWAAN, bad)
        _ENV["LLM_TIMEOUT"] = "42"
        self.assertEqual(writer.konfigurasi()["timeout"], 42)

    def test_c_file_env_rusak_tidak_crash(self):
        self._tulis(self.user / "env", "ini bukan format\n=tidak ada kunci\n# komentar\n")
        k = self._konf()  # tidak boleh melempar
        self.assertEqual(k["key"], "")
        self.assertEqual(k["base"], writer.BASE_BAWAAN)


class RedaksiKunciTest(unittest.TestCase):
    """T5-2: API key tidak bocor di jalur error CLI/job/provider/URLError (key dummy)."""

    KEY = "sk-DUMMY-rahasia-echo-123456"

    def _server_echo(self, kode=401, body_extra=""):
        KEY = self.KEY

        class Echo(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):   # /models -> provider menggemakan key di body error
                self._send(kode, {"error": {"message": f"invalid api key '{KEY}'{body_extra}"}})

            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                self.rfile.read(n)
                self._send(kode, {"error": {"message": f"bad key: {KEY}{body_extra}"}})

        srv = HTTPServer(("127.0.0.1", 0), Echo)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return f"http://127.0.0.1:{srv.server_address[1]}/v1"

    def _konf(self, base):
        return {"key": self.KEY, "base": base, "model": "m", "timeout": 10}

    def test_sensor_tidak_merusak_pesan_normal(self):
        konf = {"key": self.KEY}
        self.assertEqual(writer._sensor("pesan biasa tanpa kunci", konf),
                         "pesan biasa tanpa kunci")

    def test_daftar_model_body_provider_diredaksi(self):
        konf = self._konf(self._server_echo(401))
        with self.assertRaises(RuntimeError) as ctx:
            writer.daftar_model(konf)
        pesan = str(ctx.exception)
        self.assertNotIn(self.KEY, pesan)
        self.assertIn("***", pesan)
        self.assertIn("HTTP 401", pesan)     # info diagnostik dipertahankan

    def test_panggil_body_provider_diredaksi(self):
        konf = self._konf(self._server_echo(401))
        with self.assertRaises(SystemExit) as ctx:
            writer.panggil({"model": "m", "messages": [{"role": "user", "content": "x"}]}, konf)
        pesan = str(ctx.exception)
        self.assertNotIn(self.KEY, pesan)
        self.assertIn("***", pesan)
        self.assertIn("LLM menolak permintaan", pesan)

    def test_urlerror_diredaksi(self):
        # Base URL yang tidak bisa dihubungi; masukkan key ke reason via port invalid host.
        konf = {"key": self.KEY, "base": "http://127.0.0.1:1/v1", "model": "m", "timeout": 2}
        with self.assertRaises((SystemExit, RuntimeError)) as ctx:
            writer.panggil({"model": "m", "messages": [{"role": "user", "content": "x"}]}, konf)
        # Tidak ada key di pesan (base URL tidak memuat key, tapi pastikan tidak bocor).
        self.assertNotIn(self.KEY, str(ctx.exception))

    def test_cli_write_tidak_bocorkan_key(self):
        # End-to-end via novel.run (jalur CLI/subprocess yang dipakai job).
        tmp = Path(tempfile.mkdtemp(prefix="ncw-redaksi-"))
        proyek = tmp / "buku"
        cfg = tmp / "cfg"
        try:
            assert novel.run(["init", str(proyek), "--title", "R", "--author", "A"])[0] == 0
            (proyek / "chapters" / "bab-01.md").write_text(
                "# Bab 1 — Awal\n\nHujan berhenti.\n", encoding="utf-8")
            cfg.mkdir(parents=True, exist_ok=True)
            base = self._server_echo(401)
            (cfg / "env").write_text(
                f"LLM_API_KEY={self.KEY}\nLLM_BASE_URL={base}\nLLM_MODEL=model-a\n",
                encoding="utf-8")
            lama = _ENV.get("NOVEL_CONFIG_DIR")
            _ENV["NOVEL_CONFIG_DIR"] = str(cfg)
            for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
                _ENV.pop(k, None)
            try:
                kode, keluar, galat = novel.run(["--dir", str(proyek), "write", "1"])
            finally:
                if lama is None:
                    _ENV.pop("NOVEL_CONFIG_DIR", None)
                else:
                    _ENV["NOVEL_CONFIG_DIR"] = lama
            self.assertNotEqual(kode, 0)                 # provider menolak
            gabung = keluar + galat
            self.assertNotIn(self.KEY, gabung)           # key TIDAK bocor ke output CLI/job
            self.assertIn("***", gabung)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
