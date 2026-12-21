import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
import novel  # noqa: E402
import revision  # noqa: E402

ASLI = "# Bab 1 — Hujan\n\nHujan turun tipis sepanjang pagi. Arum menutup warung.\n"
DRAF = "# Bab 1 — Hujan\n\nHujan turun deras pagi itu. Arum menutup warung lalu pulang.\n"


class MockDraft(BaseHTTPRequestHandler):
    """Provider tiruan: mengembalikan teks draf utuh."""

    terakhir = {}
    balasan = DRAF

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        MockDraft.terakhir = json.loads(self.rfile.read(n) or b"{}")
        isi = {"choices": [{"message": {"content": MockDraft.balasan}}]}
        b = json.dumps(isi).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


class MockDraftGagal(MockDraft):
    """Provider membalas 500: draf gagal, naskah tidak berubah."""

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        self.send_response(500)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")


class SiklusRevisiTest(unittest.TestCase):
    """novel revision: draf terpisah, banding, setujui, tolak, hash basi."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-rev-"))
        self._cfg_lama = os.environ.get("NOVEL_CONFIG_DIR")
        os.environ["NOVEL_CONFIG_DIR"] = str(self.tmp / "cfg")
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "Revisi",
                          "--author", "Uji"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(ASLI, encoding="utf-8")
        self._servers = []

    def _serve(self, handler):
        srv = HTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self._servers.append(srv)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return "http://127.0.0.1:%d/v1" % srv.server_address[1]

    def tearDown(self):
        if self._cfg_lama is None:
            os.environ.pop("NOVEL_CONFIG_DIR", None)
        else:
            os.environ["NOVEL_CONFIG_DIR"] = self._cfg_lama
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _env(self, handler=MockDraft):
        base = self._serve(handler)
        return mock.patch.dict(os.environ, {"LLM_API_KEY": "uji-kunci",
                                             "LLM_BASE_URL": base,
                                             "LLM_MODEL": "model-a"})

    def _draft(self, handler=MockDraft):
        with self._env(handler):
            kode, keluar, galat = novel.run(["--dir", str(self.proyek), "revision",
                                             "draft", "--bab", "1",
                                             "--instruction", "rapatkan"])
        self.assertEqual(kode, 0, keluar + galat)
        recs = revision.list_records(self.proyek)
        return recs[-1]

    def test_draf_terpisah_dan_naskah_tidak_tersentuh(self):
        rec = self._draft()
        self.assertEqual(rec["state"], "drafted")
        self.assertEqual((self.proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8"), ASLI)
        self.assertEqual(revision.text_of(self.proyek, rec["id"]), DRAF)
        self.assertEqual(rec["model"], "model-a")
        self.assertEqual(rec["base_hash"], revision.hash_text(ASLI))
        self.assertTrue(rec["history"])
        self.assertTrue((self.proyek / "revisions" / "proposals" / (rec["id"] + ".json")).is_file())

    def test_banding_menampilkan_perubahan(self):
        rec = self._draft()
        lines = revision.diff_lines(ASLI, revision.text_of(self.proyek, rec["id"]))
        self.assertTrue(any(l.startswith("+") for l in lines))
        self.assertTrue(any(l.startswith("-") for l in lines))
        stats = revision.diff_stats(ASLI, revision.text_of(self.proyek, rec["id"]))
        self.assertGreater(stats["added"], 0)

    def test_setujui_menerapkan_setelah_snapshot(self):
        rec = self._draft()
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "revision",
                                         "approve", rec["id"]])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertEqual((self.proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8"), DRAF)
        baru = revision.load(self.proyek, rec["id"])
        self.assertEqual(baru["state"], "applied")
        self.assertIn("sebelum-revisi", baru["snapshot"])
        self.assertTrue((self.proyek / "revisions" / baru["snapshot"]).is_dir())

    def test_tolak_menyimpan_jejak(self):
        rec = self._draft()
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "revision",
                                         "reject", rec["id"]])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertEqual(revision.load(self.proyek, rec["id"])["state"], "rejected")
        self.assertTrue((self.proyek / "revisions" / "proposals" / (rec["id"] + ".md")).is_file())
        self.assertEqual((self.proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8"), ASLI)

    def test_draf_gagal_tidak_menyentuh_naskah(self):
        with self._env(MockDraftGagal):
            kode, keluar, galat = novel.run(["--dir", str(self.proyek), "revision",
                                             "draft", "--bab", "1"])
        self.assertEqual(kode, 1)
        recs = revision.list_records(self.proyek)
        self.assertEqual(recs[-1]["state"], "failed")
        self.assertTrue(recs[-1]["error"])
        self.assertEqual((self.proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8"), ASLI)

    def test_setujui_ditolak_bila_bab_berubah(self):
        rec = self._draft()
        (self.proyek / "chapters" / "bab-01.md").write_text(
            ASLI + "\nSatu kalimat tambahan.\n", encoding="utf-8")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "revision",
                                         "approve", rec["id"]])
        self.assertEqual(kode, 1)
        self.assertIn("changed", (keluar + galat).lower())
        self.assertEqual(revision.load(self.proyek, rec["id"])["state"], "rejected")
        self.assertIn("Satu kalimat tambahan", (self.proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8"))

    def test_kritik_tercatat_pada_draf(self):
        rec = self._draft()
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "revision",
                                         "critique", rec["id"]])
        self.assertEqual(kode, 0, keluar + galat)
        baru = revision.load(self.proyek, rec["id"])
        self.assertEqual(baru["state"], "critiqued")
        self.assertIsInstance(baru["critique"], list)

    def test_daftar_dan_id_tidak_dikenal(self):
        rec = self._draft()
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "revision", "list"])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertIn(rec["id"], keluar)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "revision",
                                         "show", "r-tidak-ada"])
        self.assertNotEqual(kode, 0)


if __name__ == "__main__":
    unittest.main()
