import json
import sys
import threading
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
import retry  # noqa: E402
import writer  # noqa: E402


class GagalTransien(BaseHTTPRequestHandler):
    """Dua kali 503 lalu sukses (dengan usage)."""

    jumlah = 0
    kode_awal = 503
    badan_rusak = False

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        cls = type(self)
        cls.jumlah += 1
        if cls.badan_rusak:
            b = b"bukan json"
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if cls.jumlah <= 2:
            b = b'{"error": "sibuk"}'
            self.send_response(cls.kode_awal)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        b = json.dumps({"choices": [{"message": {"content": "Hujan berhenti."}}],
                        "usage": {"prompt_tokens": 5, "completion_tokens": 3,
                                  "total_tokens": 8}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


class Auth401(BaseHTTPRequestHandler):
    jumlah = 0

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        type(self).jumlah += 1
        b = b'{"error": {"message": "invalid api key"}}'
        self.send_response(401)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


def _serve(handler):
    srv = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d/v1" % srv.server_address[1]


class RetryPolicyTest(unittest.TestCase):
    """retry: bounded, exponential + jitter, only transient failures."""

    def test_delay_naik_dan_berjitter(self):
        self.assertLess(retry.delay_for(1, rng=lambda: 0.0), retry.delay_for(2, rng=lambda: 0.0))
        self.assertLessEqual(retry.delay_for(99, rng=lambda: 1.0), retry.MAX_DELAY)
        self.assertNotEqual(retry.delay_for(1, rng=lambda: 0.0),
                            retry.delay_for(1, rng=lambda: 1.0))

    def test_retryable_klasifikasi(self):
        self.assertTrue(retry.retryable(urllib.error.HTTPError("u", 429, "x", {}, None)))
        self.assertTrue(retry.retryable(urllib.error.HTTPError("u", 503, "x", {}, None)))
        self.assertFalse(retry.retryable(urllib.error.HTTPError("u", 401, "x", {}, None)))
        self.assertFalse(retry.retryable(urllib.error.HTTPError("u", 400, "x", {}, None)))
        self.assertTrue(retry.retryable(TimeoutError("t")))
        self.assertTrue(retry.retryable(ConnectionResetError()))
        self.assertFalse(retry.retryable(ValueError("bukan transien")))

    def test_batas_percobaan_dan_jeda(self):
        calls = []

        def gagal():
            calls.append(1)
            raise ConnectionResetError("putus")

        with self.assertRaises(ConnectionResetError):
            retry.call(gagal, attempts=4, sleep=lambda s: None)
        self.assertEqual(len(calls), 4)

    def test_tidak_mengulang_kegagalan_permanen(self):
        calls = []

        def permanen():
            calls.append(1)
            raise urllib.error.HTTPError("u", 401, "x", {}, None)

        with self.assertRaises(urllib.error.HTTPError):
            retry.call(permanen, attempts=3, sleep=lambda s: None)
        self.assertEqual(len(calls), 1)

    def test_pembatalan_tidak_diulang(self):
        calls = []

        def batal():
            calls.append(1)
            raise KeyboardInterrupt()

        with self.assertRaises(KeyboardInterrupt):
            retry.call(batal, attempts=3, sleep=lambda s: None)
        self.assertEqual(len(calls), 1)

    def test_sukses_percobaan_pertama_tanpa_jeda(self):
        jeda = []
        self.assertEqual(retry.call(lambda: "ok", attempts=3, sleep=jeda.append), "ok")
        self.assertEqual(jeda, [])


class RetryProviderTest(unittest.TestCase):
    """writer.complete/complete_safe: 503 dipulihkan, 401 langsung gagal."""

    def setUp(self):
        GagalTransien.jumlah = 0
        GagalTransien.kode_awal = 503
        GagalTransien.badan_rusak = False
        Auth401.jumlah = 0
        self._sleep = retry.time.sleep
        retry.time.sleep = lambda s: None

    def tearDown(self):
        retry.time.sleep = self._sleep

    def _konf(self, base):
        return {"key": "kunci-uji", "base": base, "model": "model-a", "timeout": 5}

    def test_503_dicoba_lagi_lalu_sukses(self):
        srv, base = _serve(GagalTransien)
        try:
            hasil = writer.complete({"model": "m", "messages": []}, self._konf(base))
            self.assertEqual(hasil, "Hujan berhenti.")
            self.assertEqual(GagalTransien.jumlah, 3)
        finally:
            srv.shutdown(); srv.server_close()

    def test_429_dicoba_lagi(self):
        GagalTransien.kode_awal = 429
        srv, base = _serve(GagalTransien)
        try:
            self.assertEqual(writer.complete_safe({"messages": []}, self._konf(base)),
                             "Hujan berhenti.")
            self.assertEqual(GagalTransien.jumlah, 3)
        finally:
            srv.shutdown(); srv.server_close()

    def test_500_dicoba_lagi(self):
        GagalTransien.kode_awal = 500
        srv, base = _serve(GagalTransien)
        try:
            self.assertEqual(writer.complete_safe({"messages": []}, self._konf(base)),
                             "Hujan berhenti.")
        finally:
            srv.shutdown(); srv.server_close()

    def test_401_tidak_dicoba_lagi(self):
        srv, base = _serve(Auth401)
        try:
            with self.assertRaises(RuntimeError):
                writer.complete({"model": "m", "messages": []}, self._konf(base))
            self.assertEqual(Auth401.jumlah, 1)
        finally:
            srv.shutdown(); srv.server_close()

    def test_balasan_rusak_dicoba_lagi(self):
        GagalTransien.badan_rusak = True
        GagalTransien.jumlah = 0
        srv, base = _serve(GagalTransien)
        try:
            with self.assertRaises(RuntimeError):
                writer.complete_safe({"messages": []}, self._konf(base))
            self.assertEqual(GagalTransien.jumlah, retry.MAX_ATTEMPTS)
        finally:
            srv.shutdown(); srv.server_close()

    def test_usage_dikembalikan_dari_chat_with_usage(self):
        GagalTransien.jumlah = 2
        srv, base = _serve(GagalTransien)
        try:
            isi, usage = writer.chat_with_usage({"messages": []}, self._konf(base))
            self.assertEqual(isi, "Hujan berhenti.")
            self.assertEqual(usage["label"], "actual")
            self.assertEqual(usage["total_tokens"], 8)
        finally:
            srv.shutdown(); srv.server_close()


class DuplikatRevisiTest(unittest.TestCase):
    """A revision cannot be applied twice (A-004: no duplicate manuscript mutation)."""

    def test_approve_dua_kali_ditolak(self):
        import shutil
        import tempfile
        import novel
        import revision

        tmp = Path(tempfile.mkdtemp(prefix="ncw-dup-"))
        try:
            proyek = tmp / "buku"
            assert novel.run(["init", str(proyek), "--title", "D",
                              "--author", "A"])[0] == 0
            (proyek / "chapters" / "bab-01.md").write_text(
                "# Bab 1 — Awal\n\nHujan turun.\n", encoding="utf-8")
            rec = {"schema": revision.SCHEMA, "id": "r-uji", "chapter": "bab-01",
                   "state": "drafted", "created": "x", "updated": "x",
                   "instruction": "", "model": "m",
                   "base_hash": revision.hash_text("# Bab 1 — Awal\n\nHujan turun.\n"),
                   "draft_hash": "", "source": "llm", "history": [],
                   "critique": [], "snapshot": "", "error": ""}
            teks = "# Bab 1 — Awal\n\nHujan deras turun.\n"
            rec["draft_hash"] = revision.hash_text(teks)
            revision._save(proyek, rec, teks)
            revision.approve(proyek, rec)
            with self.assertRaises(RuntimeError):
                revision.approve(proyek, rec)
            self.assertEqual(revision.load(proyek, "r-uji")["state"], "applied")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
