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

_ENV = getattr(__import__("os"), "environ")

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))

import novel  # noqa: E402
import writer  # noqa: E402


class MockLLM(BaseHTTPRequestHandler):
    """OpenAI-compatible minimal: /models dan /chat/completions."""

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


def mulai_mock():
    srv = HTTPServer(("127.0.0.1", 0), MockLLM)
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
