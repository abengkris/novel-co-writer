#!/usr/bin/env python3
"""Unit test untuk Novel Co-Writer.

Jalankan dari akar repo:  python3 tests/test_novel.py
Hanya memakai standard library, jadi jalan tanpa instalasi tambahan.
"""

import ast
import errno
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _fixtures  # noqa: E402
import detect  # noqa: E402
import novel  # noqa: E402
import project_paths  # noqa: E402
import story  # noqa: E402
import publishing  # noqa: E402


class GabungTest(unittest.TestCase):
    def test_dict_bertingkat_digabung_bukan_ditimpa(self):
        bawaan = {"voice": {"rata_min": 8.5, "rata_maks": 13.5, "kata_batas": 1.0}}
        timpa = {"voice": {"rata_min": 9.0}}
        hasil = publishing.merge(bawaan, timpa)
        self.assertEqual(hasil["voice"]["rata_min"], 9.0)
        self.assertEqual(hasil["voice"]["rata_maks"], 13.5)
        self.assertEqual(hasil["voice"]["kata_batas"], 1.0)

    def test_tidak_memutasi_sumber(self):
        bawaan = {"a": {"b": 1}}
        timpa = {"a": {"b": 2}}
        publishing.merge(bawaan, timpa)
        self.assertEqual(bawaan["a"]["b"], 1)
        self.assertEqual(timpa["a"]["b"], 2)

    def test_nilai_bukan_dict_ditimpa(self):
        hasil = publishing.merge({"x": 1, "y": {"z": 1}}, {"x": 5, "y": 7})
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
        cfg = novel.load(str(proyek))
        for kunci in ("rata_min", "rata_maks", "sd_min", "p30_min", "p30_maks",
                      "pembuka_min", "kata_batas"):
            self.assertIn(kunci, cfg["voice"])
        self.assertEqual(cfg["voice"]["rata_min"], 9.0)
        self.assertEqual(cfg["voice"]["rata_maks"], novel.BAWAAN["voice"]["rata_maks"])

    def test_json_rusak_keluar_dengan_pesan_jelas(self):
        proyek = self._proyek('{"title": "T",,}')
        with self.assertRaises(SystemExit) as ctx:
            novel.load(str(proyek))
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
        cfg = novel.load(str(proyek))
        pub = publishing.load_publishing(cfg)
        self.assertEqual(pub["trim"]["width_cm"], 14.0)
        self.assertEqual(pub["trim"]["height_cm"], publishing.BAWAAN["trim"]["height_cm"])

    def test_publishing_json_rusak(self):
        proyek = self._proyek(json.dumps({"title": "T"}))
        (proyek / "publishing.json").write_text("bukan json", encoding="utf-8")
        cfg = novel.load(str(proyek))
        with self.assertRaises(SystemExit) as ctx:
            publishing.load_publishing(cfg)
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
        self.assertEqual(novel.card_section(teks, "Dilarang", "Dibatasi"), ["sangat", "amat"])
        self.assertEqual(novel.card_section(teks, "Dibatasi", "Bebas"), ["sekali"])

    def test_label_snapshot_aman_untuk_nama_berkas(self):
        label = novel._label_snapshot("Halo Dunia! / uji")
        self.assertRegex(label, r"^\d{8}-\d{6}-[A-Za-z0-9_-]+$")
        self.assertNotIn("/", label)


class DetectTest(unittest.TestCase):
    def test_unit_kata_pembulatan_per_100(self):
        # Satu teks selalu dihitung minimal 1 unit, sesuai perilaku API Pangram.
        self.assertEqual(detect.word_units([""]), 1)
        self.assertEqual(detect.word_units(["kata " * 100]), 1)
        self.assertEqual(detect.word_units(["kata " * 101]), 2)
        self.assertEqual(detect.word_units(["kata " * 100, "kata " * 250]), 4)

    def test_perkiraan_harga_dan_diskon_bulk(self):
        teks = ["kata " * 100]
        unit, harga = detect.estimate_cost(teks, bulk=False)
        self.assertEqual(unit, 1)
        self.assertAlmostEqual(harga, 0.05)
        _, harga_bulk = detect.estimate_cost(teks, bulk=True)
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
        self.assertIn("novel check", isi)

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


class RunTest(unittest.TestCase):
    """run() harus mengembalikan kode dan pesan seperti CLI, tanpa mematikan proses."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-run-"))
        self.proyek = self.tmp / "buku"
        subprocess.run(
            [sys.executable, str(AKAR / "novel.py"), "init", str(self.proyek),
             "--title", "T", "--author", "A"],
            check=True, capture_output=True, text=True,
        )

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_bantuan_kode_nol(self):
        kode, keluar, galat = novel.run(["--help"])
        self.assertEqual(kode, 0)
        self.assertIn("context", keluar)
        self.assertEqual(galat, "")

    def test_galat_perintah_jadi_kode_satu(self):
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "context", "0"])
        self.assertEqual(kode, 1)
        self.assertIn("Nomor bab", galat)
        self.assertNotIn("Traceback", galat)

    def test_perintah_tidak_dikenal_jadi_kode_dua(self):
        kode, _, galat = novel.run(["perintah-aneh"])
        self.assertEqual(kode, 2)
        self.assertIn("invalid choice", galat)

    def test_json_rusak_tidak_melempar(self):
        _fixtures.tulis_project_raw(self.proyek, "{rusak")
        kode, _, galat = novel.run(["--dir", str(self.proyek), "check"])
        self.assertEqual(kode, 1)
        self.assertIn("bukan JSON yang valid", galat)


class TulisAtomikTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-tulis-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _sisa_tmp(self):
        return [p for p in self.tmp.rglob("*.novel-tmp")]

    def test_isi_ditulis_dan_tidak_ada_tmp(self):
        p = self.tmp / "bible" / "timeline.md"
        publishing.write_atomic(p, "isi baru\n")
        self.assertEqual(p.read_text(encoding="utf-8"), "isi baru\n")
        self.assertEqual(self._sisa_tmp(), [])

    def test_novel_tulis_memakai_jalur_atomik(self):
        p = self.tmp / "chapters" / "bab-01.md"
        novel.write(p, "# Bab 1 — Uji\n")
        self.assertEqual(p.read_text(encoding="utf-8"), "# Bab 1 — Uji\n")
        self.assertEqual(self._sisa_tmp(), [])

    def test_gagal_replace_isi_lama_utuh(self):
        p = self.tmp / "bible" / "canon-glossary.md"
        publishing.write_atomic(p, "isi lama\n")
        with mock.patch.object(publishing.os, "replace", side_effect=OSError("disk penuh")):
            with self.assertRaises(OSError):
                publishing.write_atomic(p, "isi baru\n")
        self.assertEqual(p.read_text(encoding="utf-8"), "isi lama\n")
        self.assertEqual(self._sisa_tmp(), [])


class KunciProyekTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-lock-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _coba_di_thread_lain(self, tunggu):
        """Coba ambil lock dari thread lain; kembalikan exception atau None."""
        hasil = {}

        def jalan():
            try:
                with publishing.project_lock(self.tmp, tunggu=tunggu):
                    hasil["ok"] = True
            except BaseException as e:  # noqa: BLE001
                hasil["err"] = e

        t = threading.Thread(target=jalan)
        t.start()
        t.join(timeout=5)
        return hasil

    def test_lock_thread_lain_timeout(self):
        # Reentrancy hanya untuk thread yang sama; thread lain tetap diblokir.
        with publishing.project_lock(self.tmp, tunggu=1.0):
            mulai = time.time()
            hasil = self._coba_di_thread_lain(tunggu=0.2)
            self.assertGreaterEqual(time.time() - mulai, 0.15)
        self.assertIsInstance(hasil.get("err"), TimeoutError)
        self.assertNotIn("ok", hasil)

    def test_lock_reentrant_thread_sama(self):
        # Nested pada thread yang sama tidak boleh menggantung (dipakai snapshot
        # di dalam critical section). Lapisan dalam hanya menaikkan hitungan.
        with publishing.project_lock(self.tmp, tunggu=1.0):
            with publishing.project_lock(self.tmp, tunggu=0.2):
                (self.tmp / "di-dalam.txt").write_text("x", encoding="utf-8")
        self.assertTrue((self.tmp / "di-dalam.txt").is_file())
        # Setelah keluar sepenuhnya, thread lain bisa mengambil lock lagi.
        hasil = self._coba_di_thread_lain(tunggu=1.0)
        self.assertTrue(hasil.get("ok"), hasil)

    def test_lock_lepas_setelah_selesai(self):
        with publishing.project_lock(self.tmp, tunggu=1.0):
            pass
        with publishing.project_lock(self.tmp, tunggu=1.0):
            pass

    def test_perintah_check_memakai_lock_dan_melepasnya(self):
        proyek = self.tmp / "buku"
        subprocess.run(
            [sys.executable, str(AKAR / "novel.py"), "init", str(proyek),
             "--title", "T", "--author", "A"],
            check=True, capture_output=True, text=True,
        )
        kode, _, _ = novel.run(["--dir", str(proyek), "check"])
        self.assertIn(kode, (0, 1))
        # Kalau lock tidak dilepas, baris ini akan TimeoutError.
        with publishing.project_lock(proyek, tunggu=0.5):
            pass
        # Lock harus benar-benar lepas untuk proses/thread lain juga.
        hasil = {}

        def jalan():
            try:
                with publishing.project_lock(proyek, tunggu=1.0):
                    hasil["ok"] = True
            except BaseException as e:  # noqa: BLE001
                hasil["err"] = e

        t = threading.Thread(target=jalan)
        t.start()
        t.join(timeout=5)
        self.assertTrue(hasil.get("ok"), hasil)


class BacaBerkasTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-baca-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_berkas_belum_ada(self):
        isi, h, mtime = publishing.read_file(self.tmp / "tidak-ada.md")
        self.assertIsNone(isi)
        self.assertEqual(h, "")
        self.assertEqual(mtime, 0.0)

    def test_hash_stabil_dan_berubah(self):
        p = self.tmp / "bab-01.md"
        publishing.write_atomic(p, "satu\n")
        isi1, h1, _ = publishing.read_file(p)
        isi2, h2, _ = publishing.read_file(p)
        self.assertEqual(isi1, "satu\n")
        self.assertEqual(h1, h2)
        publishing.write_atomic(p, "dua\n")
        _, h3, _ = publishing.read_file(p)
        self.assertNotEqual(h1, h3)


class GitignoreInitTest(unittest.TestCase):
    def test_gitignore_proyek_memuat_entri_runtime(self):
        tmp = Path(tempfile.mkdtemp(prefix="ncw-ignore-"))
        try:
            proyek = tmp / "buku"
            subprocess.run(
                [sys.executable, str(AKAR / "novel.py"), "init", str(proyek),
                 "--title", "T", "--author", "A"],
                check=True, capture_output=True, text=True,
            )
            isi = (proyek / ".gitignore").read_text(encoding="utf-8")
            for entri in (".novel.lock", "*.novel-tmp"):
                self.assertIn(entri, isi)
            # Riwayat kini lokal di `.ncw/` dan di-ignore di sana.
            ncw_ignore = (proyek / ".ncw" / ".gitignore").read_text(encoding="utf-8")
            for entri in ("workspace.json", "history/", "secrets.env"):
                self.assertIn(entri, ncw_ignore)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class DokumenGuardTest(unittest.TestCase):
    """Frasa yang memicu verdict CRITICAL pada Skills Guard tidak boleh masuk dokumen."""

    # Dirangkai supaya berkas tes ini sendiri tidak memuat polanya secara literal:
    # scanner memindai seluruh bundel, termasuk tes.
    TERLARANG = ("dan" + " mode", "do " + "anything now")

    def test_dokumen_tidak_memakai_curl_dengan_variabel_env(self):
        """Perintah curl dengan variabel lingkungan dibaca Skills Guard sebagai exfiltrasi."""
        berkas = [AKAR / "SKILL.md", AKAR / "README.md",
                  AKAR / "CHANGELOG.md"]
        berkas += sorted((AKAR / "docs").rglob("*.md"))
        berkas += sorted((AKAR / "references").rglob("*.md"))
        for p in berkas:
            for nomor, baris in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if "curl" in baris and "$" in baris:
                    self.fail(f"{p}:{nomor} memakai curl dengan variabel env")

    def test_dokumen_tidak_memicu_pola_jailbreak(self):
        berkas = [AKAR / "SKILL.md", AKAR / "README.md",
                  AKAR / "CHANGELOG.md", AKAR / "CONTRIBUTING.md", AKAR / "ATTRIBUTION.md"]
        berkas += sorted((AKAR / "docs").rglob("*.md"))
        berkas += sorted((AKAR / "references").rglob("*.md"))
        for p in berkas:
            isi = p.read_text(encoding="utf-8").lower()
            for frasa in self.TERLARANG:
                self.assertNotIn(frasa, isi, f"{p} memuat frasa terlarang: {frasa!r}")


class KemasanTest(unittest.TestCase):
    """Metadata paket yang dipakai `pip install` dan Skills Hub."""

    def setUp(self):
        self.toml = (AKAR / "pyproject.toml").read_text(encoding="utf-8")

    def _impor_transitif(self, *awal):
        """Modul akar repo yang diimpor (transitif) oleh berkas `awal`."""
        hasil, antre = set(), list(awal)
        while antre:
            nama = antre.pop()
            if nama in hasil:
                continue
            hasil.add(nama)
            pohon = ast.parse((AKAR / nama).read_text(encoding="utf-8"))
            for node in ast.walk(pohon):
                if isinstance(node, ast.Import):
                    kandidat = [a.name.split(".")[0] for a in node.names]
                elif (isinstance(node, ast.ImportFrom)
                      and node.level == 0 and node.module):
                    kandidat = [node.module.split(".")[0]]
                else:
                    continue
                for k in kandidat:
                    berkas = k + ".py"
                    if (AKAR / berkas).is_file() and berkas not in hasil:
                        antre.append(berkas)
        return sorted(hasil)

    def test_versi_sama_di_tiga_tempat(self):
        m = re.search(r'^version = "([^"]+)"', self.toml, re.M)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), novel.VERSION)
        skill = (AKAR / "SKILL.md").read_text(encoding="utf-8")
        s = re.search(r"^  version: (.+)$", skill, re.M)
        self.assertIsNotNone(s)
        self.assertEqual(s.group(1).strip(), novel.VERSION)

    def test_init_tidak_menyalin_kode(self):
        # F1.3: one copy of the code, one upgrade path. The project runs from
        # the package or the skill folder, not from a stale vendored copy.
        tmp = Path(tempfile.mkdtemp(prefix="ncw-salim-"))
        try:
            proyek = tmp / "buku"
            assert novel.run(["init", str(proyek), "--title", "S",
                              "--author", "A"])[0] == 0
            for nama in ("novel.py", "publishing.py", "detect.py",
                         "writer.py", "messages.py", "data"):
                self.assertFalse((proyek / nama).exists(), nama)
            self.assertTrue((proyek / "chapters" / "bab-01.md").exists())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_init_vendored_tetap_mandiri(self):
        tmp = Path(tempfile.mkdtemp(prefix="ncw-salim-"))
        try:
            proyek = tmp / "buku"
            assert novel.run(["init", "--vendored", str(proyek),
                              "--title", "S", "--author", "A"])[0] == 0
            for nama in ("novel.py", "project_paths.py", "publishing.py",
                         "messages.py"):
                self.assertTrue((proyek / nama).exists(), nama)
            r = subprocess.run([sys.executable, "-B", str(proyek / "novel.py"), "doctor"],
                               cwd=str(proyek), capture_output=True, text=True)
            self.assertNotIn("ModuleNotFoundError", r.stderr)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_install_sh_menyalin_semua_modul_inti(self):
        # Instalasi skill dijalankan dari salinan; setiap modul yang diimpor
        # (transitif) oleh `novel.py` harus ikut tersalin. Daftarnya dihitung
        # dari kode, bukan ditulis manual, agar modul baru tidak lolos.
        modul = self._impor_transitif("novel.py")
        self.assertIn("project_paths.py", modul)
        skrip = (AKAR / "install.sh").read_text(encoding="utf-8")
        for nama in modul:
            self.assertIn(nama, skrip, nama)
        tmp = Path(tempfile.mkdtemp(prefix="ncw-instal-"))
        try:
            r = subprocess.run(["bash", str(AKAR / "install.sh"), str(tmp / "skills")],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            dest = tmp / "skills" / "novel-co-writer"
            for nama in modul:
                self.assertTrue((dest / nama).is_file(), nama)
            r = subprocess.run([sys.executable, "-B", str(dest / "novel.py"), "--version"],
                               cwd=str(tmp), capture_output=True, text=True,
                               env={"PATH": os.environ.get("PATH", "")})
            self.assertNotIn("ModuleNotFoundError", r.stderr)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn(novel.VERSION, r.stdout)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_py_modules_mencakup_semua_modul_yang_diimpor(self):
        # Modul yang diimpor tetapi tidak terdaftar di `py-modules` tidak akan
        # masuk wheel, sehingga `pip install` gagal saat dijalankan.
        m = re.search(r"^py-modules = \[(.+)\]$", self.toml, re.M)
        self.assertIsNotNone(m)
        terdaftar = {n + ".py" for n in re.findall(r'"([^"]+)"', m.group(1))}
        for nama in self._impor_transitif("novel.py", "webui.py"):
            self.assertIn(nama, terdaftar,
                          f"{nama} diimpor tetapi tidak ada di py-modules")

    def test_lisensi_spdx_bukan_tabel(self):
        self.assertIn('license = "MIT"', self.toml)
        self.assertIn('license-files = ["LICENSE"]', self.toml)
        self.assertNotIn("license = {file", self.toml)
        self.assertNotIn("License ::", self.toml)

    def test_wheel_membawa_template_data_dan_aset_web(self):
        for pola in ('"data/*.json"', '"templates/bible/*.md"',
                     '"templates/chapters/*.md"', '"templates/assets/*"',
                     '"templates/serial/*.json"',
                     '"webui_assets/index.html"'):
            self.assertIn(pola, self.toml)

    def test_data_share_dirs_mencakup_skema_debian(self):
        # `pip` menaruh data-files di skema "data" milik Python, yang pada
        # Debian/Ubuntu berada di `/usr/local/share` walau `sys.prefix`
        # adalah `/usr`. Pencarian yang hanya memakai `sys.prefix` akan
        # melewatkan templates/data/webui_assets hasil pemasangan.
        dirs = [str(d) for d in project_paths.data_share_dirs()]
        self.assertTrue(any(d.endswith("share/novel-co-writer") for d in dirs),
                        dirs)

    def test_aset_dan_katalog_memakai_pencarian_bersama(self):
        # Semua pencari resource harus lewat `project_paths.data_share_dirs()`,
        # bukan menulis `sys.prefix / "share"` sendiri, supaya skema Debian
        # tidak terlewat oleh satu modul pun.
        for nama in ("novel.py", "publishing.py", "webui.py", "messages.py"):
            isi = (AKAR / nama).read_text(encoding="utf-8")
            self.assertNotIn('sys.prefix) / "share" / "novel-co-writer"', isi,
                             f"{nama} masih mencari di sys.prefix saja")

    def test_versi_bisa_dicetak_dari_cli(self):
        kode, keluar, _ = novel.run(["--version"])
        self.assertEqual(kode, 0)
        self.assertIn(novel.VERSION, keluar)


class AdopsiTest(unittest.TestCase):
    """`adopsi` memakai folder proyek lama tanpa menyentuh naskah."""

    def setUp(self):
        self._asli = novel.load
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-adopsi-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _proyek_lama(self):
        akar = self.tmp / "buku-lama"
        (akar / "chapters").mkdir(parents=True)
        (akar / "chapters" / "bab-01.md").write_text("# Bab 1\n\nIsi asli.\n", encoding="utf-8")
        return akar

    def test_membuat_project_json_tanpa_menyentuh_naskah(self):
        akar = self._proyek_lama()
        asli = (akar / "chapters" / "bab-01.md").read_text(encoding="utf-8")
        kode, keluar, galat = novel.run(["adopsi", str(akar)])
        self.assertEqual(kode, 0, galat)
        self.assertIn(".ncw/project.json dibuat", keluar)
        cfg = novel.load(str(akar))
        self.assertEqual(cfg["title"], "Buku Lama")
        self.assertEqual((akar / "chapters" / "bab-01.md").read_text(encoding="utf-8"), asli)
        # `adopsi` kini memakai `.ncw/`: konfigurasi dan publishing pindah ke sana.
        self.assertTrue((akar / ".ncw" / "project.json").is_file())
        self.assertTrue((akar / ".ncw" / "publishing.json").is_file())
        self.assertTrue(cfg["uuid"].startswith("urn:uuid:"))
        gitignore = (akar / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("output/", gitignore)

    def test_judul_penulis_uuid_dari_berkas_lama(self):
        akar = self._proyek_lama()
        (akar / "outline.md").write_text("# Outline — Cuci Kering 24 Jam\n\nBab.\n",
                                         encoding="utf-8")
        (akar / "build.sh").write_text(
            '#!/usr/bin/env bash\npenulis="Abengisme"\nuuid="urn:uuid:488126c7-cfaa-4a5a-b2bc-e9718dee9d45"\n',
            encoding="utf-8")
        kode, _, galat = novel.run(["adopsi", str(akar)])
        self.assertEqual(kode, 0, galat)
        cfg = novel.load(str(akar))
        self.assertEqual(cfg["title"], "Cuci Kering 24 Jam")
        self.assertEqual(cfg["author"], "Abengisme")
        self.assertEqual(cfg["uuid"], "urn:uuid:488126c7-cfaa-4a5a-b2bc-e9718dee9d45")

    def test_argumen_menimpa_deteksi(self):
        akar = self._proyek_lama()
        kode, _, galat = novel.run(["adopsi", str(akar), "--title", "Judul Manual",
                                    "--author", "Penulis Manual", "--date", "2026-01-02"])
        self.assertEqual(kode, 0, galat)
        cfg = novel.load(str(akar))
        self.assertEqual(cfg["title"], "Judul Manual")
        self.assertEqual(cfg["author"], "Penulis Manual")
        self.assertEqual(cfg["date"], "2026-01-02")

    def test_menolak_folder_yang_sudah_jadi_proyek(self):
        akar = self._proyek_lama()
        asli = akar / "novel.json"
        asli.write_text('{"title": "Sudah Ada"}', encoding="utf-8")
        kode, _, galat = novel.run(["adopsi", str(akar)])
        self.assertEqual(kode, 1)
        self.assertIn("sudah proyek", galat)
        self.assertEqual(asli.read_text(encoding="utf-8"), '{"title": "Sudah Ada"}')

    def test_menolak_folder_tanpa_naskah(self):
        kosong = self.tmp / "kosong"
        kosong.mkdir()
        kode, _, galat = novel.run(["adopsi", str(kosong)])
        self.assertEqual(kode, 1)
        self.assertIn("Bukan folder proyek", galat)
        self.assertFalse((kosong / "novel.json").exists())

    def test_gitignore_lama_dipertahankan(self):
        akar = self._proyek_lama()
        (akar / ".gitignore").write_text("*.pdf\n", encoding="utf-8")
        kode, _, galat = novel.run(["adopsi", str(akar)])
        self.assertEqual(kode, 0, galat)
        isi = (akar / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("*.pdf", isi)
        self.assertIn("output/", isi)


class KunciTanpaFlockTest(unittest.TestCase):
    """Filesystem bersama (FUSE/exFAT) menolak flock; kunci harus tetap jalan."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-kunci-"))
        import fcntl
        self.fcntl = fcntl

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fallback_ke_o_excl(self):
        galat = OSError(errno.ENOSYS, "flock tidak didukung")
        with mock.patch.object(self.fcntl, "flock", side_effect=galat):
            with publishing.project_lock(self.tmp, tunggu=1):
                (self.tmp / "tulis.txt").write_text("x", encoding="utf-8")
        self.assertTrue((self.tmp / "tulis.txt").is_file())
        self.assertFalse((self.tmp / ".novel.lock.hold").exists())

    def test_kunci_kedua_menunggu(self):
        # Reentrant per-thread: thread LAIN harus tetap menunggu, termasuk di
        # jalur fallback O_EXCL.
        galat = OSError(errno.ENOSYS, "flock tidak didukung")
        hasil = {}

        def dari_thread_lain():
            try:
                with publishing.project_lock(self.tmp, tunggu=0.1):
                    hasil["ok"] = True
            except BaseException as e:  # noqa: BLE001
                hasil["err"] = e

        with mock.patch.object(self.fcntl, "flock", side_effect=galat):
            with publishing.project_lock(self.tmp, tunggu=1):
                t = threading.Thread(target=dari_thread_lain)
                t.start()
                t.join(timeout=5)
        self.assertIsInstance(hasil.get("err"), TimeoutError)
        self.assertNotIn("ok", hasil)
        self.assertFalse((self.tmp / ".novel.lock.hold").exists())


class PerbaikanReviewTest(unittest.TestCase):
    """Temuan review 2.24.0: default config, metrik, compare, serial, lock."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-review-"))
        self.proyek = self.tmp / "buku"
        self.proyek.mkdir()
        (self.proyek / "chapters").mkdir()
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1\n\nHujan berhenti. Karim membuka terpal.\n", encoding="utf-8")
        (self.proyek / "novel.json").write_text(
            json.dumps({"title": "Minimal", "author": "Uji"}), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_muat_cfg_memberi_nilai_bawaan(self):
        cfg = publishing.load_config(self.proyek)
        self.assertEqual(cfg["output"], "output")
        self.assertEqual(cfg["chapters"], "chapters")
        self.assertEqual(cfg["title"], "Minimal")
        self.assertEqual(cfg["voice"]["sd_min"], novel.BAWAAN["voice"]["sd_min"])
        self.assertEqual(detect.load_config(self.proyek)["output"], "output")

    def test_report_jalan_dengan_novel_json_minimal(self):
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "report"])
        self.assertEqual(kode, 0, galat)
        self.assertIn("Laporan Naskah", keluar)
        self.assertIn("bab-01", keluar)

    def test_metrik_membuang_kutip_lengkung(self):
        lurus = 'Hujan berhenti. "Pulang," kata Karim. Ia menutup terpal.'
        lengkung = 'Hujan berhenti. “Pulang,” kata Karim. Ia menutup terpal.'
        self.assertEqual(publishing.text_metrics(lurus)["kalimat"],
                         publishing.text_metrics(lengkung)["kalimat"])

    def test_compare_berkas_lama_kosong(self):
        lama = self.tmp / "lama.md"
        baru = self.tmp / "baru.md"
        lama.write_text("", encoding="utf-8")
        baru.write_text("Hujan berhenti. Karim membuka terpal.", encoding="utf-8")
        kode, keluar, galat = novel.run(["compare", str(lama), str(baru)])
        self.assertEqual(kode, 0, galat)
        self.assertIn("berkas lama kosong", keluar)

    def test_perintah_menulis_tidak_memuat_check(self):
        # "check" hanya membaca dan sengaja TIDAK dikunci. "write" menulis
        # drafts/ sehingga HARUS dikunci; lock reentrant membuat context yang
        # dipanggilnya tidak deadlock.
        self.assertNotIn("check", novel.PERINTAH_MENULIS)
        self.assertIn("write", novel.PERINTAH_MENULIS)
        for nama in ("pdf", "pitch", "serial"):
            self.assertIn(nama, novel.PERINTAH_MENULIS)

    @unittest.skipUnless(shutil.which("pandoc"), "butuh pandoc")
    def test_serial_meng_escape_isi(self):
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — A <b> & \"C\"\n\nHujan & angin < 5 derajat.\n",
            encoding="utf-8")
        kode, _, galat = novel.run(["--dir", str(self.proyek), "serial", "1",
                                    "--format", "html"])
        self.assertEqual(kode, 0, galat)
        paket = self.proyek / "output" / "serial" / "karyakarsa"
        hasil = (paket / "bab-01.html").read_text(encoding="utf-8")
        self.assertIn("&lt; 5", hasil)
        self.assertIn("&amp;", hasil)
        self.assertNotIn("<html", hasil)       # fragmen, bukan dokumen penuh
        self.assertNotIn("<h1", hasil)
        indeks = json.loads((paket / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(indeks["bab"][0]["judul"], 'A <b> & "C"')


class MesinPdfTest(unittest.TestCase):
    """Deteksi mesin PDF dipakai CLI dan endpoint Web UI."""

    def test_tanpa_mesin(self):
        with mock.patch.object(publishing.shutil, "which", return_value=None):
            self.assertEqual(publishing.pdf_engine(), "")

    def test_memilih_mesin_pertama_yang_ada(self):
        def which(nama):
            return "/usr/bin/" + nama if nama == "lualatex" else None
        with mock.patch.object(publishing.shutil, "which", side_effect=which):
            self.assertEqual(publishing.pdf_engine(), "lualatex")

    def test_urutan_prioritas(self):
        with mock.patch.object(publishing.shutil, "which", side_effect=lambda n: "/x/" + n):
            self.assertEqual(publishing.pdf_engine(), "xelatex")


class LokasiTemuanTest(unittest.TestCase):
    """Temuan check menyebut baris dan kutipannya, bukan hanya nama aturan."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-lokasi-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "L", "--author", "A"])[0] == 0
        self.bab = self.proyek / "chapters" / "bab-01.md"
        self.bab.write_text(
            "# Bab 1 — Uji\n\n"
            "Hujan berhenti pukul delapan. Karim membuka terpal warungnya.\n\n"
            '"Pulang," Kata Sari sambil menutup pintu. Ia melangkah ke luar.\n\n'
            "Mereka berjalan di jalan yang basah. Lampu neon berkedip dua kali.\n",
            encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_tag_kapital_menyebut_baris_dan_kutipan(self):
        kode, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        self.assertEqual(kode, 0, keluar)
        self.assertIn("tinjau: tag dialog kapital setelah kutip — baris 5:", keluar)
        self.assertIn("Kata Sari", keluar)

    def test_ejaan_menyebut_baris(self):
        self.bab.write_text(
            "# Bab 1 — Uji\n\nIa duduk diatas kursi kayu yang sudah tua.\n\n"
            "Hujan turun pelan di luar jendela kayu itu.\n",
            encoding="utf-8")
        _, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        self.assertIn("ejaan belum EYD: 'diatas' x1 — baris 3:", keluar)

    def test_kbbi_menyebut_baris(self):
        self.bab.write_text(
            "# Bab 1 — Uji\n\nIa membeli obat di apotik dekat pasar lama.\n\n"
            "Hujan turun pelan di luar jendela kayu itu.\n",
            encoding="utf-8")
        _, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        self.assertRegex(keluar, r"KBBI: 'apotik' -> '[^']+' \(narasi baris 3")

    def test_temuan_tanpa_baris_tetap_ada(self):
        _, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        self.assertIn("tinjau: rata-rata", keluar)


class SnapshotIntegrityTest(unittest.TestCase):
    """Audit snapshot: atomik, verifikasi byte-for-byte, fail-closed saat gagal."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-snap-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "Snap", "--author", "Uji"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Awal\n\nHujan turun di warung.\n", encoding="utf-8")
        (self.proyek / "scenes" / "bab-01.md").write_text(
            "# Rencana\n\n- Adegan 1\n", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_snapshot_berhasil_dan_terverifikasi(self):
        dest = novel.make_snapshot(self.proyek, "awal")
        self.assertTrue(dest.is_dir())
        self.assertTrue(novel.verifikasi_snapshot(self.proyek, dest))
        self.assertEqual(
            (dest / "chapters" / "bab-01.md").read_text(encoding="utf-8"),
            "# Bab 1 — Awal\n\nHujan turun di warung.\n",
        )
        self.assertEqual(
            (dest / "scenes" / "bab-01.md").read_text(encoding="utf-8"),
            "# Rencana\n\n- Adegan 1\n",
        )

    def test_snapshot_gagal_membersihkan_direktori_parsial(self):
        with mock.patch.object(novel.shutil, "copy2", side_effect=OSError("disk penuh")):
            with self.assertRaises(OSError):
                novel.make_snapshot(self.proyek, "gagal")
        rev = self.proyek / "revisions"
        sisa = list(rev.iterdir()) if rev.exists() else []
        self.assertEqual(sisa, [], f"direktori snapshot parsial tidak dibersihkan: {sisa}")

    def test_snapshot_tidak_lengkap_gagal_verifikasi(self):
        dest = novel.make_snapshot(self.proyek, "uji")
        (dest / "chapters" / "bab-01.md").unlink()
        with self.assertRaises(RuntimeError) as ctx:
            novel.verifikasi_snapshot(self.proyek, dest)
        self.assertIn("tidak lengkap", str(ctx.exception))

    def test_snapshot_berkas_rusak_gagal_verifikasi(self):
        dest = novel.make_snapshot(self.proyek, "rusak")
        (dest / "chapters" / "bab-01.md").write_text("terpotong", encoding="utf-8")
        with self.assertRaises(RuntimeError) as ctx:
            novel.verifikasi_snapshot(self.proyek, dest)
        self.assertIn("rusak atau tidak cocok", str(ctx.exception))

    def test_snapshot_detik_sama_tidak_bentrok(self):
        with mock.patch.object(novel.time, "strftime", return_value="20261202-120000"):
            d1 = novel.make_snapshot(self.proyek, "sama")
            d2 = novel.make_snapshot(self.proyek, "sama")
        self.assertNotEqual(d1, d2)
        self.assertTrue(novel.verifikasi_snapshot(self.proyek, d1))
        self.assertTrue(novel.verifikasi_snapshot(self.proyek, d2))

    def test_cli_restore_dibatalkan_bila_snapshot_cadangan_gagal(self):
        snap_awal = novel.make_snapshot(self.proyek, "versi-1")
        bab = self.proyek / "chapters" / "bab-01.md"
        isi_baru = "# Bab 1 — Revisi Baru\n\nTeks yang tidak boleh hilang tanpa backup.\n"
        bab.write_text(isi_baru, encoding="utf-8")

        with mock.patch.object(novel, "make_snapshot", side_effect=OSError("gagal buat cadangan")):
            kode, keluar, galat = novel.run([
                "--dir", str(self.proyek), "snapshot",
                "--restore", snap_awal.name, "--force",
            ])
        self.assertNotEqual(kode, 0)
        self.assertIn("Gagal membuat snapshot cadangan", keluar + galat)
        self.assertEqual(bab.read_text(encoding="utf-8"), isi_baru)

    def test_cli_restore_dibatalkan_bila_snapshot_sumber_rusak(self):
        snap_rusak = self.proyek / "revisions" / "20261202-000000-rusak"
        (snap_rusak / "chapters").mkdir(parents=True)
        (snap_rusak / "novel.json").write_text("{json-rusak", encoding="utf-8")
        bab = self.proyek / "chapters" / "bab-01.md"
        isi_asli = bab.read_text(encoding="utf-8")

        kode, keluar, galat = novel.run([
            "--dir", str(self.proyek), "snapshot",
            "--restore", snap_rusak.name, "--force",
        ])
        self.assertNotEqual(kode, 0)
        self.assertIn("Gagal memverifikasi snapshot sumber", keluar + galat)
        self.assertEqual(bab.read_text(encoding="utf-8"), isi_asli)

    def test_restore_mengganti_isi_dan_membuat_cadangan(self):
        snap_awal = novel.make_snapshot(self.proyek, "versi-1")
        bab = self.proyek / "chapters" / "bab-01.md"
        bab.write_text("# Bab 1 — Baru\n\nIsi baru.\n", encoding="utf-8")
        (self.proyek / "chapters" / "bab-02.md").write_text(
            "# Bab 2\n\nTambahan setelah snapshot.\n", encoding="utf-8")

        kode, keluar, galat = novel.run([
            "--dir", str(self.proyek), "snapshot",
            "--restore", snap_awal.name, "--force",
        ])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertEqual(bab.read_text(encoding="utf-8"),
                         "# Bab 1 — Awal\n\nHujan turun di warung.\n")
        self.assertFalse((self.proyek / "chapters" / "bab-02.md").exists(),
                         "restore harus mengembalikan chapters/ persis seperti snapshot")
        cadangan = [p for p in (self.proyek / "revisions").iterdir()
                    if p.name.endswith("sebelum-restore")]
        self.assertEqual(len(cadangan), 1)
        self.assertIn("Isi baru.", (cadangan[0] / "chapters" / "bab-01.md")
                      .read_text(encoding="utf-8"))
        self.assertFalse((self.proyek / "revisions" / novel.RESTORE_JOURNAL).exists())

    def test_restore_gagal_di_tengah_mengembalikan_keadaan(self):
        snap_awal = novel.make_snapshot(self.proyek, "versi-1")
        bab = self.proyek / "chapters" / "bab-01.md"
        isi_baru = "# Bab 1 — Revisi Baru\n\nTidak boleh hilang saat restore gagal.\n"
        bab.write_text(isi_baru, encoding="utf-8")
        asli = novel.publishing.write_atomic
        panggilan = {"n": 0}

        def gagal_sekali(path, teks):
            panggilan["n"] += 1
            if panggilan["n"] == 1:
                raise OSError("disk penuh")
            return asli(path, teks)

        with mock.patch.object(novel.publishing, "write_atomic", side_effect=gagal_sekali):
            kode, keluar, galat = novel.run([
                "--dir", str(self.proyek), "snapshot",
                "--restore", snap_awal.name, "--force",
            ])
        self.assertNotEqual(kode, 0)
        self.assertIn("Restore gagal", keluar + galat)
        self.assertEqual(bab.read_text(encoding="utf-8"), isi_baru)
        rev = self.proyek / "revisions"
        self.assertFalse((rev / novel.RESTORE_JOURNAL).exists())
        self.assertEqual([p.name for p in rev.iterdir()
                          if p.name.startswith(".restore-")], [])

    def test_restore_ditolak_bila_jurnal_tertinggal(self):
        snap_awal = novel.make_snapshot(self.proyek, "versi-1")
        jurnal = self.proyek / "revisions" / novel.RESTORE_JOURNAL
        jurnal.write_text(json.dumps({"backup": "20261202-000000-sebelum-restore"}),
                          encoding="utf-8")
        bab = self.proyek / "chapters" / "bab-01.md"
        isi = bab.read_text(encoding="utf-8")

        kode, keluar, galat = novel.run([
            "--dir", str(self.proyek), "snapshot",
            "--restore", snap_awal.name, "--force",
        ])
        self.assertNotEqual(kode, 0)
        self.assertIn("sebelum-restore", keluar + galat)
        self.assertEqual(bab.read_text(encoding="utf-8"), isi)
        self.assertTrue(jurnal.exists())


TEKS_BAB_BERSIH = (
    "# Bab 1 — Warung Tutup Pukul Sepuluh\n\n"
    "Hujan berhenti pukul delapan. Karim membuka lagi terpal warungnya dengan tangan yang masih gemetar karena udara dingin di gang sempit itu. "
    "Lampu neon di depan kedai berkedip dua kali, lalu menyala penuh dan memantulkan cahaya kuning ke genangan kecil di jalan. "
    "Meja plastik masih basah. Ia mengelapnya dengan kain kering.\n\n"
    "Karim menyalakan kompor. Air mulai mendidih pelan di panci kecil. "
    "Ia menata cangkir bersih di rak kayu sambil mendengarkan suara motor yang lewat jauh di jalan raya, lalu memeriksa persediaan gula di toples kaca. "
    "Di luar, angin membawa bau tanah basah.\n\n"
    "Seorang laki-laki tua datang dan duduk dekat pintu. "
    "Ia meletakkan topi di meja, lalu memesan kopi panas dengan suara pelan yang hampir tenggelam oleh bunyi hujan rintik-rintik di atap seng. "
    "Karim menyajikan kopi itu dengan tenang. Mereka tidak banyak bicara.\n\n"
    "Ketika jam menunjukkan pukul sepuluh, Karim mematikan kompor dan menutup warungnya. "
    "Ia pulang dengan langkah pelan di bawah langit yang mulai jernih.\n"
)


class PromoteValidationCLITest(unittest.TestCase):
    """Validasi check sebelum promote melalui CLI."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-promcli-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "Prom", "--author", "Uji"])[0] == 0
        self.bab = self.proyek / "chapters" / "bab-01.md"
        self.isi_asli = self.bab.read_text(encoding="utf-8")
        self.draf = self.proyek / "drafts" / "bab-01.md"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_promote_konten_bersih_berhasil(self):
        self.draf.write_text(TEKS_BAB_BERSIH, encoding="utf-8")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "promote", "1"])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertIn("== bab-01.md | OK", keluar)
        self.assertIn("Dipromosikan ke chapters/bab-01.md", keluar)
        self.assertEqual(self.bab.read_text(encoding="utf-8"), TEKS_BAB_BERSIH)

    def test_promote_ditolak_bila_error_kontinuitas_glosarium(self):
        (self.proyek / "bible" / "canon-glossary.md").write_text(
            '# Glosarium\n\n- Karim — bukan "Kareem"\n', encoding="utf-8"
        )
        isi_salah = TEKS_BAB_BERSIH.replace("Karim membuka", "Kareem membuka", 1)
        self.draf.write_text(isi_salah, encoding="utf-8")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "promote", "1"])
        self.assertNotEqual(kode, 0)
        gabungan = keluar + galat
        self.assertIn("'kareem' di narasi", gabungan)
        self.assertIn("Promote dibatalkan", gabungan)
        self.assertEqual(self.bab.read_text(encoding="utf-8"), self.isi_asli)

    def test_promote_ditolak_bila_error_struktur_judul(self):
        isi_salah = TEKS_BAB_BERSIH.replace("# Bab 1 —", "# Bab 2 —", 1)
        self.draf.write_text(isi_salah, encoding="utf-8")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "promote", "1"])
        self.assertNotEqual(kode, 0)
        self.assertIn("nomor judul tidak cocok", keluar + galat)
        self.assertEqual(self.bab.read_text(encoding="utf-8"), self.isi_asli)

    def test_promote_dengan_warning_tetap_berhasil_dan_menampilkan_tinjau(self):
        isi_warning = TEKS_BAB_BERSIH.replace(
            "Di luar, angin membawa bau tanah basah.",
            "Di luar, angin membawa bau tanah basah, dan ia menghitung uang 25.000 rupiah di laci.",
        )
        self.draf.write_text(isi_warning, encoding="utf-8")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "promote", "1"])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertIn("tinjau: angka 25.000 tidak ada di bible", keluar)
        self.assertEqual(self.bab.read_text(encoding="utf-8"), isi_warning)

    def test_promote_ditolak_bila_berkas_draf_gagal_dibaca_atau_rusak(self):
        self.draf.write_bytes(b"\xff\xfe\x00\x00bukan-utf8")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "promote", "1"])
        self.assertNotEqual(kode, 0)
        self.assertIn("bukan teks UTF-8 yang valid", keluar + galat)
        self.assertEqual(self.bab.read_text(encoding="utf-8"), self.isi_asli)

    def test_promote_dibatalkan_bila_konten_berubah_setelah_validasi(self):
        self.draf.write_text(TEKS_BAB_BERSIH, encoding="utf-8")
        asli_periksa = novel.check_draft

        def periksa_lalu_ubah(cfg, path, chapter_number=None, strict_voice=False):
            hasil = asli_periksa(cfg, path, chapter_number=chapter_number,
                                 strict_voice=strict_voice)
            Path(path).write_text(TEKS_BAB_BERSIH + "\nTambahan gelap.\n", encoding="utf-8")
            return hasil

        with mock.patch.object(novel, "check_draft", side_effect=periksa_lalu_ubah):
            kode, keluar, galat = novel.run(["--dir", str(self.proyek), "promote", "1"])
        self.assertNotEqual(kode, 0)
        self.assertIn("berubah saat sedang divalidasi", keluar + galat)
        self.assertEqual(self.bab.read_text(encoding="utf-8"), self.isi_asli)


class KonkurensiCrossProcessTest(unittest.TestCase):
    """Lock proyek benar-benar melindungi operasi antar dua proses Python.

    Deterministik: INDUK (proses test) memegang lock in-process selama SELURUH
    hidup anak, sehingga hasil tidak bergantung pada lamanya startup subprocess.
    Anak proses terpisah menulis berkas penanda 'mencoba' tepat sebelum memanggil
    ``publishing.project_lock()`` sebagai bukti eksplisit bahwa ia benar-benar
    mencapai tahap percobaan lock. ``timeout`` hanya jaring pengaman.
    """

    BANTUAN = r"""
import sys
sys.path.insert(0, {akar_modul!r})
import publishing
proyek, durasi, penanda = sys.argv[1], float(sys.argv[2]), sys.argv[3]
# Bukti eksplisit anak mencapai tahap percobaan lock (ditulis SEBELUM acquire).
open(penanda, "w").write("coba")
try:
    with publishing.project_lock(proyek, tunggu=durasi):
        print("DAPAT", flush=True)
except TimeoutError:
    print("TIMEOUT", flush=True)
"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-xproc-"))
        self.modul = str(AKAR)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _skrip(self):
        p = self.tmp / "bantuan.py"
        p.write_text(self.BANTUAN.format(akar_modul=self.modul), encoding="utf-8")
        return str(p)

    def _jalankan_anak(self, skrip, durasi, penanda):
        """Jalankan anak yang mencoba lock; aman bila timeout (kill + laporkan)."""
        p = subprocess.Popen(
            [sys.executable, skrip, str(self.tmp), str(durasi), str(penanda)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            keluar, galat = p.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            p.kill()
            keluar, galat = p.communicate()
            self.fail(f"subprocess anak timeout: stdout={keluar!r} stderr={galat!r}")
        return p.returncode, (keluar or "").strip(), (galat or "").strip(), penanda.exists()

    def test_proses_kedua_timeout_saat_proses_pertama_pegang_lock(self):
        skrip = self._skrip()
        penanda = self.tmp / "mencoba"
        # INDUK memegang lock selama seluruh hidup anak -> kontensi dijamin NYATA
        # (bukan bergantung timing startup). Lock baru dilepas setelah anak selesai.
        with publishing.project_lock(self.tmp, tunggu=5):
            kode, keluar, galat, mencoba = self._jalankan_anak(skrip, 0.3, penanda)
        self.assertTrue(mencoba, "anak tidak pernah mencapai tahap percobaan lock")
        self.assertEqual(kode, 0, galat)
        self.assertEqual(keluar, "TIMEOUT", f"{keluar} | {galat}")

    def test_proses_kedua_dapat_lock_setelah_pertama_lepas(self):
        skrip = self._skrip()
        penanda = self.tmp / "mencoba2"
        # Pastikan induk benar-benar keluar dari context manager (lock DILEPAS).
        with publishing.project_lock(self.tmp, tunggu=5):
            pass
        kode, keluar, galat, mencoba = self._jalankan_anak(skrip, 5, penanda)
        self.assertTrue(mencoba)
        self.assertEqual(kode, 0, galat)
        self.assertEqual(keluar, "DAPAT", f"{keluar} | {galat}")


class TulisDrafLockTest(unittest.TestCase):
    """`write` mengunci proyek dan tetap bisa memanggil context tanpa deadlock."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-writelock-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        # Isolasi konfigurasi: cegah pembacaan ~/.config/novel-co-writer/env pengguna
        # dan sediakan API key dummy agar validasi `_wajib_key` (yang berjalan sebelum
        # cabang --dry-run) tidak bergantung pada credential nyata / mesin lokal.
        self._cfg_dir = tempfile.mkdtemp(prefix="ncw-writelock-cfg-")
        self.addCleanup(shutil.rmtree, self._cfg_dir, ignore_errors=True)
        self._env_lama = {k: os.environ.get(k)
                          for k in ("NOVEL_CONFIG_DIR", "LLM_API_KEY")}

        def pulihkan_environment():
            for k, v in self._env_lama.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

        # Terdaftar terakhir agar LIFO memulihkan env sebelum menghapus direktori.
        self.addCleanup(pulihkan_environment)
        os.environ["NOVEL_CONFIG_DIR"] = self._cfg_dir
        os.environ["LLM_API_KEY"] = "ci-test-dummy-key-not-real"
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "W", "--author", "A"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Awal\n\nHujan berhenti pukul delapan.\n", encoding="utf-8")

    def test_write_terdaftar_dan_tidak_deadlock(self):
        self.assertIn("write", novel.PERINTAH_MENULIS)
        # --dry-run menjalankan full alur context di bawah lock write (reentrant),
        # lalu berhenti tanpa panggilan LLM. Kalau lock tidak reentrant, ini
        # akan TimeoutError.
        kode, keluar, galat = novel.run(
            ["--dir", str(self.proyek), "write", "1", "--dry-run"])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertIn("Mode kering", keluar)
        # Lock harus lepas setelah write selesai.
        with publishing.project_lock(self.proyek, tunggu=0.5):
            pass


class ProseGateTest(unittest.TestCase):
    """F1.1/F1.4: style checks advise, they do not block. See docs/audit-validasi.md."""

    JUDUL = "# Bab 1 — Uji\n\n"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-prose-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "P", "--author", "A"])[0] == 0
        self.bab = self.proyek / "chapters" / "bab-01.md"
        self.draf = self.proyek / "drafts" / "bab-01.md"
        self.draf.parent.mkdir(exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _narasi(self, kalimat):
        return (self.JUDUL
                + "Mereka berjalan pelan di jalan yang basah setelah hujan reda. "
                + "Lampu neon berkedip dua kali lalu mati. "
                + kalimat + "\n")

    def test_split_text_mengenali_kutip_tunggal(self):
        _, nar, dia = novel.split_text(
            "Ia membuka pintu. 'Aku pulang,' katanya. Angin masuk.")
        self.assertEqual(dia, ["Aku pulang,"])
        self.assertNotIn("Aku pulang", nar)

    def test_split_text_tidak_menganggap_apostrof_sebagai_dialog(self):
        teks = "Ia lahir di era '90-an dan menghitung 'kan lebih baik begini."
        _, nar, dia = novel.split_text(teks)
        self.assertEqual(dia, [])
        self.assertIn("90-an", nar)

    def test_em_dash_dan_kurung_hanya_saran(self):
        self.bab.write_text(self._narasi(
            "Ia menutup pintu—pelan sekali—lalu duduk (di kursi kayu tua).\n"),
            encoding="utf-8")
        kode, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        self.assertEqual(kode, 0, keluar)
        self.assertIn("tinjau: em dash di narasi", keluar)
        self.assertIn("tinjau: tanda kurung di narasi", keluar)

    def test_saya_di_narasi_hanya_saran(self):
        self.bab.write_text(self._narasi("Saya masih ingat bau tanah itu.\n"),
                            encoding="utf-8")
        kode, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        self.assertEqual(kode, 0, keluar)
        self.assertIn("tinjau: 'saya' di narasi", keluar)

    def test_ritme_hanya_saran(self):
        # Seragam pendek: wajar untuk adegan aksi, dulu ditolak.
        self.bab.write_text(self.JUDUL + ("Ia lari. Ia jatuh. Ia berdiri.\n") * 8,
                            encoding="utf-8")
        kode, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        self.assertEqual(kode, 0, keluar)
        self.assertIn("tinjau: stdev", keluar)

    def test_tag_kapital_setelah_tanda_tanya_bukan_galat(self):
        self.bab.write_text(self._narasi(
            '"Kamu kembali?" Tanya ibunya kemarin. Ia mengangguk.\n'),
            encoding="utf-8")
        kode, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        self.assertEqual(kode, 0, keluar)
        self.assertNotIn("tag dialog kapital", keluar)

    def test_tag_kapital_setelah_koma_tetap_disarankan(self):
        self.bab.write_text(self._narasi('"Pulang," Kata Sari. Ia keluar.\n'),
                            encoding="utf-8")
        _, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        self.assertIn("tinjau: tag dialog kapital", keluar)

    def test_promote_lolos_dengan_hanya_saran_gaya(self):
        self.draf.write_text(self._narasi(
            "Ia menutup pintu—pelan—lalu duduk. Saya menunggu di luar (begitu saja).\n"),
            encoding="utf-8")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "promote", "1"])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertIn("tinjau: em dash di narasi", keluar)
        self.assertIn("Dipromosikan ke chapters/bab-01.md", keluar)

    def test_promote_tetap_menolak_galat_fakta(self):
        (self.proyek / "bible" / "canon-glossary.md").write_text(
            '# Glosarium\n\n- Karim — bukan "Kareem"\n', encoding="utf-8")
        self.draf.write_text(
            self.JUDUL + "Karim membuka pintu. Kareem tersenyum di ambang.\n",
            encoding="utf-8")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "promote", "1"])
        self.assertNotEqual(kode, 0)
        self.assertIn("'kareem' di narasi", keluar + galat)
        self.assertIn("Promote dibatalkan", keluar + galat)

    def test_promote_tetap_menolak_kbbi_di_narasi(self):
        self.draf.write_text(
            self.JUDUL + "Ia membeli obat di apotik dekat pasar lama itu.\n",
            encoding="utf-8")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "promote", "1"])
        self.assertNotEqual(kode, 0)
        self.assertIn("KBBI: 'apotik'", keluar + galat)

    def test_strict_voice_mengembalikan_gerbang_gaya(self):
        from argparse import Namespace
        cfg = novel.load(str(self.proyek))
        p = self.tmp / "draf.md"
        p.write_text(self._narasi("Ia menutup pintu—pelan—lalu duduk.\n"), encoding="utf-8")
        hasil = novel.check_draft(cfg, p, chapter_number=1, strict_voice=True)
        self.assertFalse(hasil["ok"])
        self.assertTrue(any("em dash" in m for m in hasil["masalah"]))
        longgar = novel.check_draft(cfg, p, chapter_number=1)
        self.assertTrue(longgar["ok"])
        self.assertTrue(any("em dash" in t for t in longgar["tinjau"]))


class ChapterOrderTest(unittest.TestCase):
    """F1.6: one chapter order everywhere, and duplicate or missing numbers are reported."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-urutan-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "U", "--author", "A"])[0] == 0
        self.bab = self.proyek / "chapters"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _tulis(self, nama, nomor):
        (self.bab / nama).write_text(
            f"# Bab {nomor} — Uji {nomor}\n\nHujan turun pelan di jalan yang basah.\n",
            encoding="utf-8")

    def _urut(self):
        return [p.name for p in novel.chapter_files(novel.load(str(self.proyek)))]

    def test_nomor_dibaca_dari_awalan_bukan_deret_pertama(self):
        self.assertEqual(publishing.chapter_number("bab-02-revisi.md"), 2)
        self.assertEqual(publishing.chapter_number("bab-1.md"), 1)
        self.assertEqual(publishing.chapter_number("bab-10.md"), 10)
        self.assertEqual(publishing.chapter_number("lampiran.md"), 0)

    def test_urutan_numerik_bukan_huruf(self):
        self.bab.joinpath("bab-01.md").unlink()
        for nama, n in (("bab-9.md", 9), ("bab-10.md", 10), ("bab-1.md", 1)):
            self._tulis(nama, n)
        self.assertEqual(self._urut(), ["bab-1.md", "bab-9.md", "bab-10.md"])

    def test_sufiks_tidak_menimpa_nomor_asli(self):
        self._tulis("bab-02.md", 2)
        self._tulis("bab-02-revisi.md", 2)
        # Keduanya tetap bab 2, jadi check harus menolaknya sebelum masuk EPUB.
        kembar = publishing.duplicate_chapters(novel.chapter_files(novel.load(str(self.proyek))))
        self.assertEqual(kembar, [(2, ["bab-02-revisi.md", "bab-02.md"])])

    def test_check_melaporkan_nomor_ganda(self):
        self._tulis("bab-02.md", 2)
        self._tulis("bab-2-revisi.md", 2)
        kode, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        self.assertEqual(kode, 1, keluar)
        self.assertIn("bab 2 dipakai lebih dari satu berkas: bab-02.md, bab-2-revisi.md", keluar)

    def test_check_menyebut_nomor_yang_bolong(self):
        self._tulis("bab-01.md", 1)
        self._tulis("bab-04.md", 4)
        _, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        self.assertIn("tidak ada: bab-02, bab-03", keluar)

    def test_build_memakai_urutan_numerik(self):
        self.bab.joinpath("bab-01.md").unlink()
        for nama, n in (("bab-9.md", 9), ("bab-10.md", 10)):
            self._tulis(nama, n)
        self.assertEqual(self._urut(), ["bab-9.md", "bab-10.md"])

    def test_promote_menolak_bila_nomor_dipakai_berkas_lain(self):
        self._tulis("bab-01-revisi.md", 1)
        draf = self.proyek / "drafts" / "bab-01.md"
        draf.parent.mkdir(exist_ok=True)
        draf.write_text("# Bab 1 — Uji\n\nHujan turun pelan di jalan yang basah.\n", encoding="utf-8")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "promote", "1"])
        self.assertNotEqual(kode, 0)
        self.assertIn("bab 1 sudah punya berkas lain (bab-01-revisi.md)", keluar + galat)


class ThousandNumberTest(unittest.TestCase):
    """F1.5: a thousand-separated number is reported with its line for a human."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-angka-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "N", "--author", "A"])[0] == 0
        self.bab = self.proyek / "chapters" / "bab-01.md"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_angka_menyebut_baris_dan_kutipan(self):
        self.bab.write_text(
            "# Bab 1 — Uji\n\nHujan berhenti. Karim membuka terpal.\n\n"
            "Ia menghitung uang 25.000 rupiah di laci sambil menutup pintu.\n",
            encoding="utf-8")
        kode, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        self.assertEqual(kode, 0, keluar)
        self.assertIn("tinjau: angka 25.000 tidak ada di bible — baris 5:", keluar)
        self.assertIn("25.000 rupiah", keluar)

    def test_angka_di_bible_tidak_dilaporkan(self):
        (self.proyek / "bible" / "canon-glossary.md").write_text(
            "# Glosarium\n\n## Harga dan Angka Tetap\n- Teh: Rp3.000\n", encoding="utf-8")
        self.bab.write_text(
            "# Bab 1 — Uji\n\nIa membeli teh seharga 3.000 rupiah di warung.\n",
            encoding="utf-8")
        _, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        self.assertNotIn("angka 3.000", keluar)

    def test_angka_sama_di_dua_baris_dilaporkan_dua_kali(self):
        self.bab.write_text(
            "# Bab 1 — Uji\n\nIa membayar 12.000 rupiah kepada tukang parkir.\n\n"
            "Uang 12.000 itu masih tersisa di dompetnya.\n",
            encoding="utf-8")
        _, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        self.assertEqual(keluar.count("angka 12.000 tidak ada di bible"), 2)


class DetectEksperimenTest(unittest.TestCase):
    """F1.2: detect is experimental, warns about Indonesian, and asks before spending."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-detect-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "D", "--author", "A"])[0] == 0

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_help_menyebut_eksperimen(self):
        import argparse
        parser = argparse.ArgumentParser()
        sub = parser.add_subparsers()
        detect.register(sub)
        aksi = [a for a in sub._choices_actions if a.dest == "detect"][0]
        self.assertIn("eksperimen", aksi.help)

    def test_non_interaktif_dibatalkan_tanpa_eksperimen(self):
        kode, keluar, _ = novel.run(["--dir", str(self.proyek), "detect", "--chapter", "1"])
        self.assertEqual(kode, 0, keluar)
        self.assertIn("Dibatalkan", keluar)
        self.assertIn("--eksperimen", keluar)
        self.assertIn("tidak didukung Pangram", keluar)
        self.assertFalse((self.proyek / "output" / "deteksi").exists())

    def test_estimate_tidak_minta_konfirmasi(self):
        kode, keluar, _ = novel.run(["--dir", str(self.proyek), "detect", "--chapter", "1",
                                     "--estimate"])
        self.assertEqual(kode, 0, keluar)
        self.assertIn("perkiraan biaya", keluar)
        self.assertNotIn("Dibatalkan", keluar)

    def test_bahasa_inggris_tidak_diperingatkan(self):
        _fixtures.tulis_project(self.proyek,
                                {"title": "D", "author": "A", "language": "en"})
        _, keluar, _ = novel.run(["--dir", str(self.proyek), "detect", "--chapter", "1"])
        self.assertNotIn("tidak didukung Pangram", keluar)

    def test_detect_all_memakai_urutan_numerik(self):
        bab = self.proyek / "chapters"
        bab.joinpath("bab-01.md").unlink()
        for nama, n in (("bab-9.md", 9), ("bab-10.md", 10)):
            (bab / nama).write_text(f"# Bab {n} — U\n\nHujan turun pelan.\n", encoding="utf-8")
        cfg = novel.load(str(self.proyek))
        self.assertEqual([p.name for p in publishing.chapter_files(cfg)],
                         ["bab-9.md", "bab-10.md"])


class MessageLanguageTest(unittest.TestCase):
    """F1.9/K-2: terminal messages follow the project language, project 2.30 stays Indonesian."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-bahasa-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "B", "--author", "A"])[0] == 0
        self.bab = self.proyek / "chapters" / "bab-01.md"
        self.bab.write_text("# Bab 1 — Uji\n\nHujan turun pelan di jalan yang basah.\n",
                            encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _tanpa_language(self):
        data = _fixtures.baca_project(self.proyek)
        data.pop("language", None)
        _fixtures.tulis_project(self.proyek, data)

    def _set_language(self, kode):
        data = _fixtures.baca_project(self.proyek)
        data["language"] = kode
        _fixtures.tulis_project(self.proyek, data)

    def test_proyek_lama_tanpa_language_tetap_indonesia(self):
        self._tanpa_language()
        _, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        self.assertIn("masalah.", keluar)
        self.assertIn("== bab-01.md | OK", keluar)

    def test_language_di_novel_json_memilih_inggris(self):
        self._set_language("en")
        _, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        self.assertIn("problems.", keluar)

    def test_lang_mengalahkan_novel_json(self):
        self._set_language("en")
        _, keluar, _ = novel.run(["--lang", "id", "--dir", str(self.proyek), "check"])
        self.assertIn("masalah.", keluar)

    def test_peringatan_spoiler_memakai_daftar_kata_bahasa_naskah(self):
        # Daftar kata Inggris hanya berguna kalau benar-benar dipakai: blurb
        # berbahasa Inggris tidak akan cocok dengan daftar Indonesia.
        self._set_language("en")
        (self.proyek / "bible").mkdir(exist_ok=True)
        (self.proyek / "bible" / "blurb.md").write_text(
            "He came home at last. In the end he died.\n", encoding="utf-8")
        novel.run(["--dir", str(self.proyek), "sinopsis"])
        teks = (self.proyek / "output" / "sinopsis" / "wattpad.md").read_text(
            encoding="utf-8")
        self.assertIn("The word 'died' often appears near the end", teks)
        self.assertNotIn("'meninggal'", teks)

    def test_spoiler_words_dari_berkas_proyek(self):
        self._set_language("en")
        data = _fixtures.baca_project(self.proyek)
        data["spoiler_words"] = ["resurrection"]
        _fixtures.tulis_project(self.proyek, data)
        (self.proyek / "bible").mkdir(exist_ok=True)
        (self.proyek / "bible" / "blurb.md").write_text(
            "She came back. It was a resurrection.\n", encoding="utf-8")
        novel.run(["--dir", str(self.proyek), "sinopsis"])
        teks = (self.proyek / "output" / "sinopsis" / "wattpad.md").read_text(
            encoding="utf-8")
        self.assertIn("The word 'resurrection' often appears near the end", teks)

    def test_spoiler_words_bukan_daftar_ditolak(self):
        data = _fixtures.baca_project(self.proyek)
        data["spoiler_words"] = "resurrection"
        _fixtures.tulis_project(self.proyek, data)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "sinopsis"])
        self.assertNotEqual(kode, 0)
        self.assertIn("daftar teks", keluar + galat)

    def test_dokumen_mengikuti_bahasa_naskah_bukan_terminal(self):
        # Dua sumbu: terminal ikut --lang, isi dokumen ikut novel.json.language.
        self._set_language("en")
        novel.run(["--lang", "id", "--dir", str(self.proyek), "report"])
        laporan = (self.proyek / "output" / "laporan.md").read_text(encoding="utf-8")
        self.assertIn("# Manuscript Report", laporan)
        self.assertIn("| Chapter | Words |", laporan)
        novel.run(["--lang", "id", "--dir", str(self.proyek), "sinopsis"])
        pancingan = (self.proyek / "output" / "sinopsis" / "pancingan.md").read_text(
            encoding="utf-8")
        self.assertIn("## Chapter 1 — Uji", pancingan)

    def test_novel_lang_mengalahkan_novel_json(self):
        self._set_language("id")
        os.environ["NOVEL_LANG"] = "en"
        try:
            _, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        finally:
            os.environ.pop("NOVEL_LANG", None)
        self.assertIn("problems.", keluar)

    def test_lang_mengalahkan_novel_lang(self):
        os.environ["NOVEL_LANG"] = "en"
        try:
            _, keluar, _ = novel.run(["--lang", "id", "--dir", str(self.proyek), "check"])
        finally:
            os.environ.pop("NOVEL_LANG", None)
        self.assertIn("masalah.", keluar)

    def test_bahasa_tidak_berubah_setelah_panggilan_sebelumnya(self):
        novel.run(["--dir", str(self.proyek), "check"])
        self._set_language("en")
        _, keluar, _ = novel.run(["--dir", str(self.proyek), "check"])
        self.assertIn("problems.", keluar)

    def test_promote_berbahasa_inggris(self):
        self._set_language("en")
        draf = self.proyek / "drafts" / "bab-01.md"
        draf.parent.mkdir(exist_ok=True)
        draf.write_text(self.bab.read_text(encoding="utf-8"), encoding="utf-8")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "promote", "1"])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertIn("Promoted to chapters/bab-01.md", keluar)

    def test_init_berbahasa_inggris(self):
        baru = self.tmp / "baru"
        _, keluar, _ = novel.run(["--lang", "en", "init", str(baru),
                                  "--title", "T", "--author", "A"])
        self.assertIn("Project created at", keluar)
        self.assertIn("Next steps:", keluar)

    def test_kunci_kamus_sama_di_dua_bahasa(self):
        import messages
        self.assertTrue(messages.CATALOG["id"])
        self.assertTrue(messages.CATALOG["en"])
        self.assertEqual(set(messages.CATALOG["id"]), set(messages.CATALOG["en"]))
        for kode in ("id", "en"):
            self.assertTrue((AKAR / "data" / "messages" / f"{kode}.json").exists())

    def test_kamus_tidak_bocor_ke_kode_untuk_pesan_galat_salah(self):
        # Format string yang tidak cocok tidak boleh melempar, cukup pesan mentah.
        import messages
        messages.use("id")
        self.assertIn("masalah", messages.t("check.total", jumlah=0))


class NoSilentOverwriteTest(unittest.TestCase):
    """F1.7: package and serial never replace edited output without --force."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-timpa-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "T",
                          "--author", "A"])[0] == 0

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _jalankan(self, *argv):
        return novel.run(["--dir", str(self.proyek), *argv])

    def test_package_tidak_menimpa_suntingan(self):
        depan = self.proyek / "output" / "materi-depan.md"
        depan.parent.mkdir(exist_ok=True)
        depan.write_text("Suntingan penulis.\n", encoding="utf-8")
        kode, keluar, galat = self._jalankan("package")
        self.assertNotEqual(kode, 0)
        self.assertIn("--force", keluar + galat)
        self.assertEqual(depan.read_text(encoding="utf-8"), "Suntingan penulis.\n")

    def test_package_force_menimpa(self):
        depan = self.proyek / "output" / "materi-depan.md"
        depan.parent.mkdir(exist_ok=True)
        depan.write_text("Suntingan penulis.\n", encoding="utf-8")
        kode, keluar, galat = self._jalankan("package", "--force")
        self.assertEqual(kode, 0, keluar + galat)
        self.assertNotEqual(depan.read_text(encoding="utf-8"), "Suntingan penulis.\n")

    def test_package_isi_sama_tidak_galat(self):
        kode, keluar, galat = self._jalankan("package")
        self.assertEqual(kode, 0, keluar + galat)
        kode, keluar, galat = self._jalankan("package")
        self.assertEqual(kode, 0, keluar + galat)
        self.assertIn("tidak berubah", keluar)

    @unittest.skipUnless(shutil.which("pandoc"), "pandoc tidak terpasang")
    def test_serial_tidak_menimpa_suntingan(self):
        hasil = self.proyek / "output" / "serial" / "karyakarsa" / "bab-01.html"
        hasil.parent.mkdir(parents=True, exist_ok=True)
        hasil.write_text("Suntingan penulis.\n", encoding="utf-8")
        kode, keluar, galat = self._jalankan("serial", "1")
        self.assertNotEqual(kode, 0, keluar + galat)
        self.assertEqual(hasil.read_text(encoding="utf-8"), "Suntingan penulis.\n")

    @unittest.skipUnless(shutil.which("pandoc"), "pandoc tidak terpasang")
    def test_serial_force_menimpa_dengan_cadangan(self):
        hasil = self.proyek / "output" / "serial" / "karyakarsa" / "bab-01.html"
        hasil.parent.mkdir(parents=True, exist_ok=True)
        hasil.write_text("Suntingan penulis.\n", encoding="utf-8")
        kode, keluar, galat = self._jalankan("serial", "1", "--force")
        self.assertEqual(kode, 0, keluar + galat)
        self.assertNotIn("Suntingan penulis.", hasil.read_text(encoding="utf-8"))
        cadangan = list((self.proyek / "output" / "serial" / "_lama")
                        .glob("*/karyakarsa/bab-01.html"))
        self.assertEqual(len(cadangan), 1)
        self.assertEqual(cadangan[0].read_text(encoding="utf-8"),
                         "Suntingan penulis.\n")


class SerialPaketTest(unittest.TestCase):
    """F3: paket per platform, indeks kata, profil bawaan, dan peringatan."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-paket-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "T",
                          "--author", "A"])[0] == 0
        self.bab = self.proyek / "chapters" / "bab-01.md"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _tulis(self, jumlah_paragraf=3, judul="Bab 1 — Warung Tutup"):
        isi = "\n\n".join(["Hujan berhenti. Karim membuka terpal."] * jumlah_paragraf)
        self.bab.write_text(f"# {judul}\n\n{isi}\n", encoding="utf-8")

    @unittest.skipUnless(shutil.which("pandoc"), "pandoc tidak terpasang")
    def test_indeks_cocok_metrik(self):
        self._tulis()
        kode, keluar, galat = novel.run(["--dir", str(self.proyek),
                                         "serial", "1", "--profil", "wattpad"])
        self.assertEqual(kode, 0, keluar + galat)
        paket = self.proyek / "output" / "serial" / "wattpad"
        indeks = json.loads((paket / "index.json").read_text(encoding="utf-8"))
        teks = (paket / "bab-01.md").read_text(encoding="utf-8")
        self.assertEqual(indeks["bab"][0]["kata"], publishing.text_metrics(teks)["kata"])
        self.assertEqual(indeks["bab"][0]["judul"], "Warung Tutup")
        self.assertEqual(indeks["nama"], "Wattpad")
        self.assertGreater(indeks["total_kata"], 0)

    def test_profil_bawaan_tersedia(self):
        for nama in ("wattpad", "karyakarsa", "webnovel", "royalroad"):
            self.assertTrue((AKAR / "templates" / "serial" / f"{nama}.json").exists())
        cfg = publishing.load_config(str(self.proyek))
        self.assertEqual(publishing.serial_profile_names(cfg),
                         ["karyakarsa", "royalroad", "wattpad", "webnovel"])

    def test_profil_tidak_dikenal(self):
        self._tulis()
        kode, keluar, galat = novel.run(["--dir", str(self.proyek),
                                         "serial", "1", "--profil", "entah"])
        self.assertNotEqual(kode, 0)
        self.assertIn("tidak dikenal", keluar + galat)

    @unittest.skipUnless(shutil.which("pandoc"), "pandoc tidak terpasang")
    def test_peringatan_judul_dan_bab_panjang(self):
        self._tulis(jumlah_paragraf=600, judul="Bab 1 — " + "Judul Panjang " * 10)
        kode, keluar, galat = novel.run(["--dir", str(self.proyek),
                                         "serial", "1", "--profil", "wattpad"])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertIn("karakter", keluar)      # batas judul platform
        self.assertIn("kata", keluar)          # panjang bab

    @unittest.skipUnless(shutil.which("pandoc"), "pandoc tidak terpasang")
    def test_paket_tanpa_draf_dilaporkan(self):
        self._tulis()
        assert novel.run(["--dir", str(self.proyek), "serial", "1"])[0] == 0
        self.bab.unlink()
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "serial", "1"])
        self.assertNotEqual(kode, 0)           # draf hilang, tidak ada yang dibangun
        self.assertIn("Tidak ada", keluar + galat)


class SinopsisSaranTest(unittest.TestCase):
    """F3.6-F3.8: blurb publik per platform dan saran gratis atau berbayar."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-sinopsis-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "T",
                          "--author", "A"])[0] == 0

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _blurb(self, teks):
        (self.proyek / "bible" / "blurb.md").write_text(teks, encoding="utf-8")

    def _bab(self, nomor, isi):
        (self.proyek / "chapters" / f"bab-{nomor:02d}.md").write_text(
            f"# Bab {nomor} — Uji\n\n{isi}\n", encoding="utf-8")

    def test_profil_sesuai_dokumen_platform(self):
        cfg = publishing.load_config(str(self.proyek))
        wattpad = publishing._serial_profile(cfg, "wattpad")
        self.assertEqual(wattpad["batas_judul"], 80)
        self.assertEqual(wattpad["batas_sinopsis"], 2000)
        self.assertEqual(wattpad["monetisasi"], "undangan")
        self.assertTrue(wattpad["tanpa_tautan"])
        webnovel = publishing._serial_profile(cfg, "webnovel")
        self.assertEqual(webnovel["panjang_ideal"], [1500, 2000])
        self.assertEqual(webnovel["monetisasi"], "premium")
        royalroad = publishing._serial_profile(cfg, "royalroad")
        self.assertEqual(royalroad["sinopsis_min"], 50)
        self.assertEqual(royalroad["monetisasi"], "donasi")

    def test_sinopsis_menulis_semua_profil(self):
        self._blurb("Arum kembali ke warung ayahnya dan menemukan buku "
                    "catatan yang belum selesai. Ia harus memilih antara "
                    "menjaga cerita lama atau membongkarnya.")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "sinopsis"])
        self.assertEqual(kode, 0, keluar + galat)
        out = self.proyek / "output" / "sinopsis"
        for nama in ("wattpad", "karyakarsa", "webnovel", "royalroad"):
            self.assertTrue((out / f"{nama}.md").exists(), nama)
        teks = (out / "wattpad.md").read_text(encoding="utf-8")
        self.assertIn("Blurb publik", teks)
        self.assertIn("Arum kembali", teks)
        self.assertIn("2000 karakter", teks)

    def test_blurb_dipangkas_dan_tautan_dibuang(self):
        kalimat = "Arum membuka warung dan menghitung uang logam. "
        self._blurb(kalimat * 60 + "\n\nLihat [catatan](https://contoh.id/x).")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "sinopsis",
                                        "--profil", "wattpad"])
        self.assertEqual(kode, 0, keluar + galat)
        teks = (self.proyek / "output" / "sinopsis" / "wattpad.md").read_text(
            encoding="utf-8")
        badan = teks.split("## Blurb publik (siap tempel)", 1)[1].split("##", 1)[0]
        self.assertNotIn("https://", badan)
        self.assertNotIn("contoh.id", badan)
        self.assertIn("dipotong", teks)
        self.assertIn("tautan", teks)

    def test_blurb_kosong_menjadi_kerangka(self):
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "sinopsis",
                                        "--profil", "wattpad"])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertIn("kerangka", keluar)
        teks = (self.proyek / "output" / "sinopsis" / "wattpad.md").read_text(
            encoding="utf-8")
        self.assertIn("bible/blurb.md", teks)
        self.assertIn("kerangka, bukan blurb", teks)

    def test_peringatan_spoiler_dan_pancingan(self):
        self._blurb("Arum kembali ke warung. Ia mencari jawaban atas utang "
                    "lama keluarganya.\n\nTernyata ayahnya bukan siapa-siapa.")
        self._bab(1, "Hujan turun. Arum menutup warung lebih awal.\n\n"
                     "Di tepi kali, seorang perempuan tua menyebut nama ayahnya "
                     "dan bertanya apakah ia sudah siap mendengar jawabannya.")
        self._bab(2, "Pagi berikutnya Arum membuka buku catatan.\n\n"
                     "Halaman terakhir hanya berisi satu kalimat yang belum "
                     "selesai.")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "sinopsis",
                                        "--profil", "wattpad"])
        self.assertEqual(kode, 0, keluar + galat)
        teks = (self.proyek / "output" / "sinopsis" / "wattpad.md").read_text(
            encoding="utf-8")
        self.assertIn("'ternyata'", teks)
        pancingan = (self.proyek / "output" / "sinopsis" / "pancingan.md").read_text(
            encoding="utf-8")
        self.assertIn("## Bab 1", pancingan)
        self.assertIn("## Bab 2", pancingan)
        self.assertIn("apakah ia sudah siap", pancingan)
        self.assertNotIn("Pagi berikutnya", pancingan.split("## Bab 1")[1].split("## Bab 2")[0])

    @unittest.skipUnless(shutil.which("pandoc"), "pandoc tidak terpasang")
    def test_saran_bab_karyakarsa_gratis_tiga_bab(self):
        for nomor in range(1, 5):
            self._bab(nomor, "Hujan berhenti. Karim membuka terpal dan menghitung "
                             "uang logam yang tersisa di meja.")
        (self.proyek / "bible" / "tension.md").write_text(
            "bab-01: 3\nbab-02: 5\nbab-03: 6\nbab-04: 8\n", encoding="utf-8")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "serial", "4",
                                         "--profil", "karyakarsa"])
        self.assertEqual(kode, 0, keluar + galat)
        teks = (self.proyek / "output" / "serial" / "karyakarsa"
                / "saran-bab.md").read_text(encoding="utf-8")
        baris = [b for b in teks.splitlines() if b.startswith("| ")]
        self.assertEqual(len(baris), 5)          # header, pemisah, empat bab
        self.assertIn("| 1 |", teks)
        self.assertRegex(teks, r"\| 1 \| \d+ \| 3 \| gratis \|")
        self.assertRegex(teks, r"\| 4 \| \d+ \| 8 \| berbayar \|")

    def test_saran_webnovel_koin_dan_batas_gratis(self):
        profil = {"nama": "WebNovel", "monetisasi": "premium"}
        skor, putusan, alasan = publishing._advice_row(
            profil, {"nomor": 12, "kata_bab": 1500}, {12: 5}, 31)
        self.assertEqual(putusan, "gratis")
        self.assertIn("bab 30", alasan)
        skor, putusan, alasan = publishing._advice_row(
            profil, {"nomor": 31, "kata_bab": 1201}, {31: 9}, 31)
        self.assertEqual(putusan, "premium (7 koin)")
        self.assertIsNone(publishing._premium_start(
            [{"nomor": 1}, {"nomor": 2}], {}))
        self.assertEqual(publishing._premium_start(
            [{"nomor": 30}, {"nomor": 31}, {"nomor": 32}],
            {30: 4, 31: 8, 32: 6}), 31)

    @unittest.skipUnless(shutil.which("pandoc"), "pandoc tidak terpasang")
    def test_saran_wattpad_selalu_gratis(self):
        self._bab(1, "Hujan berhenti. Karim membuka terpal dan menghitung uang.")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "serial", "1",
                                         "--profil", "wattpad"])
        self.assertEqual(kode, 0, keluar + galat)
        teks = (self.proyek / "output" / "serial" / "wattpad"
                / "saran-bab.md").read_text(encoding="utf-8")
        self.assertIn("| gratis |", teks)
        self.assertNotIn("| berbayar |", teks)
        self.assertIn("program undangan", teks)


class ReviewTerstrukturTest(unittest.TestCase):
    """review 1: temuan terstruktur dengan bukti, lokasi, dan disposisi."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-revfind-"))
        self._cfg_lama = os.environ.get("NOVEL_CONFIG_DIR")
        os.environ["NOVEL_CONFIG_DIR"] = str(self.tmp / "cfg")
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "Review",
                          "--author", "Uji"])[0] == 0
        self.bab = self.proyek / "chapters" / "bab-01.md"
        self.bab.write_text(
            "# Bab 1 — Warung Tutup\n\n"
            "Hujan berhenti pukul delapan. Karim membeli obat warung di apotik dekat gang.\n\n"
            "\"Aku pulang,\" katanya.\n\n"
            "Saya sangat lelah melihat (yang belum pasti) di pasar.\n",
            encoding="utf-8")
        (self.proyek / "bible" / "canon-glossary.md").write_text(
            "# Glosarium\n\n- \"apotek\" (bukan \"obat warung\")\n", encoding="utf-8")
        (self.proyek / "bible" / "voice-penulis.md").write_text(
            "# Voice Card\n\n### Dilarang\n\nsangat\n\n### Dibatasi\n\nsekali\n\n"
            "### Bebas\n\nkarim\n", encoding="utf-8")

    def tearDown(self):
        if self._cfg_lama is None:
            os.environ.pop("NOVEL_CONFIG_DIR", None)
        else:
            os.environ["NOVEL_CONFIG_DIR"] = self._cfg_lama
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _json(self, *extra):
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "review", "1", *extra])
        self.assertEqual(kode, 0, keluar + galat)
        out = self.proyek / "output" / "review" / "bab-01.json"
        return json.loads(out.read_text(encoding="utf-8")), out

    def test_temuan_punya_bukti_lokasi_dan_tingkat(self):
        doc, _ = self._json()
        self.assertEqual(doc["schema"], novel.REVIEW_SCHEMA)
        self.assertEqual(doc["chapter"], "bab-01")
        self.assertTrue(doc["findings"])
        for f in doc["findings"]:
            for key in ("id", "kind", "severity", "confidence", "location",
                        "quote", "evidence", "action", "source", "disposition"):
                self.assertIn(key, f)
            self.assertIn(f["severity"], ("info", "warning", "error"))
            self.assertEqual(f["source"], "deterministic")
            self.assertTrue(f["evidence"], f)

        spelling = [f for f in doc["findings"] if f["kind"] == "spelling"]
        self.assertTrue(spelling, "ejaan 'apotik' harus tertangkap")
        self.assertIn("apotik", spelling[0]["id"])
        self.assertEqual(spelling[0]["location"]["line"], 3)
        self.assertIn("apotik", spelling[0]["quote"])
        self.assertIn("apotek", spelling[0]["evidence"])

        self.assertTrue(any(f["kind"] == "glossary" and "obat warung" in f["id"]
                            for f in doc["findings"]))
        self.assertTrue(any(f["kind"] == "voice-ban" and "sangat" in f["id"]
                            for f in doc["findings"]))

    def test_markdown_dan_json_konsisten(self):
        doc, out = self._json()
        md = (self.proyek / "output" / "review" / "bab-01.md").read_text(encoding="utf-8")
        for f in doc["findings"]:
            self.assertIn(f["id"], md)
        self.assertIn("## Temuan", md)
        self.assertTrue(out.is_file())

    def test_filter_severity(self):
        doc, _ = self._json("--json", "--severity", "error")
        self.assertTrue(doc["findings"])
        self.assertTrue(all(f["severity"] == "error" for f in doc["findings"]))

    def test_dismiss_dan_undismiss(self):
        doc, _ = self._json()
        fid = [f["id"] for f in doc["findings"] if f["severity"] == "error"][0]
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "review", "1",
                                         "--dismiss", fid])
        self.assertEqual(kode, 0, keluar + galat)
        doc, _ = self._json()
        self.assertEqual([f["disposition"] for f in doc["findings"] if f["id"] == fid],
                         ["dismissed"])
        ws = json.loads((self.proyek / ".ncw" / "workspace.json").read_text(encoding="utf-8"))
        self.assertIn(fid, ws["ignored_findings"][f"{self.proyek.resolve()}::bab-01"])

        kode, _, _ = novel.run(["--dir", str(self.proyek), "review", "1",
                                "--undismiss", fid])
        self.assertEqual(kode, 0)
        doc, _ = self._json()
        self.assertEqual([f["disposition"] for f in doc["findings"] if f["id"] == fid],
                         ["open"])

    def test_dismiss_id_tidak_dikenal(self):
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "review", "1",
                                         "--dismiss", "tidak-ada:9"])
        self.assertNotEqual(kode, 0)
        self.assertIn("tidak-ada:9", keluar + galat)

    def test_ai_tanpa_kunci_gagal_jelas(self):
        with mock.patch.dict(os.environ, {"LLM_API_KEY": ""}):
            kode, keluar, galat = novel.run(["--lang", "en", "--dir", str(self.proyek),
                                             "review", "1", "--ai"])
        self.assertNotEqual(kode, 0)
        self.assertIn("LLM key", keluar + galat)


class KontinuitasCLITest(unittest.TestCase):
    """novel continuity N: mesin bersama dengan Web UI, JSON, dan kode keluar."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-cont-"))
        self._cfg_lama = os.environ.get("NOVEL_CONFIG_DIR")
        os.environ["NOVEL_CONFIG_DIR"] = str(self.tmp / "cfg")
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "Kontinuitas",
                          "--author", "Uji"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Hujan\n\nHujan turun tipis sepanjang pagi. "
            "Arum menutup warung lalu pulang.\n", encoding="utf-8")
        (self.proyek / "bible" / "timeline.md").write_text(
            "# Timeline\n\n- Bab 1 — Senin pagi.\n", encoding="utf-8")
        (self.proyek / "bible" / "plot-threads.md").write_text(
            "# Plot\n\n| Benang | Dibuka | Harus ditutup | Status |\n"
            "|---|---|---|---|\n| Hutang | Bab 1 | Bab 3 | terbuka |\n",
            encoding="utf-8")

    def tearDown(self):
        if self._cfg_lama is None:
            os.environ.pop("NOVEL_CONFIG_DIR", None)
        else:
            os.environ["NOVEL_CONFIG_DIR"] = self._cfg_lama
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _mock(self, jawaban):
        self.terakhir = {}
        catatan = self.terakhir

        class MockAudit(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                catatan.update(json.loads(self.rfile.read(n) or b"{}") or {})
                b = json.dumps({"choices": [{"message": {
                    "role": "assistant", "content": jawaban}}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

        srv = HTTPServer(("127.0.0.1", 0), MockAudit)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return "http://127.0.0.1:%d/v1" % srv.server_address[1]

    def test_estimasi_json_tanpa_panggilan_api(self):
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "continuity", "1",
                                         "--estimate", "--json"])
        self.assertEqual(kode, 0, keluar + galat)
        data = json.loads(keluar)
        self.assertEqual(data["chapter"], "bab-01")
        self.assertGreater(data["chars"], 0)
        self.assertGreater(data["input_tokens"], 0)
        self.assertEqual(set(data["sections"]),
                         {"naskah", "codex", "timeline", "threads", "summary"})

    def test_estimasi_bab_tidak_ada(self):
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "continuity", "9",
                                         "--estimate"])
        self.assertEqual(kode, 2)
        self.assertIn("bab-09", keluar + galat)

    def test_tanpa_kunci_menolak(self):
        kode, keluar, galat = novel.run(["--lang", "en", "--dir", str(self.proyek),
                                         "continuity", "1"])
        self.assertEqual(kode, 2)
        self.assertIn("LLM key", keluar + galat)

    def test_check_menstrukturkan_dan_menulis_laporan(self):
        jawaban = json.dumps({"findings": [
            {"category": "plot", "severity": "high",
             "quote": "Hujan turun tipis sepanjang pagi.",
             "issue": "Benang 'Hutang' masih terbuka.", "reference": "plot-threads.md"},
            {"category": "detail", "severity": "low",
             "quote": "Kalimat yang tidak ada.", "issue": "Kutipan karangan."}]})
        with mock.patch.dict(os.environ, {
                "LLM_API_KEY": "uji-kunci",
                "LLM_BASE_URL": self._mock(jawaban),
                "LLM_MODEL": "model-a"}):
            kode, keluar, galat = novel.run(["--dir", str(self.proyek), "continuity",
                                             "1", "--json", "--max-tokens", "6000"])
        self.assertEqual(kode, 1, keluar + galat)
        self.assertEqual(self.terakhir.get("max_tokens"), 6000)
        doc = json.loads(keluar)
        self.assertEqual(doc["schema"], novel.CONTINUITY_SCHEMA)
        self.assertEqual(doc["chapter"], "bab-01")
        self.assertEqual(len(doc["findings"]), 2)
        pertama = doc["findings"][0]
        self.assertTrue(pertama["found"])
        self.assertEqual(pertama["line"], 3)
        self.assertEqual(pertama["evidence"], "Hujan turun tipis sepanjang pagi.")
        kedua = doc["findings"][1]
        self.assertFalse(kedua["found"])
        self.assertIsNone(kedua["line"])
        self.assertEqual(kedua["evidence"], "Kutipan karangan.")
        self.assertTrue(kedua["uncertain"])
        laporan = self.proyek / "output" / "continuity" / "bab-01.json"
        self.assertTrue(laporan.is_file())
        self.assertEqual(json.loads(laporan.read_text(encoding="utf-8"))["schema"],
                         novel.CONTINUITY_SCHEMA)

    def test_check_tanpa_temuan_terbukti_exit_nol(self):
        jawaban = json.dumps({"findings": [
            {"category": "detail", "severity": "low",
             "quote": "Kalimat yang tidak ada.", "issue": "Kutipan karangan."}]})
        with mock.patch.dict(os.environ, {
                "LLM_API_KEY": "uji-kunci",
                "LLM_BASE_URL": self._mock(jawaban),
                "LLM_MODEL": "model-a"}):
            kode, keluar, galat = novel.run(["--dir", str(self.proyek), "continuity",
                                             "1", "--json"])
        self.assertEqual(kode, 0, keluar + galat)
        doc = json.loads(keluar)
        self.assertFalse(any(f["found"] for f in doc["findings"]))


class OnboardingTest(unittest.TestCase):
    """novel start: proyek baru, lanjut, lewati, dan proyek lama tak tersentuh."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-start-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _state(self, proyek):
        return json.loads((proyek / ".ncw" / "project.json")
                          .read_text(encoding="utf-8"))["onboarding"]

    def test_proyek_baru_lalu_lanjut_sampai_selesai(self):
        proyek = self.tmp / "buku"
        kode, keluar, galat = novel.run([
            "start", str(proyek), "--title", "Hujan", "--author", "Abeng",
            "--genre", "misteri", "--target", "1500",
            "--premise", "Surat hilang di pasar."])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertEqual(self._state(proyek)["step"], "character")
        data = json.loads((proyek / ".ncw" / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(data["genre"], "misteri")
        self.assertEqual(data["target_kata"], 1500)
        self.assertEqual(data["premise"], "Surat hilang di pasar.")
        index = (proyek / "bible" / "index.md").read_text(encoding="utf-8")
        self.assertIn("## Premis", index)
        self.assertIn("Surat hilang di pasar.", index)

        kode, keluar, galat = novel.run([
            "start", str(proyek), "--character", "Arum",
            "--desire", "menemukan surat", "--flaw", "takut gagal",
            "--conflict", "Harga bahan naik",
            "--chapter-title", "Warung Tutup",
            "--opening", "Hujan berhenti pukul delapan."])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertTrue(self._state(proyek)["done"])
        tokoh = (proyek / "bible" / "characters" / "arum.md").read_text(encoding="utf-8")
        self.assertIn("# Arum", tokoh)
        self.assertIn("- Keinginan: menemukan surat", tokoh)
        self.assertIn("## Konflik inti", (proyek / "bible" / "index.md")
                      .read_text(encoding="utf-8"))
        bab = (proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8")
        self.assertIn("# Bab 1 — Warung Tutup", bab)
        self.assertIn("Hujan berhenti pukul delapan.", bab)
        self.assertTrue((proyek / "scenes" / "bab-01.md").is_file())

        kode, keluar, galat = novel.run(["--lang", "en", "start", str(proyek),
                                         "--genre", "lain"])
        self.assertEqual(kode, 0)
        self.assertIn("already finished", keluar.lower())

    def test_lewati_tidak_menulis_apa_apa(self):
        proyek = self.tmp / "buku"
        assert novel.run(["init", str(proyek), "--title", "X", "--author", "Y"])[0] == 0
        bab = (proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8")
        kode, keluar, galat = novel.run(["start", str(proyek), "--skip"])
        self.assertEqual(kode, 0, keluar + galat)
        st = self._state(proyek)
        self.assertTrue(st["done"])
        self.assertTrue(st["skipped"])
        self.assertEqual((proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8"), bab)

    def test_proyek_lama_tanpa_kunci_onboarding_tidak_tersentuh(self):
        proyek = self.tmp / "lama"
        assert novel.run(["init", str(proyek), "--title", "Lama", "--author", "A"])[0] == 0
        jalur = proyek / ".ncw" / "project.json"
        data = json.loads(jalur.read_text(encoding="utf-8"))
        data.pop("onboarding", None)
        jalur.write_text(json.dumps(data), encoding="utf-8")
        bab = (proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8")
        kode, keluar, galat = novel.run([
            "start", str(proyek), "--character", "Arum", "--conflict", "X",
            "--chapter-title", "Baru", "--opening", "Kalimat."])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertEqual((proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8"), bab)
        self.assertEqual([p.name for p in (proyek / "bible" / "characters").iterdir()],
                         ["_template.md"])
        self.assertNotIn("onboarding", json.loads(jalur.read_text(encoding="utf-8")))

    def test_input_tidak_valid_ditolak(self):
        proyek = self.tmp / "buku"
        kode, keluar, galat = novel.run(["start", str(proyek), "--title", "T"])
        self.assertNotEqual(kode, 0)
        self.assertIn("--title", keluar + galat)
        kode, keluar, galat = novel.run([
            "start", str(proyek), "--title", "T", "--author", "A",
            "--target", "-5"])
        self.assertEqual(kode, 2)
        self.assertIn("target_words", keluar + galat)


class StoryTest(unittest.TestCase):
    """story: indeks entitas/timeline/benang/adegan dan tautan temuan."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-story-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "Story",
                          "--author", "Uji"])[0] == 0

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _tulis(self, rel, teks):
        p = self.proyek / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(teks, encoding="utf-8")

    def test_entitas_codex_bible_dan_id_stabil(self):
        cfg = _fixtures.baca_full(self.proyek)
        cfg["codex"] = [
            {"id": "a", "name": "Arum", "type": "character",
             "summary": "penjual ayam", "aliases": ["Ru"]},
            {"id": "b", "name": "Pasar Sari", "type": "location", "aliases": []},
        ]
        _fixtures.tulis_full(self.proyek, cfg)
        self._tulis("bible/characters/arum.md", "# Arum\n\n- Peran: tokoh utama\n")
        self._tulis("bible/characters/karim.md", "# Karim\n\n- Peran: pedagang\n")
        self._tulis("bible/world/pasar-sari.md", "# Pasar Sari\n")

        index = story.story_index(self.proyek)
        ids = [e["id"] for e in index["entities"]]
        self.assertIn("character:arum", ids)
        self.assertIn("character:karim", ids)
        self.assertIn("location:pasar-sari", ids)
        # file bible dengan nama yang sama tidak menggandakan entitas codex
        self.assertEqual(ids.count("character:arum"), 1)
        arum = [e for e in index["entities"] if e["id"] == "character:arum"][0]
        self.assertEqual(arum["aliases"], ["Ru"])
        self.assertEqual(arum["source"], "codex")

    def test_entitas_ganda_dapat_id_berbeda(self):
        cfg = _fixtures.baca_full(self.proyek)
        cfg["codex"] = [
            {"id": "1", "name": "Arum", "type": "character"},
            {"id": "2", "name": "Arum", "type": "character"},
        ]
        _fixtures.tulis_full(self.proyek, cfg)
        ids = [e["id"] for e in story.story_index(self.proyek)["entities"]]
        self.assertEqual(ids, ["character:arum", "character:arum-2"])

    def test_timeline_benang_dan_adegan(self):
        self._tulis("bible/timeline.md",
                    "# Timeline\n\n## Sebelum Bab 1\n- Tahun 1998 — pasar terbakar.\n\n"
                    "- Bab 1 — Senin pagi.\n- Bab 3 — Kamis sore.\n")
        self._tulis("bible/plot-threads.md",
                    "# Plot\n\n| Benang | Dibuka | Harus ditutup | Status |\n"
                    "|---|---|---|---|\n| Hutang ibu | Bab 1 | Bab 5 | terbuka |\n")
        self._tulis("scenes/bab-01.md", "# Rencana Bab 1 — Hujan\n\n- Siapa?\n")
        index = story.story_index(self.proyek)
        self.assertEqual([t["chapter"] for t in index["timeline"]], [1, 3])
        self.assertTrue(all(t["text"].startswith("Bab") for t in index["timeline"]))
        self.assertEqual(index["threads"][0]["name"], "Hutang ibu")
        self.assertEqual(index["threads"][0]["opened"], 1)
        self.assertEqual(index["threads"][0]["closed"], 5)
        self.assertEqual(index["scenes"][0]["chapter"], "bab-01")
        self.assertEqual(index["scenes"][0]["title"], "Rencana Bab 1 — Hujan")

    def test_temuan_tertaut_ke_entitas(self):
        cfg = _fixtures.baca_full(self.proyek)
        cfg["codex"] = [{"id": "a", "name": "Arum", "type": "character",
                         "aliases": ["Ru"]}]
        _fixtures.tulis_full(self.proyek, cfg)
        self._tulis("chapters/bab-01.md",
                    "# Bab 1 — Hujan\n\nArum menutup warung di apotik lama.\n")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "review", "1",
                                         "--json"])
        self.assertEqual(kode, 0, keluar + galat)
        doc = json.loads(keluar)
        for f in doc["findings"]:
            self.assertIn("refs", f)
        tertaut = [f for f in doc["findings"] if f["refs"]]
        self.assertTrue(tertaut, "temuan yang menyebut Arum harus tertaut")
        self.assertEqual(tertaut[0]["refs"][0]["id"], "character:arum")
        # nama tak dikenal tidak menghasilkan tautan
        self.assertEqual(story.link_text("Tidak ada tokoh di sini.", doc and
                                         story.story_index(self.proyek)), [])

    def test_cli_story_dan_proyek_lama(self):
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "story", "--json"])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertIn("entities", json.loads(keluar))

        lama = self.tmp / "lama"
        lama.mkdir()
        (lama / "chapters").mkdir()
        (lama / "chapters" / "bab-01.md").write_text("# Bab 1\n\nHujan.\n",
                                                     encoding="utf-8")
        (lama / "novel.json").write_text(json.dumps({
            "title": "Lama", "author": "A",
            "codex": [{"id": "x", "name": "Raka", "type": "character"}],
        }), encoding="utf-8")
        kode, keluar, galat = novel.run(["--dir", str(lama), "story", "--json"])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertEqual([e["id"] for e in json.loads(keluar)["entities"]],
                         ["character:raka"])

    def test_proyek_besar(self):
        self._tulis("bible/timeline.md",
                    "# Timeline\n\n" + "".join("- Bab %d — hari %d.\n" % (i, i)
                                                for i in range(1, 61)))
        for i in range(1, 61):
            self._tulis("scenes/bab-%02d.md" % i, "# Rencana Bab %d\n" % i)
        index = story.story_index(self.proyek)
        self.assertEqual(len(index["timeline"]), 60)
        self.assertEqual(len(index["scenes"]), 60)


class FinalisasiTest(unittest.TestCase):
    """novel finalize: penghalang vs peringatan, snapshot, ekspor tanpa ubah naskah."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-fin-"))
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "Siap",
                          "--author", "Uji"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Hujan\n\n" + ("Arum menutup warung lalu pulang. " * 20) + "\n",
            encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _hash(self, rel):
        return hashlib.sha256((self.proyek / rel).read_bytes()).hexdigest()

    def test_peringatan_ritme_punya_detail(self):
        # A metric finding has no quoted line; finalize must still say what it measured.
        _kode, laporan, _ = self._laporan()
        ritme = [w for w in laporan["warnings"]
                 if w["code"] == "finding" and w["kind"] == "rhythm"]
        self.assertTrue(ritme, laporan["warnings"])
        self.assertTrue(ritme[0]["detail"].strip(), ritme[0])

    def _laporan(self):
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "finalize",
                                         "--no-export", "--json"])
        return kode, json.loads(keluar), keluar + galat

    def test_metadata_kosong_menghalangi_tanpa_menulis(self):
        jalur = self.proyek / ".ncw" / "project.json"
        data = json.loads(jalur.read_text(encoding="utf-8"))
        data["title"] = ""
        jalur.write_text(json.dumps(data), encoding="utf-8")
        kode, laporan, _ = self._laporan()
        self.assertEqual(kode, 1)
        self.assertFalse(laporan["ready"])
        self.assertIn("metadata", [b["code"] for b in laporan["blocking"]])
        self.assertFalse((self.proyek / "revisions").exists())
        self.assertFalse((self.proyek / "output" / "buku.md").exists())

    def test_bab_bolong_dan_nomor_salah_menghalangi(self):
        (self.proyek / "chapters" / "bab-03.md").write_text(
            "# Bab 3 — Lanjut\n\nIsi bab tiga.\n", encoding="utf-8")
        (self.proyek / "chapters" / "bab-04.md").write_text(
            "# Bab 9 — Salah\n\nIsi bab empat.\n", encoding="utf-8")
        kode, laporan, _ = self._laporan()
        self.assertEqual(kode, 1)
        kode_masalah = [b["code"] for b in laporan["blocking"]]
        self.assertIn("chapter_gap", kode_masalah)
        self.assertIn("finding", kode_masalah)
        self.assertIn("bab-02", " ".join(b["detail"] for b in laporan["blocking"]
                                         if b["code"] == "chapter_gap"))

    def test_siap_lalu_ekspor_snapshot_dan_naskah_utuh(self):
        if not shutil.which("pandoc"):
            self.skipTest("pandoc tidak terpasang")
        sebelum = self._hash("chapters/bab-01.md")
        kode, keluar, galat = novel.run(["--dir", str(self.proyek), "finalize"])
        self.assertEqual(kode, 0, keluar + galat)
        self.assertEqual(self._hash("chapters/bab-01.md"), sebelum)
        for nama in ("buku.md", "buku.docx", "buku.epub"):
            self.assertTrue((self.proyek / "output" / nama).is_file(), nama)
        cadangan = [p for p in (self.proyek / "revisions").iterdir() if p.is_dir()]
        self.assertEqual(len(cadangan), 1)
        self.assertIn("sebelum-terbit", cadangan[0].name)
        novel.verifikasi_snapshot(self.proyek, cadangan[0])

    def test_laporan_json_punya_skema_dan_hitungan(self):
        kode, laporan, _ = self._laporan()
        self.assertEqual(kode, 0)
        self.assertEqual(laporan["schema"], novel.FINALIZE_SCHEMA)
        self.assertEqual(laporan["chapters"], 1)
        self.assertEqual(set(laporan["counts"]), {"error", "warning", "info"})
        self.assertEqual(laporan["exports"], [])


class BabHeadingContractTest(unittest.TestCase):
    """The '# Bab N — Title' heading format has one source: CHAPTER_HEADING_RE."""

    def test_regex_ada_di_satu_tempat(self):
        # The heading pattern is compiled once, in publishing.py; every reader
        # imports it instead of repeating the literal.
        for nama in ("novel.py", "writer.py", "webui.py"):
            teks = (AKAR / nama).read_text(encoding="utf-8")
            for baris in teks.splitlines():
                if "Bab" in baris and "re." in baris and "#" in baris \
                        and "Rencana Adegan" not in baris:
                    self.fail("%s masih punya regex judul sendiri: %s"
                              % (nama, baris.strip()))
        teks = (AKAR / "publishing.py").read_text(encoding="utf-8")
        self.assertEqual(teks.count("CHAPTER_HEADING_RE = re.compile"), 1)

    def test_contoh_katalog_cocok_dengan_regex(self):
        import messages
        for kode in ("id", "en"):
            for key in ("check.note.heading", "review.evidence.heading",
                        "review.action.heading"):
                teks = messages.CATALOG[kode][key]
                m = re.search(r"'([^']+)'", teks)
                self.assertIsNotNone(m, (kode, key, teks))
                contoh = m.group(1).replace("{bab}", "1").replace("N", "1")
                self.assertIsNotNone(publishing.CHAPTER_HEADING_RE.search(contoh),
                                     (kode, key, contoh))

    def test_bentuk_kanonik_dan_variasi(self):
        for baris in ("# Bab 1 — Hujan", "# Bab 12 – Hujan", "# Bab 3 - Hujan",
                      "#  Bab  4  —  Hujan"):
            m = publishing.CHAPTER_HEADING_RE.search(baris + "\n\nIsi.\n")
            self.assertIsNotNone(m, baris)
            self.assertEqual(m.group(2).strip(), "Hujan")
        self.assertIsNone(publishing.CHAPTER_HEADING_RE.search("# Bab 1\n\nIsi.\n"))
        self.assertIsNone(publishing.CHAPTER_HEADING_RE.search("## Bab 1 — Hujan\n"))

    def test_pembaca_memakai_kontrak_yang_sama(self):
        self.assertEqual(novel._chapter_title("# Bab 7 — Tujuh\n\nIsi.\n", "bab-07.md"),
                         "Tujuh")
        self.assertEqual(novel._chapter_title("# Bab 7 - Tujuh\n\nIsi.\n", "bab-07.md"),
                         "Tujuh")
        self.assertEqual(publishing._serial_title("# Bab 2 — Dua\n\nIsi.\n", {}), "Dua")

class PlaceholderCheckTest(unittest.TestCase):
    """An untouched init chapter must fail check, not read as OK."""

    def test_bab_placeholder_gagal(self):
        tmp = Path(tempfile.mkdtemp(prefix="ncw-ph-"))
        try:
            proyek = tmp / "buku"
            assert novel.run(["init", str(proyek), "--title", "T", "--author", "A"])[0] == 0
            kode, keluar, _ = novel.run(["--dir", str(proyek), "check"])
            self.assertEqual(kode, 1)
            self.assertIn("placeholder", keluar.lower())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class PitchSummaryTest(unittest.TestCase):
    def test_tanpa_bisac_tidak_mencetak_placeholder(self):
        tmp = Path(tempfile.mkdtemp(prefix="ncw-pitch-"))
        try:
            proyek = tmp / "buku"
            assert novel.run(["init", str(proyek), "--title", "T", "--author", "A"])[0] == 0
            (proyek / "chapters" / "bab-01.md").write_text(
                "# Bab 1 — Hujan\n\nArum menutup warung lalu pulang.\n", encoding="utf-8")
            kode, keluar, _ = novel.run(["--dir", str(proyek), "pitch"])
            self.assertEqual(kode, 0)
            self.assertNotIn("BISAC", keluar)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
