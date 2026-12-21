import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
import novel  # noqa: E402
import usage  # noqa: E402
import writer  # noqa: E402


class UsageMock(BaseHTTPRequestHandler):
    """Satu balasan sukses dengan usage, atau 500 tanpa usage."""

    kode = 200
    kirim_usage = True

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        cls = type(self)
        if cls.kode != 200:
            b = b'{"error": {"message": "rusak kunci rahasia-xyz"}}'
            self.send_response(cls.kode)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        isi = {"choices": [{"message": {"content": "Hujan berhenti."}}]}
        if cls.kirim_usage:
            isi["usage"] = {"prompt_tokens": 100, "completion_tokens": 40,
                            "total_tokens": 140}
        b = json.dumps(isi).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


def _serve(handler):
    srv = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d/v1" % srv.server_address[1]


class UsageLedgerTest(unittest.TestCase):
    """usage: akuntansi, metadata hilang, galat penyedia, redaksi data sensitif."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-usage-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "U",
                          "--author", "A"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Awal\n\nHujan berhenti.\n", encoding="utf-8")
        UsageMock.kode = 200
        UsageMock.kirim_usage = True

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_kosong_tanpa_file(self):
        self.assertEqual(usage.entries(self.proyek), [])
        s = usage.summary(self.proyek)
        self.assertEqual(s["calls"], 0)
        self.assertEqual(s["cost_usd"], 0.0)

    def test_record_dengan_usage_aktual(self):
        usage.record(self.proyek, "continuity", "gpt-4.1-mini",
                     usage={"prompt_tokens": 1000, "completion_tokens": 200,
                            "total_tokens": 1200})
        s = usage.summary(self.proyek)
        self.assertEqual(s["calls"], 1)
        self.assertEqual(s["actual_usage_calls"], 1)
        self.assertEqual(s["tokens"]["input"], 1000)
        self.assertGreater(s["cost_usd"], 0)
        self.assertEqual(s["unknown_cost_calls"], 0)

    def test_tanpa_usage_metadata_ditandai(self):
        usage.record(self.proyek, "continuity", "gpt-4.1-mini",
                     estimated={"input": 500, "output": 100})
        s = usage.summary(self.proyek)
        self.assertEqual(s["actual_usage_calls"], 0)
        self.assertEqual(s["tokens"]["input"], 500)
        row = usage.entries(self.proyek)[0]
        self.assertIsNone(row["usage"])
        self.assertEqual(row["estimated"]["input"], 500)

    def test_harga_tak_dikenal_marked_unknown(self):
        row = usage.record(self.proyek, "write", "model-lokal-xyz",
                           usage={"prompt_tokens": 10, "completion_tokens": 5})
        self.assertIsNone(row["cost_usd"])
        self.assertEqual(row["cost_source"], "unknown")
        self.assertEqual(usage.summary(self.proyek)["unknown_cost_calls"], 1)

    def test_galat_penyedia_dicatat_dan_diredaksi(self):
        usage.record(self.proyek, "continuity", "gpt-4.1-mini", ok=False,
                     error="HTTP 401 invalid key rahasia-xyz",
                     secret="rahasia-xyz")
        row = usage.entries(self.proyek)[0]
        self.assertFalse(row["ok"])
        self.assertNotIn("rahasia-xyz", json.dumps(row))
        self.assertIn("***", row["error"])
        self.assertEqual(usage.summary(self.proyek)["errors"], 1)

    def test_teks_naskah_dan_prompt_tidak_disimpan(self):
        usage.record(self.proyek, "continuity", "gpt-4.1-mini",
                     usage={"prompt_tokens": 1, "completion_tokens": 1})
        isi = usage.path_of(self.proyek).read_text(encoding="utf-8")
        self.assertNotIn("Hujan berhenti", isi)
        self.assertNotIn("prompt", isi.lower().replace("prompt_tokens", ""))

    def test_record_lewat_continuity_check(self):
        srv, base = _serve(UsageMock)
        try:
            os.environ["LLM_API_KEY"] = "kunci-uji-1234"
            os.environ["LLM_BASE_URL"] = base
            os.environ["LLM_MODEL"] = "gpt-4.1-mini"
            try:
                writer.continuity_check(self.proyek, "bab-01")
            finally:
                for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
                    os.environ.pop(k, None)
            rows = usage.entries(self.proyek)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["kind"], "continuity")
            self.assertEqual(rows[0]["usage"]["total_tokens"], 140)
        finally:
            srv.shutdown(); srv.server_close()

    def test_cli_usage_json(self):
        usage.record(self.proyek, "write", "gpt-4.1-mini",
                     usage={"prompt_tokens": 5, "completion_tokens": 5})
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "usage", "--json"])
        self.assertEqual(kode, 0, keluar + galat)
        data = json.loads(keluar)
        self.assertEqual(data["calls"], 1)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "usage"])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertIn("1", keluar)


if __name__ == "__main__":
    unittest.main()
