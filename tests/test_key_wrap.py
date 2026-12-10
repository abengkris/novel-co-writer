"""M2.1a: perangkat kedua membuka DEK lewat bungkus di server.

Yang diuji di sini adalah hal yang tidak bisa diuji dengan menyalin berkas:
perangkat kedua hanya bermodal frasa sandi, dan server tidak pernah bisa
membuka apa pun.
"""

import base64
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sync_client as sc  # noqa: E402


class ServerTiruan:
    """Server yang menyimpan salt dan bungkus, dan menegakkan aturan yang sama.

    Sengaja tidak menyimpan DEK: kalau tes ini hanya lulus karena server memegang
    kuncinya, ia tidak membuktikan apa pun tentang E2EE.
    """

    def __init__(self):
        self.salt = None
        self.wraps = {}  # device_id -> (iv, ciphertext)

    def get_key(self, project_id, device_id):
        if not self.wraps:
            return {"kdf_salt": self.salt, "device_id": device_id, "wrap": None}
        # Perangkat sendiri diutamakan, lalu yang terbaru.
        if device_id in self.wraps:
            iv, ct = self.wraps[device_id]
            return {"kdf_salt": self.salt, "device_id": device_id, "wrap": {"iv": iv, "ciphertext": ct, "device_id": device_id}}
        other, (iv, ct) = sorted(self.wraps.items())[-1]
        return {"kdf_salt": self.salt, "device_id": device_id, "wrap": {"iv": iv, "ciphertext": ct, "device_id": other}}

    def post_key(self, project_id, device_id, payload):
        if self.salt is not None and self.salt != payload["kdf_salt"]:
            raise sc.SyncHttpError(409, "salt_conflict", {})
        if payload.get("kdf_salt"):
            self.salt = payload["kdf_salt"]
        if device_id in self.wraps:
            return {"status": "unchanged"}
        self.wraps[device_id] = (payload["wrap_iv"], payload["wrapped_dek"])
        return {"status": "created"}


def _proyek(tmp, nama="novel"):
    root = Path(tmp) / nama
    (root / "chapters").mkdir(parents=True)
    (root / ".ncw").mkdir(parents=True)
    (root / "chapters" / "01.md").write_text("Bab Satu\n\nHujan turun.\n", encoding="utf-8")
    return root


def _nilai(root, kunci):
    return sc._read_env_value(root / ".ncw" / "secrets.env", kunci)


class BukaKunciTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.server = ServerTiruan()
        self.pid = "11111111-2222-3333-4444-555555555555"

    def klien(self, root):
        return sc.SyncClient(root, self.pid, self.server)

    def test_perangkat_pertama_membuat_dan_mendaftarkan_bungkus(self):
        root = _proyek(self.tmp, "a")
        dek = self.klien(root).open_key("frasa sandi panjang")

        self.assertEqual(len(dek), 32)
        self.assertIsNotNone(self.server.salt)
        self.assertEqual(len(self.server.wraps), 1)
        # DEK benar-benar tersimpan lokal, dan salt ikut tersimpan.
        self.assertEqual(_nilai(root, "NCW_SYNC_DEK"), base64.b64encode(dek).decode())
        self.assertEqual(_nilai(root, "NCW_SYNC_KDF_SALT"), self.server.salt)

    def test_perangkat_kedua_membuka_dek_yang_sama_tanpa_menyalin_berkas(self):
        a = _proyek(self.tmp, "a")
        b = _proyek(self.tmp, "b")
        dek_a = self.klien(a).open_key("frasa sandi panjang")

        # B hanya tahu frasa sandi. Tidak ada berkas yang disalin dari A.
        self.assertFalse((b / ".ncw" / "secrets.env").exists() or _nilai(b, "NCW_SYNC_DEK"))
        dek_b = self.klien(b).open_key("frasa sandi panjang")

        self.assertEqual(dek_a, dek_b, "perangkat kedua harus mendapat DEK yang sama")
        self.assertEqual(len(self.server.wraps), 2, "setiap perangkat mendaftarkan bungkusnya sendiri")

    def test_frasa_sandi_salah_gagal_tanpa_mengubah_apa_pun(self):
        a = _proyek(self.tmp, "a")
        b = _proyek(self.tmp, "b")
        self.klien(a).open_key("frasa sandi panjang")

        with self.assertRaises(ValueError) as ctx:
            self.klien(b).open_key("frasa sandi SALAH")
        self.assertIn("tidak cocok", str(ctx.exception))
        # Tidak ada DEK yang ditulis: kalau ditulis, perangkat B akan mengira
        # dirinya punya kunci yang sah dan semua unggahannya tidak bisa dibuka.
        self.assertIsNone(_nilai(b, "NCW_SYNC_DEK"))

    def test_salt_proyek_tidak_bisa_diganti(self):
        a = _proyek(self.tmp, "a")
        self.klien(a).open_key("frasa sandi panjang")
        salt_asli = self.server.salt
        assert salt_asli

        salt_lain = base64.b64encode(os.urandom(16)).decode()
        root = _proyek(self.tmp, "c")
        # Coba pakai salt berbeda. Salt proyek di server menang, dan tidak boleh
        # diganti diam-diam: itu akan memberi perangkat ini kunci yang tidak bisa
        # dibuka siapa pun, termasuk dirinya sendiri nanti.
        with self.assertRaises(ValueError) as ctx:
            self.klien(root).open_key("frasa sandi panjang", salt_lain)
        self.assertIn("berbeda", str(ctx.exception))
        self.assertEqual(self.server.salt, salt_asli, "salt proyek tidak boleh berubah")
        self.assertIsNone(_nilai(root, "NCW_SYNC_DEK"))

    def test_bungkus_tidak_bisa_dibuka_server(self):
        """Server memegang ciphertext dan salt; tanpa frasa sandi itu bukan apa-apa."""
        a = _proyek(self.tmp, "a")
        dek = self.klien(a).open_key("frasa sandi panjang")
        iv, ct = next(iter(self.server.wraps.values()))
        mentah = base64.b64decode(ct)

        self.assertNotIn(dek, mentah, "DEK tidak boleh muncul di bungkus")
        self.assertEqual(len(mentah), 32 + 16, "ciphertext 32 byte + tag 16 byte")

    def test_perangkat_lama_mendaftarkan_bungkus_tanpa_mengganti_dek(self):
        """DEK yang sudah ada di disk dipakai; hanya bungkusnya yang didaftarkan."""
        a = _proyek(self.tmp, "a")
        # Tiru keadaan sebelum M2.1a: DEK ada, salt ada, tidak ada bungkus.
        dek_lama = os.urandom(32)
        salt = base64.b64encode(os.urandom(16)).decode()
        sc._write_env_value(a / ".ncw" / "secrets.env", "NCW_SYNC_DEK", base64.b64encode(dek_lama).decode())
        sc._write_env_value(a / ".ncw" / "secrets.env", "NCW_SYNC_KDF_SALT", salt)
        self.assertEqual(self.server.wraps, {})

        klien = self.klien(a)
        klien.open_key("frasa sandi panjang")
        # open_key mendaftarkan bungkus untuk DEK lama ini tanpa menggantinya.
        self.assertEqual(len(self.server.wraps), 1)

        # Perangkat lain membuka bungkus itu dan mendapat DEK lama, bukan yang baru.
        b = _proyek(self.tmp, "b")
        dek_b = self.klien(b).open_key("frasa sandi panjang")
        self.assertEqual(dek_b, dek_lama)
        self.assertEqual(_nilai(a, "NCW_SYNC_DEK"), base64.b64encode(dek_lama).decode())

    def test_daftar_bungkus_dua_kali_idempoten(self):
        a = _proyek(self.tmp, "a")
        klien = self.klien(a)
        dek = klien.open_key("frasa sandi panjang")
        salt = _nilai(a, "NCW_SYNC_KDF_SALT")
        assert salt

        # open_key sudah mendaftarkan satu bungkus; memanggil lagi tidak menambah.
        self.assertFalse(klien.register_wrap("frasa sandi panjang", salt))
        self.assertEqual(len(self.server.wraps), 1)
        self.assertEqual(base64.b64decode(_nilai(a, "NCW_SYNC_DEK") or ""), dek)


if __name__ == "__main__":
    unittest.main(verbosity=2)
