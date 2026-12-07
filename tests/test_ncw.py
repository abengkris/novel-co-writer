#!/usr/bin/env python3
"""Tes untuk tata letak `.ncw/`: resolusi jalur, init, migrasi, workspace, secrets.

Jalankan dari akar repo:  python3 tests/test_ncw.py
Hanya standard library, sama seperti tes lain.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import novel  # noqa: E402
import project_paths  # noqa: E402
import writer  # noqa: E402


class ResolvePathsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-paths-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_mode_legacy_bila_tanpa_ncw(self):
        (self.tmp / "novel.json").write_text("{}", encoding="utf-8")
        jalur = project_paths.resolve_paths(self.tmp)
        self.assertEqual(jalur.mode, "legacy")
        self.assertTrue(jalur.is_legacy)
        self.assertFalse(jalur.has_ncw)
        self.assertEqual(jalur.project_file, self.tmp / "novel.json")
        self.assertEqual(jalur.codex_file, self.tmp / "novel.json")
        self.assertEqual(jalur.publishing_file, self.tmp / "publishing.json")
        self.assertEqual(jalur.history_dir, self.tmp / ".novel_history")

    def test_mode_ncw_bila_direktori_ada(self):
        project_paths.init_ncw(self.tmp)
        jalur = project_paths.resolve_paths(self.tmp)
        self.assertEqual(jalur.mode, "ncw")
        self.assertTrue(jalur.has_ncw)
        self.assertEqual(jalur.project_file, self.tmp / ".ncw" / "project.json")
        self.assertEqual(jalur.codex_file, self.tmp / ".ncw" / "codex.json")
        self.assertEqual(jalur.publishing_file, self.tmp / ".ncw" / "publishing.json")
        self.assertEqual(jalur.workspace_file, self.tmp / ".ncw" / "workspace.json")
        self.assertEqual(jalur.history_dir, self.tmp / ".ncw" / "history")
        self.assertEqual(jalur.secrets_file, self.tmp / ".ncw" / "secrets.env")

    def test_ncw_menang_bila_keduanya_ada(self):
        (self.tmp / "novel.json").write_text("{}", encoding="utf-8")
        project_paths.init_ncw(self.tmp)
        self.assertEqual(project_paths.resolve_paths(self.tmp).mode, "ncw")

    def test_ensure_gitignore_idempoten_dan_pertahankan_baris_lain(self):
        ncw = self.tmp / ".ncw"
        ncw.mkdir()
        (ncw / ".gitignore").write_text("punya-saya\n", encoding="utf-8")
        project_paths.ensure_ncw_gitignore(ncw)
        project_paths.ensure_ncw_gitignore(ncw)
        isi = (ncw / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("punya-saya", isi)
        for baris in ("workspace.json", "history/", "secrets.env"):
            self.assertEqual(isi.count(baris), 1)


class InitNcwTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-init2-"))
        self.proyek = self.tmp / "buku"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_init_membuat_ncw_dan_gitignore(self):
        kode, keluar, galat = novel.run(
            ["init", str(self.proyek), "--title", "Judul", "--author", "Nama"])
        self.assertEqual(kode, 0, galat)
        ncw = self.proyek / ".ncw"
        self.assertTrue(ncw.is_dir())
        for nama in ("project.json", "codex.json", "publishing.json", "workspace.json"):
            self.assertTrue((ncw / nama).is_file(), nama)
        self.assertTrue((ncw / "history").is_dir())
        self.assertFalse((self.proyek / "novel.json").exists())
        cfg = json.loads((ncw / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["title"], "Judul")
        self.assertNotIn("codex", cfg, "codex harus di berkas terpisah")
        self.assertEqual(json.loads((ncw / "codex.json").read_text(encoding="utf-8")), [])
        ignore = (ncw / ".gitignore").read_text(encoding="utf-8").splitlines()
        for baris in ("workspace.json", "history/", "secrets.env"):
            self.assertIn(baris, ignore)
        # `novel.muat` membaca mode `.ncw/` seolah-olah novel.json lama.
        muat = novel.muat(str(self.proyek))
        self.assertEqual(muat["title"], "Judul")


class MigrateNcwTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-migrate-"))
        self.proyek = self.tmp / "buku"
        self.proyek.mkdir()
        (self.proyek / "chapters").mkdir()
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1\n\nIsi asli.\n", encoding="utf-8")
        meta = {
            "title": "Lama", "author": "A", "language": "id",
            "daily_word_target": 700, "crutch_words": ["sangat"],
            "voice_guide": "Pendek.",
            "codex": [{"id": "arum", "name": "Arum", "type": "character"}],
        }
        (self.proyek / "novel.json").write_text(
            json.dumps(meta, indent=2), encoding="utf-8")
        (self.proyek / "publishing.json").write_text(
            json.dumps({"trim": {"width_cm": 14.0}}), encoding="utf-8")
        hist = self.proyek / ".novel_history" / "refactor" / "x"
        hist.mkdir(parents=True)
        (hist / "bab-01.md").write_text("lama", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_dry_run_tidak_menulis(self):
        kode, keluar, _ = novel.run(["migrate-ncw", str(self.proyek), "--dry-run"])
        self.assertEqual(kode, 0)
        self.assertTrue((self.proyek / "novel.json").exists())
        self.assertFalse((self.proyek / ".ncw").exists())

    def test_migrasi_memindahkan_data_tanpa_kehilangan(self):
        sebelum = (self.proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8")
        kode, _, galat = novel.run(["migrate-ncw", str(self.proyek)])
        self.assertEqual(kode, 0, galat)

        ncw = self.proyek / ".ncw"
        self.assertTrue(ncw.is_dir())
        self.assertFalse((self.proyek / "novel.json").exists())
        self.assertFalse((self.proyek / "publishing.json").exists())
        self.assertFalse((self.proyek / ".novel_history").exists())

        meta = json.loads((ncw / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["title"], "Lama")
        self.assertEqual(meta["daily_word_target"], 700)
        self.assertEqual(meta["crutch_words"], ["sangat"])
        self.assertNotIn("codex", meta)
        self.assertEqual(json.loads((ncw / "codex.json").read_text(encoding="utf-8")),
                         [{"id": "arum", "name": "Arum", "type": "character"}])
        self.assertEqual(
            json.loads((ncw / "publishing.json").read_text(encoding="utf-8")),
            {"trim": {"width_cm": 14.0}})
        self.assertTrue((ncw / "history" / "refactor" / "x" / "bab-01.md").is_file())
        self.assertEqual(
            (self.proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8"),
            sebelum)
        # Mode aktif kini `.ncw/` dan muat tetap melihat judul + codex.
        self.assertEqual(project_paths.resolve_paths(self.proyek).mode, "ncw")
        muat = novel.muat(str(self.proyek))
        self.assertEqual(muat["title"], "Lama")
        self.assertEqual(muat["codex"], [{"id": "arum", "name": "Arum",
                                          "type": "character"}])

    def test_menolak_proyek_yang_sudah_ncw(self):
        novel.run(["migrate-ncw", str(self.proyek)])
        kode, _, galat = novel.run(["migrate-ncw", str(self.proyek)])
        self.assertEqual(kode, 1)
        self.assertIn(".ncw", galat)

    def test_menolak_folder_bukan_proyek(self):
        kosong = self.tmp / "kosong"
        kosong.mkdir()
        kode, _, galat = novel.run(["migrate-ncw", str(kosong)])
        self.assertEqual(kode, 1)
        self.assertFalse((kosong / ".ncw").exists())


class WorkspaceApiTest(unittest.TestCase):
    """Roundtrip `GET /api/bootstrap` + `PUT /api/workspace`."""

    def setUp(self):
        from test_webui import ServerUji
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-ws-"))
        self.server_uji = ServerUji
        self.proyek = self.tmp / "buku"
        self.assertEqual(
            novel.run(["init", str(self.proyek), "--title", "W", "--author", "A"])[0], 0)
        self.server = ServerUji(self.proyek, token="t" * 16)

    def tearDown(self):
        self.server.tutup()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_bootstrap_memuat_workspace_kosong(self):
        status, boot, _ = self.server.get_json("/api/bootstrap")
        self.assertEqual(status, 200)
        self.assertEqual(boot["workspace"], {})
        self.assertTrue(boot["ncw"])

    def test_put_workspace_roundtrip_dan_tersimpan_di_berkas(self):
        isi = {
            "theme": "dark", "font": "mono", "prose_size": 20,
            "prose_leading": "2.0", "prose_measure": "72ch",
            "typewriter": True, "diction_check": True,
            "binder_collapsed": {"bab-01": True},
            "active_chapter": "bab-01", "active_scene": "bab-01#1",
            "ignored_findings": {"<akar>::bab-01": ["a\u0001b"]},
        }
        status, data = self.server.kirim("PUT", "/api/workspace",
                                         {"workspace": isi})
        self.assertEqual(status, 200, data)
        # Kunci yang dikenal dikembalikan; isi berkas sama.
        for kunci, nilai in isi.items():
            self.assertEqual(data["workspace"].get(kunci), nilai, kunci)
        disk = json.loads((self.proyek / ".ncw" / "workspace.json")
                          .read_text(encoding="utf-8"))
        self.assertEqual(disk["theme"], "dark")
        self.assertEqual(disk["ignored_findings"], {"<akar>::bab-01": ["a\u0001b"]})
        # Bootstrap berikutnya membaca nilai yang sama.
        _, boot, _ = self.server.get_json("/api/bootstrap")
        self.assertEqual(boot["workspace"]["theme"], "dark")
        self.assertEqual(boot["workspace"]["binder_collapsed"], {"bab-01": True})

    def test_put_workspace_menyaring_kunci_asing(self):
        status, data = self.server.kirim(
            "PUT", "/api/workspace",
            {"workspace": {"theme": "light", "tidak_dikenal": 1}})
        self.assertEqual(status, 200, data)
        self.assertNotIn("tidak_dikenal", data["workspace"])
        disk = json.loads((self.proyek / ".ncw" / "workspace.json")
                          .read_text(encoding="utf-8"))
        self.assertNotIn("tidak_dikenal", disk)

    def test_legacy_put_workspace_no_op(self):
        from test_webui import ServerUji
        lama = self.tmp / "lama"
        lama.mkdir()
        (lama / "novel.json").write_text(
            json.dumps({"title": "Lama", "codex": []}), encoding="utf-8")
        srv = ServerUji(lama, token="t" * 16)
        try:
            status, data = srv.kirim("PUT", "/api/workspace",
                                     {"workspace": {"theme": "dark"}})
            self.assertEqual(status, 200, data)
            self.assertFalse((lama / ".ncw").exists(),
                             "proyek legacy tidak boleh diam-diam jadi .ncw")
            _, boot, _ = srv.get_json("/api/bootstrap")
            self.assertEqual(boot["workspace"], {})
            self.assertFalse(boot["ncw"])
        finally:
            srv.tutup()

    def test_legacy_bootstrap_membaca_codex_dari_novel_json(self):
        """Regresi: mode lama menyimpan codex di `novel.json`, bukan berkas terpisah."""
        from test_webui import ServerUji
        lama = self.tmp / "lama-codex"
        lama.mkdir()
        (lama / "novel.json").write_text(json.dumps({
            "title": "Lama",
            "codex": [{"id": "arum", "name": "Arum", "type": "character"}],
        }), encoding="utf-8")
        srv = ServerUji(lama, token="t" * 16)
        try:
            status, boot, _ = srv.get_json("/api/bootstrap")
            self.assertEqual(status, 200)
            self.assertEqual([c["name"] for c in boot["codex"]], ["Arum"],
                             "codex legacy harus terbaca dari novel.json")
            self.assertFalse(boot["ncw"])
        finally:
            srv.tutup()


class SecretsEnvTest(unittest.TestCase):
    """`.ncw/secrets.env` menimpa `.env` proyek, tanpa merusak isolasi config."""

    KUNCI = ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-secrets-"))
        self.proyek = self.tmp / "buku"
        self.assertEqual(
            novel.run(["init", str(self.proyek), "--title", "S", "--author", "A"])[0], 0)
        self._asli_env = {k: os.environ.pop(k, None) for k in self.KUNCI}
        self._asli_cfg = os.environ.get("NOVEL_CONFIG_DIR")
        # Isolasi: arahkan config pengguna ke folder kosong supaya config asli
        # mesin (yang mungkin berisi LLM_API_KEY sungguhan) tidak terbaca.
        self.cfg_dir = self.tmp / "cfg"
        os.environ["NOVEL_CONFIG_DIR"] = str(self.cfg_dir)

    def tearDown(self):
        for k, v in self._asli_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        if self._asli_cfg is None:
            os.environ.pop("NOVEL_CONFIG_DIR", None)
        else:
            os.environ["NOVEL_CONFIG_DIR"] = self._asli_cfg
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _tulis(self, nama, isi):
        (self.proyek / ".ncw" / nama).write_text(isi, encoding="utf-8")

    def test_secrets_env_dipakai(self):
        self._tulis("secrets.env", "LLM_API_KEY=proyek-rahasia\n")
        konf = writer.konfigurasi(self.proyek, sertakan_proyek=True)
        self.assertEqual(konf["key"], "proyek-rahasia")

    def test_secrets_env_menimpa_dotenv_proyek(self):
        self._tulis("secrets.env", "LLM_API_KEY=dari-secrets\n")
        (self.proyek / ".env").write_text("LLM_API_KEY=dari-dotenv\n", encoding="utf-8")
        konf = writer.konfigurasi(self.proyek, sertakan_proyek=True)
        self.assertEqual(konf["key"], "dari-secrets")

    def test_os_environ_menang_atas_secrets_env(self):
        self._tulis("secrets.env", "LLM_API_KEY=dari-secrets\n")
        os.environ["LLM_API_KEY"] = "dari-env"
        konf = writer.konfigurasi(self.proyek, sertakan_proyek=True)
        self.assertEqual(konf["key"], "dari-env")

    def test_config_pengguna_menang_atas_secrets_env(self):
        self.cfg_dir.mkdir(parents=True)
        (self.cfg_dir / "env").write_text("LLM_API_KEY=dari-global\n", encoding="utf-8")
        self._tulis("secrets.env", "LLM_API_KEY=dari-secrets\n")
        konf = writer.konfigurasi(self.proyek, sertakan_proyek=True)
        self.assertEqual(konf["key"], "dari-global")

    def test_web_ui_tidak_membaca_secrets_proyek(self):
        self._tulis("secrets.env", "LLM_API_KEY=proyek-rahasia\n")
        konf = writer.konfigurasi(self.proyek, sertakan_proyek=False)
        self.assertEqual(konf["key"], "", "Web UI hanya boleh pakai kredensial server")


if __name__ == "__main__":
    unittest.main(verbosity=2)
