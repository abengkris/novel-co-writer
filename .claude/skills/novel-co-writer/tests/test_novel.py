#!/usr/bin/env python3
"""Unit test untuk Novel Co-Writer.

Jalankan dari akar repo:  python3 tests/test_novel.py
Hanya memakai standard library, jadi jalan tanpa instalasi tambahan.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))

import detect  # noqa: E402
import novel  # noqa: E402
import publishing  # noqa: E402


class GabungTest(unittest.TestCase):
    def test_dict_bertingkat_digabung_bukan_ditimpa(self):
        bawaan = {"voice": {"rata_min": 8.5, "rata_maks": 13.5, "kata_batas": 1.0}}
        timpa = {"voice": {"rata_min": 9.0}}
        hasil = publishing.gabung(bawaan, timpa)
        self.assertEqual(hasil["voice"]["rata_min"], 9.0)
        self.assertEqual(hasil["voice"]["rata_maks"], 13.5)
        self.assertEqual(hasil["voice"]["kata_batas"], 1.0)

    def test_tidak_memutasi_sumber(self):
        bawaan = {"a": {"b": 1}}
        timpa = {"a": {"b": 2}}
        publishing.gabung(bawaan, timpa)
        self.assertEqual(bawaan["a"]["b"], 1)
        self.assertEqual(timpa["a"]["b"], 2)

    def test_nilai_bukan_dict_ditimpa(self):
        hasil = publishing.gabung({"x": 1, "y": {"z": 1}}, {"x": 5, "y": 7})
        self.assertEqual(hasil, {"x": 5, "y": 7})


class MuatTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-test-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _proyek(self, isi_json):
        (self.tmp / "novel.json").write_text(isi_json, encoding="utf-8")
        return self.tmp

    def test_voice_sebagian_tetap_punya_ambang_lain(self):
        proyek = self._proyek(json.dumps({"title": "T", "voice": {"rata_min": 9.0}}))
        cfg = novel.muat(str(proyek))
        for kunci in ("rata_min", "rata_maks", "sd_min", "p30_min", "p30_maks",
                      "pembuka_min", "kata_batas"):
            self.assertIn(kunci, cfg["voice"])
        self.assertEqual(cfg["voice"]["rata_min"], 9.0)
        self.assertEqual(cfg["voice"]["rata_maks"], novel.BAWAAN["voice"]["rata_maks"])

    def test_json_rusak_keluar_dengan_pesan_jelas(self):
        proyek = self._proyek('{"title": "T",,}')
        with self.assertRaises(SystemExit) as ctx:
            novel.muat(str(proyek))
        pesan = str(ctx.exception)
        self.assertIn("novel.json", pesan)
        self.assertIn("bukan JSON yang valid", pesan)
        self.assertIn("baris", pesan)

    def test_json_rusak_tidak_mencetak_traceback(self):
        proyek = self._proyek("{rusak")
        hasil = subprocess.run(
            [sys.executable, str(AKAR / "novel.py"), "--dir", str(proyek), "check"],
            capture_output=True, text=True,
        )
        self.assertNotEqual(hasil.returncode, 0)
        self.assertNotIn("Traceback", hasil.stderr)
        gabungan = hasil.stdout + hasil.stderr
        self.assertIn("novel.json", gabungan)

    def test_publishing_sebagian_merge_trim(self):
        proyek = self._proyek(json.dumps({"title": "T"}))
        (proyek / "publishing.json").write_text(
            json.dumps({"trim": {"width_cm": 14.0}}), encoding="utf-8")
        cfg = novel.muat(str(proyek))
        pub = publishing.muat_pub(cfg)
        self.assertEqual(pub["trim"]["width_cm"], 14.0)
        self.assertEqual(pub["trim"]["height_cm"], publishing.BAWAAN["trim"]["height_cm"])

    def test_publishing_json_rusak(self):
        proyek = self._proyek(json.dumps({"title": "T"}))
        (proyek / "publishing.json").write_text("bukan json", encoding="utf-8")
        cfg = novel.muat(str(proyek))
        with self.assertRaises(SystemExit) as ctx:
            publishing.muat_pub(cfg)
        self.assertIn("publishing.json", str(ctx.exception))


class BuildGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-build-"))
        self.proyek = self.tmp / "buku"
        subprocess.run(
            [sys.executable, str(AKAR / "novel.py"), "init", str(self.proyek),
             "--title", "T", "--author", "A"],
            check=True, capture_output=True, text=True,
        )

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_build_tanpa_pandoc_keluar_kode_2_tanpa_output(self):
        # Env minimal, bukan salinan penuh, karena tes ini hanya ingin PATH kosong.
        env = {"PATH": "/tidak-ada"}
        hasil = subprocess.run(
            [sys.executable, str(AKAR / "novel.py"), "--dir", str(self.proyek), "build"],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(hasil.returncode, 2, hasil.stdout + hasil.stderr)
        self.assertIn("pandoc", hasil.stdout)
        self.assertNotIn("Traceback", hasil.stderr)

    def test_build_tanpa_pandoc_tidak_menulis_berkas(self):
        env = {"PATH": "/tidak-ada"}
        subprocess.run(
            [sys.executable, str(AKAR / "novel.py"), "--dir", str(self.proyek), "build"],
            capture_output=True, text=True, env=env,
        )
        out = self.proyek / "output"
        ditulis = [p.name for p in out.iterdir()] if out.exists() else []
        self.assertEqual(ditulis, [], f"build parsial menulis {ditulis}")


class InitTest(unittest.TestCase):
    def test_init_menolak_folder_tidak_kosong(self):
        tmp = Path(tempfile.mkdtemp(prefix="ncw-init-"))
        try:
            (tmp / "ada.txt").write_text("x", encoding="utf-8")
            hasil = subprocess.run(
                [sys.executable, str(AKAR / "novel.py"), "init", str(tmp),
                 "--title", "T", "--author", "A"],
                capture_output=True, text=True,
            )
            self.assertEqual(hasil.returncode, 1)
            self.assertIn("tidak kosong", hasil.stdout + hasil.stderr)
            self.assertEqual((tmp / "ada.txt").read_text(encoding="utf-8"), "x")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TeksTest(unittest.TestCase):
    def test_kalimat_memisah_tiga_penanda(self):
        self.assertEqual(len(novel.kalimat("Hujan turun. Angin bertiup! Gelap sekali?")), 3)

    def test_dialog_mengambil_isi_kutip(self):
        self.assertEqual(novel.dialog('Ia berkata "halo" lalu pergi'), ["halo"])
        self.assertEqual(novel.dialog("“selamat pagi” katanya"), ["selamat pagi"])

    def test_dialog_dua_gaya_kutip_dalam_satu_teks(self):
        teks = 'Ia berkata "halo". Lalu “apa?” tanyanya.'
        self.assertEqual(novel.dialog(teks), ["halo", "apa?"])

    def test_narasi_membuang_dialog(self):
        hasil = novel.narasi('Ia berkata "halo" lalu pergi')
        self.assertNotIn("halo", hasil)
        self.assertIn("pergi", hasil)

    def test_metrik_kunci_dan_nilai(self):
        m = novel.metrik("Hujan turun deras. Angin bertiup kencang.")
        self.assertEqual(m["kalimat"], 2)
        self.assertAlmostEqual(m["rata"], 3.0)
        self.assertEqual(m["kata"], 6)

    def test_metrik_teks_kosong_tidak_error(self):
        self.assertEqual(novel.metrik("")["kalimat"], 0)

    def test_bagian_kartu(self):
        teks = "### Dilarang\nsangat, amat\n\n### Dibatasi\nsekali\n\n### Bebas\napa saja\n"
        self.assertEqual(novel.bagian_kartu(teks, "Dilarang", "Dibatasi"), ["sangat", "amat"])
        self.assertEqual(novel.bagian_kartu(teks, "Dibatasi", "Bebas"), ["sekali"])

    def test_label_snapshot_aman_untuk_nama_berkas(self):
        label = novel._label_snapshot("Halo Dunia! / uji")
        self.assertRegex(label, r"^\d{8}-\d{6}-[A-Za-z0-9_-]+$")
        self.assertNotIn("/", label)


class DetectTest(unittest.TestCase):
    def test_unit_kata_pembulatan_per_100(self):
        # Satu teks selalu dihitung minimal 1 unit, sesuai perilaku API Pangram.
        self.assertEqual(detect.unit_kata([""]), 1)
        self.assertEqual(detect.unit_kata(["kata " * 100]), 1)
        self.assertEqual(detect.unit_kata(["kata " * 101]), 2)
        self.assertEqual(detect.unit_kata(["kata " * 100, "kata " * 250]), 4)

    def test_perkiraan_harga_dan_diskon_bulk(self):
        teks = ["kata " * 100]
        unit, harga = detect.perkiraan(teks, bulk=False)
        self.assertEqual(unit, 1)
        self.assertAlmostEqual(harga, 0.05)
        _, harga_bulk = detect.perkiraan(teks, bulk=True)
        self.assertAlmostEqual(harga_bulk, 0.04)


class ContextTest(unittest.TestCase):
    """Paket konteks per bab: apa yang masuk, apa yang dibuang, dan anggarannya."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-context-"))
        self.proyek = self.tmp / "buku"
        subprocess.run(
            [sys.executable, str(AKAR / "novel.py"), "init", str(self.proyek),
             "--title", "Warung", "--author", "Uji"],
            check=True, capture_output=True, text=True,
        )
        bible = self.proyek / "bible"
        (bible / "canon-glossary.md").write_text(
            "# Canon\n\n## Nama Tokoh — Ejaan Tetap\n- Karim — \"Pak Karim\"\n\n"
            "## Harga dan Angka Tetap\n- Teh: Rp3.000\n- \"warung\" (bukan \"warkop\")\n",
            encoding="utf-8")
        (bible / "timeline.md").write_text(
            "# Timeline\n\n## Sebelum Bab 1\n- Karim membuka warung.\n\n## Per Bab\n"
            "- Bab 1 — Sabtu malam, hujan.\n- Bab 5 — RAHASIA-BAB5.\n",
            encoding="utf-8")
        (bible / "plot-threads.md").write_text(
            "# Plot\n\n| Benang | Dibuka | Harus ditutup | Status |\n|---|---|---|---|\n"
            "| Uang kurang | Bab 1 | Bab 2 | terbuka |\n"
            "| Utang lunas | Bab 1 | Bab 2 | tutup RAHASIA-TUTUP |\n",
            encoding="utf-8")
        (bible / "voice-penulis.md").write_text(
            "# Voice\n\n### Dilarang\nsangat, amat\n\n### Dibatasi\nsekali\n\n### Bebas\napa saja\n",
            encoding="utf-8")
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Warung Tutup\n\nHujan berhenti pukul delapan. Karim membuka terpal.\n\n"
            + "\n\n".join("Kalimat pendek tentang warung." for _ in range(20))
            + "\n\nIa memikirkan uang Rp12.000.\n",
            encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _jalankan(self, *argumen):
        return subprocess.run(
            [sys.executable, str(AKAR / "novel.py"), "--dir", str(self.proyek),
             "context", *[str(a) for a in argumen]],
            capture_output=True, text=True,
        )

    def _berkas(self, bab=2):
        return (self.proyek / "output" / "konteks" / f"bab-{bab:02d}.md").read_text(encoding="utf-8")

    def test_menulis_paket_konteks_lengkap(self):
        hasil = self._jalankan(2)
        self.assertEqual(hasil.returncode, 0, hasil.stdout + hasil.stderr)
        isi = self._berkas()
        self.assertIn("## Kanon", isi)
        self.assertIn("Karim", isi)
        self.assertIn("Rp3.000", isi)
        self.assertIn("## Jejak bab sebelumnya", isi)
        self.assertIn("Bab 1 — Warung Tutup", isi)
        self.assertIn("Belum ada rencana", isi)
        self.assertIn("python3 novel.py check", isi)

    def test_timeline_bab_masa_depan_tidak_ikut(self):
        self._jalankan(2)
        isi = self._berkas()
        self.assertNotIn("RAHASIA-BAB5", isi)
        self.assertIn("Bab 1", isi)

    def test_benang_yang_sudah_tutup_dibuang(self):
        self._jalankan(2)
        isi = self._berkas()
        self.assertIn("Uang kurang", isi)
        self.assertNotIn("RAHASIA-TUTUP", isi)

    def test_anggaran_kata_dipotong(self):
        hasil = self._jalankan(2, "--maks-kata", 200)
        self.assertEqual(hasil.returncode, 0)
        isi = self._berkas()
        self.assertLessEqual(len(isi.split()), 420)
        self.assertIn("dipotong", isi)

    def test_cetak_tidak_menulis_berkas(self):
        hasil = self._jalankan(2, "--cetak")
        self.assertEqual(hasil.returncode, 0)
        self.assertIn("# Konteks Bab 2", hasil.stdout)
        self.assertIn("## Kanon", hasil.stdout)
        self.assertFalse((self.proyek / "output" / "konteks").exists())

    def test_judul_dan_target_dari_rencana(self):
        scenes = self.proyek / "scenes"
        scenes.mkdir(exist_ok=True)
        (scenes / "bab-02.md").write_text(
            "# Rencana Adegan — Bab 2 — Judul Rencana\n\n## Adegan 1\n\n"
            "- POV: Karim\n- Lokasi dan waktu: Warung, malam\n- Keinginan: pulang\n"
            "- Konflik: hujan\n- Hasil: tinggal\n- Target kata: 1.200\n",
            encoding="utf-8")
        self._jalankan(2)
        isi = self._berkas()
        self.assertIn("Judul Rencana", isi)
        self.assertIn("(1200 kata)", isi)
        self.assertNotIn("Belum ada rencana", isi)

    def test_nomor_bab_tidak_valid(self):
        hasil = self._jalankan(0)
        self.assertNotEqual(hasil.returncode, 0)
        self.assertIn("Nomor bab", hasil.stdout + hasil.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
