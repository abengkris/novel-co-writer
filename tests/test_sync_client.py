#!/usr/bin/env python3
"""Uji klien sinkronisasi ``.ncw/`` (M2.5).

Jalankan dari akar repo:  python3 tests/test_sync_client.py

Yang paling penting di sini adalah ***paritas lintas bahasa***: `sync_client.py`
harus menurunkan kunci dan `content_id` yang persis sama dengan implementasi
TypeScript acuan. Vektor di bawah dihitung dengan menjalankan
`packages/shared/dist/crypto.js` (Node), bukan dengan kode Python ini, jadi
sebuah perbedaan akan gagal di sini alih-alih menjadi manuskrip yang tidak bisa
dibuka berbulan-bulan kemudian.
"""

import base64
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))

import sync_client as sc  # noqa: E402

try:
    import cryptography  # noqa: F401

    PUNYA_CRYPTOGRAPHY = True
except ImportError:  # pragma: no cover - lingkungan tanpa paket opsional
    PUNYA_CRYPTOGRAPHY = False

# Vektor acuan, dihitung dengan packages/shared/dist/crypto.js.
VEKTOR = {
    "passphrase": "kata sandi uji yang panjang",
    "salt_b64": "MDEyMzQ1Njc4OWFiY2RlZg==",
    "master_hex": "0d83eaec27fe44a422b09a2f839e873d5a978913109d4c5ddd6931292fc45125",
    "sync_index_key_hex": "928cba53675a54a7845a4a1669b85f5af1de557b909057b6f6abc00235a969f9",
    "plaintext_b64": "SGFsbyBkdW5pYSwgaW5pIGJhYiBzYXR1Lgo=",
    "plaintext_sha256_hex": "fa8526d66967b54578fe44344aa9188164c396d3cc2ec39574a00c11723a8218",
    "content_id_b64": "Z0oooaQApS9zVKPKKpEoV8tjqMx+LFPzF9CPOInXeng=",
    "dek_hex": "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f",
    "aad": "11111111-1111-1111-1111-111111111111|chapters/01.md|22222222-2222-2222-2222-222222222222",
    "sealed_iv_b64": "E7xur3uRHMU5e5zB",
    "sealed_cipher_b64": "AalVTxw65qH5HlaADh0aV1fEOYWYeSZ4OsKwoE8ZtsK0J6cS7I06kjlN",
}


class UjiTurunanKunci(unittest.TestCase):
    def test_master_key_cocok_dengan_typescript(self):
        master = sc.derive_master_key(VEKTOR["passphrase"], VEKTOR["salt_b64"])
        self.assertEqual(master.hex(), VEKTOR["master_hex"])

    def test_subkunci_cocok_dengan_typescript(self):
        master = sc.derive_master_key(VEKTOR["passphrase"], VEKTOR["salt_b64"])
        sub = sc.derive_subkeys(master)
        self.assertEqual(sub.sync_index_key.hex(), VEKTOR["sync_index_key_hex"])

    def test_content_id_cocok_dengan_typescript(self):
        sync_key = bytes.fromhex(VEKTOR["sync_index_key_hex"])
        plaintext = base64.b64decode(VEKTOR["plaintext_b64"])
        self.assertEqual(sc.sha256(plaintext).hex(), VEKTOR["plaintext_sha256_hex"])
        self.assertEqual(sc.content_id(sync_key, sc.sha256(plaintext)), VEKTOR["content_id_b64"])

    def test_iterasi_pbkdf2_sesuai_blueprint(self):
        self.assertEqual(sc.PBKDF2_ITERATIONS, 600_000)

    def test_salt_terlalu_pendek_ditolak(self):
        with self.assertRaises(ValueError):
            sc.derive_master_key("apa saja", base64.b64encode(b"pendek").decode())

    def test_file_uuid_stabil_dan_berbeda_per_path(self):
        a = sc.file_uuid_for("proj-1", "chapters/01.md")
        b = sc.file_uuid_for("proj-1", "chapters/01.md")
        c = sc.file_uuid_for("proj-1", "chapters/02.md")
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)


@unittest.skipUnless(PUNYA_CRYPTOGRAPHY, "butuh paket cryptography")
class UjiAesGcm(unittest.TestCase):
    def test_bisa_membuka_berkas_yang_disegel_typescript(self):
        cipher = sc.AesGcmCipher()
        dek = bytes.fromhex(VEKTOR["dek_hex"])
        plaintext = cipher.open(dek, VEKTOR["sealed_iv_b64"], VEKTOR["sealed_cipher_b64"], VEKTOR["aad"].encode())
        self.assertEqual(plaintext, base64.b64decode(VEKTOR["plaintext_b64"]))

    def test_putar_balik_segel_dan_buka(self):
        cipher = sc.AesGcmCipher()
        dek = os.urandom(32)
        data = b"bab satu\nparagraf satu\n"
        aad = sc.file_aad("proj", "chapters/01.md", sc.file_uuid_for("proj", "chapters/01.md"))
        iv_b64, ct_b64 = cipher.seal(dek, data, aad)
        self.assertEqual(cipher.open(dek, iv_b64, ct_b64, aad), data)
        self.assertEqual(cipher.sealed_length(len(data)), len(base64.b64decode(iv_b64)) + len(base64.b64decode(ct_b64)))

    def test_aad_salah_gagal_dibuka(self):
        cipher = sc.AesGcmCipher()
        dek = os.urandom(32)
        data = b"rahasia"
        iv_b64, ct_b64 = cipher.seal(dek, data, b"proj|chapters/01.md|uuid-1")
        with self.assertRaises(Exception):
            cipher.open(dek, iv_b64, ct_b64, b"proj|chapters/02.md|uuid-1")


class UjiManifes(unittest.TestCase):
    def _proyek(self, tmp):
        root = Path(tmp)
        (root / "chapters").mkdir()
        (root / "scenes").mkdir()
        (root / ".ncw" / "history").mkdir(parents=True)
        (root / "chapters" / "01.md").write_text("bab satu", encoding="utf-8")
        (root / "scenes" / "a.md").write_text("adegan", encoding="utf-8")
        (root / ".ncw" / "project.json").write_text("{}", encoding="utf-8")
        (root / ".ncw" / "workspace.json").write_text("{}", encoding="utf-8")
        (root / ".ncw" / "secrets.env").write_text("X=1\n", encoding="utf-8")
        (root / ".ncw" / "history" / "01.md.old").write_text("lama", encoding="utf-8")
        (root / "catatan.txt").write_text("bukan bagian", encoding="utf-8")
        return root

    def test_hanya_berkas_yang_disinkronkan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._proyek(tmp)
            paths = sc.collect_paths(root)
        self.assertEqual(paths, [".ncw/project.json", "chapters/01.md", "scenes/a.md"])
        self.assertNotIn(".ncw/workspace.json", paths)
        self.assertNotIn(".ncw/secrets.env", paths)
        self.assertNotIn(".ncw/history/01.md.old", paths)
        self.assertNotIn("catatan.txt", paths)


class TransportPalsu:
    """Transport tiruan: mencatat panggilan, mengembalikan rencana yang ditentukan."""

    def __init__(self, plan, commit=None):
        self._plan = plan
        self._commit = commit or {"revision": 1, "changed": True}
        self.puts = []
        self.commits = []
        self.gets = {}
        self.plan_calls = []
        self.plans = []  # rencana berikutnya untuk panggilan /plan ke-2 dan seterusnya

    def plan(self, project_id, base_revision, files):
        self.plan_calls.append((project_id, base_revision, [dict(f) for f in files]))
        if len(self.plan_calls) > 1 and self.plans:
            return self.plans.pop(0)
        return self._plan

    def commit(self, project_id, base_revision, files):
        self.commits.append((project_id, base_revision, [dict(f) for f in files]))
        if isinstance(self._commit, Exception):
            raise self._commit
        return self._commit

    def put_presigned(self, url, headers, body):
        self.puts.append((url, dict(headers), body))

    def get_presigned(self, url):
        return self.gets[url]


class UjiPush(unittest.TestCase):
    def _siapkan(self, tmp):
        root = Path(tmp)
        (root / "chapters").mkdir()
        (root / "chapters" / "01.md").write_bytes(b"isi bab satu")
        return root

    def test_push_mengunggah_lalu_commit_dan_menyimpan_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._siapkan(tmp)
            sync_key = bytes(range(32))
            dek = os.urandom(32)
            cipher = sc.AesGcmCipher()
            plaintext = b"isi bab satu"
            size = cipher.sealed_length(len(plaintext))
            plan = {
                "latest_revision": 0,
                "uploads": [{"path": "chapters/01.md", "url": "https://r2.test/put", "headers": {"content-length": str(size)}, "size_bytes": size}],
                "downloads": [],
                "conflicts": [],
            }
            transport = TransportPalsu(plan, {"revision": 1, "changed": True})
            client = sc.SyncClient(root, "proj-1", transport, cipher=cipher, dek=dek)
            summary = client.push(sync_key)

            self.assertEqual(summary.revision, 1)
            self.assertEqual(summary.uploaded, ["chapters/01.md"])
            self.assertEqual(len(transport.puts), 1)
            url, headers, body = transport.puts[0]
            self.assertEqual(len(body), size)
            self.assertEqual(len(transport.commits), 1)
            _, base_rev, commit_files = transport.commits[0]
            self.assertEqual(base_rev, 0)
            self.assertEqual(commit_files[0]["content_id"], sc.content_id(sync_key, sc.sha256(plaintext)))
            # State tersimpan dan bisa dibaca lagi.
            state = sc.SyncState.load(root)
            self.assertEqual(state.base_revision, 1)
            self.assertEqual(state.files["chapters/01.md"], commit_files[0]["content_id"])

    def test_konflik_mencadangkan_lokal_dan_tidak_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._siapkan(tmp)
            sync_key = bytes(range(32))
            plan = {
                "latest_revision": 5,
                "uploads": [],
                "downloads": [],
                "conflicts": [{"path": "chapters/01.md", "server_revision": 5}],
            }
            transport = TransportPalsu(plan)
            client = sc.SyncClient(root, "proj-1", transport, cipher=sc.PlaintextCipher(), dek=os.urandom(32))
            with self.assertRaises(sc.SyncConflict):
                client.push(sync_key)
            self.assertEqual(len(transport.commits), 0)
            # Berkas lokal tidak berubah, dan ada cadangan di history.
            self.assertEqual((root / "chapters" / "01.md").read_bytes(), b"isi bab satu")
            cadangan = list((root / ".ncw" / "history").glob("chapters__01.md.*.local"))
            self.assertEqual(len(cadangan), 1)

    def test_unduhan_diterapkan_bila_lokal_tidak_berubah(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._siapkan(tmp)
            # state lama: file dikenal dengan content_id lain, dan lokal belum berubah dari state
            sync_key = bytes(range(32))
            server_plain = b"versi server"
            cipher = sc.PlaintextCipher()
            aad = sc.file_aad("proj-1", "server/only.md", sc.file_uuid_for("proj-1", "server/only.md"))
            iv_b64, ct_b64 = cipher.seal(os.urandom(32), server_plain, aad)
            body = (base64.b64decode(iv_b64) if iv_b64 else b"") + base64.b64decode(ct_b64)
            plan = {
                "latest_revision": 7,
                "uploads": [],
                "downloads": [{"path": "server/only.md", "url": "https://r2.test/get", "size_bytes": len(body), "revision": 7}],
                "conflicts": [],
            }
            transport = TransportPalsu(plan, {"revision": 7, "changed": True})
            transport.gets["https://r2.test/get"] = body
            client = sc.SyncClient(root, "proj-1", transport, cipher=cipher, dek=os.urandom(32))
            summary = client.push(sync_key)
            self.assertEqual(summary.downloaded, ["server/only.md"])
            self.assertEqual((root / "server" / "only.md").read_bytes(), server_plain)

    def test_hapus_lokal_menjadi_tombstone_di_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._siapkan(tmp)
            sync_key = bytes(range(32))
            # state mengaku pernah punya chapters/hapus.md
            state = sc.SyncState(base_revision=2, files={"chapters/hapus.md": "lama"})
            state.save(root)
            plan = {"latest_revision": 2, "uploads": [], "downloads": [], "conflicts": []}
            transport = TransportPalsu(plan, {"revision": 3, "changed": True})
            client = sc.SyncClient(root, "proj-1", transport, cipher=sc.PlaintextCipher(), dek=os.urandom(32))
            client.push(sync_key)
            _, base_rev, commit_files = transport.commits[0]
            self.assertEqual(base_rev, 2)
            self.assertIn({"path": "chapters/hapus.md", "content_id": "", "ciphertext_sha256": ""}, commit_files)


class UjiDek(unittest.TestCase):
    def test_dek_dibuat_sekali_dan_disimpan_600(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            client = sc.SyncClient(root, "proj-1", TransportPalsu({}), cipher=sc.PlaintextCipher())
            first = client.dek()
            self.assertEqual(len(first), 32)
            secrets = root / ".ncw" / "secrets.env"
            self.assertTrue(secrets.exists())
            self.assertEqual(oct(secrets.stat().st_mode & 0o777), oct(0o600))
            # Klien baru membaca nilai yang sama, bukan membuat ulang.
            again = sc.SyncClient(root, "proj-1", TransportPalsu({}), cipher=sc.PlaintextCipher()).dek()
            self.assertEqual(first, again)


class UjiUrlAman(unittest.TestCase):
    def test_https_dan_loopback_http_diterima(self):
        for url in ("https://api.novelcowriter.com/v1", "http://127.0.0.1:8787",
                    "http://localhost:8787", "http://[::1]:8787"):
            self.assertEqual(sc._safe_url(url), url)

    def test_skema_lain_ditolak(self):
        for url in ("file:///etc/passwd", "ftp://example.com/x",
                    "http://evil.example.com/x", "gopher://x", ""):
            with self.assertRaises(ValueError):
                sc._safe_url(url)

    def test_transport_menolak_base_tidak_aman(self):
        with self.assertRaises(ValueError):
            sc.HttpTransport("http://api.example.com", "tok")


class UjiDebouncer(unittest.TestCase):
    def test_beberapa_pemicu_menjadi_satu_panggilan(self):
        calls = []
        deb = sc.Debouncer(0.05, lambda: calls.append(time.monotonic()))
        for _ in range(5):
            deb.trigger()
            time.sleep(0.005)
        time.sleep(0.15)
        self.assertEqual(len(calls), 1)

    def test_batal_sebelum_menembak(self):
        calls = []
        deb = sc.Debouncer(0.05, lambda: calls.append(1))
        deb.trigger()
        deb.cancel()
        time.sleep(0.12)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
