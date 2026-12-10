#!/usr/bin/env python3
"""Uji penggabung tiga arah (M2.6).

Jalankan dari akar repo:  python3 tests/test_sync_merge.py

Sifat yang dijaga bukan "hasilnya rapi", melainkan **tidak ada kata yang hilang**:
setiap baris dari versi lokal dan versi server harus muncul di hasil gabungan
atau di daftar konflik. Uji acak di bawah memeriksa itu pada 400 kombinasi
suntingan, karena bug gabungan biasanya muncul pada pola yang tidak terpikirkan,
bukan pada contoh yang ditulis tangan.
"""

import random
import sys
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))

import sync_merge as sm  # noqa: E402


def baris(*teks):
    """Basis satu paragraf per baris, seperti aturan penulisan proyek."""
    return [t + "\n" for t in teks]


class UjiKasusDasar(unittest.TestCase):
    def test_satu_sisi_berubah_bukan_konflik(self):
        base = baris("a", "b", "c")
        hasil = sm.merge3(base, baris("a", "B", "c"), base)
        self.assertTrue(hasil.clean)
        self.assertEqual(hasil.text(), "a\nB\nc\n")

    def test_kedua_sisi_identik_bukan_konflik(self):
        base = baris("a", "b")
        ubah = baris("a", "B")
        hasil = sm.merge3(base, ubah, ubah)
        self.assertTrue(hasil.clean)
        self.assertEqual(hasil.text(), "a\nB\n")

    def test_paragraf_berbeda_digabung_bersih(self):
        base = baris("satu", "dua", "tiga", "empat")
        lokal = baris("satu", "DUA", "tiga", "empat")
        server = baris("satu", "dua", "tiga", "EMPAT")
        hasil = sm.merge3(base, lokal, server)
        self.assertTrue(hasil.clean)
        self.assertEqual(hasil.text(), "satu\nDUA\ntiga\nEMPAT\n")

    def test_penyisipan_di_tempat_berbeda_digabung(self):
        base = baris("satu", "dua")
        lokal = baris("awal", "satu", "dua")
        server = baris("satu", "dua", "akhir")
        hasil = sm.merge3(base, lokal, server)
        self.assertTrue(hasil.clean)
        self.assertEqual(hasil.text(), "awal\nsatu\ndua\nakhir\n")

    def test_penghapusan_di_satu_sisi_dan_suntingan_di_lain(self):
        base = baris("a", "b", "c", "d")
        lokal = baris("a", "c", "d")           # hapus b
        server = baris("a", "b", "c", "D")     # sunting d
        hasil = sm.merge3(base, lokal, server)
        self.assertTrue(hasil.clean)
        self.assertEqual(hasil.text(), "a\nc\nD\n")

    def test_suntingan_di_baris_sama_adalah_konflik(self):
        base = baris("a", "b", "c")
        lokal = baris("a", "LOKAL", "c")
        server = baris("a", "SERVER", "c")
        hasil = sm.merge3(base, lokal, server)
        self.assertFalse(hasil.clean)
        self.assertEqual(len(hasil.conflicts), 1)
        konflik = hasil.conflicts[0]
        # Kedua versi disimpan, bukan salah satu yang dipilih diam-diam.
        self.assertEqual(konflik.local, ["LOKAL\n"])
        self.assertEqual(konflik.remote, ["SERVER\n"])
        # Tempat di hasil memakai versi lokal, dan server tidak hilang dari laporan.
        self.assertEqual(hasil.text(), "a\nLOKAL\nc\n")

    def test_dua_penyisipan_berbeda_di_titik_sama_adalah_konflik(self):
        base = baris("a", "b")
        lokal = baris("a", "X", "b")
        server = baris("a", "Y", "b")
        hasil = sm.merge3(base, lokal, server)
        self.assertFalse(hasil.clean)
        self.assertEqual(hasil.conflicts[0].local, ["X\n"])
        self.assertEqual(hasil.conflicts[0].remote, ["Y\n"])

    def test_penyisipan_sama_di_titik_sama_bukan_konflik(self):
        base = baris("a", "b")
        sama = baris("a", "X", "b")
        hasil = sm.merge3(base, sama, sama)
        self.assertTrue(hasil.clean)
        self.assertEqual(hasil.text(), "a\nX\nb\n")

    def test_berkas_kosong_di_satu_sisi(self):
        base = baris("a", "b")
        hasil = sm.merge3(base, [], base)
        self.assertTrue(hasil.clean)
        self.assertEqual(hasil.text(), "")

    def test_basis_kosong_dua_sisi_menulis_isi_berbeda(self):
        hasil = sm.merge3([], baris("lokal"), baris("server"))
        self.assertFalse(hasil.clean)

    def test_berkas_konflik_memuat_kedua_versi(self):
        teks = sm.conflict_file(baris("versi lokal"), baris("versi server"))
        self.assertIn("<<<<<<< lokal", teks)
        self.assertIn("=======", teks)
        self.assertIn("versi lokal", teks)
        self.assertIn("versi server", teks)
        self.assertIn(">>>>>>> server", teks)

    def test_berkas_konflik_menutup_baris_terakhir(self):
        teks = sm.conflict_file(["tanpa newline"], ["lain"])
        self.assertIn("tanpa newline\n", teks)


class UjiTidakAdaKataHilang(unittest.TestCase):
    """Uji acak: setiap baris dari kedua sisi harus tetap ada di suatu tempat."""

    KATA = ["alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta"]

    def _acak_teks(self, rnd, n):
        return [rnd.choice(self.KATA) + f"-{rnd.randrange(100)}\n" for _ in range(n)]

    def _mutasi(self, rnd, teks):
        """Suning teks secara acak: sisip, hapus, atau ganti satu baris."""
        keluaran = list(teks)
        operasi = rnd.choice(["sisip", "hapus", "ganti", "diam"])
        if operasi == "diam" or not keluaran:
            return keluaran
        idx = rnd.randrange(len(keluaran))
        if operasi == "sisip":
            keluaran.insert(idx, f"baru-{rnd.randrange(1000)}\n")
        elif operasi == "hapus":
            keluaran.pop(idx)
        else:
            keluaran[idx] = f"ubah-{rnd.randrange(1000)}\n"
        return keluaran

    def test_400_kombinasi_tanpa_baris_hilang(self):
        rnd = random.Random(20261210)  # benih tetap: uji deterministik
        for kasus in range(400):
            base = self._acak_teks(rnd, rnd.randrange(0, 6))
            lokal = self._mutasi(rnd, base)
            server = self._mutasi(rnd, base)
            hasil = sm.merge3(base, lokal, server)

            # Kumpulan baris yang masih terwakili di hasil atau di laporan konflik.
            terwakili = set(hasil.lines)
            for konflik in hasil.conflicts:
                terwakili.update(konflik.local)
                terwakili.update(konflik.remote)

            for sisi, nama, lawan in ((lokal, "lokal", server), (server, "server", lokal)):
                for baris_ in sisi:
                    # Baris yang memang dihapus oleh sisi lawan, dan tidak ditulis
                    # ulang oleh sisi ini, hilang secara sah: penghapusan adalah
                    # suntingan, bukan kehilangan. Yang tidak boleh hilang adalah
                    # baris yang masih dipilih oleh setidaknya satu sisi.
                    if baris_ in base and baris_ not in lawan and baris_ not in hasil.lines:
                        continue
                    if baris_ in base and baris_ not in hasil.lines and not any(
                        baris_ in c.local or baris_ in c.remote for c in hasil.conflicts
                    ):
                        # Satu-satunya jalan hilang yang sah: sisi lain menghapusnya
                        # dan tidak ada konflik yang menyimpannya.
                        self.assertNotIn(
                            baris_,
                            lawan,
                            f"kasus {kasus}: baris {baris_!r} masih ada di {nama} tetapi "
                            f"hilang dari hasil tanpa konflik. base={base} lokal={lokal} "
                            f"server={server} hasil={hasil.lines}",
                        )
                        continue
                    self.assertIn(
                        baris_,
                        terwakili,
                        f"kasus {kasus}: baris {baris_!r} dari {nama} hilang. "
                        f"base={base} lokal={lokal} server={server} hasil={hasil.lines} "
                        f"konflik={[(c.local, c.remote) for c in hasil.conflicts]}",
                    )

    def test_hasil_bersih_identik_dengan_menerapkan_kedua_suntingan(self):
        rnd = random.Random(7)
        for _ in range(150):
            # Minimal 3 baris: dengan 1 baris, "awal" dan "akhir" adalah baris yang
            # sama, jadi kedua sisi menyunting tempat yang sama dan konflik memang
            # jawaban yang benar.
            base = self._acak_teks(rnd, rnd.randrange(3, 9))
            lokal = list(base)
            server = list(base)
            lokal[0] = "lokal-awal\n"
            server[-1] = "server-akhir\n"
            hasil = sm.merge3(base, lokal, server)
            self.assertTrue(hasil.clean, f"seharusnya bersih: {base}")
            self.assertEqual(hasil.lines[0], "lokal-awal\n")
            self.assertEqual(hasil.lines[-1], "server-akhir\n")
            # Suntingan di tengah milik kedua versi tetap utuh.
            self.assertEqual(hasil.lines[1:-1], base[1:-1])


if __name__ == "__main__":
    unittest.main(verbosity=2)