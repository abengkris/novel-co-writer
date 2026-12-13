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

import messages
import publishing
import project_paths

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
    """Delegasi ke publishing agar nilai bawaan proyek selalu sama."""
    return publishing.muat_cfg(project)


_KEY_FILE = None
_PROJECT_DIR = None


def _dari_berkas(path):
    return project_paths.read_env_file(path).get("PANGRAM_API_KEY") or None


_HTTP_CODES = (401, 402, 403, 404, 413, 422, 429, 503)


def kunci():
    nilai = os.environ.get("PANGRAM_API_KEY", "").strip()
    if nilai:
        return nilai
    kandidat = []
    if _KEY_FILE:
        kandidat.append(Path(_KEY_FILE))
    if _PROJECT_DIR:
        # `.ncw/secrets.env` menimpa `.env` di akar proyek.
        kandidat.append(project_paths.project_secrets_file(_PROJECT_DIR))
        kandidat.append(Path(_PROJECT_DIR) / ".env")
    kandidat += [Path(".env"), Path.home() / ".config" / "novel-co-writer" / "env"]
    for p in kandidat:
        if p.exists():
            nilai = _dari_berkas(p)
            if nilai:
                return nilai
    sys.exit(messages.t("detect.no_key"))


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
        pesan = messages.t(f"detect.http.{e.code}") if e.code in _HTTP_CODES \
            else messages.t("detect.http_other", kode=e.code)
        sys.exit(messages.t("detect.http_error", pesan=pesan, badan=badan[:600]))
    except urllib.error.URLError as e:
        sys.exit(messages.t("detect.unreachable", galat=e.reason))


def ambil_teks(args, cfg):
    if args.text:
        return [("teks", args.text)]
    if args.file:
        p = Path(args.file)
        if not p.exists():
            sys.exit(messages.t("cli.no_file", path=p))
        return [(p.stem, p.read_text(encoding="utf-8"))]
    if args.chapter:
        p = cfg["_akar"] / cfg["chapters"] / f"bab-{int(args.chapter):02d}.md"
        if not p.exists():
            sys.exit(messages.t("cli.no_file", path=p))
        return [(p.stem, p.read_text(encoding="utf-8"))]
    if args.all:
        berkas = publishing.berkas_bab(cfg)
        if not berkas:
            sys.exit(messages.t("cli.no_chapters"))
        return [(p.stem, p.read_text(encoding="utf-8")) for p in berkas]
    sys.exit(messages.t("detect.no_source"))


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
            sys.exit(messages.t("detect.timeout_task", tid=tid))
        time.sleep(1)


def bulk(items, model, timeout):
    unit = unit_kata([x["text"] for x in items])
    if unit > BATAS_UNIT_BULK:
        sys.exit(messages.t("detect.bulk_limit", unit=unit, batas=BATAS_UNIT_BULK))
    r = panggil("POST", "/bulk", {"items": items, "model": model})
    bid = r["bulk_id"]
    mulai = time.time()
    while True:
        s = panggil("GET", f"/bulk/{bid}")
        if s.get("status") in ("succeeded", "failed", "partial"):
            break
        if time.time() - mulai > timeout:
            sys.exit(messages.t("detect.timeout_bulk", bid=bid))
        time.sleep(2)
    return panggil("GET", f"/bulk/{bid}/results?offset=0&limit=1000")


def ringkas(label, hasil, maks_window=3):
    if not hasil or hasil.get("stage") != "STAGE_SUCCESS":
        print(messages.t("detect.result_failed", label=label))
        return
    print(messages.t(
        "detect.result_line",
        label=label,
        prediksi=hasil.get("prediction_short", "?"),
        ai=hasil.get("fraction_ai") or 0,
        dibantu=hasil.get("fraction_ai_assisted") or 0,
        manusia=hasil.get("fraction_human") or 0,
    ))
    tampil = 0
    for w in hasil.get("windows", []):
        if w.get("label") == "Human Written":
            continue
        if w.get("confidence") != "High":
            continue
        potongan = " ".join(w.get("text", "").split())[:120]
        print(messages.t("detect.result_window", label=w.get("label"),
                         skor=w.get("ai_assistance_score") or 0, potongan=potongan))
        tampil += 1
        if tampil >= maks_window:
            break


def cmd_detect(args):
    global _KEY_FILE, _PROJECT_DIR
    _KEY_FILE = args.key_file
    cfg = muat_cfg(args.dir)
    _PROJECT_DIR = cfg["_akar"]

    if args.estimate:
        teks = ambil_teks(args, cfg)
        isi = [t for _, t in teks]
        pakai_bulk = len(teks) > 1 and not args.single
        unit, harga = perkiraan(isi, pakai_bulk)
        mode = "bulk" if pakai_bulk else "single"
        print(messages.t("detect.estimate_texts", jumlah=len(teks),
                         kata=sum(len(t.split()) for t in isi)))
        print(messages.t("detect.estimate_cost", unit=unit, harga=harga, mode=mode))
        return 0

    if not (args.balance or args.models):
        _peringatan_bahasa(cfg)
        if not getattr(args, "eksperimen", False) and not _konfirmasi_eksperimen():
            print(messages.t("detect.cancelled"))
            return 0

    if args.balance:
        r = panggil("GET", "/balance")
        print(messages.t("detect.balance_available", nilai=r.get("available_balance_usd", "?")))
        print(messages.t("detect.balance_purchased", nilai=r.get("purchased_balance_usd", "?")))
        print(messages.t("detect.balance_subscription",
                         nilai=r.get("subscription_included_balance_usd", "?")))
        return 0

    if args.models:
        r = panggil("GET", "/models")
        print("\n".join(r.get("models", [])))
        return 0

    teks = ambil_teks(args, cfg)
    isi = [t for _, t in teks]
    pakai_bulk = len(teks) > 1 and not args.single
    unit, harga = perkiraan(isi, pakai_bulk)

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
    print(messages.t("detect.raw_results", path=path))
    return 0


def _peringatan_bahasa(cfg):
    bahasa = (cfg.get("language") or "").lower()
    if bahasa in BAHASA_DIDUKUNG:
        return
    nama = bahasa or messages.t("detect.language_unset")
    print(messages.t("detect.warn_unsupported", nama=nama))
    print()


def _konfirmasi_eksperimen():
    """Ask before spending credit; a non-interactive caller needs --eksperimen."""
    print(messages.t("detect.confirm_intro"))
    if not sys.stdin.isatty():
        print(messages.t("detect.confirm_noninteractive"))
        return False
    try:
        jawab = input(messages.t("detect.confirm_prompt")).strip().lower()
    except EOFError:
        return False
    return jawab in ("y", "ya")


def register(sub):
    p = sub.add_parser(
        "detect",
        help=messages.t("help.detect.help"),
        description=(
            messages.t("help.detect.description")),

        epilog=(
            messages.t("help.detect.epilog")
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--text", help=messages.t("help.detect.text"))
    p.add_argument("--file", help=messages.t("help.detect.file"))
    p.add_argument("--chapter", type=int, help=messages.t("help.detect.chapter"))
    p.add_argument("--all", action="store_true", help=messages.t("help.detect.all"))
    p.add_argument("--model", help=messages.t("help.detect.model"))
    p.add_argument("--key-file", help=messages.t("help.detect.key-file"))
    p.add_argument("--models", action="store_true", help=messages.t("help.detect.models"))
    p.add_argument("--balance", action="store_true", help=messages.t("help.detect.balance"))
    p.add_argument("--estimate", action="store_true", help=messages.t("help.detect.estimate"))
    p.add_argument("--single", action="store_true", help=messages.t("help.detect.single"))
    p.add_argument("--dashboard-link", action="store_true", help=messages.t("help.detect.dashboard-link"))
    p.add_argument("--json", action="store_true", help=messages.t("help.detect.json"))
    p.add_argument("--top", type=int, default=3, help=messages.t("help.detect.top"))
    p.add_argument("--timeout", type=int, default=300, help=messages.t("help.detect.timeout"))
    p.add_argument("--out", default="output/deteksi", help=messages.t("help.detect.out"))
    p.add_argument("--eksperimen", action="store_true",
                   help=messages.t("help.detect.eksperimen"))
    p.set_defaults(func=cmd_detect)
