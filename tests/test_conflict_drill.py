#!/usr/bin/env python3
"""Drill konflik M2.6: dua klien menyunting bab yang sama secara offline.

Jalankan dari akar repo:  python3 tests/test_conflict_drill.py

Yang dibuktikan bukan "tidak error", melainkan **nol kata hilang**: setiap kalimat
yang ditulis salah satu penulis harus muncul di berkas akhir, atau kedua versi
disimpan di `<nama>.conflict.md`. Dua skenario:

1. Suntingan di paragraf berbeda  -> digabung otomatis, kedua perubahan hidup.
2. Suntingan di paragraf yang sama -> tidak digabung; `.conflict.md` memuat kedua
   versi utuh, dan berkas asli tidak kehilangan satu kata pun.
"""

import base64
import os
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))

import sync_client as sc  # noqa: E402

try:
    import cryptography  # noqa: F401

    PUNYA_CRYPTOGRAPHY = True
except ImportError:  # pragma: no cover
    PUNYA_CRYPTOGRAPHY = False


class CipherUji(sc.PlaintextCipher):
    """Plaintext + IV palsu, supaya format objek tetap IV||isi seperti GCM asli."""

    iv_prefix_len = sc.IV_BYTES

    def sealed_length(self, plaintext_len):
        return plaintext_len + sc.IV_BYTES + sc.GCM_TAG_BYTES

    def seal(self, dek, plaintext, aad):
        iv = b"\x00" * sc.IV_BYTES
        # PAD supaya panjangnya sama dengan GCM (isi + tag), jadi ukuran yang
        # ditandatangani cocok dengan yang benar-benar diunggah.
        return base64.b64encode(iv).decode(), base64.b64encode(plaintext + b"\x00" * sc.GCM_TAG_BYTES).decode()

    def open(self, dek, iv_b64, ciphertext_b64, aad):
        return base64.b64decode(ciphertext_b64)[: -sc.GCM_TAG_BYTES] or b""


class ServerPalsu:
    """Server ncw-cloud tiruan: menyimpan objek, menghitung revisi, dan mendeteksi konflik.

    Perilakunya sengaja menyalin aturan sungguhan: perbandingan pada content_id,
    konflik bila revisi server melewati basis klien, dan commit yang menaikkan
    revisi.
    """

    def __init__(self, cipher):
        self.cipher = cipher
        self.objects = {}      # path -> bytes
        self.content = {}      # path -> content_id
        self.revision = 0
        self.dek = os.urandom(32)

    # ---- transport yang dipakai SyncClient -------------------------------
    def put_presigned(self, url, headers, body):
        # URL berbentuk https://r2/<object key>?put, jadi kunci diambil dari path
        # setelah host, bukan segmen terakhir (path-nya mengandung '/').
        path = url.split("://", 1)[1].split("/", 1)[1].split("?", 1)[0]
        self.objects[path] = body

    def get_presigned(self, url):
        path = url.split("://", 1)[1].split("/", 1)[1].split("?", 1)[0]
        return self.objects[path]

    def plan(self, project_id, base_revision, files):
        uploads, downloads, conflicts = [], [], []
        klien = {f["path"]: f for f in files}
        for path, entry in klien.items():
            if entry.get("deleted"):
                continue
            server_cid = self.content.get(path)
            if server_cid is None:
                uploads.append({"path": path, "url": f"https://r2/{path}?put", "size_bytes": entry["size_bytes"]})
            elif server_cid != entry["content_id"]:
                if self.revision > base_revision:
                    conflicts.append({"path": path, "server_revision": self.revision, "url": f"https://r2/{path}?get"})
                else:
                    uploads.append({"path": path, "url": f"https://r2/{path}?put", "size_bytes": entry["size_bytes"]})
        for path, cid in self.content.items():
            if path not in klien and self.revision > base_revision:
                downloads.append({"path": path, "url": f"https://r2/{path}?get", "revision": self.revision})
        return {"latest_revision": self.revision, "uploads": uploads, "downloads": downloads, "conflicts": conflicts}

    def commit(self, project_id, base_revision, files):
        if base_revision != self.revision:
            raise sc.SyncHttpError(409, "revision_conflict", {})
        berubah = False
        for entry in files:
            if entry.get("deleted"):
                continue
            self.content[entry["path"]] = entry["content_id"]
            berubah = True
        if berubah:
            self.revision += 1
        return {"revision": self.revision, "changed": berubah}


def proyek(tmp, isi):
    root = Path(tmp)
    (root / "chapters").mkdir(parents=True, exist_ok=True)
    (root / ".ncw").mkdir(exist_ok=True)
    (root / "chapters" / "01.md").write_text(isi, encoding="utf-8")
    return root


class DrillKonflik(unittest.TestCase):
    def setUp(self):
        self.cipher = CipherUji()
        self.server = ServerPalsu(self.cipher)
        self.dek = os.urandom(32)
        self.kunci = bytes(range(32))

    def _klien(self, root):
        return sc.SyncClient(root, "proj-1", self.server, cipher=self.cipher, dek=self.dek)

    def test_suntingan_paragraf_berbeda_digabung_dan_tidak_ada_yang_hilang(self):
        asli = "Bab Satu\n\nHujan turun di Jakarta.\n\nKota menahan napas.\n\nSore itu panjang.\n"
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            root_a = proyek(a, asli)
            root_b = proyek(b, asli)

            # Kedua klien mulai dari keadaan yang sama.
            self._klien(root_a).push(self.kunci)          # revisi 1
            self._klien(root_b).push(self.kunci)          # revisi 1 (tidak berubah)

            # A menyunting paragraf kedua, offline.
            (root_a / "chapters" / "01.md").write_text(
                "Bab Satu\n\nHujan turun di Jakarta, deras sekali.\n\nKota menahan napas.\n\nSore itu panjang.\n",
                encoding="utf-8",
            )
            # B menyunting paragraf keempat, offline.
            (root_b / "chapters" / "01.md").write_text(
                "Bab Satu\n\nHujan turun di Jakarta.\n\nKota menahan napas.\n\nSore itu panjang dan sunyi.\n",
                encoding="utf-8",
            )

            self._klien(root_a).push(self.kunci)          # A menang duluan
            ringkas = self._klien(root_b).push(self.kunci)  # B harus menggabung

            akhir = (root_b / "chapters" / "01.md").read_text(encoding="utf-8")
            self.assertIn("deras sekali", akhir, "suntingan A hilang")
            self.assertIn("panjang dan sunyi", akhir, "suntingan B hilang")
            self.assertIn("Kota menahan napas", akhir)
            self.assertEqual(ringkas.merged, ["chapters/01.md"])
            self.assertEqual(ringkas.conflicted, [])
            # Hasil gabungan benar-benar sampai ke server.
            server_isi = self.server.objects["chapters/01.md"]
            self.assertIn(b"deras sekali", server_isi)
            self.assertIn(b"panjang dan sunyi", server_isi)

    def test_suntingan_paragraf_sama_menulis_conflict_md_dan_menyimpan_semua_kata(self):
        asli = "Bab Satu\n\nHujan turun di Jakarta.\n\nKota menahan napas.\n"
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            root_a = proyek(a, asli)
            root_b = proyek(b, asli)
            self._klien(root_a).push(self.kunci)
            self._klien(root_b).push(self.kunci)

            (root_a / "chapters" / "01.md").write_text(
                "Bab Satu\n\nHujan turun deras di Jakarta.\n\nKota menahan napas.\n", encoding="utf-8"
            )
            (root_b / "chapters" / "01.md").write_text(
                "Bab Satu\n\nHujan turun pelan di Jakarta.\n\nKota menahan napas.\n", encoding="utf-8"
            )

            self._klien(root_a).push(self.kunci)

            with self.assertRaises(sc.SyncConflict):
                self._klien(root_b).push(self.kunci)

            # Versi lokal tidak ditimpa.
            lokal = (root_b / "chapters" / "01.md").read_text(encoding="utf-8")
            self.assertIn("pelan", lokal)

            # .conflict.md memuat kedua versi utuh.
            berkas = root_b / "chapters" / "01.conflict.md"
            self.assertTrue(berkas.is_file(), "berkas konflik tidak ditulis")
            teks = berkas.read_text(encoding="utf-8")
            self.assertIn("<<<<<<< lokal", teks)
            self.assertIn("pelan", teks)
            self.assertIn("deras", teks)
            self.assertIn(">>>>>>> server", teks)
            # Tidak ada satu kata pun dari kedua versi yang hilang.
            for kata in ("Hujan", "turun", "pelan", "deras", "Jakarta", "Kota", "menahan", "napas"):
                self.assertIn(kata, teks, f"kata {kata!r} hilang dari berkas konflik")

            # Salinan lokal juga tersimpan di history.
            cadangan = list((root_b / ".ncw" / "history").glob("chapters__01.md.*.local"))
            self.assertTrue(cadangan, "cadangan lokal tidak ditulis")

    def test_gabungan_tidak_mengubah_paragraf_yang_tidak_disunting(self):
        asli = "A\n\nB\n\nC\n\nD\n"
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            root_a = proyek(a, asli)
            root_b = proyek(b, asli)
            self._klien(root_a).push(self.kunci)
            self._klien(root_b).push(self.kunci)
            (root_a / "chapters" / "01.md").write_text("A\n\nB diubah\n\nC\n\nD\n", encoding="utf-8")
            (root_b / "chapters" / "01.md").write_text("A\n\nB\n\nC\n\nD diubah\n", encoding="utf-8")
            self._klien(root_a).push(self.kunci)
            self._klien(root_b).push(self.kunci)
            akhir = (root_b / "chapters" / "01.md").read_text(encoding="utf-8")
            self.assertEqual(akhir.count("A"), 1)
            self.assertEqual([ln for ln in akhir.splitlines() if ln.strip()], ["A", "B diubah", "C", "D diubah"])


if __name__ == "__main__":
    unittest.main(verbosity=2)