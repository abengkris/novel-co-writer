#!/usr/bin/env python3
"""Deteksi AI opsional lewat Pangram.

Memakai REST API langsung, tanpa dependensi Python tambahan.
Membutuhkan PANGRAM_API_KEY. Setiap panggilan memakai kredit Pangram.
"""

import argparse
import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import publishing

BASE = os.environ.get("PANGRAM_BASE_URL", "https://text.external-api.pangram.com")
HARGA_PER_UNIT = 0.05
DISKON_BULK = 0.20
BATAS_UNIT_BULK = 1000

BAHASA_DIDUKUNG = {
    "en", "ar", "zh", "cs", "nl", "fr", "de", "el", "hi", "hu", "it",
    "ja", "ko", "fa", "pl", "pt", "ro", "ru", "es", "sv", "tr", "uk",
    "ur", "vi",
}


def muat_cfg(project):
    p = Path(project) / "novel.json"
    if not p.exists():
        sys.exit(f"novel.json tidak ditemukan di {Path(project).resolve()}.")
    cfg = publishing.muat_json(p)
    cfg["_akar"] = Path(project).resolve()
    return cfg


_KEY_FILE = None
_PROJECT_DIR = None


def _dari_berkas(path):
    try:
        for baris in Path(path).read_text(encoding="utf-8").splitlines():
            baris = baris.strip()
            if baris.startswith("export "):
                baris = baris[7:].strip()
            if baris.startswith("PANGRAM_API_KEY="):
                nilai = baris.split("=", 1)[1].strip().strip('"').strip("'")
                if nilai:
                    return nilai
    except OSError:
        return None
    return None


def kunci():
    nilai = os.environ.get("PANGRAM_API_KEY", "").strip()
    if nilai:
        return nilai
    kandidat = []
    if _KEY_FILE:
        kandidat.append(Path(_KEY_FILE))
    if _PROJECT_DIR:
        kandidat.append(Path(_PROJECT_DIR) / ".env")
    kandidat += [Path(".env"), Path.home() / ".config" / "novel-co-writer" / "env"]
    for p in kandidat:
        if p.exists():
            nilai = _dari_berkas(p)
            if nilai:
                return nilai
    sys.exit(
        "PANGRAM_API_KEY belum diisi.\n"
        "Buat key di https://www.pangram.com/apikey, lalu pilih satu:\n"
        "  export PANGRAM_API_KEY=...\n"
        "  tulis PANGRAM_API_KEY=... di .env proyek\n"
        "  tulis di ~/.config/novel-co-writer/env (chmod 600)\n"
        "  pakai --key-file /path/ke/berkas"
    )


def panggil(method, path, payload=None, timeout=60):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("x-api-key", kunci())
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        badan = e.read().decode("utf-8", errors="replace")
        pesan = {
            401: "API key salah atau tidak ada",
            402: "kredit API habis",
            403: "model tidak aktif untuk key ini",
            404: "task tidak ditemukan",
            413: "permintaan melebihi batas",
            422: "input atau model tidak valid",
            429: "melebihi batas permintaan",
            503: "model sedang tidak tersedia",
        }.get(e.code, f"HTTP {e.code}")
        sys.exit(f"Pangram: {pesan}\n{badan[:600]}")
    except urllib.error.URLError as e:
        sys.exit(f"Tidak bisa menghubungi Pangram: {e.reason}")


def ambil_teks(args, cfg):
    if args.text:
        return [("teks", args.text)]
    if args.file:
        p = Path(args.file)
        if not p.exists():
            sys.exit(f"Tidak ada {p}")
        return [(p.stem, p.read_text(encoding="utf-8"))]
    if args.chapter:
        p = cfg["_akar"] / cfg["chapters"] / f"bab-{int(args.chapter):02d}.md"
        if not p.exists():
            sys.exit(f"Tidak ada {p}")
        return [(p.stem, p.read_text(encoding="utf-8"))]
    if args.all:
        import glob
        pola = str(cfg["_akar"] / cfg["chapters"] / "bab-*.md")
        berkas = sorted(Path(x) for x in glob.glob(pola))
        if not berkas:
            sys.exit("Tidak ada chapters/bab-*.md")
        return [(p.stem, p.read_text(encoding="utf-8")) for p in berkas]
    sys.exit("Pilih sumber: --text, --file, --chapter N, atau --all.")


def unit_kata(teks):
    return sum(max(1, math.ceil(len(t.split()) / 100)) for t in teks)


def perkiraan(teks, bulk):
    unit = unit_kata(teks)
    harga = unit * HARGA_PER_UNIT * ((1 - DISKON_BULK) if bulk else 1)
    return unit, harga


def task(text, model, dashboard, timeout):
    r = panggil("POST", "/task", {
        "text": text,
        "model": model,
        "public_dashboard_link": dashboard,
    })
    tid = r["task_id"]
    mulai = time.time()
    while True:
        s = panggil("GET", f"/task/{tid}")
        if s.get("stage") in ("STAGE_SUCCESS", "STAGE_FAILED"):
            return s
        if time.time() - mulai > timeout:
            sys.exit(f"Timeout menunggu task {tid}.")
        time.sleep(1)


def bulk(items, model, timeout):
    unit = unit_kata([x["text"] for x in items])
    if unit > BATAS_UNIT_BULK:
        sys.exit(f"Bulk {unit} unit, melebihi batas {BATAS_UNIT_BULK}. Pecah per beberapa bab.")
    r = panggil("POST", "/bulk", {"items": items, "model": model})
    bid = r["bulk_id"]
    mulai = time.time()
    while True:
        s = panggil("GET", f"/bulk/{bid}")
        if s.get("status") in ("succeeded", "failed", "partial"):
            break
        if time.time() - mulai > timeout:
            sys.exit(f"Timeout menunggu bulk {bid}.")
        time.sleep(2)
    return panggil("GET", f"/bulk/{bid}/results?offset=0&limit=1000")


def ringkas(label, hasil, maks_window=3):
    if not hasil or hasil.get("stage") != "STAGE_SUCCESS":
        print(f"{label}: gagal")
        return
    print(
        f"{label}: {hasil.get('prediction_short', '?')} | "
        f"AI {hasil.get('fraction_ai', 0):.0%} | "
        f"assisted {hasil.get('fraction_ai_assisted', 0):.0%} | "
        f"human {hasil.get('fraction_human', 0):.0%}"
    )
    tampil = 0
    for w in hasil.get("windows", []):
        if w.get("label") == "Human Written":
            continue
        if w.get("confidence") != "High":
            continue
        potongan = " ".join(w.get("text", "").split())[:120]
        print(f"   {w.get('label')} ({w.get('ai_assistance_score', 0):.2f}): {potongan}")
        tampil += 1
        if tampil >= maks_window:
            break


def cmd_detect(args):
    global _KEY_FILE, _PROJECT_DIR
    _KEY_FILE = args.key_file
    cfg = muat_cfg(args.dir)
    _PROJECT_DIR = cfg["_akar"]

    if args.balance:
        r = panggil("GET", "/balance")
        print(f"Tersedia : ${r.get('available_balance_usd', '?')}")
        print(f"Pembelian: ${r.get('purchased_balance_usd', '?')}")
        print(f"Langganan: ${r.get('subscription_included_balance_usd', '?')}")
        return 0

    if args.models:
        r = panggil("GET", "/models")
        print("\n".join(r.get("models", [])))
        return 0

    teks = ambil_teks(args, cfg)
    isi = [t for _, t in teks]
    pakai_bulk = len(teks) > 1 and not args.single
    unit, harga = perkiraan(isi, pakai_bulk)

    if args.estimate:
        mode = "bulk" if pakai_bulk else "single"
        print(f"{len(teks)} teks, {sum(len(t.split()) for t in isi)} kata")
        print(f"{unit} unit, perkiraan biaya ${harga:.2f} ({mode})")
        return 0

    if cfg.get("language") and cfg["language"] not in BAHASA_DIDUKUNG:
        print(
            f"Peringatan: bahasa '{cfg['language']}' tidak ada dalam daftar bahasa "
            "yang didukung Pangram. Anggap hasil sebagai sinyal, bukan putusan."
        )

    model = args.model or cfg.get("pangram_model", "pangram-4")
    hasil = {}

    if pakai_bulk:
        items = [{"id": nama, "text": isi_teks} for nama, isi_teks in teks]
        r = bulk(items, model, args.timeout)
        for item in r.get("items", []):
            hasil[item.get("id", str(item.get("index")))] = item.get("result")
        for gagal in r.get("failed_items", []):
            hasil[gagal.get("id", str(gagal.get("index")))] = {"stage": "STAGE_FAILED", "error": gagal.get("error")}
    else:
        for nama, isi_teks in teks:
            hasil[nama] = task(isi_teks, model, args.dashboard_link, args.timeout)

    if args.json:
        print(json.dumps(hasil, indent=2, ensure_ascii=False))
    else:
        for nama, res in hasil.items():
            ringkas(nama, res, args.top)

    out = cfg["_akar"] / args.out
    out.mkdir(parents=True, exist_ok=True)
    path = out / (time.strftime("%Y%m%d-%H%M%S") + ".json")
    path.write_text(json.dumps({"model": model, "results": hasil}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Hasil mentah: {path}")
    return 0


def register(sub):
    p = sub.add_parser(
        "detect",
        help="deteksi AI lewat Pangram",
        description="Mengirim teks ke Pangram dan menampilkan skor AI, AI-assisted, dan human.",
        epilog=(
            "Butuh PANGRAM_API_KEY. Setiap panggilan memakai kredit Pangram.\n"
            "Contoh: novel detect --chapter 1\n"
            "        novel detect --all --estimate\n"
            "        novel detect --all"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--text", help="teks langsung")
    p.add_argument("--file", help="berkas teks")
    p.add_argument("--chapter", type=int, help="nomor bab")
    p.add_argument("--all", action="store_true", help="semua bab lewat Bulk API")
    p.add_argument("--model", help="model Pangram (default: pangram-4)")
    p.add_argument("--key-file", help="berkas berisi PANGRAM_API_KEY=...")
    p.add_argument("--models", action="store_true", help="tampilkan model yang tersedia")
    p.add_argument("--balance", action="store_true", help="tampilkan saldo kredit API")
    p.add_argument("--estimate", action="store_true", help="perkiraan unit dan biaya, tanpa memanggil API")
    p.add_argument("--single", action="store_true", help="paksa satu task per teks")
    p.add_argument("--dashboard-link", action="store_true", help="sertakan tautan dashboard publik")
    p.add_argument("--json", action="store_true", help="cetak hasil mentah ke layar")
    p.add_argument("--top", type=int, default=3, help="jumlah window AI yang ditampilkan (default: 3)")
    p.add_argument("--timeout", type=int, default=300, help="batas tunggu detik (default: 300)")
    p.add_argument("--out", default="output/deteksi", help="folder hasil JSON")
    p.set_defaults(func=cmd_detect)
