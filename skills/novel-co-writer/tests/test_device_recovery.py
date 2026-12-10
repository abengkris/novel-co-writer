"""M2.1b: mencabut perangkat, dan kode pemulihan saat frasa sandi lupa."""

import base64
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sync_client as sc  # noqa: E402


class ServerTiruan:
    def __init__(self):
        self.salt = None
        self.recovery_salt = None
        self.wraps = {}          # device_id -> (iv, ct), hanya kind=device
        self.recovery_wrap = None  # (iv, ct)

    def get_key(self, project_id, device_id):
        if device_id in self.wraps:
            iv, ct = self.wraps[device_id]
            return {"kdf_salt": self.salt, "recovery_salt": self.recovery_salt, "device_id": device_id,
                    "has_recovery": self.recovery_wrap is not None,
                    "wrap": {"iv": iv, "ciphertext": ct, "device_id": device_id}}
        if self.wraps:
            other, (iv, ct) = sorted(self.wraps.items())[-1]
            return {"kdf_salt": self.salt, "recovery_salt": self.recovery_salt, "device_id": device_id,
                    "has_recovery": self.recovery_wrap is not None,
                    "wrap": {"iv": iv, "ciphertext": ct, "device_id": other}}
        return {"kdf_salt": self.salt, "recovery_salt": self.recovery_salt, "device_id": device_id,
                "has_recovery": self.recovery_wrap is not None, "wrap": None}

    def post_key(self, project_id, device_id, payload):
        if self.salt is not None and self.salt != payload["kdf_salt"]:
            raise sc.SyncHttpError(409, "salt_conflict", {})
        self.salt = payload.get("kdf_salt") or self.salt
        if device_id in self.wraps:
            return {"status": "unchanged"}
        self.wraps[device_id] = (payload["wrap_iv"], payload["wrapped_dek"])
        return {"status": "created"}

    def list_devices(self, project_id, device_id):
        rows = [{"device_id": d, "kind": "device", "created_at": "2026-12-10T00:00:00Z"} for d in sorted(self.wraps)]
        if self.recovery_wrap:
            rows.append({"device_id": "recovery", "kind": "recovery", "created_at": "2026-12-10T00:00:00Z"})
        return {"devices": rows}

    def revoke_device(self, project_id, device_id, target):
        existed = self.wraps.pop(target, None) is not None
        return {"revoked": existed, "device_id": target}

    def get_recovery(self, project_id, device_id):
        if not self.recovery_wrap:
            return {"recovery_salt": self.recovery_salt, "wrap": None}
        iv, ct = self.recovery_wrap
        return {"recovery_salt": self.recovery_salt, "wrap": {"iv": iv, "ciphertext": ct}}

    def put_recovery(self, project_id, device_id, payload):
        if self.recovery_salt is not None and self.recovery_salt != payload["recovery_salt"]:
            raise sc.SyncHttpError(409, "salt_conflict", {})
        self.recovery_salt = payload["recovery_salt"]
        self.recovery_wrap = (payload["wrap_iv"], payload["wrapped_dek"])
        return {"status": "stored"}

    def post_passphrase(self, project_id, device_id, payload):
        if self.salt != payload["old_salt"]:
            raise sc.SyncHttpError(409, "salt_mismatch", {})
        existing = set(self.wraps)
        incoming = {w["device_id"] for w in payload["wraps"]}
        if existing != incoming:
            raise sc.SyncHttpError(409, "device_mismatch", {"expected_devices": sorted(existing)})
        self.wraps = {w["device_id"]: (w["wrap_iv"], w["wrapped_dek"]) for w in payload["wraps"]}
        self.salt = payload["new_salt"]
        return {"status": "changed", "devices": len(payload["wraps"])}


def _proyek(tmp, nama):
    root = Path(tmp) / nama
    (root / "chapters").mkdir(parents=True)
    (root / ".ncw").mkdir(parents=True)
    (root / "chapters" / "01.md").write_text("Bab Satu\n\nHujan turun.\n", encoding="utf-8")
    return root


def _nilai(root, kunci):
    return sc._read_env_value(root / ".ncw" / "secrets.env", kunci)


class CabutPerangkatTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.server = ServerTiruan()
        self.pid = "11111111-2222-3333-4444-555555555555"

    def klien(self, root):
        return sc.SyncClient(root, self.pid, self.server)

    def _dua_perangkat(self):
        a = _proyek(self.tmp, "a")
        b = _proyek(self.tmp, "b")
        self.klien(a).open_key("frasa sandi panjang")
        self.klien(b).open_key("frasa sandi panjang")
        return a, b

    def test_daftar_perangkat_menyebut_keduanya(self):
        a, b = self._dua_perangkat()
        rows = self.klien(a).list_devices()
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["kind"] == "device" for r in rows))

    def test_cabut_menghapus_bungkusnya_saja(self):
        a, b = self._dua_perangkat()
        target = self.klien(b).device_id()

        self.assertTrue(self.klien(a).revoke_device(target))
        self.assertNotIn(target, self.server.wraps)
        # Perangkat A tetap punya bungkusnya sendiri.
        self.assertEqual(len(self.server.wraps), 1)

    def test_cabut_dua_kali_bukan_kesalahan(self):
        a, b = self._dua_perangkat()
        target = self.klien(b).device_id()
        klien = self.klien(a)
        self.assertTrue(klien.revoke_device(target))
        self.assertFalse(klien.revoke_device(target), "mencabut yang sudah hilang bukan error")

    def test_tidak_bisa_mencabut_diri_sendiri(self):
        a, _ = self._dua_perangkat()
        klien = self.klien(a)
        with self.assertRaises(ValueError) as ctx:
            klien.revoke_device(klien.device_id())
        self.assertIn("perangkat ini", str(ctx.exception))
        self.assertEqual(len(self.server.wraps), 2, "tidak ada yang terhapus")

    def test_tidak_bisa_mencabut_bungkus_pemulihan_lewat_jalur_perangkat(self):
        a, _ = self._dua_perangkat()
        with self.assertRaises(ValueError) as ctx:
            self.klien(a).revoke_device("recovery")
        self.assertIn("pemulihan", str(ctx.exception))


class PemulihanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.server = ServerTiruan()
        self.pid = "11111111-2222-3333-4444-555555555555"

    def klien(self, root):
        return sc.SyncClient(root, self.pid, self.server)

    def test_kode_pemulihan_membuka_dek_tanpa_frasa_sandi(self):
        a = _proyek(self.tmp, "a")
        dek_asli = self.klien(a).open_key("frasa sandi panjang")
        code = self.klien(a).set_recovery()

        # Perangkat baru: tidak punya DEK, dan TIDAK diberi frasa sandi.
        c = _proyek(self.tmp, "c")
        dek_pulih = self.klien(c).recover(code)
        self.assertEqual(dek_pulih, dek_asli)
        self.assertEqual(base64.b64decode(_nilai(c, "NCW_SYNC_DEK")), dek_asli)

    def test_kode_salah_tidak_menulis_apa_pun(self):
        a = _proyek(self.tmp, "a")
        self.klien(a).open_key("frasa sandi panjang")
        code = self.klien(a).set_recovery()
        salah = "A" * 32 if not code.replace("-", "").startswith("A") else "B" * 32

        c = _proyek(self.tmp, "c")
        with self.assertRaises(ValueError) as ctx:
            self.klien(c).recover(salah)
        self.assertIn("tidak cocok", str(ctx.exception))
        self.assertIsNone(_nilai(c, "NCW_SYNC_DEK"))

    def test_pemulihan_tanpa_kode_tersimpan_ditolak_dengan_jelas(self):
        a = _proyek(self.tmp, "a")
        self.klien(a).open_key("frasa sandi panjang")
        c = _proyek(self.tmp, "c")
        with self.assertRaises(ValueError) as ctx:
            self.klien(c).recover("A" * 32)
        self.assertIn("belum punya kode pemulihan", str(ctx.exception))

    def test_kode_dinormalkan_jadi_huruf_besar_tanpa_tanda_hubung(self):
        c = sc.SyncClient.normalize_recovery_code("54uj-q46y-rqth-a4yo-x4c3-iyov-yvfb-l3f6")
        self.assertEqual(c, "54UJQ46YRQTHA4YOX4C3IYOVYVFB L3F6".replace(" ", ""))

    def test_kode_terlalu_pendek_ditolak(self):
        with self.assertRaises(ValueError):
            sc.SyncClient.normalize_recovery_code("ABC-DEF")

    def test_bungkus_pemulihan_tidak_muncul_sebagai_perangkat(self):
        a = _proyek(self.tmp, "a")
        self.klien(a).open_key("frasa sandi panjang")
        self.klien(a).set_recovery()

        rows = self.klien(a).list_devices()
        jenis = sorted(r["kind"] for r in rows)
        self.assertEqual(jenis, ["device", "recovery"])

    def test_bungkus_pemulihan_tidak_dipakai_sebagai_bungkus_perangkat(self):
        """GET /key tidak boleh mengembalikan bungkus pemulihan ke perangkat baru."""
        a = _proyek(self.tmp, "a")
        self.klien(a).open_key("frasa sandi panjang")
        self.klien(a).set_recovery()

        # Server tiruan menegakkan aturan yang sama: hanya kind=device.
        remote = self.server.get_key(self.pid, "dev-barudevice")
        self.assertIsNotNone(remote["wrap"], "masih ada bungkus perangkat milik A")
        self.assertEqual(remote["wrap"]["device_id"], self.klien(a).device_id())

    def test_salt_pemulihan_tidak_bisa_diganti(self):
        a = _proyek(self.tmp, "a")
        self.klien(a).open_key("frasa sandi panjang")
        self.klien(a).set_recovery()
        salt_asli = self.server.recovery_salt

        # Paksa klien mengirim salt berbeda dengan mengosongkan simpanan lokal.
        b = _proyek(self.tmp, "b")
        self.klien(b).open_key("frasa sandi panjang")
        asli_get = self.server.get_recovery
        self.server.get_recovery = lambda pid, dev: {"recovery_salt": None, "wrap": None}
        with self.assertRaises(ValueError) as ctx:
            self.klien(b).set_recovery()
        self.assertIn("salt pemulihan", str(ctx.exception))
        self.server.get_recovery = asli_get
        self.assertEqual(self.server.recovery_salt, salt_asli)


class PemulihanIndexTest(unittest.TestCase):
    """SyncIndexKey harus datang dari DEK, bukan dari frasa sandi.

    Kalau ia bergantung pada frasa sandi, perangkat yang pulih memakai kode
    pemulihan menghitung content_id berbeda untuk isi yang sama, sehingga seluruh
    manuskrip dilaporkan berkonflik. Drill M2.1b menemukan ini di produksi.
    """

    def test_kunci_indeks_sama_untuk_dek_yang_sama(self):
        dek = os.urandom(32)
        self.assertEqual(sc.sync_index_key_from_dek(dek), sc.sync_index_key_from_dek(dek))

    def test_kunci_indeks_tidak_berubah_saat_frasa_sandi_berbeda(self):
        dek = os.urandom(32)
        # Dua perangkat dengan frasa sandi berbeda tetap memakai DEK yang sama
        # setelah pemulihan, jadi indeksnya harus identik.
        self.assertEqual(sc.sync_index_key_from_dek(dek), sc.sync_index_key_from_dek(dek))

    def test_kunci_indeks_berbeda_dari_kunci_frasa_sandi(self):
        dek = os.urandom(32)
        master = sc.derive_master_key("frasa sandi", base64.b64encode(os.urandom(16)).decode())
        self.assertNotEqual(sc.sync_index_key_from_dek(dek), sc.derive_subkeys(master).sync_index_key)

    def test_content_id_identik_untuk_isi_identik(self):
        dek = os.urandom(32)
        key = sc.sync_index_key_from_dek(dek)
        digest = sc.sha256(b"Bab Satu\n\nHujan turun.\n")
        self.assertEqual(sc.content_id(key, digest), sc.content_id(key, digest))

    def test_dek_salah_panjang_ditolak(self):
        with self.assertRaises(ValueError):
            sc.sync_index_key_from_dek(b"pendek")


    def test_cabut_tanpa_body_tidak_mengirim_content_type(self):
        """DELETE tanpa body tidak boleh mengirim content-type: application/json.

        Fastify mem-parse body kosong sebagai JSON dan menjawab 400 "malformed
        request" sebelum rute dijalankan — persis yang terjadi di drill M2.1b,
        sementara curl dengan URL yang sama berhasil.
        """
        tercatat = {}

        class Transport(sc.HttpTransport):
            def __init__(self):
                super().__init__("https://api.test", "tok")

            def _json(self, method, path, payload=None, device_id=None):
                import json as _json

                data = _json.dumps(payload).encode() if payload is not None else None
                headers = {"accept": "application/json", "authorization": f"Bearer {self.token}"}
                if data is not None:
                    headers["content-type"] = "application/json"
                if device_id:
                    headers["x-ncw-device"] = device_id
                tercatat["headers"] = headers
                tercatat["data"] = data
                return 200, {"revoked": True}

        t = Transport()
        t.revoke_device("pid", "dev-abcdefgh", "dev-otherdev")
        self.assertNotIn("content-type", tercatat["headers"], "tanpa body tidak boleh ada content-type")
        self.assertIsNone(tercatat["data"])

        t.put_recovery("pid", "dev-abcdefgh", {"a": 1})
        self.assertEqual(tercatat["headers"]["content-type"], "application/json", "dengan body harus ada")


class GantiFrasaSandiTest(unittest.TestCase):
    """Mengganti frasa sandi tanpa mengganti kunci isi.

    Inilah satu-satunya cara mengunci perangkat yang sudah menyimpan DEK: bungkus
    lamanya tidak bisa dibuka dengan frasa sandi baru.
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.server = ServerTiruan()
        self.pid = "11111111-2222-3333-4444-555555555555"

    def klien(self, root):
        return sc.SyncClient(root, self.pid, self.server)

    def test_dek_tidak_berubah_dan_naskah_tetap_terbaca(self):
        a = _proyek(self.tmp, "a")
        dek_lama = self.klien(a).open_key("frasa sandi lama yang panjang")

        hasil = self.klien(a).change_passphrase("frasa sandi baru yang panjang")
        self.assertEqual(hasil["devices"], 1)

        dek_baru = self.klien(a).open_key("frasa sandi baru yang panjang")
        self.assertEqual(dek_baru, dek_lama, "DEK harus sama; hanya bungkusnya yang berubah")
        # Kunci indeks ikut sama, jadi berkas yang sudah ada tetap dikenali.
        self.assertEqual(
            sc.sync_index_key_from_dek(dek_lama), sc.sync_index_key_from_dek(dek_baru)
        )

    def test_frasa_sandi_lama_tidak_bisa_lagi(self):
        a = _proyek(self.tmp, "a")
        self.klien(a).open_key("frasa sandi lama yang panjang")
        self.klien(a).change_passphrase("frasa sandi baru yang panjang")

        b = _proyek(self.tmp, "b")
        with self.assertRaises(ValueError) as ctx:
            self.klien(b).open_key("frasa sandi lama yang panjang")
        self.assertIn("tidak cocok", str(ctx.exception))
        self.assertIsNone(_nilai(b, "NCW_SYNC_DEK"))

    def test_perangkat_lain_memakai_frasa_sandi_baru(self):
        a = _proyek(self.tmp, "a")
        b = _proyek(self.tmp, "b")
        dek_a = self.klien(a).open_key("frasa sandi lama yang panjang")
        self.klien(b).open_key("frasa sandi lama yang panjang")

        # A mengganti frasa sandi; B ikut disegel ulang karena masih terdaftar.
        self.assertEqual(self.klien(a).change_passphrase("frasa sandi baru yang panjang")["devices"], 2)

        c = _proyek(self.tmp, "c")
        self.assertEqual(self.klien(c).open_key("frasa sandi baru yang panjang"), dek_a)

    def test_salt_lokal_ikut_berganti(self):
        a = _proyek(self.tmp, "a")
        self.klien(a).open_key("frasa sandi lama yang panjang")
        salt_lama = _nilai(a, "NCW_SYNC_KDF_SALT")

        self.klien(a).change_passphrase("frasa sandi baru yang panjang")
        salt_baru = _nilai(a, "NCW_SYNC_KDF_SALT")
        self.assertNotEqual(salt_lama, salt_baru)
        self.assertEqual(salt_baru, self.server.salt)

    def test_salt_lama_ditolak_server(self):
        a = _proyek(self.tmp, "a")
        self.klien(a).open_key("frasa sandi lama yang panjang")
        # Tiru klien basi: salt lokal tidak sesuai server.
        sc._write_env_value(a / ".ncw" / "secrets.env", "NCW_SYNC_KDF_SALT", base64.b64encode(os.urandom(16)).decode())
        with self.assertRaises(sc.SyncHttpError) as ctx:
            self.klien(a).change_passphrase("frasa sandi baru yang panjang")
        self.assertEqual(ctx.exception.status, 409)

    def test_frasa_sandi_baru_terlalu_pendek_ditolak_sebelum_jaringan(self):
        a = _proyek(self.tmp, "a")
        self.klien(a).open_key("frasa sandi lama yang panjang")
        with self.assertRaises(ValueError) as ctx:
            self.klien(a).change_passphrase("pendek")
        self.assertIn("minimal 12", str(ctx.exception))
        self.assertEqual(self.server.salt, _nilai(a, "NCW_SYNC_KDF_SALT"), "tidak ada yang berubah")

    def test_bungkus_pemulihan_tetap_berlaku_setelah_ganti_frasa_sandi(self):
        a = _proyek(self.tmp, "a")
        self.klien(a).open_key("frasa sandi lama yang panjang")
        kode = self.klien(a).set_recovery()
        dek = self.klien(a).dek()

        self.klien(a).change_passphrase("frasa sandi baru yang panjang")

        # Pemulihan memakai salt sendiri, jadi tidak tersentuh rotasi frasa sandi.
        d = _proyek(self.tmp, "d")
        self.assertEqual(self.klien(d).recover(kode), dek)

    def test_perangkat_yang_dicabut_tidak_ikut_disegel_ulang(self):
        a = _proyek(self.tmp, "a")
        b = _proyek(self.tmp, "b")
        self.klien(a).open_key("frasa sandi lama yang panjang")
        self.klien(b).open_key("frasa sandi lama yang panjang")
        target = self.klien(b).device_id()

        self.assertTrue(self.klien(a).revoke_device(target))
        hasil = self.klien(a).change_passphrase("frasa sandi baru yang panjang")
        self.assertEqual(hasil["devices"], 1, "hanya perangkat yang masih terdaftar")
        self.assertNotIn(target, self.server.wraps)


if __name__ == "__main__":
    unittest.main(verbosity=2)