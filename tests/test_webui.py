#!/usr/bin/env python3
"""Tes handler Web UI (Fase 1): server di port acak, tanpa jaringan luar.

Jalankan dari akar repo:  python3 tests/test_webui.py
"""

import base64
import contextlib
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

from http.server import BaseHTTPRequestHandler, HTTPServer

_ENV = getattr(os, "environ")

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _fixtures  # noqa: E402
import novel  # noqa: E402
import webui  # noqa: E402
import messages  # noqa: E402

# Anggaran waktu cleanup. Setiap tahap punya batas sendiri sehingga caller
# kedua (_CLOSE_WAIT_BATAS / _LIFECYCLE_WAIT) selalu lebih besar dari total
# anggaran owner dan tidak pernah melaporkan kegagalan palsu.
_BATAS_SHUTDOWN = 5.0     # serve loop diminta berhenti (dijalankan terbatas)
_BATAS_DRAIN = 10.0       # handler aktif dikuras
_BATAS_JOIN = 5.0         # serve thread di-join
_BATAS_SERVER = _BATAS_SHUTDOWN + _BATAS_DRAIN + _BATAS_JOIN   # 20 detik
_CLOSE_WAIT_BATAS = _BATAS_SERVER + 15.0                       # 35 detik
_BATAS_WORKER = 95.0      # join worker paralel
_BATAS_JOB = 90.0         # tunggu proses job selesai
_BATAS_MOCK = 5.0         # join thread mock
_LIFECYCLE_WAIT = (_BATAS_WORKER + _BATAS_JOB + _BATAS_SERVER
                   + _BATAS_MOCK + 45.0)                       # 255 detik


class _GagalCleanup(RuntimeError):
    """Kegagalan satu atau lebih tahap cleanup lifecycle.

    Menyimpan daftar (tahap, exception) agar exception asli tidak hilang di
    balik pesan string. Kompatibel dengan Python 3.9 (tanpa ExceptionGroup).
    """

    def __init__(self, pesan, kegagalan):
        self.kegagalan = [(tahap, exc) for tahap, exc in kegagalan]
        rincian = "; ".join(
            f"{tahap}: {type(exc).__name__}: {exc}" for tahap, exc in self.kegagalan)
        super().__init__(f"{pesan} [{rincian}]" if rincian else pesan)


def _jalankan_terbatas(nama, aksi, batas, kegagalan):
    """Jalankan aksi di thread terpisah dengan batas waktu nyata.

    Dipakai untuk API yang memblokir tanpa timeout (BaseServer.shutdown).
    Mengembalikan True bila aksi selesai tepat waktu. Bila melewati batas,
    kegagalan dicatat dengan identitas tahap dan thread pendamping dibiarkan
    daemon (tidak boleh menahan proses), sementara cleanup lanjutan tetap
    dijalankan — server_close() tetap menutup listener sehingga loop berhenti.
    """
    selesai = threading.Event()
    hasil = {}

    def kerja():
        try:
            aksi()
            hasil["ok"] = True
        except BaseException as exc:            # dicatat, tidak ditelan diam-diam
            hasil["err"] = exc
        finally:
            selesai.set()

    pendamping = threading.Thread(target=kerja, name=f"cleanup:{nama}", daemon=True)
    pendamping.start()
    if not selesai.wait(batas):
        kegagalan.append((nama, TimeoutError(
            f"{nama} belum selesai dalam {batas:.0f} dtk")))
        return False
    exc = hasil.get("err")
    if exc is not None:
        kegagalan.append((nama, exc))
        return False
    return True


class _Lifecycle:
    """Pemilik tunggal resource satu fixture.

    Urutan shutdown eksplisit, tidak bergantung pada LIFO callback:
      1. worker thread (join satu deadline monotonic)
      2. job background (tunggu selesai, bounded)
      3. server utama (stop_accepting -> shutdown -> drain -> server_close -> join)
      4. penutup tambahan (mock/aux), urutan pendaftaran terbalik
      5. temporary directory dihapus hanya bila langkah 1-4 bersih

    Konkurensi: satu caller menjadi pemilik cleanup; caller lain menunggu
    Event hingga cleanup selesai dan membaca hasil terminal yang sama.
    Lock tidak pernah dipegang selama operasi blocking.
    """

    def __init__(self, tmp=None):
        self.tmp = Path(tmp) if tmp is not None else None
        self.server = None
        self._penutup = []
        self._jobs = []
        self.workers = []
        self._kegagalan = []
        self._kegagalan_awal = []
        self._selesai = False
        self._berjalan = False
        self._kunci = threading.Lock()
        self._selesai_ev = threading.Event()

    # --------------------------------------------------------- pendaftaran
    def tambah_server(self, server):
        if server is None:
            return
        if self.server is not None and self.server is not server:
            self._penutup.append(("server-tambahan", server.tutup))
            return
        self.server = server

    def tambah_penutup(self, nama, fungsi):
        self._penutup.append((nama, fungsi))

    def tambah_job(self, job):
        """Daftarkan job background agar temp tidak dihapus saat masih jalan.

        Menerima dict job atau id job (job sisi server ada di ``webui.JOBS``).
        Idempotent: job yang sama tidak didaftarkan dua kali. Job ditunggu
        SETELAH worker dan SEBELUM server ditutup, agar tidak ada penulis
        temp yang masih aktif saat resource lain dibersihkan.
        """
        if isinstance(job, dict):
            jid = job.get("id")
            sumber = job
        else:
            jid = str(job)
            sumber = None
        if any(j[0] == jid for j in self._jobs):
            return

        def tunggu_job():
            data = sumber if sumber is not None else webui.JOBS.get(jid)
            if data is None:
                # Entri hilang BUKAN bukti job selesai. Tanpa bukti, perlakukan
                # sebagai belum aman sehingga temp tidak dihapus.
                raise RuntimeError(
                    f"job {jid} hilang dari registry; status tidak dapat dibuktikan")
            proses = data.get("_proses")
            if proses is not None and proses.poll() is None:
                try:
                    proses.wait(timeout=_BATAS_JOB)
                except Exception as exc:
                    raise RuntimeError(
                        f"job {jid} tidak selesai dalam {_BATAS_JOB:.0f} dtk") from exc
            data = sumber if sumber is not None else webui.JOBS.get(jid)
            if data is None:
                raise RuntimeError(
                    f"job {jid} hilang dari registry saat cleanup; status tidak jelas")
            if data.get("status") in ("antre", "jalan"):
                raise RuntimeError(
                    f"job {jid} masih {data.get('status')} saat cleanup")
        self._jobs.append((jid, tunggu_job))

    def tandai_gagal(self, nama, exc):
        """Tandai resource (mis. raw server) gagal ditutup.

        Temporary directory tidak akan dihapus walaupun langkah lain bersih.
        """
        with self._kunci:
            self._kegagalan.append((nama, exc))

    def jalankan_workers(self, threads):
        """Jalankan worker; cleanup hub sudah terdaftar sebelum start."""
        mulai = []
        for worker in threads:
            worker.start()
            mulai.append(worker)
            self.workers.append(worker)
        return mulai

    # -------------------------------------------------------------- cleanup
    def tutup(self):
        with self._kunci:
            if self._selesai:
                kegagalan = list(self._kegagalan)
                pemilik = False
            elif self._berjalan:
                kegagalan = None
                pemilik = False
            else:
                self._berjalan = True
                # Marker yang dicatat sebelum cleanup (mis. raw server gagal)
                # harus tetap dihitung; snapshot di dalam lock.
                self._kegagalan_awal = list(self._kegagalan)
                pemilik = True
        if not pemilik:
            # Bukan pemilik: tunggu hasil terminal yang sama. Tidak pernah
            # menyimpulkan sukses sebelum cleanup benar-benar selesai.
            if not self._selesai_ev.wait(_LIFECYCLE_WAIT):
                raise _GagalCleanup(
                    f"cleanup lifecycle belum selesai dalam {_LIFECYCLE_WAIT:.0f} dtk: {self.tmp}",
                    [("lifecycle-wait", TimeoutError(
                        f"owner masih berjalan setelah {_LIFECYCLE_WAIT:.0f} dtk"))])
            with self._kunci:
                kegagalan = list(self._kegagalan)
            if kegagalan:
                raise _GagalCleanup("cleanup lifecycle gagal", kegagalan)
            return

        kegagalan = []
        try:
            kegagalan = self._kegagalan_awal + self._jalankan()
            if not kegagalan and self.tmp is not None:
                try:
                    if self.tmp.exists():
                        shutil.rmtree(self.tmp)
                except Exception as exc:
                    kegagalan = [("rmtree", exc)]
        except BaseException as exc:
            # Sempit dan disengaja: pastikan handoff ownership + state terminal
            # walau terjadi interrupt; exception tetap diteruskan ke atas.
            kegagalan.append(("lifecycle", exc))
            raise
        finally:
            with self._kunci:
                # Gabungkan marker yang tercatat selama cleanup (mis.
                # tandai_gagal dari raw server) — jangan tertimpa.
                gabung = list(self._kegagalan_awal)
                for tahap, exc in self._kegagalan:
                    if (tahap, id(exc)) not in {(t, id(e)) for t, e in gabung}:
                        gabung.append((tahap, exc))
                for tahap, exc in kegagalan:
                    if (tahap, id(exc)) not in {(t, id(e)) for t, e in gabung}:
                        gabung.append((tahap, exc))
                self._kegagalan = gabung
                kegagalan = gabung
                self._selesai = True
                self._berjalan = False
            self._selesai_ev.set()
        if kegagalan:
            raise _GagalCleanup(
                f"cleanup lifecycle gagal; temporary directory dipertahankan: {self.tmp}",
                kegagalan)

    def _jalankan(self):
        kegagalan = []

        def langkah(nama, aksi):
            try:
                aksi()
            except Exception as exc:
                kegagalan.append((nama, exc))

        if self.workers:
            # Join client worker dulu agar tidak ada yang memakai server/tmp
            # saat server ditutup; satu deadline monotonic untuk semuanya.
            deadline = time.monotonic() + _BATAS_WORKER
            for worker in self.workers:
                if worker.ident is None:
                    continue
                try:
                    worker.join(timeout=max(0.0, deadline - time.monotonic()))
                except Exception as exc:
                    kegagalan.append((f"worker:{worker.name}", exc))
                    continue
                if worker.is_alive():
                    kegagalan.append(
                        (f"worker:{worker.name}", RuntimeError("thread masih hidup")))
        # Job background menulis ke temp: tunggu SEBELUM server/temp disentuh.
        for jid, tunggu in self._jobs:
            langkah(f"job:{jid}", tunggu)
        # Server sebelum penutup tambahan: handler yang masih dikuras bisa
        # memakai mock/aux; setelah server benar-benar tutup, penutup aman.
        if self.server is not None:
            langkah("server", self.server.tutup)
        for nama, fungsi in reversed(self._penutup):
            langkah(nama, fungsi)
        return kegagalan


class ServerUji:
    """Server di thread latar, port 0 (dipilih OS)."""

    def __init__(self, proyek, token=""):
        self.proyek = Path(proyek)
        self.token = token
        self.server = None
        self.port = None
        self.thread = None
        self._close_cond = threading.Condition()
        self._close_state = "OPEN"
        self._close_kegagalan = []
        self._started = False
        try:
            self.server = webui.make_server(self.proyek, "127.0.0.1", 0, token)
            self.port = self.server.server_address[1]

            self.thread = threading.Thread(target=self._loop, name="ServerUji",
                                           daemon=True)
            self.thread.start()
            self._started = True
            if not self.server.tunggu_siap(5):
                raise RuntimeError("serve_forever tidak masuk loop dalam 5 detik")
        except BaseException:
            # Exception konstruksi tetap utama; kegagalan cleanup dilaporkan
            # sebagai informasi sekunder ke stderr, tidak ditelan diam-diam.
            kegagalan = self._bersihkan_parsial()
            if kegagalan:
                print("ServerUji: cleanup parsial gagal: " + "; ".join(
                    f"{tahap}: {type(exc).__name__}: {exc}"
                    for tahap, exc in kegagalan), file=sys.stderr)
            raise

    def _loop(self):
        self.server.serve_forever()

    def _bersihkan_parsial(self):
        kegagalan = []
        server = self.server
        thread = self.thread
        if server is not None:
            langkah = [("stop_accepting", server.stop_accepting)]
            if self._started and server.loop_berjalan():
                langkah.append(("shutdown", server.shutdown))
            langkah.append(("drain_handlers",
                            lambda: server.drain_handlers(_BATAS_DRAIN)))
            langkah.append(("server_close", server.server_close))
            for tahap, aksi in langkah:
                if tahap == "shutdown":
                    _jalankan_terbatas(tahap, aksi, _BATAS_SHUTDOWN, kegagalan)
                    continue
                try:
                    hasil = aksi()
                except Exception as exc:
                    kegagalan.append((tahap, exc))
                    continue
                if tahap == "drain_handlers" and hasil is not None and not hasil[0]:
                    kegagalan.append((tahap, RuntimeError(
                        f"{hasil[1]} handler masih aktif saat konstruksi gagal")))
        if thread is not None and thread.ident is not None:
            try:
                thread.join(timeout=_BATAS_JOIN)
                if thread.is_alive():
                    kegagalan.append(("join", RuntimeError("serve thread masih hidup")))
            except Exception as exc:
                kegagalan.append(("join", exc))
        return kegagalan

    def tutup(self):
        with self._close_cond:
            # Deadline menunggu lebih besar dari total anggaran close owner
            # (shutdown ≤5 + drain 10 + join 5), sehingga caller kedua tidak
            # melaporkan kegagalan palsu saat owner masih dalam batas normal.
            tenggat = time.monotonic() + _CLOSE_WAIT_BATAS
            while self._close_state == "CLOSING":
                sisa = tenggat - time.monotonic()
                if sisa <= 0:
                    raise _GagalCleanup(
                        f"menunggu close ServerUji melebihi {_CLOSE_WAIT_BATAS:.0f} dtk",
                        [("close-owner", RuntimeError("masih CLOSING"))])
                self._close_cond.wait(sisa)
            if self._close_state == "CLOSED":
                return
            if self._close_state == "FAILED":
                raise _GagalCleanup("cleanup ServerUji sudah gagal",
                                    self._close_kegagalan)
            self._close_state = "CLOSING"
        kegagalan = []
        try:
            kegagalan = self._jalankan_close()
        except Exception as exc:
            # Error tak terduga dari close sequence: jangan sampai state
            # berakhir CLOSED padahal ada kegagalan; laporkan sebagai gagal.
            kegagalan = [("close", exc)]
        finally:
            with self._close_cond:
                self._close_kegagalan = kegagalan
                self._close_state = "FAILED" if kegagalan else "CLOSED"
                self._close_cond.notify_all()
        if kegagalan:
            raise _GagalCleanup("cleanup ServerUji gagal", kegagalan)

    def _jalankan_close(self):
        kegagalan = []
        server = self.server
        thread = self.thread

        def langkah(nama, aksi):
            try:
                return aksi()
            except Exception as exc:
                kegagalan.append((nama, exc))
                return None

        if server is not None:
            langkah("stop_accepting", server.stop_accepting)
            # shutdown() memblokir sampai loop selesai dan tidak punya timeout.
            # Batasi dengan thread pendamping agar owner tidak terjebak.
            if self._started and server.loop_berjalan():
                _jalankan_terbatas("shutdown", server.shutdown,
                                   _BATAS_SHUTDOWN, kegagalan)
            hasil = langkah("drain_handlers",
                            lambda: server.drain_handlers(_BATAS_DRAIN))
            if hasil is not None and not hasil[0]:
                kegagalan.append(("drain_handlers",
                                  RuntimeError(f"{hasil[1]} handler masih aktif")))
            langkah("server_close", server.server_close)
        if thread is not None and thread.ident is not None:
            def _join():
                thread.join(timeout=_BATAS_JOIN)
                if thread.is_alive():
                    raise RuntimeError("serve thread masih hidup")
            langkah("join", _join)
        return kegagalan


    def get(self, jalur, token=None, host=None):
        url = f"http://127.0.0.1:{self.port}{jalur}"
        req = urllib.request.Request(url)
        pakai = token if token is not None else self.token
        if pakai:
            req.add_header("Authorization", f"Bearer {pakai}")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read().decode("utf-8"), r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8"), e.headers.get("Content-Type", "")


    def get_json(self, jalur):
        status, badan, _ = self.get(jalur)
        try:
            return status, json.loads(badan), ""
        except json.JSONDecodeError:
            return status, {}, ""

    def kirim(self, metode, jalur, obj=None, token=None, asal=None):
        data = json.dumps(obj).encode("utf-8") if obj is not None else None
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{jalur}", data=data, method=metode)
        req.add_header("Content-Type", "application/json")
        pakai = token if token is not None else self.token
        if pakai:
            req.add_header("Authorization", f"Bearer {pakai}")
        if asal:
            req.add_header("Origin", asal)
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.status, json.loads(r.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8") or "{}")


def _pasang_lifecycle(test, tmp=None, class_level=False):
    """Buat satu lifecycle owner per fixture dan daftarkan satu callback.

    Satu-satunya titik penghapusan temporary directory ada di hub ini; tidak
    ada state temp terpisah yang bisa menduplikasi status server.
    """
    hub = _Lifecycle(tmp)
    if class_level:
        test.addClassCleanup(hub.tutup)
    else:
        test.addCleanup(hub.tutup)
    return hub


def _register_workers(hub, threads):
    """Jalankan worker lewat hub; hub men-join dengan satu deadline monotonic."""
    return hub.jalankan_workers(threads)


def _tutup_raw(server, thread=None):
    """Tutup server mentah (bukan ServerUji) dengan urutan drain-aware.

    Dipakai server lokal di dalam satu test yang tidak dimiliki lifecycle
    fixture. Semua tahap diupayakan; kegagalan digabung dan dilaporkan.
    """
    kegagalan = []

    def langkah(nama, aksi):
        try:
            return aksi()
        except Exception as exc:
            kegagalan.append((nama, exc))
            return None

    langkah("stop_accepting", server.stop_accepting)
    if (thread is None or thread.ident is not None) and getattr(
            server, "loop_berjalan", lambda: True)():
        _jalankan_terbatas("shutdown", server.shutdown, _BATAS_SHUTDOWN, kegagalan)
    hasil = langkah("drain_handlers", lambda: server.drain_handlers(_BATAS_DRAIN))
    if hasil is not None and not hasil[0]:
        kegagalan.append(("drain_handlers",
                          RuntimeError(f"{hasil[1]} handler masih aktif")))
    langkah("server_close", server.server_close)
    if thread is not None and thread.ident is not None:
        def _join():
            thread.join(timeout=_BATAS_JOIN)
            if thread.is_alive():
                raise RuntimeError("serve thread masih hidup")
        langkah("join", _join)
    if kegagalan:
        raise _GagalCleanup("cleanup raw server gagal", kegagalan)


class WebUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-web-"))
        cls._hub = _pasang_lifecycle(cls, cls.tmp, class_level=True)
        cls.proyek = cls.tmp / "buku"
        subprocess_init = novel.run([
            "init", str(cls.proyek), "--title", "Warung Uji", "--author", "Penulis",
        ])
        assert subprocess_init[0] == 0, subprocess_init
        (cls.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Hujan\n\nHujan berhenti pukul delapan. Karim membuka terpal.\n",
            encoding="utf-8")
        (cls.proyek / "bible" / "characters" / "raka.md").write_text(
            "# Raka\n\n- Peran: pemilik warung.\n- Keinginan: membuka cabang.\n",
            encoding="utf-8")
        (cls.proyek / "bible" / "world" / "pasar-sari.md").write_text(
            "# Pasar Sari\n\n- Letak: ujung gang.\n- Suasana: ramai sebelum subuh.\n",
            encoding="utf-8")
        with (cls.proyek / "bible" / "canon-glossary.md").open(
                "a", encoding="utf-8") as f:
            f.write('\n## Istilah Khusus\n- "cuci kering" (bukan "cuci bersih")\n')
        cls.server = ServerUji(cls.proyek)
        cls._hub.tambah_server(cls.server)

    @classmethod
    def tearDownClass(cls):
        pass

    def json_get(self, jalur):
        status, badan, tipe = self.server.get(jalur)
        self.assertIn("application/json", tipe)
        return status, json.loads(badan)

    # ---------------------------------------------------------- halaman & aset
    def test_halaman_utama(self):
        status, badan, tipe = self.server.get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", tipe)
        self.assertIn("Novel Co-Writer", badan)

    def test_aset_tidak_bisa_keluar_folder(self):
        status, _, _ = self.server.get("/assets/../../webui.py")
        self.assertIn(status, (400, 404))

    def test_null_byte_ditolak_setelah_unquote(self):
        # %00 is only decoded by unquote(); the check must run after it, or
        # Path() raises ValueError and the request becomes a 500.
        status, _, _ = self.server.get("/assets/x%00.png")
        self.assertEqual(status, 400)
        status, data = self.json_get("/api/file?path=a%00b")
        self.assertEqual(status, 400)
        self.assertEqual(data["error"]["kode"], "path_kosong")

    # ---------------------------------------------------------- API baca
    def test_project(self):
        status, data = self.json_get("/api/project")
        self.assertEqual(status, 200)
        self.assertEqual(data["judul"], "Warung Uji")
        self.assertEqual(data["bab"], 1)
        self.assertEqual(data["target_kata"], 0)
        self.assertEqual(data["batas_kata_bab"], 60000)
        self.assertEqual(data["batas_segmen"], 10000)

    def test_tree(self):
        status, data = self.json_get("/api/tree")
        self.assertEqual(status, 200)
        nama = [b["path"] for b in data["pohon"]["chapters"]]
        self.assertIn("chapters/bab-01.md", nama)

    def test_bible(self):
        status, data = self.json_get("/api/bible")
        self.assertEqual(status, 200)
        grup = {g["judul"]: g["kartu"] for g in data["grup"]}
        nama = {k["nama"] for kartu in grup.values() for k in kartu}
        self.assertIn("Raka", nama)
        self.assertIn("Pasar Sari", nama)
        self.assertIn("cuci kering", nama)
        raka = next(k for k in grup["Tokoh"] if k["nama"] == "Raka")
        self.assertEqual(raka["path"], "bible/characters/raka.md")
        self.assertIn("pemilik warung", raka["ringkas"])
        istilah = next(k for k in grup["Istilah"] if k["nama"] == "cuci kering")
        self.assertEqual(istilah["path"], "bible/canon-glossary.md")
        self.assertGreater(istilah["baris"], 0)

    def test_bible_200_berkas_di_bawah_anggaran(self):
        with tempfile.TemporaryDirectory(prefix="ncw-bible-") as tmp:
            akar = Path(tmp)
            folder = akar / "bible" / "characters"
            folder.mkdir(parents=True)
            for i in range(200):
                (folder / f"tokoh-{i:03d}.md").write_text(
                    f"# Tokoh {i}\n\n- Peran: penguji.\n", encoding="utf-8")
            webui._bible_cards(akar)  # hangatkan cache disk
            terbaik = None
            for _ in range(5):
                mulai = time.perf_counter()
                data = webui._bible_cards(akar)
                elapsed = time.perf_counter() - mulai
                terbaik = elapsed if terbaik is None else min(terbaik, elapsed)
        jumlah = sum(len(g["kartu"]) for g in data["grup"])
        self.assertEqual(jumlah, 200)
        # Anggaran nominal 200 ms; di host bersama (CI, mesin uji sibuk) satu
        # pembacaan bisa 2x lebih lambat. Ambil yang tercepat dari lima
        # percobaan dan beri kepala ruang 2,5x agar tes tidak flaky.
        self.assertLess(terbaik, 0.5, f"panel bibel {terbaik * 1000:.0f} ms")

    def test_file_bab(self):
        status, data = self.json_get("/api/file?path=chapters/bab-01.md")
        self.assertEqual(status, 200)
        self.assertIn("Hujan berhenti", data["isi"])
        self.assertGreater(data["kata"], 0)

    def test_file_akar_diizinkan(self):
        status, data = self.json_get("/api/file?path=.ncw/project.json")
        self.assertEqual(status, 200)
        self.assertIn("Warung Uji", data["isi"])

    # ---------------------------------------------------------- penjagaan
    def test_traversal_ditolak(self):
        status, data = self.json_get("/api/file?path=../../etc/passwd")
        self.assertEqual(status, 400)
        self.assertIn("error", data)

    def test_path_tersembunyi_ditolak(self):
        status, data = self.json_get("/api/file?path=.git/config")
        self.assertEqual(status, 400)

    def test_folder_runtime_tidak_dibaca(self):
        # Non-vendored projects do not ship data/, so make one to test the rule.
        (self.proyek / "data").mkdir(exist_ok=True)
        (self.proyek / "data" / "kbbi-wordlist.json").write_text("{}", encoding="utf-8")
        status, data = self.json_get("/api/file?path=data/kbbi-wordlist.json")
        self.assertEqual(status, 403)

    def test_endpoint_tidak_dikenal(self):
        status, data = self.json_get("/api/apa-ini")
        self.assertEqual(status, 404)

    def test_host_aneh_ditolak(self):
        koneksi = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        koneksi.putrequest("GET", "/api/project", skip_host=True)
        koneksi.putheader("Host", "penyerang.example")
        koneksi.endheaders()
        resp = koneksi.getresponse()
        self.assertEqual(resp.status, 421)
        koneksi.close()

    # ---------------------------------------------------------- perintah
    def test_check(self):
        status, data = self.json_get("/api/check")
        self.assertEqual(status, 200)
        self.assertIn(data["kode"], (0, 1))
        self.assertIsInstance(data["keluaran"], str)

    def test_context(self):
        status, data = self.json_get("/api/context?bab=1&maks_kata=400")
        self.assertEqual(status, 200)
        self.assertEqual(data["kode"], 0)
        self.assertIn("Konteks Bab 1", data["keluaran"])

    def test_context_bab_tidak_valid(self):
        status, data = self.json_get("/api/context?bab=0")
        self.assertEqual(status, 400)

    def test_context_maks_tidak_valid(self):
        status, _ = self.json_get("/api/context?bab=1&maks_kata=10")
        self.assertEqual(status, 400)


class TokenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-web-token-"))
        cls._hub = _pasang_lifecycle(cls, cls.tmp, class_level=True)
        cls.proyek = cls.tmp / "buku"
        assert novel.run(["init", str(cls.proyek), "--title", "T", "--author", "A"])[0] == 0
        cls.server = ServerUji(cls.proyek, token="rahasia-panjang-123")
        cls._hub.tambah_server(cls.server)

    @classmethod
    def tearDownClass(cls):
        pass

    def test_tanpa_token_ditolak(self):
        status, data, _ = self.server.get("/api/project", token="")
        self.assertEqual(status, 401)

    def test_token_salah_ditolak(self):
        status, _, _ = self.server.get("/api/project", token="salah")
        self.assertEqual(status, 401)

    def test_token_benar(self):
        status, _, _ = self.server.get("/api/project", token="rahasia-panjang-123")
        self.assertEqual(status, 200)

    def test_halaman_tetap_tanpa_token(self):
        status, badan, _ = self.server.get("/", token="")
        self.assertEqual(status, 200)
        self.assertIn("Novel Co-Writer", badan)


class KonfigurasiTest(unittest.TestCase):
    def test_host_non_localhost_tanpa_token_ditolak(self):
        kode = webui.main(["--host", "0.0.0.0", "--port", "0", "--dir", str(AKAR)])
        self.assertEqual(kode, 2)

    def test_token_terlalu_pendek_ditolak(self):
        kode = webui.main(["--host", "0.0.0.0", "--port", "0", "--dir", str(AKAR),
                           "--token", "pendek"])
        self.assertEqual(kode, 2)

    def test_folder_bukan_proyek_ditolak(self):
        tmp = Path(tempfile.mkdtemp(prefix="ncw-bukan-"))
        try:
            with self.assertRaises(webui.GalatAPI):
                webui.make_server(tmp, "127.0.0.1", 0)
        finally:
            shutil.rmtree(tmp)


class EditorTest(unittest.TestCase):
    """Fase 2: tulis dengan If-Match, riwayat, pratinjau, snapshot."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-edit-"))
        cls._hub = _pasang_lifecycle(cls, cls.tmp, class_level=True)
        cls.proyek = cls.tmp / "buku"
        assert novel.run(["init", str(cls.proyek), "--title", "Warung", "--author", "Uji"])[0] == 0
        cls.server = ServerUji(cls.proyek)
        cls._hub.tambah_server(cls.server)

    @classmethod
    def tearDownClass(cls):
        pass

    def _baca(self, rel):
        status, data, _ = self.server.get_json("/api/file?path=" + rel)
        self.assertEqual(status, 200, data)
        return data

    def test_tulis_berkas_baru(self):
        status, data = self.server.kirim("PUT", "/api/file", {
            "path": "scenes/bab-02.md", "isi": "# Rencana\n\n- POV: Karim\n", "if_match": ""})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["path"], "scenes/bab-02.md")
        self.assertTrue(data["hash"])
        self.assertEqual(self._baca("scenes/bab-02.md")["isi"], "# Rencana\n\n- POV: Karim\n")

    def test_tulis_menghasilkan_hash_baru_dan_riwayat(self):
        rel = "chapters/bab-01.md"
        awal = self._baca(rel)
        status, data = self.server.kirim("PUT", "/api/file", {
            "path": rel, "isi": awal["isi"] + "\nParagraf tambahan.\n", "if_match": awal["hash"]})
        self.assertEqual(status, 200, data)
        self.assertNotEqual(data["hash"], awal["hash"])
        status, hist, _ = self.server.get_json("/api/history?path=" + rel)
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(hist["versi"]), 1)
        versi = hist["versi"][0]["versi"]
        status, isi, _ = self.server.get_json(f"/api/history?path={rel}&versi={versi}")
        self.assertEqual(status, 200)
        self.assertEqual(isi["isi"], awal["isi"])

    def test_konflik_if_match(self):
        rel = "chapters/bab-01.md"
        sekarang = self._baca(rel)
        status, data = self.server.kirim("PUT", "/api/file", {
            "path": rel, "isi": "isi dari tab lain\n", "if_match": "hash-basi"})
        self.assertEqual(status, 409)
        self.assertEqual(data["sekarang"]["hash"], sekarang["hash"])
        self.assertIn("isi", data["sekarang"])

    def test_tulis_runtime_ditolak(self):
        for rel in ("novel.py", "data/kbbi-wordlist.json", "templates/bible/index.md"):
            status, data = self.server.kirim("PUT", "/api/file", {
                "path": rel, "isi": "x", "if_match": ""})
            self.assertIn(status, (400, 403), f"{rel} seharusnya ditolak, dapat {status}")

    def test_tulis_traversal_ditolak(self):
        status, _ = self.server.kirim("PUT", "/api/file", {
            "path": "../keluar.md", "isi": "x", "if_match": ""})
        self.assertEqual(status, 400)

    def test_origin_lain_ditolak(self):
        status, _ = self.server.kirim("PUT", "/api/file", {
            "path": "chapters/bab-01.md", "isi": "x", "if_match": ""},
            asal="http://penyerang.example")
        self.assertEqual(status, 403)

    def test_pratinjau_html(self):
        status, data, _ = self.server.get_json("/api/preview?path=chapters/bab-01.md")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["mode"], "html")
        self.assertIn("<h1", data["html"])

    def test_check_memberi_rinci_per_bab(self):
        status, data, _ = self.server.get_json("/api/check")
        self.assertEqual(status, 200)
        self.assertIn("rinci", data)
        self.assertIsInstance(data["rinci"]["bab"], list)
        if data["rinci"]["bab"]:
            self.assertIn("berkas", data["rinci"]["bab"][0])

    def test_snapshot_dibuat(self):
        status, data = self.server.kirim("POST", "/api/snapshot", {"label": "uji"})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["kode"], 0)
        self.assertTrue((self.proyek / "revisions").exists())

    def test_pulihkan_versi(self):
        rel = "bible/timeline.md"
        awal = self._baca(rel)
        isi_baru = awal["isi"] + "\n- Baris tambahan.\n"
        status, d1 = self.server.kirim("PUT", "/api/file", {
            "path": rel, "isi": isi_baru, "if_match": awal["hash"]})
        self.assertEqual(status, 200, d1)
        _, hist, _ = self.server.get_json("/api/history?path=" + rel)
        versi = hist["versi"][0]["versi"]
        status, d2 = self.server.kirim("POST", "/api/history/restore", {
            "path": rel, "versi": versi, "if_match": d1["hash"]})
        self.assertEqual(status, 200, d2)
        self.assertEqual(self._baca(rel)["isi"], awal["isi"])
        self.assertIn("snapshot", d2)


class JobTest(unittest.TestCase):
    """Fase 3: job pipeline (run, polling, cancel, validasi argumen)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-job-"))
        cls._hub = _pasang_lifecycle(cls, cls.tmp, class_level=True)
        cls.proyek = cls.tmp / "buku"
        assert novel.run(["init", str(cls.proyek), "--title", "J", "--author", "A"])[0] == 0
        (cls.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Uji\n\nHujan turun. Karim membuka warung.\n", encoding="utf-8")
        cls.server = ServerUji(cls.proyek)
        cls._hub.tambah_server(cls.server)

    @classmethod
    def tearDownClass(cls):
        pass

    def _tunggu(self, jid, batas=90):
        # Daftarkan ke hub agar temp tidak dihapus bila job masih berjalan
        # ketika test berakhir (mis. assertion gagal lebih awal).
        self._hub.tambah_job(jid)
        akhir = time.time() + batas
        while time.time() < akhir:
            status, data = self.server.kirim("GET", "/api/jobs/" + jid)
            self.assertEqual(status, 200, data)
            if data["status"] not in ("antre", "jalan"):
                return data
            time.sleep(0.4)
        self.fail(f"job {jid} tidak selesai dalam {batas} detik")

    def test_build_sebagai_job(self):
        status, mulai = self.server.kirim("POST", "/api/run", {"cmd": "build", "args": []})
        self.assertEqual(status, 202, mulai)
        self._hub.tambah_job(mulai["id"])
        selesai = self._tunggu(mulai["id"])
        self.assertEqual(selesai["kode"], 0, selesai)
        self.assertEqual(selesai["status"], "selesai")
        gabung = "\n".join(selesai["log"])
        self.assertIn("epub", gabung.lower())
        self.assertTrue((self.proyek / "output" / "buku.epub").exists())

    def test_perintah_berbahaya_ditolak(self):
        for isi in ({"cmd": "init", "args": []},
                    {"cmd": "detect", "args": ["--all"]},
                    {"cmd": "build", "args": ["--shell"]},
                    {"cmd": "build", "args": ["x\ny"]},
                    {"cmd": "", "args": []}):
            status, data = self.server.kirim("POST", "/api/run", isi)
            self.assertEqual(status, 400, f"{isi} seharusnya ditolak: {data}")

    def test_daftar_job(self):
        status, data = self.server.kirim("GET", "/api/jobs")
        self.assertEqual(status, 200)
        self.assertIn("jobs", data)
        self.assertIsInstance(data["jobs"], list)

    def test_job_tidak_ada(self):
        status, _ = self.server.kirim("GET", "/api/jobs/9999")
        self.assertEqual(status, 404)

    def test_batal_job(self):
        status, mulai = self.server.kirim("POST", "/api/run", {"cmd": "build", "args": []})
        self.assertEqual(status, 202)
        status, _ = self.server.kirim("POST", f"/api/jobs/{mulai['id']}/cancel", {})
        self.assertEqual(status, 200)
        selesai = self._tunggu(mulai["id"], batas=90)
        self.assertIn(selesai["status"], ("dibatalkan", "selesai", "gagal"))


class SerialTest(unittest.TestCase):
    """Perintah `serial` menghasilkan paket tempel yang bersih per platform."""

    def test_paket_bersih(self):
        tmp = Path(tempfile.mkdtemp(prefix="ncw-serial-"))
        try:
            proyek = tmp / "buku"
            assert novel.run(["init", str(proyek), "--title", "S", "--author", "A"])[0] == 0
            (proyek / "chapters" / "bab-01.md").write_text(
                "# Bab 1 — Warung Tutup\n\nHujan berhenti. Karim membuka terpal.\n\n***\n\n"
                "Nur datang membawa tas.\n", encoding="utf-8")
            kode, keluar, galat = novel.run(["--dir", str(proyek), "serial", "1"])
            self.assertEqual(kode, 0, keluar + galat)
            paket = proyek / "output" / "serial" / "karyakarsa"
            html = (paket / "bab-01.html").read_text(encoding="utf-8")
            self.assertIn("<p>", html)
            self.assertNotIn("<h1", html)          # judul internal dibuang
            self.assertNotIn("<head", html)        # fragmen tanpa kepala dokumen
            self.assertNotIn("<body", html)
            self.assertNotIn("***", html)          # pemisah adegan diganti
            self.assertIn("⁂", html)
            for nama in ("bab-01.md", "bab-01.txt", "index.json"):
                self.assertTrue((paket / nama).exists(), nama)
        finally:
            shutil.rmtree(tmp)


class SettingsPromoteTest(unittest.TestCase):
    """Fase 4: pengaturan kredensial server dan promosi draf."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-set-"))
        cls.proyek = cls.tmp / "buku"
        cls._cfg_lama = _ENV.get("NOVEL_CONFIG_DIR")
        cls._env_lama = {k: _ENV.get(k) for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL")}

        def pulihkan_env():
            if cls._cfg_lama is None:
                _ENV.pop("NOVEL_CONFIG_DIR", None)
            else:
                _ENV["NOVEL_CONFIG_DIR"] = cls._cfg_lama
            for key, value in cls._env_lama.items():
                if value is None:
                    _ENV.pop(key, None)
                else:
                    _ENV[key] = value

        cls._hub = _Lifecycle(cls.tmp)

        def bersihkan_kelas():
            # Urutan eksplisit: resource (server/mock/temp) dulu, environment
            # paling akhir. Satu callback agar tidak bergantung pada LIFO dan
            # agar temp tetap terdaftar sejak awal.
            try:
                cls._hub.tutup()
            finally:
                pulihkan_env()

        cls.addClassCleanup(bersihkan_kelas)
        assert novel.run(["init", str(cls.proyek), "--title", "S", "--author", "A"])[0] == 0
        (cls.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Awal\n\nHujan berhenti.\n", encoding="utf-8")
        _ENV["NOVEL_CONFIG_DIR"] = str(cls.tmp / "cfg")
        for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
            _ENV.pop(k, None)
        cls.mock = _mock_llm()
        cls.base = cls.mock.base
        cls._hub.tambah_penutup("mock", cls.mock.tutup)
        cls.server = ServerUji(cls.proyek)
        cls._hub.tambah_server(cls.server)

    @classmethod
    def tearDownClass(cls):
        pass

    def test_awal_kunci_kosong(self):
        status, data, _ = self.server.get_json("/api/settings")
        self.assertEqual(status, 200)
        self.assertFalse(data["llm"]["key_set"])

    def test_simpan_kunci_tidak_mengembalikan_nilai(self):
        rahasia = "sk-rahasia-panjang-1234"
        status, data = self.server.kirim("POST", "/api/settings/llm", {
            "base_url": self.base, "model": "model-a", "api_key": rahasia})
        self.assertEqual(status, 200, data)
        self.assertTrue(data["key_set"])
        self.assertNotIn(rahasia, json.dumps(data))
        self.assertNotIn("key_tail", json.dumps(data))
        env = (self.tmp / "cfg" / "env")
        self.assertTrue(env.exists())
        self.assertEqual(env.stat().st_mode & 0o777, 0o600)
        self.assertIn(rahasia, env.read_text(encoding="utf-8"))
        _, s, _ = self.server.get_json("/api/settings")
        self.assertTrue(s["llm"]["key_set"])
        self.assertNotIn("key_tail", s["llm"])
        self.assertNotIn("1234", json.dumps(s))       # potongan ekor pun tak boleh
        self.assertNotIn("rahasia", json.dumps(s))

    def test_tes_koneksi_meredaksi_key_dari_pesan_galat(self):
        rahasia = "sk-bocor-jangan-sampai-keluar-9999"
        self.server.kirim("POST", "/api/settings/llm", {
            "base_url": self.base, "model": "model-a", "api_key": rahasia})
        pesan = "HTTP 401 dari provider: key=" + rahasia + " ditolak"

        def gagal(_konf):
            raise RuntimeError(pesan)

        with mock.patch.object(webui.writer, "list_models", side_effect=gagal):
            status, data = self.server.kirim("POST", "/api/settings/test", {})
        self.assertEqual(status, 200, data)
        self.assertFalse(data["ok"])
        self.assertNotIn(rahasia, json.dumps(data))
        self.assertIn("***", data["pesan"])

    def test_base_url_tidak_valid(self):
        status, _ = self.server.kirim("POST", "/api/settings/llm", {"base_url": "ftp://x"})
        self.assertEqual(status, 400)

    def test_kunci_terlalu_pendek(self):
        status, _ = self.server.kirim("POST", "/api/settings/llm", {"api_key": "abc"})
        self.assertEqual(status, 400)

    def test_tes_koneksi_ke_mock(self):
        self.server.kirim("POST", "/api/settings/llm", {
            "base_url": self.base, "model": "model-a", "api_key": "sk-uji-12345678"})
        _ENV["LLM_BASE_URL"] = self.base
        try:
            status, data = self.server.kirim("POST", "/api/settings/test", {})
            self.assertEqual(status, 200, data)
            self.assertTrue(data["ok"], data)
            self.assertEqual(data["jumlah"], 2)
        finally:
            _ENV.pop("LLM_BASE_URL", None)

    def test_tes_koneksi_meneruskan_pesan_galat(self):
        self.server.kirim("POST", "/api/settings/llm", {
            "base_url": "https://contoh.invalid/v1", "model": "m",
            "api_key": "kunci-uji-1234"})
        pesan = ("HTTP 403 Forbidden dari https://contoh.invalid/v1/models — "
                 + "x" * 260 + " | ditolak penyedia")
        with mock.patch.object(webui.writer, "list_models",
                               side_effect=RuntimeError(pesan)):
            status, data = self.server.kirim("POST", "/api/settings/test", {})
        self.assertEqual(status, 200)
        self.assertFalse(data["ok"])
        self.assertIn("HTTP 403", data["pesan"])
        self.assertGreater(len(data["pesan"]), 200)

    def test_promote_draf_ke_chapters(self):
        isi_draf = (
            "# Bab 1 — Awal\n\n"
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
        status, d = self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md", "isi": isi_draf, "if_match": ""})
        self.assertEqual(status, 200, d)
        _, bab, _ = self.server.get_json("/api/file?path=chapters/bab-01.md")
        status, data = self.server.kirim("POST", "/api/promote", {
            "bab": 1, "if_match": bab["hash"]})
        self.assertEqual(status, 200, data)
        self.assertTrue(data["validasi"]["ok"])
        _, baru, _ = self.server.get_json("/api/file?path=chapters/bab-01.md")
        self.assertEqual(baru["isi"], isi_draf)
        self.assertTrue((self.proyek / "revisions").exists())

    def test_promote_konflik(self):
        self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md", "isi": "# Bab 1 — Awal\n\nDraf.\n", "if_match": ""})
        status, _ = self.server.kirim("POST", "/api/promote", {"bab": 1, "if_match": "hash-basi"})
        self.assertEqual(status, 409)

    def test_promote_tanpa_draf(self):
        status, _ = self.server.kirim("POST", "/api/promote", {"bab": 7, "if_match": ""})
        self.assertEqual(status, 404)


class _MockPlainServer(HTTPServer):
    """HTTPServer kecil yang memberi tahu saat serve loop benar-benar aktif."""

    def __init__(self, *args, **kwargs):
        self._siap = threading.Event()
        self._berjalan = False
        super().__init__(*args, **kwargs)

    def service_actions(self):
        self._berjalan = True
        self._siap.set()

    def tunggu_siap(self, timeout):
        return self._siap.wait(timeout)

    def loop_berjalan(self):
        return self._berjalan

    def serve_forever(self, poll_interval=0.5):
        # Latch di-reset saat loop keluar: shutdown() setelah loop mati tidak
        # boleh menunggu event yang tak akan pernah di-set lagi.
        try:
            super().serve_forever(poll_interval)
        finally:
            self._berjalan = False


class _MockLLM:
    """Pemilik server mock LLM: listener + thread + readiness + close.

    HTTPServer tidak punya ``tutup``; ownership dibungkus objek ini dan cleanup
    tidak pernah menunjuk method yang tidak ada.
    """

    def __init__(self, server, thread, base):
        self.server = server
        self.thread = thread
        self.base = base
        self._ditutup = False
        self._kegagalan = []
        self._kunci = threading.Lock()

    def tutup(self):
        with self._kunci:
            if self._ditutup:
                kegagalan = list(self._kegagalan)
                pemilik = False
            else:
                self._ditutup = True
                kegagalan = []
                pemilik = True
        if not pemilik:
            if kegagalan:
                raise _GagalCleanup("cleanup mock LLM sudah gagal", kegagalan)
            return

        def langkah(nama, aksi):
            try:
                aksi()
            except Exception as exc:
                kegagalan.append((nama, exc))

        # shutdown hanya sah bila loop benar-benar berjalan; kalau tidak,
        # shutdown() menunggu event yang tak pernah diset.
        if self.thread.ident is not None and self.server.loop_berjalan():
            _jalankan_terbatas("mock.shutdown", self.server.shutdown,
                               _BATAS_SHUTDOWN, kegagalan)
        langkah("mock.server_close", self.server.server_close)
        if self.thread.ident is not None:
            def _join():
                self.thread.join(timeout=_BATAS_MOCK)
                if self.thread.is_alive():
                    raise RuntimeError("mock thread masih hidup")
            langkah("mock.join", _join)
        with self._kunci:
            self._kegagalan = kegagalan
        if kegagalan:
            raise _GagalCleanup("cleanup mock LLM gagal", kegagalan)


def _mock_llm():
    """Server OpenAI-compatible kecil untuk /models."""
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            b = json.dumps({"data": [{"id": "model-a"}, {"id": "model-b"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

    srv = _MockPlainServer(("127.0.0.1", 0), H)
    thread = threading.Thread(target=srv.serve_forever, name="mock-llm", daemon=True)
    try:
        thread.start()
        if not srv.tunggu_siap(5):
            raise RuntimeError("mock LLM tidak masuk serve loop dalam 5 detik")
    except BaseException:
        # Partial failure: hentikan loop (bila sudah jalan), tutup listener,
        # lalu join bounded agar tidak ada thread yatim.
        kegagalan = []
        if thread.ident is not None and srv.loop_berjalan():
            _jalankan_terbatas("shutdown", srv.shutdown, _BATAS_SHUTDOWN, kegagalan)
        try:
            srv.server_close()
        except Exception as exc:
            kegagalan.append(("server_close", exc))
        if thread.ident is not None:
            thread.join(timeout=_BATAS_MOCK)
            if thread.is_alive():
                kegagalan.append(("join", RuntimeError("mock thread masih hidup")))
        if kegagalan:
            print("mock LLM: cleanup parsial gagal: " + "; ".join(
                f"{t}: {type(e).__name__}: {e}" for t, e in kegagalan),
                file=sys.stderr)
        raise
    return _MockLLM(srv, thread, f"http://127.0.0.1:{srv.server_address[1]}/v1")


class MultiProyekTest(unittest.TestCase):
    """Fase 5: daftar proyek dan pergantian proyek aktif."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-multi-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.root = self.tmp / "novel"
        self.root.mkdir()
        for nama, judul in (("a", "Novel A"), ("b", "Novel B")):
            proyek = self.root / nama
            assert novel.run(["init", str(proyek), "--title", judul, "--author", "U"])[0] == 0
        (self.root / "bukan-proyek").mkdir()
        self.server = ServerUji(self.root / "a")
        self._hub.tambah_server(self.server)

    def tearDown(self):
        pass

    def test_daftar_proyek(self):
        status, data, _ = self.server.get_json("/api/projects")
        self.assertEqual(status, 200)
        judul = sorted(p["judul"] for p in data["proyek"])
        self.assertEqual(judul, ["Novel A", "Novel B"])

    def test_buka_proyek_lain(self):
        status, data = self.server.kirim("POST", "/api/open",
                                         {"path": str(self.root / "b")})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["proyek"]["judul"], "Novel B")
        _, sekarang, _ = self.server.get_json("/api/project")
        self.assertEqual(sekarang["judul"], "Novel B")

    def test_tolak_proyek_di_luar_izin(self):
        luar = self.tmp / "luar"
        assert novel.run(["init", str(luar), "--title", "Luar", "--author", "U"])[0] == 0
        status, data = self.server.kirim("POST", "/api/open", {"path": str(luar)})
        self.assertEqual(status, 403, data)

    def test_tolak_folder_bukan_proyek(self):
        status, _ = self.server.kirim("POST", "/api/open",
                                      {"path": str(self.root / "bukan-proyek")})
        self.assertEqual(status, 403)

    def test_path_kosong(self):
        status, _ = self.server.kirim("POST", "/api/open", {"path": ""})
        self.assertEqual(status, 400)


class KoneksiDilepasTest(unittest.TestCase):
    """Peramban yang memutus koneksi tidak boleh menghasilkan traceback."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-rst-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "p"
        kode = novel.run(["init", str(self.proyek), "--title", "T", "--author", "A"])[0]
        self.assertEqual(kode, 0)
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def tearDown(self):
        pass

    def test_reset_saat_membaca_tidak_mencetak_traceback(self):
        buf = io.StringIO()
        s = socket.create_connection(("127.0.0.1", self.server.port), timeout=5)
        s.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        with contextlib.redirect_stderr(buf):
            s.close()
            time.sleep(0.5)
        self.assertNotIn("Traceback", buf.getvalue())
        status, _, _ = self.server.get_json("/api/project")[:3]
        self.assertEqual(status, 200)

    def test_galat_lain_tetap_dilaporkan(self):
        buf = io.StringIO()
        try:
            raise ValueError("contoh")
        except ValueError:
            with contextlib.redirect_stderr(buf):
                self.server.server.handle_error(None, ("127.0.0.1", 1))
        self.assertIn("ValueError", buf.getvalue())


class DesainShellTest(unittest.TestCase):
    """DESIGN.md: shell 100vh, header 48, binder 256, inspector 340, status 32."""

    def setUp(self):
        self.html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        self.padat = "".join(self.html.split())

    def test_ukuran_shell_dan_kolom(self):
        self.assertIn("height:100vh", self.padat)
        self.assertIn("height:48px", self.padat)
        self.assertIn("flex:0048px", self.padat)
        self.assertIn("grid-template-columns:256pxminmax(0,1fr)340px", self.padat)
        self.assertIn("flex:0032px", self.padat)

    def test_ukuran_naskah(self):
        self.assertIn("max-width:var(--prose-measure,68ch)", self.padat)
        self.assertIn("font-size:var(--prose-size,18px)", self.padat)
        self.assertIn("line-height:var(--prose-leading,1.85)", self.padat)

    def test_tema_dan_font(self):
        for tema in ('[data-theme="sepia"]', '[data-theme="dark"]', '[data-theme="light"]'):
            self.assertIn(tema, self.padat)
        for font in ('[data-font="serif"]', '[data-font="sans"]', '[data-font="mono"]'):
            self.assertIn(font, self.padat)

    def test_zen_menyembunyikan_panel(self):
        self.assertIn('#app-shell[data-zen="true"]#binder', self.padat)
        self.assertIn('#app-shell[data-zen="true"]#inspector', self.padat)
        self.assertIn("data-zen", self.html)


class HeaderKeamananTest(unittest.TestCase):
    """CSP: inline <style>/<script> lewat hash, tanpa unsafe-inline/unsafe-eval."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-csp-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "U",
                          "--author", "A"])[0] == 0
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def _ambil(self, jalur):
        url = f"http://127.0.0.1:{self.server.port}{jalur}"
        req = urllib.request.Request(url)
        pakai = self.server.token
        if pakai:
            req.add_header("Authorization", f"Bearer {pakai}")
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, dict(r.headers)

    def test_halaman_membawa_csp_dan_frame_ancestors(self):
        status, kepala = self._ambil("/")
        self.assertEqual(status, 200)
        csp = kepala.get("Content-Security-Policy", "")
        self.assertIn("default-src 'self'", csp)
        self.assertIn("frame-ancestors 'self'", csp)
        self.assertIn("object-src 'none'", csp)
        self.assertNotIn("unsafe-inline", csp)
        self.assertNotIn("unsafe-eval", csp)
        self.assertEqual(kepala.get("X-Frame-Options"), "SAMEORIGIN")

    def test_hash_script_dan_style_cocok_dengan_halaman(self):
        _, kepala = self._ambil("/")
        csp = kepala.get("Content-Security-Policy", "")
        html = (AKAR / "webui_assets" / "index.html").read_bytes()
        for nama in (b"style", b"script"):
            isi = re.search(rb"<%s>(.*?)</%s>" % (nama, nama), html, re.S).group(1)
            harap = "'sha256-" + base64.b64encode(
                hashlib.sha256(isi).digest()).decode("ascii") + "'"
            self.assertIn(harap, csp, "hash %s tidak ada di CSP" % nama.decode())

    def test_api_juga_membawa_csp(self):
        status, kepala = self._ambil("/api/project")
        self.assertEqual(status, 200)
        self.assertIn("Content-Security-Policy", kepala)


class DesainKomponenTest(unittest.TestCase):
    """Hook uji, codex, toolbar AI, diff card, dan modal ekspor harus ada."""

    def setUp(self):
        self.html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")

    def test_data_testid_wajib(self):
        for hook in ("editor-textarea", "chapter-list", "ai-floating-toolbar",
                     "ai-diff-card", "codex-quick-peek", "export-modal",
                     "toggle-zen", "export-button"):
            self.assertIn('data-testid="' + hook + '"', self.html, hook)

    def test_inspector_codex(self):
        for tanda in ('id="codex-search"', 'id="codex-list"', 'id="codex-form"',
                      'id="voice-guide"', 'id="snapshot-list"'):
            self.assertIn(tanda, self.html)
        self.assertIn("/api/codex", self.html)

    def test_toolbar_ai_dan_diff(self):
        for tanda in ('id="ai-toolbar"', 'id="diff-original"', 'id="diff-proposal"',
                      'id="diff-replace"', 'id="diff-insert"',
                      'data-testid="diff-context"', 'data-testid="diff-variant-tabs"',
                      'data-testid="diff-proposal"',
                      'data-testid="diff-insert-phrase"'):
            self.assertIn(tanda, self.html)
        self.assertIn("/api/ai/transform", self.html)
        self.assertIn("VARIASI_[123]", self.html)
        self.assertIn("function pecahVariasi(", self.html)
        self.assertIn("codex_context", self.html)
        self.assertIn("diff-insert-phrase", self.html)

    def test_seam_storage_hanya_adapter_yang_memanggil_fetch(self):
        """M6.1: semua akses data lewat `window.NCWStorage`.

        Kalau satu `fetch()` lolos di luar adapter, PWA akan memakai jalur itu
        dan adapter cloud tidak pernah terpakai — jadi jumlahnya dikunci.
        """
        self.assertIn("window.NCWStorage = NCWStorage", self.html)
        self.assertIn("LocalServerAdapter.prototype.request", self.html)
        self.assertIn("LocalServerAdapter.prototype.stream", self.html)
        self.assertIn("return 'local-server';", self.html)
        self.assertEqual(self.html.count("fetch("), 2,
                         "hanya LocalServerAdapter yang boleh memanggil fetch()")
        self.assertIn("function api(path, opts) { return NCWStorage.request(path, opts); }",
                      self.html)
        # Aksi AI juga harus lewat seam, bukan fetch sendiri.
        self.assertIn("NCWStorage.stream('/api/ai/transform'", self.html)

    def test_adapter_bisa_dipasang_dari_halaman_induk(self):
        """2.42.0: iframe induk memasang adapter lewat `window.__ncwAdapter`."""
        self.assertIn("window.__ncwAdapter", self.html)
        self.assertIn("hasAdapter: function ()", self.html)
        # Dipasang lewat satu titik, bukan tersebar di beberapa tempat.
        self.assertIn("if (window.__ncwAdapter)", self.html)
        self.assertIn("NCWStorage.setAdapter(window.__ncwAdapter)", self.html)

    def test_modal_ekspor(self):
        for tanda in ('id="export-modal"', 'id="export-format"', 'id="export-generate"',
                      'id="export-font"', 'id="export-validate"'):
            self.assertIn(tanda, self.html)
        self.assertIn("/api/publish", self.html)
        self.assertIn('value="md"', self.html)
        self.assertIn('id="export-scope"', self.html)

    def test_kontrol_tipografi_byok_dan_expand(self):
        for tanda in ('id="btn-font-dec"', 'id="btn-font-inc"',
                      'id="leading-switch"', 'id="measure-switch"',
                      'id="prose-size-label"',
                      'data-testid="prose-size-minus"',
                      'data-testid="prose-size-plus"'):
            self.assertIn(tanda, self.html)
        self.assertIn('data-mode="expand"', self.html)
        for tanda in ('id="llm-base"', 'id="llm-model"', 'id="llm-key"',
                      'id="btn-test-llm"', '/api/settings/llm',
                      '/api/settings/test'):
            self.assertIn(tanda, self.html)

    def test_snapshot_dan_pemulihan(self):
        self.assertIn("/api/snapshots", self.html)
        self.assertIn("/api/snapshots/restore", self.html)

    def test_tanpa_kerangka_luar(self):
        self.assertNotIn("<script src=", self.html)
        for terlarang in ("cdn.", "unpkg", "jsdelivr", "react", "vue", "tailwind"):
            self.assertNotIn(terlarang, self.html.lower(), terlarang)

    def test_memakai_platform_bukan_kode_tangan(self):
        # Panduan Modern Web Guidance: <progress> untuk target kata, replaceChildren()
        # untuk mengosongkan wadah, isComposing untuk Enter saat IME aktif.
        self.assertIn('id="goal" value="0" max="100"', self.html)
        self.assertIn("field-sizing: content", self.html)
        self.assertNotIn(".innerHTML = ''", self.html)
        self.assertIn("e.isComposing", self.html)


def _baca_workspace(proyek):
    """Isi `.ncw/workspace.json` (dict kosong bila belum ada)."""
    f = Path(proyek) / ".ncw" / "workspace.json"
    if not f.is_file():
        return {}
    return json.loads(f.read_text(encoding="utf-8") or "{}")


class KatalogBahasaTest(unittest.TestCase):
    """Label UI dua bahasa harus ada di katalog pesan, bukan hardcode."""

    WAJIB = ("ui.header.export", "ui.binder.title", "ui.ai.replace",
             "ui.codex.search", "ui.export.title", "ui.status.saved")

    def test_kunci_ada_di_id_dan_en(self):
        for kode in ("id", "en"):
            data = json.loads((AKAR / "data" / "messages" / (kode + ".json"))
                              .read_text(encoding="utf-8"))
            for kunci in self.WAJIB:
                self.assertIn(kunci, data, (kode, kunci))

    def test_server_mengirim_kedua_katalog(self):
        tmp = Path(tempfile.mkdtemp(prefix="ncw-katalog-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        proyek = tmp / "buku"
        self.assertEqual(novel.run(["init", str(proyek), "--title", "K",
                                    "--author", "A"])[0], 0)
        data = webui._bootstrap(proyek)
        self.assertIn("id", data["translations"])
        self.assertIn("en", data["translations"])
        self.assertIn("ui.header.export", data["translations"]["en"])


class ApiBaruWebTest(unittest.TestCase):
    """Endpoint UI baru: bootstrap, bab, codex, snapshot, transform."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-apibaru-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        self.assertEqual(novel.run(["init", str(self.proyek), "--title", "B",
                                    "--author", "A"])[0], 0)
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def tearDown(self):
        pass

    def test_bootstrap_lengkap(self):
        status, data, _ = self.server.get_json("/api/bootstrap")
        self.assertEqual(status, 200)
        for kunci in ("title", "chapters", "codex", "voice_guide",
                      "daily_word_target", "translations", "fonts", "snapshots"):
            self.assertIn(kunci, data)
        self.assertEqual(data["chapters"][0]["id"], "bab-01")
        self.assertIn("ui.header.export", data["translations"]["id"])

    def test_put_bab_if_match_dan_konflik(self):
        status, data, _ = self.server.get_json("/api/chapters/bab-01")
        self.assertEqual(status, 200)
        lama = data["hash"]
        status, hasil = self.server.kirim(
            "PUT", "/api/chapters/bab-01",
            {"isi": "# Bab 1\n\nKalimat baru.\n", "if_match": lama})
        self.assertEqual(status, 200)
        self.assertNotEqual(hasil["hash"], lama)
        status, _ = self.server.kirim(
            "PUT", "/api/chapters/bab-01", {"isi": "x", "if_match": lama})
        self.assertEqual(status, 409)

    def test_codex_disimpan_dan_dinormalkan(self):
        status, data = self.server.kirim(
            "PUT", "/api/codex",
            {"codex": [{"name": "Aria", "type": "character",
                        "summary": "Tokoh utama", "aliases": ["Ar"]}]})
        self.assertEqual(status, 200)
        self.assertEqual(data["codex"][0]["id"], "aria")
        self.assertEqual(data["codex"][0]["aliases"], ["Ar"])
        tersimpan = _fixtures.baca_codex(self.proyek)
        self.assertEqual(tersimpan[0]["name"], "Aria")

    def test_pdf_font_disimpan_dan_dikembalikan_bootstrap(self):
        status, data = self.server.kirim(
            "PUT", "/api/codex",
            {"voice_guide": "Kalimat pendek.", "pdf_font": "DejaVu Serif"})
        self.assertEqual(status, 200)
        status, boot, _ = self.server.get_json("/api/bootstrap")
        self.assertEqual(boot["pdf_font"], "DejaVu Serif")
        tersimpan = _fixtures.baca_project(self.proyek)
        self.assertEqual(tersimpan["pdf_font"], "DejaVu Serif")
        self.assertIn("pdf_font", boot)

    def test_bab_baru_dan_snapshot_restore(self):
        status, bab = self.server.kirim("POST", "/api/chapters", {})
        self.assertEqual(status, 201)
        self.assertEqual(bab["id"], "bab-02")
        status, snap = self.server.kirim("POST", "/api/snapshots",
                                            {"chapter": "bab-01"})
        self.assertEqual(status, 201)
        nama = snap["name"]
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1\n\nRusak.\n", encoding="utf-8")
        status, pulih = self.server.kirim("POST", "/api/snapshots/restore",
                                             {"name": nama})
        self.assertEqual(status, 200)
        self.assertIn("Bab 1", pulih["isi"])

    def test_snapshot_nama_tidak_valid_ditolak(self):
        status, _ = self.server.kirim("POST", "/api/snapshots/restore",
                                         {"name": "../../novel.json"})
        self.assertEqual(status, 400)

    def test_transform_tanpa_kunci_memberi_pesan_jelas(self):
        kosong = {"key": "", "base": "http://x", "model": "m", "timeout": 5}
        with mock.patch.object(webui.writer, "konfigurasi", return_value=kosong):
            status, data = self.server.kirim(
                "POST", "/api/ai/transform",
                {"chapter": "bab-01", "start": 0, "end": 3,
                 "selected": "# B", "mode": "show"})
        self.assertEqual(status, 400)
        self.assertEqual(data["error"]["kode"], "kunci_llm")

    def test_ai_menolak_sebelum_pemberitahuan_dibaca(self):
        """M4.4: panggilan AI pertama ditolak sampai `ai_disclosure` tercatat.

        Kuncinya sengaja ada (mock), supaya yang diuji adalah gerbang
        pemberitahuan, bukan `kunci_llm`.
        """
        ada_kunci = {"key": "sk-uji", "base": "http://127.0.0.1:9", "model": "m",
                     "timeout": 1}
        badan = {"chapter": "bab-01", "start": 0, "end": 3,
                 "selected": "# B", "mode": "show"}
        with mock.patch.object(webui.writer, "konfigurasi", return_value=ada_kunci):
            status, data = self.server.kirim("POST", "/api/ai/transform", badan)
        self.assertEqual(status, 400, data)
        self.assertEqual(data["error"]["kode"], "disclosure_ai")

        # Setelah dicatat lewat PUT /api/workspace, gerbangnya terbuka: permintaan
        # lanjut ke penyedia (yang tidak ada di sini) sehingga gagalnya bukan lagi
        # `disclosure_ai`.
        status, _ = self.server.kirim("PUT", "/api/workspace",
                                      {"workspace": {"ai_disclosure": True}})
        self.assertEqual(status, 200)
        self.assertTrue(_baca_workspace(self.proyek).get("ai_disclosure"))

        # Setelah gerbangnya terbuka, permintaan berlanjut sebagai aliran SSE
        # (penyedianya tidak ada di sini, jadi yang dibaca hanya bingkainya).
        with mock.patch.object(webui.writer, "konfigurasi", return_value=ada_kunci):
            req = urllib.request.Request(
                f"http://127.0.0.1:{self.server.port}/api/ai/transform",
                data=json.dumps(badan).encode("utf-8"), method="POST")
            req.add_header("Content-Type", "application/json")
            req.add_header("Authorization", "Bearer " + self.server.token)
            with urllib.request.urlopen(req, timeout=15) as r:
                status, isi = r.status, r.read().decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn("codex_context", isi)

    def test_workspace_membuang_kunci_pemberitahuan_yang_tak_dikenal(self):
        status, data = self.server.kirim(
            "PUT", "/api/workspace",
            {"workspace": {"ai_disclosure": True, "bukan_kunci": "x"}})
        self.assertEqual(status, 200)
        self.assertEqual(data["workspace"].get("ai_disclosure"), True)
        self.assertNotIn("bukan_kunci", data["workspace"])

    def test_detect_bahasa_indonesia_ditolak_jelas(self):
        status, data = self.server.kirim("POST", "/api/detect",
                                            {"chapter": "bab-01"})
        self.assertEqual(status, 400)
        self.assertEqual(data["error"]["kode"], "bahasa_tidak_didukung")


class KonteksAITest(unittest.TestCase):
    """Perakitan konteks AI: jendela teks, codex relevan, dan voice guide."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-konteks-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.proyek = self.tmp / "buku"
        self.assertEqual(novel.run(["init", str(self.proyek), "--title", "K",
                                    "--author", "A"])[0], 0)
        self.isi = ("# Bab 1\n\nArum membuka warung. Hujan turun di Pasar Sari.\n"
                    "Arum menutup pintu, lalu pergi.\n")
        (self.proyek / "chapters" / "bab-01.md").write_text(self.isi, encoding="utf-8")
        cfg = _fixtures.baca_full(self.proyek)
        cfg["voice_guide"] = "Kalimat pendek, dialog dengan tanda kutip lurus."
        cfg["codex"] = [
            {"id": "arum", "name": "Arum", "type": "character",
             "summary": "Penjual ayam.", "aliases": ["Ar"]},
            {"id": "pasar-sari", "name": "Pasar Sari", "type": "location",
             "summary": "Pasar di ujung gang.", "aliases": []},
            {"id": "tak-muncul", "name": "Zubair", "type": "character",
             "summary": "Tidak ada di bab ini.", "aliases": []},
        ]
        _fixtures.tulis_full(self.proyek, cfg)

    def test_context_window_memotong_sekitar_pilihan(self):
        teks = self.isi
        tengah = teks.index("Arum menutup")
        before, selected, after = webui._context_window(teks, tengah, tengah + 4,
                                                        chars=6)
        self.assertEqual(selected, "Arum")
        self.assertEqual(before, teks[tengah - 6:tengah])
        self.assertEqual(after, teks[tengah + 4:tengah + 10])

    def test_codex_hits_hanya_yang_muncul(self):
        codex = webui._normalise_codex([
            {"name": "Arum", "type": "character", "summary": "Penjual ayam."},
            {"name": "Pasar Sari", "type": "location", "summary": "Pasar."},
            {"name": "Zubair", "type": "character", "summary": "Absen."},
        ])
        hits = webui._codex_hits(codex, self.isi)
        nama = sorted(e["name"] for e in hits)
        self.assertEqual(nama, ["Arum", "Pasar Sari"])

    def test_ai_chat_memuat_voice_codex_dan_instruksi(self):
        tengah = self.isi.index("Hujan turun")
        payload = {"chapter": "bab-01", "start": tengah, "end": tengah + 11,
                   "selected": "Hujan turun", "mode": "sensory"}
        konf = {"key": "x", "base": "http://x", "model": "m", "timeout": 5}
        with mock.patch.object(webui.writer, "konfigurasi", return_value=konf):
            chat, _, konteks = webui._ai_chat(self.proyek, payload)
        prompt = chat["messages"][1]["content"]
        self.assertIn("Kalimat pendek", prompt)
        self.assertIn("KONTEKS CODEX", prompt)
        self.assertIn("SEDANG DIBAHAS DI ADEGAN SEKITAR", prompt)
        self.assertIn("Arum", prompt)
        self.assertIn("Pasar Sari", prompt)
        self.assertNotIn("Zubair", prompt)
        self.assertIn("Hujan turun", prompt)
        self.assertIn("auditif & taktil", prompt)
        self.assertIn("===VARIASI_1===", prompt)
        self.assertTrue(chat["stream"])
        alasan = {e["name"]: e["reason"] for e in konteks}
        self.assertEqual(alasan.get("Arum"), "nearby")
        self.assertEqual(alasan.get("Pasar Sari"), "nearby")
        self.assertNotIn("Zubair", alasan)

    def test_ai_chat_custom_tanpa_instruksi_ditolak(self):
        payload = {"chapter": "bab-01", "start": 0, "end": 3,
                   "selected": "# B", "mode": "custom"}
        with self.assertRaises(webui.GalatAPI) as cukup:
            webui._ai_chat(self.proyek, payload)
        self.assertEqual(cukup.exception.kode, "instruksi_kosong")

    def test_ai_chat_expand_membaca_kartu_adegan(self):
        (self.proyek / "scenes").mkdir(exist_ok=True)
        (self.proyek / "scenes" / "bab-01.md").write_text(
            "# Rencana Adegan — Bab 1\n\n## Adegan 1\n- Keinginan: membuka warung\n",
            encoding="utf-8")
        tengah = self.isi.index("Hujan turun")
        payload = {"chapter": "bab-01", "start": tengah, "end": tengah + 11,
                   "selected": "Hujan turun", "mode": "expand"}
        konf = {"key": "x", "base": "http://x", "model": "m", "timeout": 5}
        with mock.patch.object(webui.writer, "konfigurasi", return_value=konf):
            chat, _, _ = webui._ai_chat(self.proyek, payload)
        prompt = chat["messages"][1]["content"]
        self.assertIn("KARTU ADEGAN", prompt)
        self.assertIn("membuka warung", prompt)
        self.assertIn("KERANGKA DI EDITOR", prompt)
        self.assertIn("Kembangkan kerangka adegan", prompt)
        self.assertIn("Hujan turun", prompt)

    def test_ai_chat_expand_tanpa_kartu_ditolak(self):
        tengah = self.isi.index("Hujan turun")
        payload = {"chapter": "bab-01", "start": tengah, "end": tengah + 11,
                   "selected": "Hujan turun", "mode": "expand"}
        with self.assertRaises(webui.GalatAPI) as kosong:
            webui._ai_chat(self.proyek, payload)
        self.assertEqual(kosong.exception.kode, "adegan_kosong")


    def test_aset_dan_katalog_terdaftar_di_paket(self):
        """novel-web butuh index.html, ikon, dan data/messages; semuanya wajib terkirim."""
        pyproject = (AKAR / "pyproject.toml").read_text(encoding="utf-8")
        # Ikon ikut dikirim karena `index.html` merujuk favicon dan logo; tanpa baris
        # ini UI memasang ikon yang 404 di instalasi pip.
        for pola in ('"webui_assets/index.html"', '"webui_assets/*.svg"',
                     '"webui_assets/*.png"', '"webui_assets/*.ico"'):
            self.assertIn(pola, pyproject, f"pyproject tidak menyertakan {pola}")
        self.assertIn('"share/novel-co-writer/data/messages" = ["data/messages/*.json"]',
                      pyproject)
        manifest = (AKAR / "MANIFEST.in").read_text(encoding="utf-8")
        for pola in ("recursive-include webui_assets *",
                     "recursive-include data *.json",
                     "recursive-include templates *"):
            self.assertIn(pola, manifest)

    def test_tidak_ada_kunci_ui_yang_hilang(self):
        """Setiap t('ui.*') di index.html harus ada di katalog id dan en."""
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        dipakai = set()
        for m in re.finditer(r"t\('(ui\.[a-z0-9_.]+)'", html):
            dipakai.add(m.group(1))
        for m in re.finditer(r"'(ui\.[a-z0-9_.]+)'", html):
            dipakai.add(m.group(1))
        dipakai.discard("ui.ai.")
        self.assertTrue(dipakai)
        for kode in messages.CODES:
            katalog = json.loads((AKAR / "data" / "messages" / (kode + ".json"))
                                 .read_text(encoding="utf-8"))
            hilang = sorted(k for k in dipakai if k not in katalog)
            self.assertEqual(hilang, [], kode)


class EksporMarkdownTest(unittest.TestCase):
    """Ekspor .md: satu bab tanpa pandoc, gabungan lewat `novel build`."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-md-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.proyek = self.tmp / "buku"
        self.assertEqual(novel.run(["init", str(self.proyek), "--title", "B",
                                    "--author", "A"])[0], 0)
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Awal\n\nIsi bab satu.\n", encoding="utf-8")
        (self.proyek / "chapters" / "bab-02.md").write_text(
            "# Bab 2 — Lanjut\n\nIsi bab dua.\n", encoding="utf-8")

    def test_bab_tunggal_tanpa_pandoc(self):
        with mock.patch.object(webui.shutil, "which", return_value=None):
            hasil = webui._publish(self.proyek, {"format": "md", "scope": "chapter",
                                                 "chapter": 2})
        self.assertEqual(hasil["format"], "md")
        self.assertEqual(len(hasil["files"]), 1)
        tujuan = self.proyek / hasil["files"][0]["path"]
        self.assertTrue(tujuan.is_file())
        isi = tujuan.read_text(encoding="utf-8")
        self.assertIn("Isi bab dua", isi)
        self.assertNotIn("Isi bab satu", isi)

    def test_gabungan_memakai_build(self):
        with mock.patch.object(webui.shutil, "which", return_value="/usr/bin/pandoc"):
            with mock.patch.object(webui.novel, "run",
                                   return_value=(0, "ok", "")) as jalan:
                hasil = webui._publish(self.proyek, {"format": "md", "scope": "book"})
        jalan.assert_called_once()
        self.assertIn("build", jalan.call_args[0][0])
        self.assertEqual(hasil["format"], "md")

    def test_scope_markdown_tidak_dikenal(self):
        with self.assertRaises(webui.GalatAPI) as salah:
            webui._publish(self.proyek, {"format": "md", "scope": "semua"})
        self.assertEqual(salah.exception.kode, "scope_tidak_valid")

    def test_bab_hilang_ditolak(self):
        with self.assertRaises(webui.GalatAPI) as hilang:
            webui._publish(self.proyek, {"format": "md", "scope": "chapter",
                                         "chapter": 9})
        self.assertEqual(hilang.exception.kode, "bab_tidak_ada")


class CodexBibleTest(unittest.TestCase):
    """Codex diturunkan dari bible/ untuk proyek lama, lalu bisa diimpor."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-bible-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        self.assertEqual(novel.run(["init", str(self.proyek), "--title", "B",
                                    "--author", "A"])[0], 0)
        self._tulis_bible()

    def _tulis(self, rel, isi):
        p = self.proyek / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(isi, encoding="utf-8")

    def _tulis_bible(self):
        self._tulis("bible/characters/index.md",
                    "# Karakter\n\n- `sari.md` — Protagonis.\n")
        self._tulis("bible/characters/sari.md",
                    "# Sari Puspita — Protagonis\n\nFile ini adalah satu-satunya "
                    "sumber soal Sari.\n\n## Info Dasar\n- Nama lengkap: Sari Puspita\n"
                    "- Nama panggilan: Sari; \"Nduk\" hanya dari Bibi\n"
                    "- Usia / pekerjaan / tempat tinggal: 26 tahun; penjaga laundry\n")
        self._tulis("bible/characters/supporting.md",
                    "# Karakter Pendukung\n\n## Pak Darto\n63 tahun, tukang ojek. "
                    "Memanggil Sari \"Nduk\".\n\n## Mbak Yuli\n34 tahun, penjual "
                    "gorengan di sebelah laundry.\n")
        self._tulis("bible/world/index.md", "# Lokasi\n\n- `laundry.md` — Utama.\n")
        self._tulis("bible/world/laundry.md",
                    "# Cuci Kering Wangi Melati — Lokasi Utama\n\nFile ini adalah "
                    "satu-satunya sumber soal laundry.\n\n## Info Dasar\n"
                    "- Nama: Cuci Kering Wangi Melati\n"
                    "- Jenis: laundry 24 jam di Jalan Melati\n\n"
                    "## Catatan untuk Penulis\n- Jangan diubah.\n")
        self._tulis("bible/canon-glossary.md",
                    "# Glossary\n\n## Nama Tokoh — Ejaan Tetap\n- Sari Puspita — \"Sari\"\n"
                    "\n## Istilah Khusus — Ejaan Tetap\n"
                    "- \"nota\" (bukan \"nota laundry\")\n"
                    "- \"mesin nomor tiga\" (angka, bukan \"mesin 3\")\n"
                    "\n## Pilihan Kata — Konsisten\n- \"nggak\" (bukan \"enggak\")\n"
                    "- \"menjahit\" untuk pekerjaan Sari; \"permak\" untuk perbaikan\n"
                    "\n## Harga\n- Cuci: Rp6.000/kg\n")
        self._tulis("bible/voice-penulis.md", "# Voice\n\nKalimat pendek, dialogue tajam.\n")

    def _cfg(self):
        return _fixtures.baca_full(self.proyek)

    def _set_cfg(self, **kw):
        cfg = self._cfg()
        cfg.update(kw)
        _fixtures.tulis_full(self.proyek, cfg)

    def test_entri_diturunkan_dengan_tipe_dan_alias_benar(self):
        codex = webui._bible_codex(self.proyek)
        nama = {e["name"]: e for e in codex}
        self.assertEqual(nama["Sari Puspita"]["type"], "character")
        self.assertEqual(nama["Sari Puspita"]["aliases"], ["Sari", "Nduk"])
        self.assertIn("26 tahun", nama["Sari Puspita"]["summary"])
        self.assertEqual(nama["Pak Darto"]["type"], "character")
        self.assertIn("tukang ojek", nama["Pak Darto"]["summary"])
        self.assertEqual(nama["Cuci Kering Wangi Melati"]["type"], "location")
        self.assertIn("laundry 24 jam", nama["Cuci Kering Wangi Melati"]["summary"])
        self.assertEqual(nama["mesin nomor tiga"]["type"], "lore")
        self.assertEqual(nama["nggak"]["type"], "lore")
        # index.md hanya daftar isi, dan baris harga bukan istilah tetap.
        self.assertNotIn("Karakter", nama)
        self.assertNotIn("Lokasi", nama)
        self.assertNotIn("Cuci", nama)
        ids = [e["id"] for e in codex]
        self.assertEqual(len(ids), len(set(ids)))

    def test_bootstrap_memakai_fallback_bible_tanpa_menulis(self):
        sebelum = self._cfg()
        data = webui._bootstrap(self.proyek)
        self.assertEqual(data["codex_source"], "bible")
        self.assertEqual(data["voice_source"], "bible")
        self.assertIn("Kalimat pendek", data["voice_guide"])
        self.assertTrue(data["codex"])
        self.assertEqual(self._cfg(), sebelum, "fallback tidak boleh menulis disk")

    def test_codex_tersimpan_menang_atas_bible(self):
        self._set_cfg(codex=[{"id": "x", "name": "Manual", "type": "lore",
                              "summary": "Entri manual.", "aliases": []}],
                      voice_guide="Aturan manual.")
        data = webui._bootstrap(self.proyek)
        self.assertEqual(data["codex_source"], "novel")
        self.assertEqual(data["voice_source"], "novel")
        self.assertEqual([e["name"] for e in data["codex"]], ["Manual"])

    def test_ai_chat_memakai_codex_fallback(self):
        isi = "# Bab 1\n\nSari membuka warung. Pak Darto menunggu di luar.\n"
        (self.proyek / "chapters" / "bab-01.md").write_text(isi, encoding="utf-8")
        self._set_cfg(voice_card="bible/voice-penulis.md")
        tengah = isi.index("Sari")
        konf = {"key": "x", "base": "http://x", "model": "m", "timeout": 5}
        with mock.patch.object(webui.writer, "konfigurasi", return_value=konf):
            chat, _, konteks = webui._ai_chat(self.proyek, {
                "chapter": "bab-01", "start": tengah, "end": tengah + 4,
                "selected": "Sari", "mode": "sensory"})
        prompt = chat["messages"][1]["content"]
        self.assertIn("Sari Puspita", prompt)
        self.assertIn("Pak Darto", prompt)
        self.assertIn("Kalimat pendek", prompt)
        self.assertIn("LANGSUNG DISEBUT DI SELEKSI", prompt)
        alasan = {e["name"]: e["reason"] for e in konteks}
        self.assertEqual(alasan.get("Sari Puspita"), "direct")
        self.assertEqual(alasan.get("Pak Darto"), "nearby")

    def test_impor_menulis_novel_json_dan_mengubah_sumber(self):
        server = ServerUji(self.proyek)
        self._hub.tambah_server(server)
        status, data = server.kirim("POST", "/api/codex/import", {})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["codex_source"], "novel")
        self.assertEqual(data["voice_source"], "novel")
        self.assertIn("Kalimat pendek", self._cfg()["voice_guide"])
        self.assertGreaterEqual(len(self._cfg()["codex"]), 4)
        # Setelah tersimpan, bootstrap berikutnya membaca novel.json.
        lagi = webui._bootstrap(self.proyek)
        self.assertEqual(lagi["codex_source"], "novel")
        self.assertEqual(lagi["codex"], data["codex"])

    def test_impor_menolak_menimpa_tanpa_replace(self):
        server = ServerUji(self.proyek)
        self._hub.tambah_server(server)
        self._set_cfg(codex=[{"id": "x", "name": "Manual", "type": "lore",
                              "summary": "Manual.", "aliases": []}])
        status, data = server.kirim("POST", "/api/codex/import", {})
        self.assertEqual(status, 409)
        self.assertEqual(data["error"]["kode"], "codex_ada")
        self.assertEqual(self._cfg()["codex"][0]["name"], "Manual")

    def test_impor_tanpa_bible_ditolak(self):
        shutil.rmtree(self.proyek / "bible")
        server = ServerUji(self.proyek)
        self._hub.tambah_server(server)
        status, data = server.kirim("POST", "/api/codex/import", {})
        self.assertEqual(status, 404)
        self.assertEqual(data["error"]["kode"], "bible_kosong")


class SnapshotLamaTest(unittest.TestCase):
    """Snapshot format lama .novel-history/chapters/<bab>/ tampil dan dipulihkan."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-snaplama-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        self.assertEqual(novel.run(["init", str(self.proyek), "--title", "B",
                                    "--author", "A"])[0], 0)
        self.lama_dir = self.proyek / ".novel-history" / "chapters" / "bab-01"
        self.lama_dir.mkdir(parents=True)
        self.isi_lama = "# Bab 1\n\nVersi lama sebelum diedit.\n"
        self.salinan = self.lama_dir / "20261201-194016-386.md"
        self.salinan.write_text(self.isi_lama, encoding="utf-8")
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1\n\nVersi baru.\n", encoding="utf-8")
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def test_bootstrap_menampilkan_snapshot_lama(self):
        status, data = self.server.kirim("GET", "/api/bootstrap")
        self.assertEqual(status, 200)
        lama = [s for s in data["snapshots"] if s["source"] == "legacy"]
        self.assertEqual(len(lama), 1)
        self.assertEqual(lama[0]["name"], "20261201-194016-386.md")
        self.assertEqual(lama[0]["chapter_id"], "bab-01")
        self.assertEqual(lama[0]["timestamp"], "20261201-194016-386")

    def test_pulihkan_snapshot_lama(self):
        status, data = self.server.kirim("POST", "/api/snapshots/restore", {
            "name": "20261201-194016-386.md", "source": "legacy", "chapter": "bab-01"})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["isi"], self.isi_lama)
        self.assertEqual((self.proyek / "chapters" / "bab-01.md")
                         .read_text(encoding="utf-8"), self.isi_lama)
        # Pemulihan tidak memindahkan berkas lama, dan versi sekarang disnapshot.
        self.assertTrue(self.salinan.is_file())
        self.assertTrue(any(_fixtures.history_dir(self.proyek).glob("bab-01_*.md")))

    def test_nama_snapshot_lama_tidak_boleh_traversal(self):
        for nama in ("../bab-01.md", "../../novel.json", "x.md", ""):
            status, data = self.server.kirim("POST", "/api/snapshots/restore", {
                "name": nama, "source": "legacy", "chapter": "bab-01"})
            self.assertEqual(status, 400, (nama, data))
            self.assertEqual(data["error"]["kode"], "snapshot_tidak_valid")

    def test_source_tak_dikenal_ditolak(self):
        status, data = self.server.kirim("POST", "/api/snapshots/restore", {
            "name": "20261201-194016-386.md", "source": "lain"})
        self.assertEqual(status, 400)
        self.assertEqual(data["error"]["kode"], "snapshot_tidak_valid")


class ImporModulTetanggaTest(unittest.TestCase):
    """Instalasi editable usang tidak boleh mematikan import modul tetangga."""

    def test_messages_terdaftar_di_py_modules(self):
        teks = (AKAR / "pyproject.toml").read_text(encoding="utf-8")
        baris = next(b for b in teks.splitlines() if b.startswith("py-modules"))
        for modul in ("novel", "publishing", "detect", "webui", "writer", "messages"):
            self.assertIn('"%s"' % modul, baris, modul)

    def test_publishing_impor_tanpa_akar_repo_di_sys_path(self):
        # Simulasi finder editable lama: publishing.py dimuat dari path absolut
        # tanpa menambahkan folder repo ke sys.path. Cadangan di modul harus
        # membuat `import messages` tetap berhasil.
        tmp = Path(tempfile.mkdtemp(prefix="ncw-impor-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        skrip = (
            "import importlib.util, sys\n"
            "p = sys.argv[1]\n"
            "spec = importlib.util.spec_from_file_location('publishing', p)\n"
            "m = importlib.util.module_from_spec(spec)\n"
            "sys.modules['publishing'] = m\n"
            "spec.loader.exec_module(m)\n"
            "import messages\n"
            "print('OK', messages.__file__)\n"
        )
        hasil = subprocess.run(
            [sys.executable, "-I", "-c", skrip, str(AKAR / "publishing.py")],
            cwd=str(tmp), capture_output=True, text=True, timeout=120)
        self.assertEqual(hasil.returncode, 0, hasil.stderr)
        self.assertIn("OK", hasil.stdout)


class PerbaikanReviewWebTest(unittest.TestCase):
    """Kunci JSON pohon dan penutupan pipe job."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-reviewweb-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        kode = novel.run(["init", str(self.proyek), "--title", "R", "--author", "A"])[0]
        self.assertEqual(kode, 0)
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def tearDown(self):
        pass

    def test_tree_punya_kunci_akar(self):
        status, data, _ = self.server.get_json("/api/tree")
        self.assertEqual(status, 200)
        self.assertIn("akar", data)
        self.assertNotIn("self.akar", data)
        self.assertIn("pohon", data)

    def test_pipe_job_ditutup_saat_dibatalkan(self):
        job = {"id": "uji", "cmd": "check", "args": [], "status": "antre",
               "log": [], "kode": None, "mulai": time.time(), "selesai": None,
               "diminta_batal": False, "pid": None, "timeout": False}

        class Aliran:
            def __init__(self, job):
                self.job = job
                self.closed = False
                self.n = 0

            def __iter__(self):
                return self

            def __next__(self):
                self.n += 1
                if self.n == 1:
                    self.job["diminta_batal"] = True
                    return "mulai\n"
                raise StopIteration

            def close(self):
                self.closed = True

        class Palsu:
            pid = 4242

            def __init__(self, job):
                self.stdout = Aliran(job)
                self.kode = None
                self.dihentikan = False

            def poll(self):
                return self.kode

            def terminate(self):
                self.dihentikan = True
                self.kode = -15

            def kill(self):
                self.dihentikan = True
                self.kode = -9

            def wait(self, timeout=None):
                self.kode = self.kode if self.kode is not None else 0
                return self.kode

        palsu = Palsu(job)
        webui.JOBS["uji"] = job
        try:
            with mock.patch.object(webui, "_PUNYA_KILLPG", False), \
                 mock.patch.object(webui.subprocess, "Popen", return_value=palsu):
                webui._jalankan_job(self.proyek, "uji")
        finally:
            webui.JOBS.pop("uji", None)
        self.assertTrue(palsu.stdout.closed)
        self.assertTrue(palsu.dihentikan)
        self.assertEqual(job["status"], "dibatalkan")


class MesinPdfWebTest(unittest.TestCase):
    """Endpoint status mesin PDF hanya memberi saran teks, tanpa eksekusi."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-pdf-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "P", "--author", "A"])[0] == 0
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def tearDown(self):
        pass

    def test_status_dan_saran_perintah(self):
        status, data, _ = self.server.get_json("/api/pdf/engine")
        self.assertEqual(status, 200)
        self.assertIsInstance(data["ada"], bool)
        self.assertGreaterEqual(len(data["perintah"]), 3)
        for p in data["perintah"]:
            self.assertTrue(p["teks"])
            self.assertIn("label", p)
            self.assertIn("cocok", p)
        apt = [p for p in data["perintah"] if "apt-get" in p["teks"]]
        self.assertTrue(apt, "saran apt wajib ada")
        # apt memakai tanda hubung; "texlive-fontsrecommended" hanya untuk pkg.
        self.assertIn("texlive-fonts-recommended", apt[0]["teks"])
        self.assertNotIn("texlive-fontsrecommended", apt[0]["teks"])

    def test_tanpa_mesin_tetap_200(self):
        with mock.patch.object(webui.publishing, "pdf_engine", return_value=""):
            status, data, _ = self.server.get_json("/api/pdf/engine")
        self.assertEqual(status, 200)
        self.assertFalse(data["ada"])
        self.assertEqual(data["mesin"], "")

    def test_tidak_ada_endpoint_pemasangan(self):
        # Tidak boleh ada jalur yang menjalankan apt/pkg dari server.
        for jalur in ("/api/pdf/install", "/api/install", "/api/pdf/pasang"):
            status, _, _ = self.server.get(jalur)
            self.assertEqual(status, 404, jalur)

    def test_ui_menawarkan_format_pdf(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        for tanda in ('value="pdf"', 'value="a5"', "/api/publish"):
            self.assertIn(tanda, html)


class UnduhPdfTest(unittest.TestCase):
    """Berkas PDF di output/ bisa dilihat dan diunduh lewat UI."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-unduh-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "U", "--author", "A"])[0] == 0
        self.pdf = self.proyek / "output" / "serial" / "bab-01.pdf"
        self.pdf.parent.mkdir(parents=True, exist_ok=True)
        self.pdf.write_bytes(b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n")
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def tearDown(self):
        pass

    def _ambil(self, jalur):
        url = f"http://127.0.0.1:{self.server.port}{jalur}"
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def test_pdf_ditampilkan_inline(self):
        status, badan, kepala = self._ambil("/api/unduh?path=output/serial/bab-01.pdf")
        self.assertEqual(status, 200)
        self.assertTrue(badan.startswith(b"%PDF"))
        self.assertEqual(kepala["Content-Type"], "application/pdf")
        self.assertIn("inline", kepala["Content-Disposition"])

    def test_pdf_bisa_diunduh(self):
        status, badan, kepala = self._ambil("/api/unduh?path=output/serial/bab-01.pdf&unduh=1")
        self.assertEqual(status, 200)
        self.assertIn("attachment", kepala["Content-Disposition"])
        self.assertIn("bab-01.pdf", kepala["Content-Disposition"])

    def test_tolak_berkas_di_luar_output(self):
        status, _, _ = self._ambil("/api/unduh?path=chapters/bab-01.md")
        self.assertEqual(status, 403)

    def test_tolak_traversal(self):
        status, _, _ = self._ambil("/api/unduh?path=output/../chapters/bab-01.md")
        self.assertIn(status, (400, 403))

    def test_tolak_tipe_tidak_didukung(self):
        (self.proyek / "output" / "gambar.png").write_bytes(b"\x89PNG\r\n")
        status, _, _ = self._ambil("/api/unduh?path=output/gambar.png")
        self.assertEqual(status, 415)

    def test_berkas_tidak_ada(self):
        status, _, _ = self._ambil("/api/unduh?path=output/serial/bab-99.pdf")
        self.assertEqual(status, 404)

    def test_ui_menautkan_unduhan_hasil_ekspor(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        for tanda in ('id="export-modal"', "/api/unduh?path=", "&unduh=1"):
            self.assertIn(tanda, html)


class KeluaranTest(unittest.TestCase):
    """Semua berkas output/ muncul di sidebar dengan jenis yang benar."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-keluaran-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "K", "--author", "A"])[0] == 0
        out = self.proyek / "output"
        (out / "serial").mkdir(parents=True, exist_ok=True)
        (out / "buku.md").write_text("# Buku\n\nIsi.\n", encoding="utf-8")
        (out / "serial" / "bab-01.html").write_text("<p>halo</p>", encoding="utf-8")
        (out / "serial" / "bab-01.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
        (out / "buku.docx").write_bytes(b"PK\x03\x04docx")
        (out / "buku.epub").write_bytes(b"PK\x03\x04epub")
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def tearDown(self):
        pass

    def _ambil(self, jalur):
        url = f"http://127.0.0.1:{self.server.port}{jalur}"
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def test_semua_jenis_muncul_di_keluaran(self):
        status, data, _ = self.server.get_json("/api/tree")
        self.assertEqual(status, 200)
        nama = {b["path"]: b for b in data["pohon"]["output"]}
        for path in ("output/buku.md", "output/buku.docx", "output/buku.epub",
                     "output/serial/bab-01.pdf", "output/serial/bab-01.html"):
            self.assertIn(path, nama)
        self.assertTrue(nama["output/buku.md"]["teks"])
        self.assertFalse(nama["output/buku.docx"]["teks"])
        self.assertEqual(nama["output/buku.docx"]["jenis"], "docx")
        self.assertGreater(nama["output/buku.md"]["kata"], 0)
        self.assertEqual(nama["output/buku.epub"]["kata"], 0)

    def test_berkas_biner_tidak_dibuka_sebagai_teks(self):
        status, badan, _ = self._ambil("/api/file?path=output/buku.docx")
        self.assertEqual(status, 415)
        self.assertIn("biner", badan.decode("utf-8"))

    def test_html_dan_json_tetap_teks(self):
        status, data, _ = self.server.get_json("/api/file?path=output/serial/bab-01.html")
        self.assertEqual(status, 200)
        self.assertIn("halo", data["isi"])

    def test_unduh_docx_dan_epub(self):
        for path, tipe in (("output/buku.docx", "wordprocessingml.document"),
                           ("output/buku.epub", "application/epub+zip")):
            status, badan, kepala = self._ambil(f"/api/unduh?path={path}&unduh=1")
            self.assertEqual(status, 200, path)
            self.assertIn(tipe, kepala["Content-Type"])
            self.assertIn("attachment", kepala["Content-Disposition"])
            self.assertTrue(badan.startswith(b"PK"))

    def test_ui_menautkan_berkas_biner_lewat_unduhan(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        self.assertIn("/api/unduh?path=", html)
        self.assertIn("ui.export.done", html)


class RincianCekTest(unittest.TestCase):
    """/api/check meneruskan nomor baris dan UI bisa melompat ke sana."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-rinci-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "R", "--author", "A"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Uji\n\nHujan berhenti pukul delapan. Karim membuka terpal.\n\n"
            '"Pulang," Kata Sari sambil menutup pintu kayu.\n',
            encoding="utf-8")
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def tearDown(self):
        pass

    def test_api_menyertakan_baris(self):
        status, data, _ = self.server.get_json("/api/check")
        self.assertEqual(status, 200)
        masalah = data["rinci"]["bab"][0]["masalah"]
        kapital = [m for m in masalah if "kapital" in m["pesan"]]
        self.assertTrue(kapital, masalah)
        self.assertTrue(kapital[0]["tinjau"], "tag kapital adalah saran, bukan galat")
        self.assertEqual(kapital[0]["baris"], 5)
        self.assertIn("baris 5", kapital[0]["pesan"])
        self.assertIn("Kata Sari", kapital[0]["pesan"])

    def test_tinjau_tetap_punya_baris_untuk_dilompati(self):
        status, data, _ = self.server.get_json("/api/check")
        self.assertEqual(status, 200)
        kapital = [m for b in data["rinci"]["bab"] for m in b["masalah"]
                   if "kapital" in m["pesan"]]
        self.assertTrue(kapital)
        self.assertEqual(kapital[0]["baris"], 5)

    def test_ui_check_bisa_dijalankan_lewat_inspector(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        for tanda in ('id="btn-detect"', "/api/detect", "ui.detect.button"):
            self.assertIn(tanda, html)


class PohonBertingkatTest(unittest.TestCase):
    """Sidebar: grup accordion, subfolder, dan saringan."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-pohon-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "P", "--author", "A"])[0] == 0
        (self.proyek / "output" / "serial").mkdir(parents=True, exist_ok=True)
        (self.proyek / "output" / "serial" / "bab-01.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def tearDown(self):
        pass

    def test_rel_subfolder_dikirim(self):
        _, data, _ = self.server.get_json("/api/tree")
        pohon = data["pohon"]
        serial = [b for b in pohon["output"] if b["path"].endswith("bab-01.pdf")][0]
        self.assertEqual(serial["rel"], "serial/bab-01.pdf")
        bab = pohon["chapters"][0]
        self.assertEqual(bab["rel"], bab["nama"])
        akar = {b["nama"]: b for b in pohon["akar"]}
        self.assertIn("project.json", akar)
        self.assertEqual(akar["project.json"]["rel"], ".ncw/project.json")

    def test_bible_punya_subfolder(self):
        _, data, _ = self.server.get_json("/api/tree")
        rel = [b["rel"] for b in data["pohon"]["bible"]]
        self.assertTrue(any("/" in r for r in rel), rel)

    def test_ui_ponsel_menyembunyikan_binder(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        padat = "".join(html.split())
        self.assertIn("@media(max-width:760px)", padat)
        self.assertIn('#app-shell[data-hide-left="true"]#binder', padat)
        self.assertIn("#editor-column{padding:24px16px40vh", padat)

    def test_ui_daftar_bab_dari_bootstrap(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        for tanda in ("/api/bootstrap", "chapter-item",
                      "renderChapterList", "loadChapter"):
            self.assertIn(tanda, html)


class SnapshotWebIntegrityTest(unittest.TestCase):
    """Fail-closed pada /api/snapshot, /api/promote, dan /api/history/restore."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-websnap-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "WS", "--author", "A"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Asli\n\nKalimat asli bab satu yang tidak boleh tertimpa.\n",
            encoding="utf-8",
        )
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def tearDown(self):
        pass

    def _baca(self, rel):
        status, data, _ = self.server.get_json("/api/file?path=" + rel)
        self.assertEqual(status, 200, data)
        return data

    def test_endpoint_snapshot_gagal_mengembalikan_500(self):
        with mock.patch.object(webui.novel, "make_snapshot", side_effect=OSError("disk penuh")):
            status, data = self.server.kirim("POST", "/api/snapshot", {"label": "gagal"})
        self.assertEqual(status, 500, data)
        self.assertEqual(data["error"]["kode"], "snapshot_gagal")
        self.assertIn("disk penuh", data["error"]["pesan"])

    def test_promote_dibatalkan_bila_snapshot_gagal(self):
        awal = self._baca("chapters/bab-01.md")
        self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md",
            "isi": (
                "# Bab 1 — Draf Baru\n\n"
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
            ),
            "if_match": "",
        })
        with mock.patch.object(webui.novel, "make_snapshot", side_effect=OSError("izin ditolak")):
            status, data = self.server.kirim("POST", "/api/promote", {
                "bab": 1, "if_match": awal["hash"],
            })
        self.assertEqual(status, 500, data)
        self.assertEqual(data["error"]["kode"], "snapshot_gagal")
        sekarang = self._baca("chapters/bab-01.md")
        self.assertEqual(sekarang["isi"], awal["isi"])
        self.assertEqual(sekarang["hash"], awal["hash"])

    def test_promote_dibatalkan_bila_verifikasi_snapshot_gagal(self):
        awal = self._baca("chapters/bab-01.md")
        self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md",
            "isi": (
                "# Bab 1 — Draf Baru\n\n"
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
            ),
            "if_match": "",
        })
        with mock.patch.object(webui.novel, "verifikasi_snapshot",
                               side_effect=RuntimeError("Snapshot tidak lengkap; berkas hilang: chapters/bab-01.md")):
            status, data = self.server.kirim("POST", "/api/promote", {
                "bab": 1, "if_match": awal["hash"],
            })
        self.assertEqual(status, 500, data)
        self.assertIn(data["error"]["kode"], ("snapshot_gagal", "snapshot_tidak_valid"))
        sekarang = self._baca("chapters/bab-01.md")
        self.assertEqual(sekarang["isi"], awal["isi"])
        self.assertEqual(sekarang["hash"], awal["hash"])

    def test_history_restore_dibatalkan_bila_snapshot_gagal(self):
        rel = "bible/timeline.md"
        v1 = self._baca(rel)
        isi_v2 = v1["isi"] + "\n- Peristiwa kedua yang penting.\n"
        status, d_put = self.server.kirim("PUT", "/api/file", {
            "path": rel, "isi": isi_v2, "if_match": v1["hash"],
        })
        self.assertEqual(status, 200, d_put)
        _, hist, _ = self.server.get_json("/api/history?path=" + rel)
        versi = hist["versi"][0]["versi"]

        with mock.patch.object(webui.novel, "make_snapshot", side_effect=OSError("gagal tulis disk")):
            status, data = self.server.kirim("POST", "/api/history/restore", {
                "path": rel, "versi": versi, "if_match": d_put["hash"],
            })
        self.assertEqual(status, 500, data)
        self.assertEqual(data["error"]["kode"], "snapshot_gagal")
        sekarang = self._baca(rel)
        self.assertEqual(sekarang["isi"], isi_v2)
        self.assertEqual(sekarang["hash"], d_put["hash"])

    def test_history_restore_dibatalkan_bila_verifikasi_snapshot_gagal(self):
        rel = "bible/timeline.md"
        v1 = self._baca(rel)
        isi_v2 = v1["isi"] + "\n- Peristiwa ketiga.\n"
        status, d_put = self.server.kirim("PUT", "/api/file", {
            "path": rel, "isi": isi_v2, "if_match": v1["hash"],
        })
        self.assertEqual(status, 200, d_put)
        _, hist, _ = self.server.get_json("/api/history?path=" + rel)
        versi = hist["versi"][0]["versi"]

        with mock.patch.object(webui.novel, "verifikasi_snapshot",
                               side_effect=RuntimeError("Snapshot rusak atau tidak cocok")):
            status, data = self.server.kirim("POST", "/api/history/restore", {
                "path": rel, "versi": versi, "if_match": d_put["hash"],
            })
        self.assertEqual(status, 500, data)
        self.assertIn(data["error"]["kode"], ("snapshot_gagal", "snapshot_tidak_valid"))
        sekarang = self._baca(rel)
        self.assertEqual(sekarang["isi"], isi_v2)
        self.assertEqual(sekarang["hash"], d_put["hash"])

    def test_history_restore_dibatalkan_bila_keluaran_snapshot_tanpa_path_valid(self):
        rel = "bible/timeline.md"
        v1 = self._baca(rel)
        isi_v2 = v1["isi"] + "\n- Peristiwa keempat.\n"
        status, d_put = self.server.kirim("PUT", "/api/file", {
            "path": rel, "isi": isi_v2, "if_match": v1["hash"],
        })
        self.assertEqual(status, 200, d_put)
        _, hist, _ = self.server.get_json("/api/history?path=" + rel)
        versi = hist["versi"][0]["versi"]

        with mock.patch.object(webui, "_jalankan", return_value={"kode": 0, "keluaran": "Snapshot: /tidak/ada"}):
            status, data = self.server.kirim("POST", "/api/history/restore", {
                "path": rel, "versi": versi, "if_match": d_put["hash"],
            })
        self.assertEqual(status, 500, data)
        self.assertEqual(data["error"]["kode"], "snapshot_tidak_valid")
        sekarang = self._baca(rel)
        self.assertEqual(sekarang["isi"], isi_v2)


TEKS_WEB_BERSIH = (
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


class PromoteValidationWebTest(unittest.TestCase):
    """Validasi check sebelum promote melalui Web UI (/api/promote)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-promweb-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "PW", "--author", "A"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Asli\n\nKalimat asli bab satu yang tidak boleh tertimpa.\n",
            encoding="utf-8",
        )
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def tearDown(self):
        pass

    def _baca(self, rel):
        status, data, _ = self.server.get_json("/api/file?path=" + rel)
        self.assertEqual(status, 200, data)
        return data

    def test_promote_konten_tanpa_masalah_berhasil(self):
        awal = self._baca("chapters/bab-01.md")
        _, d_draf = self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md", "isi": TEKS_WEB_BERSIH, "if_match": "",
        })
        status, data = self.server.kirim("POST", "/api/promote", {
            "bab": 1, "if_match": awal["hash"], "if_match_draf": d_draf["hash"],
        })
        self.assertEqual(status, 200, data)
        self.assertTrue(data["validasi"]["ok"])
        self.assertEqual(data["validasi"]["masalah"], [])
        sekarang = self._baca("chapters/bab-01.md")
        self.assertEqual(sekarang["isi"], TEKS_WEB_BERSIH)

    def test_promote_diblokir_bila_ada_error_kontinuitas(self):
        awal = self._baca("chapters/bab-01.md")
        self.server.kirim("PUT", "/api/file", {
            "path": "bible/canon-glossary.md",
            "isi": '# Glosarium\n\n- Karim — bukan "Kareem"\n',
            "if_match": self._baca("bible/canon-glossary.md")["hash"],
        })
        isi_konflik = TEKS_WEB_BERSIH.replace("Karim membuka", "Kareem membuka", 1)
        self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md", "isi": isi_konflik, "if_match": "",
        })
        status, data = self.server.kirim("POST", "/api/promote", {
            "bab": 1, "if_match": awal["hash"],
        })
        self.assertEqual(status, 422, data)
        self.assertEqual(data["error"]["kode"], "validasi_gagal")
        self.assertFalse(data["validasi"]["ok"])
        self.assertTrue(any("kareem" in m for m in data["validasi"]["masalah"]))
        sekarang = self._baca("chapters/bab-01.md")
        self.assertEqual(sekarang["isi"], awal["isi"])
        self.assertFalse((self.proyek / "revisions").exists())

    def test_promote_dengan_warning_berhasil_dan_mengembalikan_tinjau(self):
        awal = self._baca("chapters/bab-01.md")
        isi_warning = TEKS_WEB_BERSIH.replace(
            "Di luar, angin membawa bau tanah basah.",
            "Di luar, angin membawa bau tanah basah, dan ia menghitung uang 25.000 rupiah di laci.",
        )
        self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md", "isi": isi_warning, "if_match": "",
        })
        status, data = self.server.kirim("POST", "/api/promote", {
            "bab": 1, "if_match": awal["hash"],
        })
        self.assertEqual(status, 200, data)
        self.assertTrue(data["validasi"]["ok"])
        angka = [t for t in data["validasi"]["tinjau"]
                 if "angka 25.000 tidak ada di bible" in t]
        self.assertEqual(len(angka), 1, data["validasi"]["tinjau"])
        self.assertIn("baris 5:", angka[0])
        sekarang = self._baca("chapters/bab-01.md")
        self.assertEqual(sekarang["isi"], isi_warning)

    def test_promote_ditolak_bila_draf_gagal_dibaca(self):
        awal = self._baca("chapters/bab-01.md")
        draf = self.proyek / "drafts" / "bab-01.md"
        draf.parent.mkdir(parents=True, exist_ok=True)
        draf.write_bytes(b"\xff\xfe\x00\x00rusak")
        status, data = self.server.kirim("POST", "/api/promote", {
            "bab": 1, "if_match": awal["hash"],
        })
        self.assertEqual(status, 422, data)
        self.assertEqual(data["error"]["kode"], "draf_tidak_terbaca")
        sekarang = self._baca("chapters/bab-01.md")
        self.assertEqual(sekarang["isi"], awal["isi"])

    def test_promote_ditolak_bila_draf_berubah_setelah_validasi_if_match_draf(self):
        awal = self._baca("chapters/bab-01.md")
        _, d_draf = self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md", "isi": TEKS_WEB_BERSIH, "if_match": "",
        })
        # Draf diubah di disk setelah pengguna memuat/memvalidasinya di UI
        (self.proyek / "drafts" / "bab-01.md").write_text(
            TEKS_WEB_BERSIH + "\nKalimat tambahan tanpa sepengetahuan pengguna.\n",
            encoding="utf-8",
        )
        status, data = self.server.kirim("POST", "/api/promote", {
            "bab": 1, "if_match": awal["hash"], "if_match_draf": d_draf["hash"],
        })
        self.assertEqual(status, 409, data)
        self.assertEqual(data["error"]["kode"], "draf_berubah")
        sekarang = self._baca("chapters/bab-01.md")
        self.assertEqual(sekarang["isi"], awal["isi"])

    def test_promote_ditolak_bila_draf_berubah_di_tengah_proses(self):
        awal = self._baca("chapters/bab-01.md")
        self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md", "isi": TEKS_WEB_BERSIH, "if_match": "",
        })
        asli_snap = webui._wajib_snapshot

        def snap_lalu_ubah(akar, label=None):
            hasil = asli_snap(akar, label)
            (Path(akar) / "drafts" / "bab-01.md").write_text(
                "# Bab 1 — Diubah\n\nBerubah diam-diam.\n", encoding="utf-8"
            )
            return hasil

        with mock.patch.object(webui, "_wajib_snapshot", side_effect=snap_lalu_ubah):
            status, data = self.server.kirim("POST", "/api/promote", {
                "bab": 1, "if_match": awal["hash"],
            })
        self.assertEqual(status, 409, data)
        self.assertEqual(data["error"]["kode"], "draf_berubah")
        sekarang = self._baca("chapters/bab-01.md")
        self.assertEqual(sekarang["isi"], awal["isi"])


class TulisKonkurenTest(unittest.TestCase):
    """Dua penulis bersamaan tidak boleh menyebabkan lost update.

    Server uji adalah ThreadingHTTPServer (thread per koneksi), jadi request
    PUT/promote/restore benar-benar berjalan paralel di thread berbeda.
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-konkuren-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "K", "--author", "A"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Awal\n\nKalimat asli yang tidak boleh hilang diam-diam.\n",
            encoding="utf-8")
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def tearDown(self):
        pass

    def _kirim_paralel(self, permintaan):
        """Jalankan beberapa request serentak; kembalikan daftar (status, data)."""
        hasil = [None] * len(permintaan)

        def kerja(i, metode, jalur, obj):
            hasil[i] = self.server.kirim(metode, jalur, obj)

        threads = [threading.Thread(target=kerja, args=(i, m, j, o))
                   for i, (m, j, o) in enumerate(permintaan)]
        # Worker didaftarkan ke lifecycle owner SEBELUM start; join memakai
        # satu deadline monotonic dan worker hidup menandai cleanup gagal.
        _register_workers(self._hub, threads)
        deadline = time.monotonic() + 60
        for t in threads:
            t.join(timeout=max(0.0, deadline - time.monotonic()))
        return hasil

    def _hash(self, rel):
        status, data, _ = self.server.get_json("/api/file?path=" + rel)
        self.assertEqual(status, 200, data)
        return data["hash"], data["isi"]

    # --- A. Concurrent PUT: satu 200, satu 409, isi = pemenang -----------
    def test_a_concurrent_put_tidak_lost_update(self):
        awal_hash, awal_isi = self._hash("chapters/bab-01.md")
        isi_a = awal_isi + "\nPerubahan A dari tab satu.\n"
        isi_b = awal_isi + "\nPerubahan B dari tab dua.\n"
        hasil = self._kirim_paralel([
            ("PUT", "/api/file", {"path": "chapters/bab-01.md", "isi": isi_a, "if_match": awal_hash}),
            ("PUT", "/api/file", {"path": "chapters/bab-01.md", "isi": isi_b, "if_match": awal_hash}),
        ])
        kode = sorted(st for st, _ in hasil)
        self.assertEqual(kode, [200, 409], hasil)
        _, akhir = self._hash("chapters/bab-01.md")
        menang = [d["hash"] for st, d in hasil if st == 200]
        _, hash_akhir, _ = webui.publishing.read_file(self.proyek / "chapters" / "bab-01.md")
        self.assertEqual(hash_akhir, menang[0])
        self.assertIn(akhir, (isi_a, isi_b))
        # Tidak ada percampuran: isi akhir persis salah satu penulisan utuh.
        self.assertTrue(akhir == isi_a or akhir == isi_b)

    # --- B. Concurrent promote: tak ada overwrite diam-diam -------------
    def test_b_concurrent_promote(self):
        # Siapkan draf bersih lalu promote dua kali serentak dengan if_match sama.
        isi_draf = (
            "# Bab 1 — Promosi\n\n"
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
        self.server.kirim("PUT", "/api/file", {
            "path": "drafts/bab-01.md", "isi": isi_draf, "if_match": ""})
        awal_hash, awal_isi = self._hash("chapters/bab-01.md")
        hasil = self._kirim_paralel([
            ("POST", "/api/promote", {"bab": 1, "if_match": awal_hash}),
            ("POST", "/api/promote", {"bab": 1, "if_match": awal_hash}),
        ])
        kode = sorted(st for st, _ in hasil)
        # Tepat satu yang menang (200); yang kalah 409 (bukan dua-duanya 200).
        self.assertEqual(kode.count(200), 1, hasil)
        self.assertIn(409, kode, hasil)
        # Hasil akhir = isi draf (konsisten, bukan campuran / bukan revert diam-diam).
        _, akhir = self._hash("chapters/bab-01.md")
        self.assertEqual(akhir, isi_draf)
        # Snapshot tetap konsisten (folder revisions ada).
        self.assertTrue((self.proyek / "revisions").exists())

    # --- C. Concurrent restore: serial/konflik terdeteksi ---------------
    def test_c_concurrent_restore(self):
        rel = "bible/timeline.md"
        v1_hash, v1_isi = self._hash(rel)
        v2_isi = v1_isi + "\n- Peristiwa v2.\n"
        st, d_put = self.server.kirim("PUT", "/api/file", {
            "path": rel, "isi": v2_isi, "if_match": v1_hash})
        self.assertEqual(st, 200, d_put)
        _, hist, _ = self.server.get_json("/api/history?path=" + rel)
        versi = hist["versi"][0]["versi"]
        sekarang_hash = d_put["hash"]
        hasil = self._kirim_paralel([
            ("POST", "/api/history/restore", {"path": rel, "versi": versi, "if_match": sekarang_hash}),
            ("POST", "/api/history/restore", {"path": rel, "versi": versi, "if_match": sekarang_hash}),
        ])
        kode = sorted(st for st, _ in hasil)
        self.assertEqual(kode.count(200), 1, hasil)
        self.assertIn(409, kode, hasil)
        # Isi akhir kembali ke versi lama (v1), konsisten.
        _, akhir = self._hash(rel)
        self.assertEqual(akhir, v1_isi)

    # --- F. Error handling: kegagalan tulis tak merusak file & lepas lock -
    def test_f_kegagalan_tulis_tidak_merusak_dan_lock_lepas(self):
        rel = "chapters/bab-01.md"
        awal_hash, awal_isi = self._hash(rel)
        galat = OSError("simulasi disk penuh")
        with mock.patch.object(webui.publishing, "write_atomic", side_effect=galat):
            status, data = self.server.kirim("PUT", "/api/file", {
                "path": rel, "isi": awal_isi + "\nGagal ditulis.\n", "if_match": awal_hash})
        self.assertEqual(status, 500, data)
        # Pesan ke browser tidak memuat detail internal (path/traceback).
        self.assertEqual(data["error"]["kode"], "internal")
        self.assertNotIn("disk penuh", data["error"]["pesan"])
        # Berkas lama utuh.
        _, akhir = self._hash(rel)
        self.assertEqual(akhir, awal_isi)
        # Lock dilepas: request berikutnya (yang menulis) berhasil.
        status, d = self.server.kirim("PUT", "/api/file", {
            "path": rel, "isi": awal_isi + "\nSetelah gagal.\n", "if_match": awal_hash})
        self.assertEqual(status, 200, d)

    # --- D. Lock timeout -> 503 proyek_terkunci (tanpa ubah berkas) ------
    def test_d_lock_timeout_503_dan_tidak_ubah_berkas(self):
        rel = "chapters/bab-01.md"
        awal_hash, awal_isi = self._hash(rel)
        # Pegang lock proyek dari thread lain selama endpoint mencoba.
        with webui.publishing.project_lock(self.proyek, tunggu=1):
            with mock.patch.object(webui, "TUNGGU_LOCK", 0.2):
                status, data = self.server.kirim("PUT", "/api/file", {
                    "path": rel, "isi": "tidak boleh masuk\n", "if_match": awal_hash})
        self.assertEqual(status, 503, data)
        self.assertEqual(data["error"]["kode"], "proyek_terkunci")
        _, akhir = self._hash(rel)
        self.assertEqual(akhir, awal_isi)


class JobTimeoutCancelTest(unittest.TestCase):
    """Tugas 2: timeout absolut, cancellation, process group, tanpa pipe deadlock.

    Memakai command job yang sudah ada di allowlist (``context``) dengan
    ``--dir``/``--maks-kata``; timeout/grace diatur lewat env.
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-jobtc-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "JT", "--author", "A"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Uji\n\nHujan turun. Karim membuka warung.\n", encoding="utf-8")
        # Matikan serializer agar tiap job langsung jalan (paralel ke thread sendiri).
        self._patch_run = mock.patch.object(webui, "JOB_RUN", threading.Lock())
        self._patch_run.start()
        self.addCleanup(self._patch_run.stop)
        self._env = {k: _ENV.get(k) for k in ("NOVEL_JOB_TIMEOUT", "NOVEL_JOB_GRACE")}
        self.addCleanup(self._bersih_env)

    def _bersih_env(self):
        for k, v in self._env.items():
            if v is None:
                _ENV.pop(k, None)
            else:
                _ENV[k] = v

    def _timeout(self, detik):
        _ENV["NOVEL_JOB_TIMEOUT"] = str(detik)

    def _grace(self, detik):
        _ENV["NOVEL_JOB_GRACE"] = str(detik)

    def _job(self, cmd, args):
        job = webui._start_job(self.proyek, cmd, args)
        self.addCleanup(webui.JOBS.pop, job["id"], None)
        # Job bisa menulis ke temporary directory; hub harus menunggunya
        # sebelum rmtree.
        self._hub.tambah_job(job)
        return job

    def _tunggu(self, job, batas=60):
        akhir = time.time() + batas
        while time.time() < akhir:
            if job["status"] not in ("antre", "jalan"):
                return job
            time.sleep(0.05)
        self.fail(f"job tidak berakhir dalam {batas} dtk: {job['status']}")

    def _pasang_tidur(self, detik=60):
        """Ganti hanya ``_open_process`` agar job menjalankan proses tidur TANPA
        output (deterministik). Supervisor, sinyal, dan process-group tetap asli;
        allowlist perintah tidak diubah."""
        def buka(_perintah):
            kwargs = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, bufsize=1)
            if os.name == "posix":
                kwargs["start_new_session"] = True
            return subprocess.Popen(
                [sys.executable, "-c", f"import time; time.sleep({detik})"], **kwargs)
        return mock.patch.object(webui, "_open_process", side_effect=buka)

    @staticmethod
    def _hidup(pid):
        if not pid:
            return False
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True

    # A. Proses tanpa output tetap kena timeout absolut --------------------
    def test_a_no_output_timeout_absolut(self):
        if os.name != "posix":
            self.skipTest("butuh POSIX sleep")
        self._timeout(1.0)
        self._grace(0.5)
        t0 = time.time()
        with self._pasang_tidur(60):
            job = self._job("context", ["99", "--maks-kata", "200"])
            # Pastikan proses (sleeper patched) benar-benar telah diluncurkan
            # SELAMA mock _open_process masih aktif. Tanpa ini, thread job bisa
            # baru memanggil _open_process setelah scope `with` berakhir -> memakai
            # peluncur asli -> menjalankan `context 99` nyata yang selesai cepat,
            # sehingga status menjadi "selesai" (race asli yang flaky).
            tenggat_pid = time.time() + 10
            while time.time() < tenggat_pid and not job.get("pid"):
                if job["status"] not in ("antre", "jalan"):
                    break
                time.sleep(0.02)
            self.assertIsNotNone(
                job.get("pid"),
                "proses background tidak terdeteksi mulai (status=%r, log=%r)"
                % (job["status"], job.get("log", [])[-3:]))
            self._tunggu(job, batas=30)
        durasi = time.time() - t0
        self.assertLess(durasi, 15, f"timeout tidak membatasi durasi ({durasi:.1f}s)")
        self.assertEqual(job["status"], "gagal")
        self.assertTrue(job["timeout"])
        self.assertIsNotNone(job["kode"])
        # Supervisor menetapkan status final lebih dulu, lalu membersihkan
        # job["pid"] di blok `finally` (setelah join reader thread) — ada jendela
        # sub-milidetik di mana status sudah final tetapi pid belum None. Tunggu
        # singkat & terbatas agar pemeriksaan "PID dibersihkan" deterministik;
        # time.sleep melepas GIL sehingga thread supervisor menyelesaikan cleanup.
        tenggat_bersih = time.time() + 2.0
        while time.time() < tenggat_bersih and job.get("pid") is not None:
            time.sleep(0.01)
        self.assertEqual(job["pid"], None, "pid tidak dibersihkan setelah job berakhir")
        self.assertTrue(any("batas waktu" in b for b in job["log"]))

    # B. Job normal selesai & log terbaca ----------------------------------
    def test_b_normal_completion(self):
        self._timeout(120)
        job = self._job("context", ["1", "--maks-kata", "400", "--cetak"])
        self._tunggu(job)
        self.assertEqual(job["status"], "selesai", job["log"][-5:])
        self.assertEqual(job["kode"], 0)
        self.assertFalse(job["timeout"])
        self.assertTrue("\n".join(job["log"]).strip(), "log kosong")

    # C. Timeout -> proses mati --------------------------------------------
    def test_c_timeout_proses_mati(self):
        if os.name != "posix":
            self.skipTest("butuh POSIX sleep")
        self._timeout(0.8)
        self._grace(0.4)
        with self._pasang_tidur(60):
            job = self._job("context", ["99", "--maks-kata", "200"])
            tenggat = time.time() + 10
            while time.time() < tenggat and not job.get("pid"):
                time.sleep(0.02)
            pid = job.get("pid")           # petik sebelum _tunggu membersihkannya
            self.assertTrue(pid and self._hidup(pid), "proses tak pernah hidup")
        self._tunggu(job, batas=30)
        self.assertEqual(job["status"], "gagal")
        self.assertTrue(job["timeout"])
        self.assertFalse(self._hidup(pid), "proses masih hidup setelah timeout")

    # D. Cancellation tanpa output -> berhenti -----------------------------
    def test_d_cancel_tanpa_output(self):
        if os.name != "posix":
            self.skipTest("butuh POSIX sleep")
        self._timeout(120)
        self._grace(0.5)
        with self._pasang_tidur(60):
            job = self._job("context", ["99", "--maks-kata", "200"])
            tenggat = time.time() + 10
            while time.time() < tenggat and not job.get("pid"):
                time.sleep(0.02)
            pid = job.get("pid")
            self.assertTrue(pid and self._hidup(pid), "job tak pernah mulai")
            self.assertTrue(webui._sinyal_grup(job["_proses"], signal.SIGTERM))
            job["diminta_batal"] = True
        self._tunggu(job, batas=30)
        self.assertEqual(job["status"], "dibatalkan")
        self.assertFalse(self._hidup(pid), "proses masih hidup setelah dibatalkan")

    def test_d2_cancel_endpoint_tanpa_output(self):
        if os.name != "posix":
            self.skipTest("butuh POSIX sleep")
        self._timeout(120)
        self._grace(0.5)
        server = ServerUji(self.proyek)
        self._hub.tambah_server(server)
        with self._pasang_tidur(60):
            job = self._job("context", ["99", "--maks-kata", "200"])
            tenggat = time.time() + 10
            while time.time() < tenggat and not job.get("pid"):
                time.sleep(0.02)
            pid = job.get("pid")
            self.assertTrue(pid and self._hidup(pid), "job tak pernah mulai")
            status, _ = server.kirim("POST", f"/api/jobs/{job['id']}/cancel", {})
        self.assertEqual(status, 200)
        self._tunggu(job, batas=30)
        self.assertEqual(job["status"], "dibatalkan")
        self.assertFalse(self._hidup(pid), "proses masih hidup setelah dibatalkan")

    # E. SIGTERM diabaikan -> SIGKILL setelah grace ------------------------
    def test_e_sigterm_diabaikan_maka_sigkill(self):
        if os.name != "posix":
            self.skipTest("butuh POSIX signal")
        self._timeout(120)
        self._grace(0.4)
        skrip = ("import signal,time;"
                 "signal.signal(signal.SIGTERM, signal.SIG_IGN);"
                 "print('siap', flush=True);"
                 "time.sleep(120)")
        proses = webui._open_process([sys.executable, "-c", skrip])
        try:
            proses.stdout.readline()  # pastikan anak sudah memasang SIG_IGN
            t0 = time.time()
            berhenti, dipaksa, tersinyal = webui._hentikan_job(proses, 0.4)
            durasi = time.time() - t0
            self.assertTrue(berhenti)
            self.assertTrue(dipaksa, "harus jatuh ke SIGKILL")
            self.assertFalse(self._hidup(proses.pid))
            self.assertGreaterEqual(durasi, 0.3)
            self.assertLess(durasi, 10)
        finally:
            if proses.poll() is None:
                proses.kill()
                proses.wait()
            proses.stdout.close()

    # F. Child process ikut dihentikan (process group) ---------------------
    def test_f_child_process_ikut_dihentikan(self):
        if not webui._PUNYA_KILLPG:
            self.skipTest("butuh killpg")
        self._timeout(120)
        self._grace(0.5)
        pidfile = self.tmp / "child.pid"
        skrip = (f"import subprocess,sys,time;"
                 f"c=subprocess.Popen([sys.executable,'-c','import time;time.sleep(120)']);"
                 f"open({str(pidfile)!r},'w').write(str(c.pid));"
                 f"print('ok', flush=True);"
                 f"time.sleep(120)")
        proses = webui._open_process([sys.executable, "-c", skrip])
        try:
            proses.stdout.readline()
            for _ in range(200):
                if pidfile.exists() and pidfile.read_text().strip():
                    break
                time.sleep(0.02)
            anak = int(pidfile.read_text().strip())
            self.assertTrue(self._hidup(anak), "child tidak pernah hidup")
            berhenti, _, _ = webui._hentikan_job(proses, 0.5)
            self.assertTrue(berhenti)
            # Beri waktu singkat agar OS mereap child yang ikut kena SIGTERM grup.
            for _ in range(100):
                if not self._hidup(anak):
                    break
                time.sleep(0.05)
            self.assertFalse(self._hidup(anak), "child process yatim masih hidup")
        finally:
            if proses.poll() is None:
                proses.kill()
                proses.wait()
            proses.stdout.close()

    # G. Output flood stdout+stderr tanpa deadlock -------------------------
    def test_g_output_flood_tanpa_deadlock(self):
        if os.name != "posix":
            self.skipTest("butuh POSIX")
        self._timeout(40)
        self._grace(1.0)
        skrip = ("import sys\n"
                 "for i in range(6000):\n"
                 "    sys.stdout.write('O'*120 + '\\n')\n"
                 "    sys.stderr.write('E'*120 + '\\n')\n"
                 "sys.stdout.flush(); sys.stderr.flush()\n")
        proses = webui._open_process([sys.executable, "-c", skrip])
        job = {"log": []}
        pembaca = threading.Thread(target=webui._baca_aliran, args=(proses, job),
                                   daemon=True)
        t0 = time.time()
        self._hub.jalankan_workers([pembaca])
        try:
            kode = proses.wait(timeout=30)  # tak boleh menggantung (pipe didrain)
        except subprocess.TimeoutExpired:
            proses.kill()
            proses.wait()
            self.fail("deadlock: output flood tidak selesai")
        pembaca.join(timeout=10)
        durasi = time.time() - t0
        proses.stdout.close()
        self.assertEqual(kode, 0)
        self.assertLess(durasi, 25, f"flood terlalu lambat/deadlock ({durasi:.1f}s)")
        self.assertTrue(job["log"], "log kosong padahal ada output flood")
        self.assertLessEqual(len(job["log"]), webui.JOBS_MAX_LOG)

    # H. Regresi: job build nyata tetap selesai ----------------------------
    def test_h_regresi_build_job(self):
        self._timeout(180)
        job = self._job("check", ["--ringkas"])
        self._tunggu(job)
        self.assertIn(job["status"], ("selesai", "gagal"))
        self.assertIsNotNone(job["kode"])
        self.assertFalse(job["timeout"])


class OriginValidationTest(unittest.TestCase):
    """Tugas 4: validasi Origin lengkap (skema+host+port) untuk endpoint mutasi.

    Server memakai IPv4 loopback + port acak (0) — sekaligus menguji port aktual
    pasca-bind dipakai untuk membangun daftar origin yang diizinkan.
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-origin-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "O", "--author", "A"])[0] == 0
        self.server = ServerUji(self.proyek)  # 127.0.0.1, port acak
        self._hub.tambah_server(self.server)
        self.port = self.server.port

    def tearDown(self):
        pass

    def _isi_bab(self):
        status, data, _ = self.server.get_json("/api/file?path=chapters/bab-01.md")
        self.assertEqual(status, 200, data)
        return data["hash"], data["isi"]

    def _put(self, asal, rel="chapters/bab-01.md", isi="PERUBAHAN\n", if_match=None):
        if if_match is None:
            _, if_match, _ = self._isi_bab()
        return self.server.kirim("PUT", "/api/file",
                                 {"path": rel, "isi": isi, "if_match": if_match}, asal=asal)

    def _tak_berubah(self, sebelum):
        _, isi = self._isi_bab()
        self.assertEqual(isi, sebelum)

    # A. Same-origin diterima ---------------------------------------------
    def test_a_same_origin_diterima(self):
        awal_hash, awal_isi = self._isi_bab()
        for asal in (f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}"):
            status, data = self._put(asal, isi=awal_isi + f"\nvia {asal}\n", if_match=awal_hash)
            self.assertEqual(status, 200, (asal, data))
            awal_hash, awal_isi = self._isi_bab()

    # B. Port berbeda ditolak + tak mengubah berkas ------------------------
    def test_b_port_berbeda_ditolak(self):
        awal_hash, awal_isi = self._isi_bab()
        status, data = self._put(f"http://127.0.0.1:{self.port + 1}",
                                 isi=awal_isi + "\nPENYERANG\n", if_match=awal_hash)
        self.assertEqual(status, 403, data)
        self.assertEqual(data["error"]["kode"], "asal_ditolak")
        self._tak_berubah(awal_isi)
        # port lain yang jelas beda
        status, _ = self._put("http://127.0.0.1:3000", isi="X\n", if_match=awal_hash)
        self.assertEqual(status, 403)

    # C. Skema berbeda ditolak --------------------------------------------
    def test_c_skema_berbeda_ditolak(self):
        awal_hash, awal_isi = self._isi_bab()
        status, data = self._put(f"https://127.0.0.1:{self.port}",
                                 isi=awal_isi + "\nHTTPS\n", if_match=awal_hash)
        self.assertEqual(status, 403, data)
        self._tak_berubah(awal_isi)

    # D. localhost vs 127.0.0.1 dinormalisasi sesuai allowlist -------------
    def test_d_localhost_dan_ip_dinormalisasi(self):
        awal_hash, awal_isi = self._isi_bab()
        status, data = self._put(f"http://LOCALHOST:{self.port}",
                                 isi=awal_isi + "\nHO\n", if_match=awal_hash)
        self.assertEqual(status, 200, data)  # case-insensitive host
        awal_hash, awal_isi = self._isi_bab()
        status, data = self._put(f"http://127.0.0.1:{self.port}",
                                 isi=awal_isi + "\nIP\n", if_match=awal_hash)
        self.assertEqual(status, 200, data)

    # E. Malformed & "null" & userinfo & port invalid ----------------------
    def test_e_null_ditolak(self):
        awal_hash, awal_isi = self._isi_bab()
        status, data = self._put("null", isi="X\n", if_match=awal_hash)
        self.assertEqual(status, 403, data)
        self.assertEqual(data["error"]["kode"], "asal_null")
        self._tak_berubah(awal_isi)

    def test_e_userinfo_ditolak(self):
        awal_hash, awal_isi = self._isi_bab()
        status, _ = self._put(f"http://user:pass@127.0.0.1:{self.port}", isi="X\n", if_match=awal_hash)
        self.assertEqual(status, 403)
        self._tak_berubah(awal_isi)

    def test_e_port_invalid_ditolak(self):
        awal_hash, awal_isi = self._isi_bab()
        for asal in ("http://127.0.0.1:notaport", "http://127.0.0.1:99999"):
            status, _ = self._put(asal, isi="X\n", if_match=awal_hash)
            self.assertEqual(status, 403, asal)
        self._tak_berubah(awal_isi)

    def test_e_format_tidak_valid_ditolak(self):
        awal_hash, awal_isi = self._isi_bab()
        for asal in ("http://", "://nohost", "127.0.0.1:8080", "ftp://127.0.0.1:8080"):
            status, _ = self._put(asal, isi="X\n", if_match=awal_hash)
            self.assertEqual(status, 403, asal)
        self._tak_berubah(awal_isi)

    # F. POST & PUT lintas-origin ditolak tanpa mengubah berkas -----------
    def test_f_post_dan_put_lintas_origin_ditolak(self):
        awal_hash, awal_isi = self._isi_bab()
        # PUT penyorang
        status, _ = self._put("http://penyerang.example", isi="X\n", if_match=awal_hash)
        self.assertEqual(status, 403)
        # POST penyorang (snapshot akan menulis revisions/ bila lolos)
        sebelum_rev = sorted((self.proyek / "revisions").glob("*")) if (self.proyek / "revisions").exists() else []
        status, data = self.server.kirim("POST", "/api/snapshot", {"label": "x"},
                                         asal="http://penyerang.example")
        self.assertEqual(status, 403, data)
        sesudah_rev = sorted((self.proyek / "revisions").glob("*")) if (self.proyek / "revisions").exists() else []
        self.assertEqual(sebelum_rev, sesudah_rev)  # tak ada snapshot dibuat
        self._tak_berubah(awal_isi)

    # G. Non-browser tanpa Origin tetap kompatibel ------------------------
    def test_g_tanpa_origin_kompatibel(self):
        awal_hash, awal_isi = self._isi_bab()
        status, data = self._put(None, isi=awal_isi + "\nnon-browser\n", if_match=awal_hash)
        self.assertEqual(status, 200, data)

    # H. Auth tidak dilemahkan Origin -------------------------------------
    def test_h_auth_dengan_origin_valid(self):
        # Server dengan token: origin valid TIDAK boleh melewati auth.
        srv = ServerUji(self.proyek, token="rahasia-panjang-123")
        self._hub.tambah_server(srv)
        awal = json.loads(srv.get("/api/file?path=chapters/bab-01.md",
                                  token="rahasia-panjang-123")[1])
        asal_ok = f"http://127.0.0.1:{srv.port}"
        # token salah -> 401 walau origin valid
        st, _ = srv.kirim("PUT", "/api/file",
                          {"path": "chapters/bab-01.md", "isi": "X\n", "if_match": awal["hash"]},
                          token="salah", asal=asal_ok)
        self.assertEqual(st, 401)
        # tanpa token -> 401
        st, _ = srv.kirim("PUT", "/api/file",
                          {"path": "chapters/bab-01.md", "isi": "X\n", "if_match": awal["hash"]},
                          token="", asal=asal_ok)
        self.assertEqual(st, 401)
        # token benar + origin valid -> 200
        st, d = srv.kirim("PUT", "/api/file",
                          {"path": "chapters/bab-01.md", "isi": awal["isi"] + "\nok\n",
                           "if_match": awal["hash"]},
                          token="rahasia-panjang-123", asal=asal_ok)
        self.assertEqual(st, 200, d)


class OriginIPv6Test(unittest.TestCase):
    """Origin IPv6 ([::1]) dinormalisasi & dibandingkan dengan benar."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-origin6-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "O6", "--author", "A"])[0] == 0

    def tearDown(self):
        pass

    def test_ipv6_kanonik(self):
        # Normalisasi [::1] -> ::1 dan pembandingan origin lengkap.
        self.assertEqual(webui._host_kanonik("[::1]"), "::1")
        self.assertEqual(webui._origin_kanonik("http", "::1", 8080), ("http", "::1", 8080))
        allowed = webui._set_origin_diizinkan({"127.0.0.1", "localhost", "::1"}, "http", 8080)
        self.assertIn(("http", "::1", 8080), allowed)
        # Origin string [::1]:8080 — seperti yang dikirim browser — cocok.
        u = urllib.parse.urlsplit("http://[::1]:8080")
        self.assertEqual(webui._origin_kanonik(u.scheme, u.hostname, u.port), ("http", "::1", 8080))

    def test_ipv6_host_diekstrak_aman(self):
        # Host header [::1]:8080 -> nama ::1 (bukan '[').
        self.assertEqual(webui._host_kanonik("[::1]:8080".split("]")[0] + "]"), "::1")

    def test_ipv6_loopback_origin(self):
        try:
            srv = webui.make_server(self.proyek, "::1", 0)  # bind IPv6 loopback
        except OSError:
            self.skipTest("IPv6 loopback tidak tersedia")
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        try:
            t.start()
            srv.tunggu_siap(5)  # sinkronisasi readiness, bukan assertion baru
            # Origin harus memakai [::1]:port (kurung siku sesuai RFC 3986).
            asal = f"http://[::1]:{port}"
            hasil = {}

            def kerja():
                req = urllib.request.Request(
                    f"http://[::1]:{port}/api/file?path=chapters/bab-01.md")
                with urllib.request.urlopen(req, timeout=10) as r:
                    hasil["data"] = json.loads(r.read())

            th = threading.Thread(target=kerja)
            self._hub.jalankan_workers([th])
            tenggat = time.monotonic() + 15
            th.join(timeout=max(0.0, tenggat - time.monotonic()))
            h = hasil["data"]["hash"]
            body = json.dumps({"path": "chapters/bab-01.md",
                               "isi": "# Bab 1\n\nvia ipv6\n", "if_match": h}).encode()
            req = urllib.request.Request(f"http://[::1]:{port}/api/file", data=body, method="PUT")
            req.add_header("Content-Type", "application/json")
            req.add_header("Origin", asal)
            with urllib.request.urlopen(req, timeout=10) as r:
                self.assertEqual(r.status, 200)
        finally:
            try:
                _tutup_raw(srv, t)
            except Exception as exc:
                self._hub.tandai_gagal("raw-server", exc)
                raise


class OriginSkemaTambahanTest(unittest.TestCase):
    """Skema HTTPS eksplisit (reverse-proxy) diizinkan bila dikonfigurasi."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-origin-https-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "OH", "--author", "A"])[0] == 0

    def tearDown(self):
        pass

    def test_https_ditolak_secara_default(self):
        # Default server = http; Origin https ke port yang sama harus ditolak.
        srv = ServerUji(self.proyek)
        self._hub.tambah_server(srv)
        awal = json.loads(srv.get("/api/file?path=chapters/bab-01.md")[1])
        st, _ = srv.kirim("PUT", "/api/file",
                          {"path": "chapters/bab-01.md", "isi": "X\n", "if_match": awal["hash"]},
                          asal=f"https://127.0.0.1:{srv.port}")
        self.assertEqual(st, 403)

    def test_https_diizinkan_bila_eksplisit(self):
        srv = webui.make_server(self.proyek, "127.0.0.1", 0, origin_tambahan={"https"})
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        try:
            t.start()
            srv.tunggu_siap(5)  # sinkronisasi readiness, bukan assertion baru

            def get_hash():
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/file?path=chapters/bab-01.md",
                                            timeout=10) as r:
                    return json.loads(r.read())
            d = get_hash()
            body = json.dumps({"path": "chapters/bab-01.md", "isi": d["isi"] + "\nhttps ok\n",
                               "if_match": d["hash"]}).encode()
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/file", data=body, method="PUT")
            req.add_header("Content-Type", "application/json")
            req.add_header("Origin", f"https://127.0.0.1:{port}")
            with urllib.request.urlopen(req, timeout=10) as r:
                self.assertEqual(r.status, 200)
        finally:
            try:
                _tutup_raw(srv, t)
            except Exception as exc:
                self._hub.tandai_gagal("raw-server", exc)
                raise


class AbbaLockOrderingTest(unittest.TestCase):
    """T5-1: EKSEKUSI(RLock) -> projlock global; promote/restore konkuren tanpa ABBA."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-abba-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "AB", "--author", "A"])[0] == 0
        for i in (1, 2, 3):
            (self.proyek / "chapters" / f"bab-{i:02d}.md").write_text(
                f"# Bab {i} — Uji\n\nHujan berhenti. Karim membuka terpal warung. " * 6 + "\n",
                encoding="utf-8")
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)
        self.base = f"http://127.0.0.1:{self.server.port}"

    def tearDown(self):
        pass

    def _hash(self, rel):
        status, data, _ = self.server.get_json("/api/file?path=" + rel)
        self.assertEqual(status, 200, data)
        return data["hash"], data["isi"]

    def _siapkan_draf(self, bab):
        # Pakai konten yang lolos `check` (TEKS_WEB_BERSIH) agar promote mencapai
        # fase tulis, bukan ditolak 422 validasi.
        self.server.kirim("PUT", "/api/file", {
            "path": f"drafts/bab-{bab:02d}.md", "isi": TEKS_WEB_BERSIH, "if_match": ""})

    def test_eksekusi_adalah_rlock(self):
        self.assertIs(type(webui.EKSEKUSI), type(threading.RLock()),
                      "EKSEKUSI harus RLock (reentrancy thread-sama)")

    def test_nested_eksekusi_thread_sama_tidak_deadlock(self):
        # Meniru _write_lock_execution -> snapshot -> _jalankan (minta EKSEKUSI lagi).
        hasil = {}

        def kerja():
            with webui.EKSEKUSI:
                with webui.EKSEKUSI:   # reacquire thread-sama: harus instan (RLock)
                    webui.novel.run(["--dir", str(self.proyek), "context", "1", "--cetak",
                                     "--maks-kata", "200"])
            hasil["ok"] = True

        t = threading.Thread(target=kerja)
        self._hub.jalankan_workers([t])
        deadline = time.monotonic() + 20
        t.join(timeout=max(0.0, deadline - time.monotonic()))
        self.assertFalse(t.is_alive(), "RLock reentrancy menggantung")
        self.assertTrue(hasil.get("ok"))

    def test_promote_dan_restore_ambil_eksekusi_sebelum_projlock(self):
        # Bukti statis: kunci nilai kode sumber (tidak mudah diuji dinamis).
        src = (AKAR / "webui.py").read_text(encoding="utf-8")
        self.assertIn("def _write_lock_execution", src)
        self.assertIn("with EKSEKUSI:\n        with _write_lock(akar):", src)
        # promote, restore, dan publish memakai helper gabungan.
        self.assertEqual(src.count("with _write_lock_execution(self.akar):"), 3)

    def _jalankan_campuran(self):
        hasil = {"ok": 0, "err": []}
        lock_hasil = threading.Lock()

        def catat(nama, st):
            with lock_hasil:
                if st in (200, 409, 422):   # sukses atau konflik-IfMatch (bukan 503/timeout)
                    hasil["ok"] += 1
                else:
                    hasil["err"].append((nama, st))

        def promote(i):
            try:
                bab = (i % 3) + 1
                self._siapkan_draf(bab)
                h, _ = self._hash(f"chapters/bab-{bab:02d}.md")
                st, _ = self.server.kirim("POST", "/api/promote", {"bab": bab, "if_match": h})
                catat("promote", st)
            except Exception as e:  # noqa: BLE001
                with lock_hasil:
                    hasil["err"].append(("promote", type(e).__name__))

        def context():
            try:
                st, _ = self.server.kirim("GET", "/api/context?bab=1&maks_kata=300")
                catat("context", st)
            except Exception as e:  # noqa: BLE001
                with lock_hasil:
                    hasil["err"].append(("context", type(e).__name__))

        def check():
            try:
                st, _ = self.server.kirim("GET", "/api/check")
                catat("check", st)
            except Exception as e:  # noqa: BLE001
                with lock_hasil:
                    hasil["err"].append(("check", type(e).__name__))

        def put(i):
            try:
                st, _ = self.server.kirim("PUT", "/api/file", {
                    "path": f"scenes/s{i}.md", "isi": "x\n", "if_match": ""})
                catat("put", st)
            except Exception as e:  # noqa: BLE001
                with lock_hasil:
                    hasil["err"].append(("put", type(e).__name__))

        ths = ([threading.Thread(target=promote, args=(i,)) for i in range(4)]
               + [threading.Thread(target=context) for _ in range(4)]
               + [threading.Thread(target=check) for _ in range(4)]
               + [threading.Thread(target=put, args=(i,)) for i in range(4)])
        self._hub.jalankan_workers(ths)
        deadline = time.monotonic() + 90
        for t in ths:
            t.join(timeout=max(0.0, deadline - time.monotonic()))
        return ths, hasil

    def test_konkuren_promote_context_check_put_tanpa_timeout(self):
        ths, hasil = self._jalankan_campuran()
        alive = [t for t in ths if t.is_alive()]
        self.assertEqual(alive, [], "ada thread menggantung (kemungkinan deadlock)")
        self.assertEqual(hasil["err"], [], f"ada kegagalan/timeout: {hasil['err']}")
        self.assertEqual(hasil["ok"], len(ths))
        # Snapshot dibuat (promote) & direktori revisions konsisten.
        self.assertTrue((self.proyek / "revisions").exists())

    def test_promote_restore_konkuren_isi_dan_history_konsisten(self):
        # Siapkan draf, promote sekali agar ada history/chapters, lalu stress
        # promote+restore pada bab yang sama; akhir harus isi valid (bukan korup).
        self._siapkan_draf(1)
        h, _ = self._hash("chapters/bab-01.md")
        st, _ = self.server.kirim("POST", "/api/promote", {"bab": 1, "if_match": h})
        self.assertEqual(st, 200)
        _, hist, _ = self.server.get_json("/api/history?path=chapters/bab-01.md")
        versi = hist["versi"][0]["versi"] if hist["versi"] else None

        def promote():
            self._siapkan_draf(1)
            hh, _ = self._hash("chapters/bab-01.md")
            self.server.kirim("POST", "/api/promote", {"bab": 1, "if_match": hh})

        def restore():
            if not versi:
                return
            hh, _ = self._hash("chapters/bab-01.md")
            self.server.kirim("POST", "/api/history/restore",
                              {"path": "chapters/bab-01.md", "versi": versi, "if_match": hh})

        ths = [threading.Thread(target=promote) for _ in range(3)] + \
              [threading.Thread(target=restore) for _ in range(3)]
        self._hub.jalankan_workers(ths)
        deadline = time.monotonic() + 90
        for t in ths:
            t.join(timeout=max(0.0, deadline - time.monotonic()))
        self.assertEqual([t for t in ths if t.is_alive()], [])
        st, data, _ = self.server.get_json("/api/file?path=chapters/bab-01.md")
        self.assertEqual(st, 200)
        self.assertIn("# Bab 1", data["isi"])           # isi utuh, bukan terpotong/korup
        _, h_akhir, _ = webui.publishing.read_file(self.proyek / "chapters" / "bab-01.md")
        self.assertEqual(h_akhir, data["hash"])          # hash konsisten dgn isi
        # history tetap dapat dibaca
        st2, hist2, _ = self.server.get_json("/api/history?path=chapters/bab-01.md")
        self.assertEqual(st2, 200)
        self.assertIsInstance(hist2["versi"], list)


class OriginStrictnessTest(unittest.TestCase):
    """T5-3: Origin harus murni scheme://host:port — tanpa path/query/fragment."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-origstrict-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "OS", "--author", "A"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Awal\n\nKalimat asli tidak boleh berubah.\n", encoding="utf-8")
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)
        self.base = f"http://127.0.0.1:{self.server.port}"

    def tearDown(self):
        pass

    def _hash_isi(self):
        status, data, _ = self.server.get_json("/api/file?path=chapters/bab-01.md")
        self.assertEqual(status, 200, data)
        return data["hash"], data["isi"]

    def _put(self, origin):
        h, isi = self._hash_isi()
        return self.server.kirim("PUT", "/api/file",
                                 {"path": "chapters/bab-01.md", "isi": isi + "\nX\n", "if_match": h},
                                 asal=origin), isi

    def test_path_query_fragment_ditolak_dan_tak_ubah_berkas(self):
        for origin in (f"{self.base}/extra", f"{self.base}/a/b", f"{self.base}?x=1",
                       f"{self.base}#frag", f"{self.base}/x?y=1#z"):
            (status, data), isi_sebelum = self._put(origin)
            self.assertEqual(status, 403, (origin, data))
            self.assertEqual(data["error"]["kode"], "asal_ditolak")
            _, isi_sesudah = self._hash_isi()
            self.assertEqual(isi_sesudah, isi_sebelum, f"berkas berubah utk Origin {origin}")

    def test_same_origin_variasi_diterima(self):
        for origin in (self.base, f"{self.base}/"):
            h, isi = self._hash_isi()
            status, data = self.server.kirim("PUT", "/api/file",
                                             {"path": "chapters/bab-01.md",
                                              "isi": isi + "\nok\n", "if_match": h}, asal=origin)
            self.assertEqual(status, 200, (origin, data))

    def test_tanpa_origin_tetap_diterima(self):
        h, isi = self._hash_isi()
        status, data = self.server.kirim("PUT", "/api/file",
                                         {"path": "chapters/bab-01.md", "isi": isi + "\nnonbrowser\n",
                                          "if_match": h}, asal=None)
        self.assertEqual(status, 200, data)

    def test_malformed_masih_ditolak(self):
        for origin in ("null", "http://", f"ftp://127.0.0.1:{self.server.port}",
                       f"http://user:pw@127.0.0.1:{self.server.port}",
                       "http://127.0.0.1:notaport", "http://127.0.0.1:99999"):
            (status, _), _ = self._put(origin)
            self.assertEqual(status, 403, origin)


class ParserAdeganTest(unittest.TestCase):
    """scene parser: kartu adegan dari scenes/bab-NN.md ke bootstrap dan bab."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-adegan-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        self.assertEqual(novel.run(["init", str(self.proyek), "--title", "S",
                                    "--author", "A"])[0], 0)
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Hujan\n\nArum menutup warung.\n", encoding="utf-8")
        (self.proyek / "scenes" / "bab-01.md").write_text(
            "# Rencana Adegan — Bab 1 — Hujan\n\n"
            "Status: rencana\n\n"
            "## Adegan 1\n\n"
            "- POV: Arum\n"
            "- Lokasi dan waktu: Warung, pagi\n"
            "- Keinginan: Menjual semua ayam\n"
            "- Konflik: Pelanggan menawar terlalu rendah\n"
            "- Hasil (ya, tapi / tidak, dan): Tukar: dapat uang, utang bertambah\n"
            "- Target kata: sekitar 1.200 kata\n"
            "- Hook ke adegan berikut: Seorang perempuan datang.\n\n"
            "Catatan: jaga keheningan pagi.\n\n"
            "## Adegan 2\n\n"
            "- POV:\n"
            "## Adegan 3\n\n"
            "- POV: Arum\n- Konflik: Pasar tutup\n",
            encoding="utf-8")
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def tearDown(self):
        pass

    def test_parser_mengisi_medan(self):
        teks = (self.proyek / "scenes" / "bab-01.md").read_text(encoding="utf-8")
        hasil = webui.parse_scene_cards(teks, 1)
        self.assertTrue(hasil["ada"])
        self.assertEqual(hasil["judul"], "Hujan")
        self.assertEqual(hasil["status"], "rencana")
        self.assertEqual([s["number"] for s in hasil["scenes"]], [1, 2, 3])
        satu = hasil["scenes"][0]
        self.assertEqual(satu["pov"], "Arum")
        self.assertEqual(satu["goal"], "Menjual semua ayam")
        self.assertEqual(satu["conflict"], "Pelanggan menawar terlalu rendah")
        self.assertTrue(satu["outcome"].startswith("Tukar:"))
        self.assertEqual(satu["target_words"], 1200)
        self.assertEqual(satu["hook"], "Seorang perempuan datang.")
        self.assertEqual(satu["notes"], "jaga keheningan pagi.")
        # Kartu kosong tetap ada supaya baris pohon tidak hilang.
        self.assertEqual(hasil["scenes"][1]["pov"], "")
        self.assertEqual(hasil["scenes"][1]["title"], "Adegan 2")

    def test_parser_tanpa_berkas(self):
        hasil = webui.parse_scene_cards("", 2)
        self.assertFalse(hasil["ada"])
        self.assertEqual(hasil["scenes"], [])

    def test_bootstrap_memuat_adegan(self):
        status, data, _ = self.server.get_json("/api/bootstrap")
        self.assertEqual(status, 200, data)
        bab = [c for c in data["chapters"] if c["id"] == "bab-01"][0]
        self.assertEqual(len(bab["scenes"]), 3)
        self.assertEqual(bab["scenes"][0]["pov"], "Arum")
        self.assertIn("akar", data)

    def test_bab_detail_memuat_adegan(self):
        status, data, _ = self.server.get_json("/api/chapters/bab-01")
        self.assertEqual(status, 200, data)
        self.assertEqual(len(data["scenes"]), 3)
        self.assertIn("Arum menutup warung", data["isi"])

    def test_html_pohon_dan_kartu_adegan(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        for tanda in ("scene-beat-card", "binder-toggle", "scene-item",
                      "renderBeatCard", "selectScene", "beat-fold"):
            self.assertIn(tanda, html)
        self.assertNotIn("chapters/bab-", html.split("function renderBeatCard")[1][:2000])


class KontinuitasAITest(unittest.TestCase):
    """Pemeriksa kontinuitas: estimasi tanpa API, lalu audit terstruktur."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-kontinuitas-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        self.assertEqual(novel.run(["init", str(self.proyek), "--title", "K",
                                    "--author", "A"])[0], 0)
        self.isi = ("# Bab 1 — Hujan\n\nArum membeli cabai di Pasar Sari. "
                    "Hujan turun tipis sepanjang pagi.\n")
        (self.proyek / "chapters" / "bab-01.md").write_text(self.isi, encoding="utf-8")
        (self.proyek / "bible" / "plot-threads.md").write_text(
            "# Plot Threads\n\n| Benang | Dibuka | Harus ditutup | Status |\n"
            "| --- | --- | --- | --- |\n"
            "| Hutang ibu | Bab 1 | Bab 5 | terbuka |\n"
            "| Bayangan | Bab 1 | Bab 2 | Tertutup — dialihkan |\n",
            encoding="utf-8")
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)
        self._env = {k: _ENV.get(k) for k in ("LLM_API_KEY", "LLM_BASE_URL",
                                              "LLM_MODEL", "LLM_THINKING",
                                              "NOVEL_CONFIG_DIR")}
        for k in self._env:
            _ENV.pop(k, None)
        # Jangan pernah menyentuh env pengguna asli: kredensial server asli
        # akan dipakai dan panggilan sungguhan bisa membebani biaya.
        _ENV["NOVEL_CONFIG_DIR"] = str(self.tmp / "cfg")

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                _ENV.pop(k, None)
            else:
                _ENV[k] = v

    def test_estimasi_tanpa_panggilan_api(self):
        asli = urllib.request.urlopen

        def terlarang(req, *a, **kw):
            url = getattr(req, "full_url", str(req))
            if "127.0.0.1" in url or "localhost" in url:
                return asli(req, *a, **kw)
            raise AssertionError("estimasi tidak boleh memanggil jaringan: " + url)

        with mock.patch("urllib.request.urlopen", side_effect=terlarang):
            status, data = self.server.kirim("POST", "/api/continuity/estimate",
                                             {"chapter": "bab-01",
                                              "model": "gpt-4.1-mini"})
        self.assertEqual(status, 200, data)
        self.assertGreater(data["chars"], 0)
        self.assertGreater(data["input_tokens"], 0)
        self.assertGreater(data["output_tokens"], 0)
        self.assertTrue(data["price_known"])
        self.assertEqual(set(data["sections"]),
                         {"naskah", "codex", "timeline", "threads", "summary"})
        harga = webui.writer.harga_model("gpt-4.1-mini")
        harap = (data["input_tokens"] * harga[0] / 1_000_000
                 + data["output_tokens"] * harga[1] / 1_000_000)
        self.assertAlmostEqual(data["price"]["total_usd"], harap)
        self.assertAlmostEqual(data["price"]["total_usd"],
                               data["price"]["input_usd"] + data["price"]["output_usd"])

    def test_estimasi_model_tak_dikenal_harga_null(self):
        status, data = self.server.kirim("POST", "/api/continuity/estimate",
                                         {"chapter": "bab-01",
                                          "model": "model-lokal-xyz"})
        self.assertEqual(status, 200, data)
        self.assertFalse(data["price_known"])
        self.assertIsNone(data["price"])

    def test_estimasi_bab_tidak_ada(self):
        status, data = self.server.kirim("POST", "/api/continuity/estimate",
                                         {"chapter": "bab-09"})
        self.assertEqual(status, 404, data)

    def test_estimasi_bab_kosong(self):
        (self.proyek / "chapters" / "bab-02.md").write_text("", encoding="utf-8")
        status, data = self.server.kirim("POST", "/api/continuity/estimate",
                                         {"chapter": "bab-02"})
        self.assertEqual(status, 400, data)
        self.assertEqual(data["error"]["kode"], "audit_kosong")

    def test_check_tanpa_kunci_ditolak(self):
        status, data = self.server.kirim("POST", "/api/continuity/check",
                                         {"chapter": "bab-01"})
        self.assertEqual(status, 400, data)
        self.assertEqual(data["error"]["kode"], "kunci_llm")

    def test_check_memanggil_penyedia_dan_menstrukturkan(self):
        class MockAudit(BaseHTTPRequestHandler):
            terakhir = {}

            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n) or b"{}")
                MockAudit.terakhir = data
                isi = "\n".join(m.get("content", "") for m in data.get("messages", []))
                if "Status campuran" not in isi:
                    jawaban = "Konteks tidak lengkap."
                else:
                    jawaban = json.dumps({"findings": [
                        {"category": "plot", "severity": "high",
                         "quote": "Hujan turun tipis sepanjang pagi.",
                         "issue": "Benang 'Bayangan' dialihkan ke bab ini.",
                         "reference": "bible/plot-threads.md"},
                        {"category": "detail", "severity": "low",
                         "quote": "Kalimat yang tidak ada.",
                         "issue": "Kutipan karangan.", "reference": ""}]})
                b = json.dumps({"choices": [{"message": {
                    "role": "assistant", "content": jawaban}}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

        srv = HTTPServer(("127.0.0.1", 0), MockAudit)
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.addCleanup(thread.join, 5)
        _ENV["LLM_API_KEY"] = "sk-uji-123456789"
        _ENV["LLM_BASE_URL"] = "http://127.0.0.1:%d/v1" % srv.server_address[1]
        _ENV["LLM_MODEL"] = "gpt-4.1"
        status, data = self.server.kirim("POST", "/api/continuity/check",
                                         {"chapter": "bab-01",
                                          "model": "gpt-4.1-mini"})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["model"], "gpt-4.1-mini")
        self.assertEqual(MockAudit.terakhir["model"], "gpt-4.1-mini")
        self.assertEqual(MockAudit.terakhir["temperature"], 0.2)
        temuan = data["findings"]
        self.assertEqual(len(temuan), 2)
        self.assertEqual(temuan[0]["kind"], "plot")
        self.assertEqual(temuan[0]["severity"], "error")
        self.assertIn("uncertain", temuan[0])
        self.assertFalse(temuan[0]["uncertain"])
        self.assertTrue(temuan[0]["found"])
        self.assertFalse(temuan[1]["found"])
        # Shared engine (`writer.parse_temuan`): verified quote carries its line.
        self.assertEqual(temuan[0]["line"], 3)
        self.assertEqual(temuan[0]["evidence"], "Hujan turun tipis sepanjang pagi.")
        self.assertIsNone(temuan[1]["line"])
        self.assertEqual(temuan[1]["evidence"], "Kutipan karangan.")
        self.assertTrue(temuan[1]["uncertain"])
        self.assertEqual(temuan[1]["severity"], "info")

    def test_html_kontinuitas_ada(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        for tanda in ("continuity-block", "continuity-estimate", "continuity-run",
                      "finding-jump", "finding-ignore", "jumpToQuote",
                      "renderFindings"):
            self.assertIn(tanda, html)
        self.assertIn("/api/continuity/estimate", html)
        self.assertIn("/api/continuity/check", html)
        self.assertIn("ncw.continuity.ignored", html)


class RetrieveWebTest(unittest.TestCase):
    """GET /api/retrieve: paket konteks relevansi lewat HTTP."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-rcweb-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "C",
                          "--author", "A"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Uji\n\nArum menutup warung.\n", encoding="utf-8")
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def test_konteks_terlacak_lewat_http(self):
        status, data, _ = self.server.get_json("/api/retrieve?chapter=1")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["schema"], "novel-co-writer/context@1")
        self.assertTrue(any(s["source"] == "chapters/bab-01.md"
                            for s in data["sections"]))

    def test_chapter_tidak_valid(self):
        status, data, _ = self.server.get_json("/api/retrieve?chapter=x")
        self.assertEqual(status, 400, data)


class EmotionWebTest(unittest.TestCase):
    """GET /api/emotion: peta busur emosi lewat HTTP."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-emoweb-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "E",
                          "--author", "A"])[0] == 0
        (self.proyek / "bible" / "emotional-arc.md").write_text(
            "# Busur Emosi\n\n| Bab | Tokoh | Emosi | Tingkat | Peristiwa |\n"
            "|---|---|---|---|---|\n| 1 | Arum | cemas | rendah | membuka warung |\n",
            encoding="utf-8")
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Uji\n\nArum membuka warung.\n", encoding="utf-8")
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def test_peta_emosi_lewat_http(self):
        status, data, _ = self.server.get_json("/api/emotion")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["schema"], "novel-co-writer/emotion@1")
        self.assertEqual(data["characters"]["Arum"][0]["emotion"], "cemas")


class VoiceWebTest(unittest.TestCase):
    """GET /api/voice: profil suara dan drift lewat HTTP."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-voiceweb-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "V",
                          "--author", "A"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Uji\n\nArum membuka warung pagi-pagi.\n", encoding="utf-8")
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def test_voice_tanpa_profil_dan_dengan_profil(self):
        status, data, _ = self.server.get_json("/api/voice")
        self.assertEqual(status, 200, data)
        self.assertIsNone(data["profile"])
        profile = {"schema": "novel-co-writer/voice@1", "words": 500,
                   "uncertain": False, "avg_sentence": 12.0, "sd_sentence": 4.0,
                   "dialogue_share": 5.0, "pov": "third",
                   "first_person_per_1000": 0.0, "third_person_per_1000": 40.0,
                   "em_dash_per_1000": 0.0, "top_words": ["arum", "warung"],
                   "allowed": {}, "samples": []}
        (self.proyek / "bible" / "voice-profile.json").write_text(
            json.dumps(profile), encoding="utf-8")
        status, data, _ = self.server.get_json("/api/voice?chapter=bab-01")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["chapters"][0]["chapter"], "bab-01")
        self.assertIn("findings", data["chapters"][0])


class TimelineWebTest(unittest.TestCase):
    """GET /api/timeline: pemeriksaan timeline deterministik lewat HTTP."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-tlweb-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "T",
                          "--author", "A"])[0] == 0
        (self.proyek / "bible" / "timeline.md").write_text(
            "# Timeline\n\n- Bab 1 — Senin pagi.\n", encoding="utf-8")
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Uji\n\nRabu malam Arum pulang.\n", encoding="utf-8")
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def test_kontradiksi_timeline_lewat_http(self):
        status, data, _ = self.server.get_json("/api/timeline?chapter=bab-01")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["schema"], "novel-co-writer/timeline@1")
        self.assertTrue(any(f["kind"] == "timeline-date" for f in data["findings"]))


class SceneWebTest(unittest.TestCase):
    """GET /api/scene: kandidat efektivitas adegan lewat HTTP."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-sceneweb-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "S",
                          "--author", "A"])[0] == 0
        (self.proyek / "scenes").mkdir(exist_ok=True)
        (self.proyek / "scenes" / "bab-01.md").write_text(
            "# Rencana Adegan — Bab 1 — Hujan\n\n## Adegan 1\n\n- POV: Arum\n",
            encoding="utf-8")
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def test_kandidat_adegan_lewat_http(self):
        status, data, _ = self.server.get_json("/api/scene?chapter=bab-01")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["schema"], "novel-co-writer/scene@1")
        self.assertTrue(any(f["kind"] == "scene-goal-missing"
                            for f in data["findings"]))


class DialogueWebTest(unittest.TestCase):
    """GET /api/dialogue: kandidat dialog per bab lewat HTTP."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-dlgweb-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "D",
                          "--author", "A"])[0] == 0
        (self.proyek / "chapters" / "bab-01.md").write_text(
            '# Bab 1 — Uji\n\n"Seperti yang sudah kamu tahu, warung ini warisan '
            'kakek kita, dan seperti yang kita sepakati kemarin kita buka tiap hari," '
            'kata Arum.\n', encoding="utf-8")
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def test_kandidat_dialog_lewat_http(self):
        status, data, _ = self.server.get_json("/api/dialogue?chapter=bab-01")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["schema"], "novel-co-writer/dialogue@1")
        self.assertTrue(any(f["kind"] == "dialogue-exposition"
                            for f in data["findings"]))
        self.assertTrue(data["findings"][0]["subjective"])


class StoryWebTest(unittest.TestCase):
    """GET /api/story: indeks cerita yang sama dengan `novel story`."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-storyweb-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "S",
                          "--author", "A"])[0] == 0
        cfg = _fixtures.baca_full(self.proyek)
        cfg["codex"] = [{"id": "a", "name": "Arum", "type": "character",
                         "aliases": ["Ru"]}]
        _fixtures.tulis_full(self.proyek, cfg)
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def test_indeks_cerita(self):
        status, data, _ = self.server.get_json("/api/story")
        self.assertEqual(status, 200, data)
        self.assertEqual([e["id"] for e in data["entities"]], ["character:arum"])
        self.assertIn("timeline", data)
        self.assertIn("threads", data)
        self.assertIn("scenes", data)


class OnboardingWebTest(unittest.TestCase):
    """Start page: /api/onboarding, langkah, lewati, dan penanda HTML."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-startweb-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        assert novel.run(["init", str(self.proyek), "--title", "U",
                          "--author", "A"])[0] == 0
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def _state(self):
        data = json.loads((self.proyek / ".ncw" / "project.json")
                          .read_text(encoding="utf-8"))
        return data.get("onboarding") or {}

    def test_status_awal_dan_kemajuan(self):
        status, data, _ = self.server.get_json("/api/onboarding")
        self.assertEqual(status, 200, data)
        self.assertTrue(data["eligible"])
        self.assertEqual(data["step"], "basics")
        status, data = self.server.kirim("POST", "/api/onboarding",
                                         {"genre": "misteri",
                                          "premise": "Surat hilang."})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["step"], "character")
        self.assertEqual(self._state()["step"], "character")
        proyek = json.loads((self.proyek / ".ncw" / "project.json")
                            .read_text(encoding="utf-8"))
        self.assertEqual(proyek["genre"], "misteri")

    def test_lewati_onboarding(self):
        status, data = self.server.kirim("POST", "/api/onboarding", {"skip": True})
        self.assertEqual(status, 200, data)
        self.assertTrue(data["done"])
        self.assertTrue(data["skipped"])
        self.assertFalse(data["eligible"])

    def test_jawaban_tidak_valid(self):
        status, data = self.server.kirim("POST", "/api/onboarding",
                                         {"target_words": "bukan-angka"})
        self.assertEqual(status, 400, data)
        self.assertEqual(data["error"]["kode"], "onboarding_tidak_valid")
        self.assertEqual(self._state()["step"], "basics")

    def test_proyek_lama_tidak_ditawari(self):
        jalur = self.proyek / ".ncw" / "project.json"
        data = json.loads(jalur.read_text(encoding="utf-8"))
        data.pop("onboarding", None)
        jalur.write_text(json.dumps(data), encoding="utf-8")
        status, state, _ = self.server.get_json("/api/onboarding")
        self.assertEqual(status, 200)
        self.assertFalse(state["eligible"])
        status, _ = self.server.kirim("POST", "/api/onboarding",
                                      {"character_name": "Arum"})
        self.assertEqual(status, 200)
        self.assertEqual([p.name for p in (self.proyek / "bible" / "characters").iterdir()],
                         ["_template.md"])
        self.assertNotIn("onboarding", json.loads(jalur.read_text(encoding="utf-8")))

    def test_html_start_page_ada(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        for tanda in ("start-page", "start-next", "start-skip", "start-fields",
                      "renderStart", "loadOnboarding", "/api/onboarding",
                      "ui.start.title"):
            self.assertIn(tanda, html)


class CatatanRevisiTest(unittest.TestCase):
    """Catatan revisi (komentar HTML) dan kata tongkat Kelompok D1."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-catatan-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        self.assertEqual(novel.run(["init", str(self.proyek), "--title", "C",
                                    "--author", "A"])[0], 0)
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1 — Hujan\n\n"
            "Pagi itu hujan turun. <!-- periksa ritme -->\n\n"
            "Arum menutup warung.\n\n"
            "<!-- catatan\nmultibaris -->\n",
            encoding="utf-8")
        (self.proyek / "chapters" / "bab-02.md").write_text(
            "# Bab 2 — Dapur\n\n"
            "<!-- ingat cabai -->\n",
            encoding="utf-8")
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def test_api_notes_urut_dan_lengkap(self):
        status, data, _ = self.server.get_json("/api/notes")
        self.assertEqual(status, 200, data)
        catatan = data["notes"]
        self.assertEqual(len(catatan), 3)
        pertama = catatan[0]
        self.assertEqual(pertama["chapter_id"], "bab-01")
        self.assertEqual(pertama["chapter_title"], "Bab 1 — Hujan")
        self.assertEqual(pertama["line"], 3)
        self.assertEqual(pertama["raw_match"], "<!-- periksa ritme -->")
        self.assertEqual(pertama["text"], "periksa ritme")
        self.assertEqual(catatan[1]["line"], 7)
        self.assertEqual(catatan[1]["text"], "catatan\nmultibaris")
        self.assertEqual(catatan[2]["chapter_id"], "bab-02")

    def test_api_notes_tanpa_komentar(self):
        (self.proyek / "chapters" / "bab-01.md").write_text(
            "# Bab 1\n\nTanpa catatan.\n", encoding="utf-8")
        (self.proyek / "chapters" / "bab-02.md").write_text(
            "# Bab 2\n\nJuga tanpa catatan.\n", encoding="utf-8")
        status, data, _ = self.server.get_json("/api/notes")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["notes"], [])

    def test_komentar_kosong_diabaikan(self):
        (self.proyek / "chapters" / "bab-02.md").write_text(
            "# Bab 2\n\n<!--   -->\n", encoding="utf-8")
        status, data, _ = self.server.get_json("/api/notes")
        self.assertEqual(status, 200, data)
        self.assertEqual([n["chapter_id"] for n in data["notes"]],
                         ["bab-01", "bab-01"])

    def test_crutch_words_disimpan_dinormalkan(self):
        status, data = self.server.kirim("PUT", "/api/codex", {
            "crutch_words": [" sangat ", "Sangat", "", "kata panjang", 5],
        })
        self.assertEqual(status, 200, data)
        self.assertEqual(data["crutch_words"], ["sangat", "kata panjang"])
        simpan = _fixtures.baca_project(self.proyek)
        self.assertEqual(simpan["crutch_words"], ["sangat", "kata panjang"])
        status, boot, _ = self.server.get_json("/api/bootstrap")
        self.assertEqual(status, 200, boot)
        self.assertEqual(boot["crutch_words"], ["sangat", "kata panjang"])

    def test_crutch_words_bawaan_kosong(self):
        status, boot, _ = self.server.get_json("/api/bootstrap")
        self.assertEqual(status, 200, boot)
        self.assertEqual(boot["crutch_words"], [])

    def test_crutch_words_bukan_daftar_ditolak(self):
        status, data = self.server.kirim("PUT", "/api/codex",
                                         {"crutch_words": "hujan"})
        self.assertEqual(status, 400, data)
        self.assertEqual(data["error"]["kode"], "crutch_tidak_valid")
        simpan = _fixtures.baca_project(self.proyek)
        self.assertNotIn("crutch_words", simpan)

    def test_html_ergonomi_d1_ada(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        for tanda in ("toggle-typewriter", "notes-list", "toggle-diction-check",
                      "note-item", "crutch-input", "crutch-add",
                      "centerCaret", "dictionRanges", "loadNotes"):
            self.assertIn(tanda, html)
        self.assertIn("/api/notes", html)
        self.assertIn("diction-echo", html)
        self.assertIn("diction-crutch", html)


class RefactorAmanTest(unittest.TestCase):
    """Refactor lintas bab dan matriks kehadiran (Kelompok D2)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ncw-refactor-"))
        self._hub = _pasang_lifecycle(self, self.tmp)
        self.proyek = self.tmp / "buku"
        self.assertEqual(novel.run(["init", str(self.proyek), "--title", "R",
                                    "--author", "A"])[0], 0)
        isi = {
            "bab-01": "# Bab 1 — Hujan\n\nArum pergi. Arumah tinggal. arum pulang.\n",
            "bab-02": "# Bab 2 — Gang\n\nAr lewat.\n",
            "bab-03": "# Bab 3 — Pasar\n\nArum kembali.\n",
            "bab-04": "# Bab 4 — Sepi\n\nTidak ada tokoh.\n",
            "bab-05": "# Bab 5 — Malam\n\nTidak ada tokoh.\n",
            "bab-06": "# Bab 6 — Subuh\n\nTidak ada tokoh.\n",
            "bab-07": "# Bab 7 — Pagi\n\nTidak ada tokoh.\n",
        }
        for cid, teks in isi.items():
            (self.proyek / "chapters" / (cid + ".md")).write_text(teks,
                                                                  encoding="utf-8")
        (self.proyek / "scenes" / "bab-01.md").write_text(
            "# Rencana Adegan — Bab 1\n\n- POV: Arum\n", encoding="utf-8")
        cfg = _fixtures.baca_full(self.proyek)
        cfg["codex"] = [
            {"name": "Arum", "type": "character",
             "summary": "Arum tokoh utama.", "aliases": ["Ar"]},
            {"name": "Sari", "type": "character",
             "summary": "Sari tokoh kedua.", "aliases": []},
        ]
        _fixtures.tulis_full(self.proyek, cfg)
        self.server = ServerUji(self.proyek)
        self._hub.tambah_server(self.server)

    def _berkas(self):
        jalur = []
        for pola in ("chapters/*.md", "scenes/*.md"):
            jalur.extend(sorted(self.proyek.glob(pola)))
        jalur.append(_fixtures.path_codex(self.proyek))
        return {p.relative_to(self.proyek).as_posix(): p.read_bytes()
                for p in jalur}

    def test_preview_tidak_mengubah_berkas(self):
        sebelum = self._berkas()
        status, data = self.server.kirim("POST", "/api/refactor/preview", {
            "old_name": "Arum", "new_name": "Sari",
            "case_sensitive": False, "include_scenes": True,
            "include_codex": True,
        })
        self.assertEqual(status, 200, data)
        self.assertEqual(data["total"], 6)
        jalur = {f["path"] for f in data["files"]}
        self.assertEqual(jalur, {"chapters/bab-01.md", "chapters/bab-03.md",
                                 "scenes/bab-01.md", ".ncw/codex.json"})
        bab1 = [f for f in data["files"] if f["path"] == "chapters/bab-01.md"][0]
        self.assertEqual(bab1["count"], 2)
        self.assertEqual(bab1["lines"][0]["line"], 3)
        self.assertIn("Arumah", bab1["lines"][0]["text"])
        self.assertEqual(sebelum, self._berkas())

    def test_preview_case_sensitive(self):
        status, data = self.server.kirim("POST", "/api/refactor/preview", {
            "old_name": "Arum", "new_name": "Sari", "case_sensitive": True,
        })
        self.assertEqual(status, 200, data)
        self.assertEqual(data["total"], 5)
        bab1 = [f for f in data["files"] if f["path"] == "chapters/bab-01.md"][0]
        self.assertEqual(bab1["count"], 1)

    def test_preview_cakupan_scenes_codex(self):
        status, data = self.server.kirim("POST", "/api/refactor/preview", {
            "old_name": "Arum", "new_name": "Sari",
            "include_scenes": False, "include_codex": False,
        })
        self.assertEqual(status, 200, data)
        self.assertEqual({f["path"] for f in data["files"]},
                         {"chapters/bab-01.md", "chapters/bab-03.md"})
        self.assertEqual(data["total"], 3)

    def test_apply_membuat_cadangan_lalu_mengganti(self):
        sebelum = self._berkas()
        status, data = self.server.kirim("POST", "/api/refactor/apply", {
            "old_name": "Arum", "new_name": "Sari",
            "case_sensitive": False, "include_scenes": True,
            "include_codex": True,
        })
        self.assertEqual(status, 200, data)
        self.assertEqual(data["total"], 6)
        self.assertTrue(data["backup_dir"].startswith(".ncw/history/refactor/"))
        self.assertEqual(len(data["backups"]), 4)
        for rel in data["backups"]:
            cadangan = self.proyek / rel
            self.assertTrue(cadangan.is_file(), rel)
            asal = rel.split("refactor/", 1)[1].split("/", 1)[1]
            self.assertEqual(cadangan.read_bytes(), sebelum[asal])
        self.assertEqual(
            (self.proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8"),
            "# Bab 1 — Hujan\n\nSari pergi. Arumah tinggal. Sari pulang.\n")
        self.assertEqual(
            (self.proyek / "chapters" / "bab-03.md").read_text(encoding="utf-8"),
            "# Bab 3 — Pasar\n\nSari kembali.\n")
        self.assertIn("POV: Sari",
                      (self.proyek / "scenes" / "bab-01.md").read_text(encoding="utf-8"))
        cfg = _fixtures.baca_codex(self.proyek)
        self.assertEqual(cfg[0]["name"], "Sari")
        self.assertEqual(cfg[0]["summary"], "Sari tokoh utama.")
        self.assertEqual(cfg[0]["aliases"], ["Ar"])

    def test_apply_kosong_ditolak_tanpa_cadangan(self):
        status, data = self.server.kirim("POST", "/api/refactor/apply", {
            "old_name": "TidakAda", "new_name": "Siapa",
        })
        self.assertEqual(status, 400, data)
        self.assertEqual(data["error"]["kode"], "refactor_kosong")
        self.assertFalse((self.proyek / ".ncw" / "history" / "refactor").exists())

    def test_apply_payload_tidak_valid(self):
        status, data = self.server.kirim("POST", "/api/refactor/apply", {
            "old_name": "Arum", "new_name": "",
        })
        self.assertEqual(status, 400, data)
        self.assertEqual(data["error"]["kode"], "refactor_tidak_valid")
        status, data = self.server.kirim("POST", "/api/refactor/apply", {
            "old_name": "Arum", "new_name": "Arum",
        })
        self.assertEqual(status, 400, data)
        self.assertEqual(data["error"]["kode"], "refactor_sama")

    def test_presence_frekuensi_dan_max_gap(self):
        status, data, _ = self.server.get_json("/api/analytics/presence")
        self.assertEqual(status, 200, data)
        self.assertEqual([c["id"] for c in data["chapters"]],
                         ["bab-01", "bab-02", "bab-03", "bab-04",
                          "bab-05", "bab-06", "bab-07"])
        arum = [c for c in data["characters"] if c["name"] == "Arum"][0]
        self.assertEqual(arum["counts"], [2, 1, 1, 0, 0, 0, 0])
        self.assertEqual(arum["total"], 4)
        self.assertEqual(arum["max_gap"], 4)
        sari = [c for c in data["characters"] if c["name"] == "Sari"][0]
        self.assertEqual(sari["counts"], [0, 0, 0, 0, 0, 0, 0])
        self.assertEqual(sari["max_gap"], 7)

    def test_presence_hanya_tokoh_character(self):
        cfg = _fixtures.baca_full(self.proyek)
        cfg["codex"].append({"name": "Pasar Sari", "type": "location",
                             "summary": "Lokasi.", "aliases": []})
        _fixtures.tulis_full(self.proyek, cfg)
        status, data, _ = self.server.get_json("/api/analytics/presence")
        self.assertEqual(status, 200, data)
        self.assertEqual([c["name"] for c in data["characters"]],
                         ["Arum", "Sari"])

    def test_html_refactor_dan_presence_ada(self):
        html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        for tanda in ("refactor-preview-btn", "refactor-apply-btn", "presence-grid",
                      "previewRefactor", "applyRefactor", "renderPresence",
                      "/api/refactor/preview", "/api/refactor/apply",
                      "/api/analytics/presence"):
            self.assertIn(tanda, html)


class TautanCloudTest(unittest.TestCase):
    """M0.7: tautan Early Access di panel Pengaturan, tanpa telemetri.

    Diperiksa dari berkas, bukan dari server: yang perlu dibuktikan adalah bahwa
    tautannya ada, mengarah ke situs, membuka tab baru dengan `noopener`, dan
    punya teks di kedua bahasa. Server tidak menambah apa pun di sini.
    """

    def setUp(self):
        self.html = (AKAR / "webui_assets" / "index.html").read_text(encoding="utf-8")
        self.id = json.loads((AKAR / "data" / "messages" / "id.json").read_text(encoding="utf-8"))
        self.en = json.loads((AKAR / "data" / "messages" / "en.json").read_text(encoding="utf-8"))

    def test_tautan_ada_di_panel_pengaturan(self):
        self.assertIn('id="cloud-block"', self.html)
        self.assertIn('data-testid="cloud-link"', self.html)
        # Panel Pengaturan, bukan panel kerja: tautan ini bukan alat menulis.
        awal_pengaturan = self.html.index('id="assist-group-settings"')
        self.assertGreater(self.html.index('id="cloud-block"'), awal_pengaturan)

    def test_tautan_ke_situs_buka_tab_baru_dengan_noopener(self):
        cocok = re.search(r'<a id="cloud-link"[^>]*>', self.html)
        self.assertIsNotNone(cocok, "anchor tautan cloud tidak ditemukan")
        tag = cocok.group(0)
        self.assertIn('href="https://novelcowriter.com/"', tag)
        self.assertIn('target="_blank"', tag)
        self.assertIn("noopener", tag)
        self.assertIn("noreferrer", tag)

    def test_tidak_ada_pelacakan_di_tautan(self):
        tag = re.search(r'<a id="cloud-link"[^>]*>', self.html).group(0)
        href = re.search(r'href="([^"]*)"', tag).group(1)
        # Diperiksa pada nilai href saja. Memindai seluruh tag pernah menandai
        # `noreferrer` sebagai parameter `ref=`, yang salah.
        self.assertNotIn("?", href, "tautan tidak boleh membawa query string pelacak")
        self.assertEqual(href, "https://novelcowriter.com/")
        for jejak in ("utm_", "gclid", "fbclid"):
            self.assertNotIn(jejak, href)

    def test_teks_ada_di_kedua_bahasa(self):
        for kunci in ("ui.cloud.title", "ui.cloud.body", "ui.cloud.link"):
            self.assertIn(kunci, self.id)
            self.assertIn(kunci, self.en)
            self.assertNotEqual(self.id[kunci].strip(), "")
            self.assertNotEqual(self.en[kunci].strip(), "")
            self.assertNotEqual(self.id[kunci], self.en[kunci],
                                f"{kunci} tidak diterjemahkan")

    def test_isi_tidak_menjanjikan_di_luar_kenyataan(self):
        # Fitur cloud belum bisa dibeli; teks tidak boleh menyiratkan bisa.
        gabungan = (self.id["ui.cloud.body"] + " " + self.id["ui.cloud.link"]).lower()
        for kata in ("berlangganan sekarang", "beli sekarang", "gratis 30 hari", "diskon"):
            self.assertNotIn(kata, gabungan)

    def test_terjemahan_diterapkan_di_antarmuka(self):
        for kunci in ("ui.cloud.title", "ui.cloud.body", "ui.cloud.link"):
            self.assertIn(f"t('{kunci}')", self.html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
