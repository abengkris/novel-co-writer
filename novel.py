#!/usr/bin/env python3
"""Novel Co-Writer: satu alat untuk menulis novel secara konsisten.

Perintah:
    python3 novel.py init <folder> --title "..." --author "..." [--lang id]
    python3 novel.py doctor
    python3 novel.py build
    python3 novel.py check [--ringkas]
    python3 novel.py compare lama.md baru.md [--ketat]
    python3 novel.py kit 6

Semua perintah dijalankan dari akar proyek novel (folder yang berisi .ncw/,
atau novel.json untuk proyek lama).
"""

import argparse
import contextlib
import difflib
import glob
import hashlib
import io
import json
import os
import re
import shutil
import statistics as st
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile
from pathlib import Path

import publishing
import detect
import writer
import messages
import project_paths

AKAR = Path(__file__).resolve().parent
VERSI = "2.37.0"


def _aset(nama):
    kandidat = [
        Path(__file__).resolve().parent / nama,
    ]
    for akar in project_paths.data_share_dirs():
        kandidat.append(akar / nama)
    for k in kandidat:
        if k.exists():
            return k
    return kandidat[0]


TEMPLATE = _aset("templates")
DATA = _aset("data") / "kbbi-wordlist.json"

BAWAAN = publishing.BAWAAN_PROYEK  # satu sumber dengan publishing/detect

DI_LEKAT = [
    "diatas", "didepan", "dirumah", "disini", "disana", "kesini", "kesana",
    "dimeja", "dikamar", "disofa", "dipinggir", "kebelakang", "kesuasana",
    "dipelbagai", "kearah", "disebelah", "dikedua", "disisi", "dikasur",
    "diluar", "didalam", "dilantai", "dijalan", "dipasar", "ditoko",
    "dikantor", "disekolah", "diruang", "dihalaman",
]

EYD_LEKAT = [
    "terimakasih", "kantung", "praktek", "jaman", "resiko", "nafas",
    "sekedar", "sistim", "standart", "tehnik", "telpon", "atlit", "apotik",
    "nasehat", "analisa", "obyek", "subyek", "ijin", "jadual",
]

DIALOG_TAGS = ("Jawab", "Ucap", "Kata", "Tanya", "Sahut", "Bisik", "Teriak",
               "Ujarnya", "Jawabnya", "Tanyanya")

# A capitalised dialogue tag is only wrong after a comma inside the quote:
# `"Pulang," Kata Sari.` A tag after `?`, `!`, `.` or `…` starts a new
# sentence, so its capital is correct (PUEBI). See docs/audit-validasi.md.
CAPITAL_TAG = re.compile(
    r",[ ”]?[”\"]\s+(" + "|".join(DIALOG_TAGS) + r")(?![A-Za-z])"
)


# ---------------------------------------------------------------- utilitas

def baca(path):
    return Path(path).read_text(encoding="utf-8")


def tulis(path, teks):
    # Satu implementasi tulis atomik untuk CLI dan Web UI (lihat publishing.tulis).
    publishing.tulis(path, teks)


def muat(project="."):
    akar = Path(project).resolve()
    jalur = project_paths.resolve_paths(akar)
    # Pemanggil langsung (Web UI, tes) tidak lewat CLI, jadi bahasa proyek
    # dipilih di sini; --lang/NOVEL_LANG tetap menang di messages.use_project.
    messages.use_project(messages.project_language(akar))
    if not jalur.project_file.is_file():
        sys.exit(messages.t("common.no_novel"))
    # `publishing.muat_json` memberi pesan galat yang menyebut berkas dan baris,
    # jadi JSON rusak di `.ncw/project.json` sama jelasnya dengan di novel.json.
    data = publishing.muat_json(jalur.project_file)
    if not isinstance(data, dict):
        sys.exit(messages.t("common.no_novel"))
    if jalur.has_ncw:
        # Mode `.ncw/` memisahkan codex ke berkasnya sendiri.
        codex = publishing.muat_json(jalur.codex_file) if jalur.codex_file.is_file() else []
    else:
        codex = data.pop("codex", None)
    cfg = publishing.gabung(BAWAAN, data)
    # Satukan lagi supaya pemanggil lama tetap melihat `cfg["codex"]` tanpa
    # tahu tata letaknya. Mode lama sudah memuatnya di dalam novel.json.
    if isinstance(codex, list) and codex:
        cfg["codex"] = codex
    cfg["_akar"] = akar
    cfg["_paths"] = jalur
    return cfg


def kata(s):
    return re.findall(r"[a-zA-Z0-9À-ÿ']+", s.lower())


def narasi(teks):
    t = re.sub(r'"[^"]*"', "", teks)
    return re.sub(r"“[^”]*”", "", t)


def dialog(teks):
    return [x.strip() for x in re.findall(r'"([^"]*)"|“([^”]*)”', teks) for x in x if x]


def kalimat(teks):
    return [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+", teks)
        if len(s.split()) > 1
    ]


QUOTE_RE = re.compile(r'"[^"]*"|“[^”]*”|\'[^\']*\'')
SINGLE_QUOTE_RE = re.compile(r"'([^']*)'")


def _is_sentence_start(teks, start):
    """True when the quote opens a sentence, so it is dialogue, not a name."""
    i = start - 1
    while i >= 0 and teks[i] in " \t":
        i -= 1
    return i < 0 or teks[i] in "\n.!?:;"


def split_text(teks):
    """Split chapter text into (body, narration, dialogue).

    Narration is what remains after removing quoted dialogue. Single quotes
    count as dialogue only when they open a sentence and wrap a whole one, as
    in `'Aku pulang,' katanya.` That keeps `'90-an` and `pukul 'kan` out of the
    dialogue list without treating an apostrophe as a quote mark (F1.4).
    """
    t = re.sub(r"^#.*$", "", teks, flags=re.M)
    d = []

    def dialogue(m):
        isi = m.group(0)[1:-1]
        if m.group(0)[0] == "'":
            if not (isi and isi[-1] in ".,!?…—-" and _is_sentence_start(t, m.start())):
                return m.group(0)
        d.append(isi.strip())
        return " "

    n = QUOTE_RE.sub(dialogue, t)
    return t, n, [x for x in d if x]


def berkas_bab(cfg):
    return publishing.berkas_bab(cfg)


def metrik(teks):
    S = kalimat(narasi(teks))
    W = [len(s.split()) for s in S]
    if not W:
        return {"kata": len(teks.split()), "kalimat": 0}
    return {
        "kata": len(teks.split()),
        "kalimat": len(S),
        "rata": st.mean(W),
        "median": st.median(W),
        "sd": st.pstdev(W) if len(W) > 1 else 0.0,
        "p30": 100 * sum(1 for x in W if x >= 30) / len(W),
    }


# ---------------------------------------------------------------- init

def cmd_init(args):
    wajib = [
        TEMPLATE / "bible" / "index.md",
        TEMPLATE / "chapters" / "bab-01.md",
    ]
    if not all(p.exists() for p in wajib):
        sys.exit(messages.t("init.template_missing", path=TEMPLATE))

    dest = Path(args.folder).resolve()
    if dest.exists() and any(dest.iterdir()):
        sys.exit(messages.t("init.not_empty", path=dest))

    for sub in ("chapters", "bible/characters", "bible/world", "output",
                "assets", "rewrite-kit", "drafts", "scenes"):
        (dest / sub).mkdir(parents=True, exist_ok=True)

    nilai = {
        "{{TITLE}}": args.title,
        "{{AUTHOR}}": args.author,
        "{{LANG}}": args.lang,
        "{{DATE}}": args.date,
    }
    for src in sorted(TEMPLATE.rglob("*")):
        if src.is_dir():
            continue
        rel = src.relative_to(TEMPLATE)
        teks = src.read_text(encoding="utf-8")
        for a, b in nilai.items():
            teks = teks.replace(a, b)
        tulis(dest / rel, teks)

    cfg = dict(BAWAAN)
    cfg.update({
        "title": args.title,
        "author": args.author,
        "language": args.lang,
        "date": args.date,
        "uuid": f"urn:uuid:{uuid.uuid4()}",
    })
    # Proyek baru memakai `.ncw/` sejak awal. Codex kosong dibuat sebagai `[]`
    # supaya lokasinya jelas dan tidak perlu ditebak saat pertama kali diisi.
    codex_awal = cfg.pop("codex", [])
    if not isinstance(codex_awal, list):
        codex_awal = []
    jalur = project_paths.init_ncw(dest)
    project_paths.write_json(jalur / project_paths.PROJECT_FILE, cfg)
    project_paths.write_json(jalur / project_paths.CODEX_FILE, codex_awal)
    sumber_pub = TEMPLATE / "publishing.json"
    if sumber_pub.is_file():
        tulis(jalur / project_paths.PUBLISHING_FILE,
              sumber_pub.read_text(encoding="utf-8"))
    project_paths.write_json(jalur / project_paths.WORKSPACE_FILE, {})

    tulis(dest / ".gitignore",
          "output/\ndrafts/\nrewrite/\nrevisions/\n"
          ".novel.lock\n.novel.lock.hold\n*.novel-tmp\n")
    if args.vendored:
        for nama in ("novel.py", "publishing.py", "detect.py", "writer.py",
                     "messages.py", "project_paths.py"):
            src = AKAR / nama
            if src.exists():
                shutil.copy2(src, dest / nama)
        if (AKAR / "data").exists():
            shutil.copytree(AKAR / "data", dest / "data", dirs_exist_ok=True)
    print(messages.t("init.done", path=dest))
    print(messages.t("init.ncw"))
    print(messages.t("init.next"))
    perintah = f"{sys.executable} {AKAR / 'novel.py'}"
    for i in range(1, 3):
        print(messages.t(f"init.step{i}"))
    for i in (3, 4):
        print(messages.t(f"init.step{i}", perintah=perintah))


def _deteksi_metadata(akar):
    """Baca judul/penulis/uuid yang sudah disebut di outline.md atau skrip build."""
    judul = penulis = uuid_ada = ""
    outline = akar / "outline.md"
    if outline.is_file():
        for baris in outline.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"^#\s+(.+)$", baris)
            if m:
                judul = re.sub(r"^Outline\s*[—–-]\s*", "", m.group(1).strip())
                break
    for skrip in sorted(akar.glob("*.sh")):
        teks = skrip.read_text(encoding="utf-8", errors="replace")
        if not penulis:
            m = re.search(r'^penulis="([^"]+)"', teks, re.M)
            if m:
                penulis = m.group(1)
        if not uuid_ada:
            m = re.search(r"urn:uuid:[0-9a-fA-F-]{36}", teks)
            if m:
                uuid_ada = m.group(0)
    return judul, penulis, uuid_ada


def _tambah_gitignore(akar):
    jalur = akar / ".gitignore"
    butuh = ["output/", "drafts/", "rewrite/", "revisions/",
             ".novel.lock", ".novel.lock.hold", "*.novel-tmp"]
    lama = jalur.read_text(encoding="utf-8").splitlines() if jalur.is_file() else []
    baru = [b for b in butuh if b not in lama]
    if not baru and jalur.is_file():
        return
    isi = "\n".join(lama + baru).strip() + "\n"
    tulis(jalur, isi)


def cmd_adopsi(args):
    akar = Path(args.folder).expanduser().resolve()
    if not akar.is_dir():
        sys.exit(messages.t("adopsi.no_folder", path=akar))
    if (akar / "novel.json").exists() or project_paths.has_ncw(akar):
        sys.exit(messages.t("adopsi.exists"))
    if not ((akar / "chapters").is_dir() or (akar / "bible").is_dir()):
        sys.exit(messages.t("adopsi.not_project"))

    judul_ada, penulis_ada, uuid_ada = _deteksi_metadata(akar)
    cfg = dict(BAWAAN)
    cfg.update({
        "title": args.title or judul_ada or akar.name.replace("-", " ").replace("_", " ").title(),
        "author": args.author or penulis_ada or BAWAAN["author"],
        "language": args.lang,
        "date": args.date or time.strftime("%Y-%m-%d"),
        "uuid": uuid_ada or f"urn:uuid:{uuid.uuid4()}",
    })
    ncw = project_paths.init_ncw(akar)
    project_paths.write_json(ncw / project_paths.PROJECT_FILE, cfg)
    project_paths.write_json(ncw / project_paths.CODEX_FILE, [])
    project_paths.write_json(ncw / project_paths.WORKSPACE_FILE, {})
    if not (ncw / project_paths.PUBLISHING_FILE).exists() and (TEMPLATE / "publishing.json").is_file():
        tulis(ncw / project_paths.PUBLISHING_FILE,
              (TEMPLATE / "publishing.json").read_text(encoding="utf-8"))
    for nama in ("output", "drafts", "scenes"):
        (akar / nama).mkdir(exist_ok=True)
    _tambah_gitignore(akar)

    bab = sorted((akar / "chapters").glob("bab-*.md"))
    print(messages.t("adopsi.done", path=akar))
    print(messages.t("adopsi.title", nilai=cfg["title"]))
    print(messages.t("adopsi.author", nilai=cfg["author"]))
    print(f"  uuid    : {cfg['uuid']}"
          + (messages.t("adopsi.uuid_src") if uuid_ada else ""))
    print(messages.t("adopsi.chapters", jumlah=len(bab)))
    print(messages.t("adopsi.next"))
    perintah = f"{sys.executable} {AKAR / 'novel.py'}"
    print(f"  {perintah} check")
    print(f"  {perintah} build")


# ---------------------------------------------------------------- migrate

def _salin_terverifikasi(sumber, tujuan):
    """Salin berkas lalu pastikan isinya identik sebelum sumber dihapus."""
    tujuan.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(sumber, tujuan)
    if sumber.read_bytes() != tujuan.read_bytes():
        raise RuntimeError(f"Salinan tidak cocok: {sumber} -> {tujuan}")
    return tujuan


def _pindah_pohon(sumber, tujuan):
    """Salin seluruh isi direktori dengan verifikasi, tanpa menghapus sumber.

    Sumber baru dihapus pemanggil setelah pergantian direktori berhasil, agar
    kegagalan di tengah jalan tidak pernah menghilangkan data riwayat lama.
    """
    if not sumber.is_dir():
        return 0
    jumlah = 0
    for p in sorted(sumber.rglob("*")):
        if p.is_dir():
            continue
        rel = p.relative_to(sumber)
        _salin_terverifikasi(p, tujuan / rel)
        jumlah += 1
    return jumlah


def cmd_migrate_ncw(args):
    """Pindahkan proyek mode lama ke tata letak ``.ncw/`` tanpa kehilangan data."""
    akar = Path(args.folder).expanduser().resolve()
    if not akar.is_dir():
        sys.exit(messages.t("migrate.no_folder", path=akar))
    if project_paths.has_ncw(akar):
        sys.exit(messages.t("migrate.sudah", path=akar / project_paths.NCW_DIR))
    sumber = project_paths.resolve_paths(akar)
    if not sumber.project_file.is_file():
        sys.exit(messages.t("migrate.bukan_legacy", path=sumber.project_file))

    try:
        data = json.loads(sumber.project_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        sys.exit(messages.t("migrate.rusak", path=sumber.project_file, galat=e))
    if not isinstance(data, dict):
        sys.exit(messages.t("migrate.rusak", path=sumber.project_file,
                            galat="bukan objek JSON"))

    terbakar = getattr(args, "dry_run", False)
    if terbakar:
        print(messages.t("migrate.preview", path=akar))
        print(f"  novel.json    -> .ncw/project.json + .ncw/codex.json")
        if sumber.legacy_publishing_file.is_file():
            print("  publishing.json -> .ncw/publishing.json")
        if sumber.legacy_history_dir.is_dir():
            jumlah = sum(1 for p in sumber.legacy_history_dir.rglob("*") if p.is_file())
            print(f"  .novel_history/ -> .ncw/history/ ({jumlah} berkas)")
        print(messages.t("migrate.preview_next"))
        return 0

    # Tulis ke folder sementara lebih dulu: kalau ada galat di tengah jalan,
    # proyek lama tetap utuh dan bisa dijalankan seperti biasa.
    sementara = akar / (".ncw-migrasi-%s" % uuid.uuid4().hex[:8])
    try:
        sementara.mkdir(parents=True, exist_ok=False)
        meta = dict(data)
        codex = meta.pop("codex", [])
        if not isinstance(codex, list):
            codex = []
        project_paths.write_json(sementara / project_paths.PROJECT_FILE, meta)
        project_paths.write_json(sementara / project_paths.CODEX_FILE, codex)
        project_paths.write_json(sementara / project_paths.WORKSPACE_FILE, {})
        project_paths.ensure_ncw_gitignore(sementara)
        (sementara / project_paths.HISTORY_DIR).mkdir(exist_ok=True)

        if sumber.legacy_publishing_file.is_file():
            _salin_terverifikasi(sumber.legacy_publishing_file,
                                 sementara / project_paths.PUBLISHING_FILE)
        if sumber.legacy_history_dir.is_dir():
            _pindah_pohon(sumber.legacy_history_dir,
                          sementara / project_paths.HISTORY_DIR)

        # Verifikasi akhir sebelum mengumumkan keberhasilan.
        for nama in (project_paths.PROJECT_FILE, project_paths.CODEX_FILE,
                     project_paths.WORKSPACE_FILE):
            if not (sementara / nama).is_file():
                raise RuntimeError(f"Berkas hasil migrasi hilang: {nama}")
        project_paths.read_json(sementara / project_paths.PROJECT_FILE, {})
        if json.loads((sementara / project_paths.PROJECT_FILE).read_text(
                encoding="utf-8")) != meta:
            raise RuntimeError("project.json hasil migrasi tidak cocok")

        tujuan = akar / project_paths.NCW_DIR
        os.replace(sementara, tujuan)
    except Exception as e:
        shutil.rmtree(sementara, ignore_errors=True)
        sys.exit(messages.t("migrate.gagal", galat=e))

    # Baru sekarang berkas lama boleh dihapus: `.ncw/` sudah berisi semuanya.
    sumber.legacy_novel_file.unlink()
    if sumber.legacy_publishing_file.is_file():
        sumber.legacy_publishing_file.unlink()
    if sumber.legacy_history_dir.is_dir():
        shutil.rmtree(sumber.legacy_history_dir, ignore_errors=True)
    _tambah_gitignore(akar)
    print(messages.t("migrate.done", path=akar / project_paths.NCW_DIR))
    print(messages.t("migrate.next"))
    return 0


# ---------------------------------------------------------------- build

def cmd_build(args):
    cfg = muat(args.dir)
    akar = cfg["_akar"]
    bab = berkas_bab(cfg)
    if not bab:
        sys.exit("Tidak ada chapters/bab-*.md")
    if not shutil.which("pandoc"):
        print("pandoc tidak ditemukan. build butuh pandoc; belum ada berkas output yang ditulis.")
        print("Pasang pandoc (https://pandoc.org/installing.html) lalu jalankan `novel build` lagi.")
        return 2

    pub = publishing.muat_pub(cfg)
    gagal, saran = publishing.cek_gambar(cfg, pub)
    for baris in saran:
        print(baris)
    if gagal:
        for baris in gagal:
            print("GAGAL:", baris)
        print("Perbaiki gambar di atas; belum ada berkas output yang ditulis.")
        return 1
    bagian = publishing.susun_bagian(cfg, pub)
    isi = publishing.susun_isi(cfg, pub)

    out = akar / cfg["output"]
    out.mkdir(exist_ok=True)
    nama = cfg.get("basename", "buku")
    md_path = out / f"{nama}.md"
    tulis(md_path, f"# {cfg['title']}\n\n\n" + isi + "\n")

    cover = akar / pub.get("cover", "assets/cover.jpg")
    with tempfile.TemporaryDirectory() as tmp:
        # One input file per chapter: pandoc splits the EPUB at every H1, so the
        # navigation gets one entry per chapter instead of one giant document.
        berkas_bagian = []
        for urutan, (nama_berkas, teks) in enumerate(bagian):
            path = Path(tmp) / f"{urutan:02d}-{nama_berkas}"
            path.write_text(teks + "\n", encoding="utf-8")
            berkas_bagian.append(str(path))
        masukan = berkas_bagian or [str(Path(tmp) / "isi.md")]

        docx_masukan = masukan
        if cover.exists():
            docx_tutup = Path(tmp) / "00-cover.md"
            docx_tutup.write_text(f"![]({cover}){{width=12cm}}\n", encoding="utf-8")
            docx_masukan = [str(docx_tutup)] + masukan

        docx = out / f"{nama}.docx"
        subprocess.run([
            "pandoc", *docx_masukan, "-o", str(docx),
            "--metadata", f"title={cfg['title']}",
            "--metadata", f"author={cfg['author']}",
            "--metadata", f"date={cfg['date']}",
            "--metadata", f"lang={cfg['language']}",
        ], check=True)
        tambah_pagebreak(docx)

        epub = out / f"{nama}.epub"
        deskripsi = " ".join(pub.get("blurb", "").split()) if pub.get("blurb") else ""
        if not deskripsi:
            bp = akar / cfg.get("blurb", "bible/blurb.md")
            if bp.exists():
                deskripsi = " ".join(bp.read_text(encoding="utf-8").split())
        cmd = [
            "pandoc", *masukan, "-o", str(epub),
            "--split-level=1",
            "--metadata", f"title={cfg['title']}",
            "--metadata", f"author={cfg['author']}",
            "--metadata", f"lang={cfg['language']}",
            "--metadata", f"date={cfg['date']}",
            "--metadata", f"identifier={cfg['uuid']}",
            "--toc", f"--toc-depth={cfg['toc_depth']}",
        ]
        css = akar / cfg["css"]
        if css.exists():
            cmd.append(f"--css={css}")
        if cover.exists():
            cmd.append(f"--epub-cover-image={cover}")
        if deskripsi:
            cmd += ["--metadata", f"description={deskripsi}"]
        subprocess.run(cmd, check=True)
        publishing.tambah_metadata_epub(epub, pub)

    valid, keluaran = publishing.validasi_epub(epub)
    if valid is None:
        print("epubcheck tidak ada; EPUB belum divalidasi.")
    elif valid:
        print("epubcheck: valid")
    else:
        print(keluaran[-2000:])
        print("epubcheck: ada masalah. EPUB tidak ditandai selesai.")
        return 1

    print(f"md   {md_path.stat().st_size:>7} byte")
    print(f"docx {docx.stat().st_size:>7} byte")
    print(f"epub {epub.stat().st_size:>7} byte")
    print(f"{len(bab)} bab, {sum(len(p.read_text(encoding='utf-8').split()) for p in bab)} kata")


def tambah_pagebreak(path):
    tmp = str(path) + ".tmp"
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/styles.xml":
                teks = data.decode("utf-8")
                m = re.search(r'<w:style [^>]*w:styleId="Heading1".*?</w:style>', teks, re.S)
                if m and "w:pageBreakBefore" not in m.group(0):
                    blok = m.group(0)
                    if "<w:keepLines />" in blok:
                        blok = blok.replace("<w:keepLines />",
                                            "<w:keepLines />\n      <w:pageBreakBefore />", 1)
                    else:
                        blok = blok.replace("<w:pPr>", "<w:pPr>\n      <w:pageBreakBefore />", 1)
                    teks = teks[:m.start()] + blok + teks[m.end():]
                data = teks.encode("utf-8")
            zout.writestr(item, data, compress_type=item.compress_type)
    os.replace(tmp, path)


# ---------------------------------------------------------------- style

def card_section(teks, nama, berikut):
    m = re.search(rf"### {nama}\s*(.*?)(?=### {berikut}|\Z)", teks, re.S | re.I)
    if not m:
        return []
    isi = re.sub(r"[`*]", "", m.group(1))
    kata_ = [k.strip().lower() for k in re.split(r"[,\n]", isi)]
    return [k for k in kata_ if k and not k.startswith("-") and "." not in k and len(k.split()) <= 3]


def check_spelling(cfg, path):
    if not DATA.exists():
        return [], []
    data = json.loads(DATA.read_text(encoding="utf-8"))
    allow = set()
    p_allow = cfg["_akar"] / cfg.get("allowlist", "allowlist.txt")
    if p_allow.exists():
        for baris in p_allow.read_text(encoding="utf-8").splitlines():
            baris = baris.strip()
            if baris and not baris.startswith("#"):
                allow.add(baris.split("|")[0].strip().lower())

    teks = baca(path)
    _, nar, dia = split_text(teks)
    gagal, catatan = [], []
    for salah, benar in data.items():
        if salah in allow:
            continue
        for m in re.finditer(r"\b" + re.escape(salah) + r"\b", nar, re.I):
            baris = nar.count("\n", 0, m.start()) + 1
            kutip = teks.splitlines()[baris - 1].strip() if baris <= len(teks.splitlines()) else ""
            gagal.append(f"KBBI: '{salah}' -> '{benar}'"
                         + (f" (narasi baris {baris}: {kutip[:72]})" if kutip
                            else f" (narasi baris {baris})"))
        for d in dia:
            if re.search(r"\b" + re.escape(salah) + r"\b", d, re.I):
                catatan.append(f"KBBI di dialog: '{salah}' -> '{benar}'")
                break
    return gagal, catatan


def _where(teks, m, sumber=None):
    """Keterangan lokasi untuk temuan: ' — baris N: kutipan baris itu'."""
    if not m:
        return ""
    dasar = sumber if sumber is not None else teks
    nomor = dasar.count("\n", 0, m.start()) + 1
    baris_asli = teks.splitlines()
    kutip = baris_asli[nomor - 1].strip() if nomor <= len(baris_asli) else ""
    if len(kutip) > 72:
        s = max(0, m.start() - dasar.rfind("\n", 0, m.start()) - 20)
        kutip = kutip[s:s + 72].strip()
    return f" — baris {nomor}: {kutip}" if kutip else f" — baris {nomor}"


def _style_findings(nar, teks):
    """Return advisory notes about prose style. Nothing here blocks a draft."""
    catatan = []

    def note(pesan, pola, sumber=nar):
        m = re.search(pola, sumber, re.I)
        if m:
            catatan.append(pesan + _where(teks, m, sumber))

    note("'saya' di narasi", r"\bsaya\b")
    note("em dash di narasi", r"—")
    note("tanda kurung di narasi", r"[()]")
    m = CAPITAL_TAG.search(teks)
    if m:
        catatan.append("tag dialog kapital setelah kutip" + _where(teks, m))
    return catatan


def check_style(cfg, path, ringkas=False):
    """Return (blocking errors, design notes) for one manuscript file.

    Only missing narration blocks here. Voice-card bans, rhythm, dashes,
    brackets, capitalised tags, and "saya" in narration are design choices
    that belong in the notes list; see docs/audit-validasi.md for why.
    """
    kartu = cfg["_akar"] / cfg["voice_card"]
    dilarang, dibatasi = ([], [])
    if kartu.exists():
        teks = kartu.read_text(encoding="utf-8")
        dilarang = card_section(teks, "Dilarang", "Dibatasi")
        dibatasi = card_section(teks, "Dibatasi", "Bebas")

    teks = baca(path)
    _, nar, dia = split_text(teks)
    S = kalimat(nar)
    total = len(teks.split())
    v = cfg["voice"]
    gagal, catatan = [], []

    if not S:
        return ["tidak ada kalimat narasi"], []

    W = [len(s.split()) for s in S]
    rata, sd = st.mean(W), st.pstdev(W) if len(W) > 1 else 0
    p30 = 100 * sum(1 for x in W if x >= 30) / len(W)
    pembuka = [re.findall(r"[A-Za-zÀ-ÿ']+", s)[0] for s in S if re.findall(r"[A-Za-zÀ-ÿ']+", s)]
    keragaman = 100 * len(set(pembuka)) / len(pembuka) if pembuka else 0

    for k in dilarang:
        m = re.search(r"\b" + re.escape(k) + r"\b", nar, re.I)
        n = len(re.findall(r"\b" + re.escape(k) + r"\b", nar, re.I))
        if n:
            catatan.append(f"kata dilarang: '{k}' x{n}" + _where(teks, m, nar))
    for k in dibatasi:
        m = re.search(r"\b" + re.escape(k) + r"\b", nar, re.I)
        n = len(re.findall(r"\b" + re.escape(k) + r"\b", nar, re.I))
        if total and n / total * 1000 > v["kata_batas"]:
            catatan.append(f"kata dibatasi: '{k}' x{n}" + _where(teks, m, nar))

    catatan += _style_findings(nar, teks)

    kbbi_keys = set()
    if DATA.exists():
        try:
            kbbi_keys = set(json.loads(DATA.read_text(encoding="utf-8")))
        except ValueError:
            pass
    for k in DI_LEKAT + [x for x in EYD_LEKAT if x not in kbbi_keys]:
        m = re.search(r"\b" + re.escape(k) + r"\b", teks, re.I)
        n = len(re.findall(r"\b" + re.escape(k) + r"\b", teks, re.I))
        if n:
            catatan.append(f"ejaan belum EYD: '{k}' x{n}" + _where(teks, m))

    if not (v["rata_min"] <= rata <= v["rata_maks"]):
        catatan.append(f"rata-rata {rata:.1f} (target {v['rata_min']}-{v['rata_maks']})")
    if sd < v["sd_min"]:
        catatan.append(f"stdev {sd:.1f} (minimal {v['sd_min']})")

    if p30 < v["p30_min"]:
        catatan.append(f"kalimat 30+ kata {p30:.1f}%")
    if p30 > v["p30_maks"]:
        catatan.append(f"kalimat 30+ kata {p30:.1f}% (banyak)")
    if keragaman < v["pembuka_min"]:
        catatan.append(f"pembuka unik {keragaman:.0f}%")
    if dia and st.mean([len(d.split()) for d in dia]) < 4:
        catatan.append("dialog pendek")

    return gagal, catatan


# Kept for callers outside this module; use split_text in new code.
def pisah_teks(teks):
    return split_text(teks)


# ---------------------------------------------------------------- fakta

def cmd_fakta(cfg, path):
    glos = baca(cfg["_akar"] / cfg["glossary"]) if (cfg["_akar"] / cfg["glossary"]).exists() else ""
    tim = baca(cfg["_akar"] / cfg["timeline"]) if (cfg["_akar"] / cfg["timeline"]).exists() else ""
    teks = baca(path)
    _, nar, _ = split_text(teks)
    gagal, tinjau = [], []

    for m in re.finditer(r'bukan\s+"([^"]+)"', glos, re.I):
        varian = m.group(1).strip().lower()
        for hit in re.finditer(r"\b" + re.escape(varian) + r"\b", nar, re.I):
            baris = nar.count("\n", 0, hit.start()) + 1
            gagal.append(f"'{varian}' di narasi baris {baris}")

    judul = re.search(r"^# Bab (\d+) — (.+)$", teks, re.M)
    nomor = re.search(r"bab-(\d+)(?:[-_.][^/\\]*)?\.md$", str(path))
    if not judul:
        gagal.append("judul tidak sesuai format '# Bab N — Judul'")
    elif nomor and int(judul.group(1)) != int(nomor.group(1)):
        gagal.append("nomor judul tidak cocok dengan nama berkas")

    acuan = set(re.findall(r"(?<![\d.])\d{1,3}(?:\.\d{3})+(?!\d)", glos + "\n" + tim))
    terlihat = set()
    for m in re.finditer(r"(?<![\d.])\d{1,3}(?:\.\d{3})+(?!\d)", teks):
        n = m.group(0)
        if n in acuan:
            continue
        lokasi = _where(teks, m)
        if lokasi in terlihat:
            continue
        terlihat.add(lokasi)
        tinjau.append(f"angka {n} tidak ada di bible" + lokasi)

    return gagal, tinjau


# ---------------------------------------------------------------- compare

def cmd_compare(args):
    lama, baru = baca(args.lama), baca(args.baru)
    ml, mb = metrik(lama), metrik(baru)
    if ml["kata"]:
        print(f"kata {ml['kata']} -> {mb['kata']} ({mb['kata']/ml['kata']:.2f}x)")
    else:
        print(f"kata 0 -> {mb['kata']} (berkas lama kosong)")
    if ml.get("kalimat") and mb.get("kalimat"):
        print(f"rata2 {ml['rata']:.1f} -> {mb['rata']:.1f} | sd {ml['sd']:.1f} -> {mb['sd']:.1f}")

    a = [tuple(kata(x)) for x in dialog(lama)]
    b = [tuple(kata(x)) for x in dialog(baru)]
    hilang, tambah, ubah = [], [], []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b).get_opcodes():
        if tag == "delete":
            hilang += dialog(lama)[i1:i2]
        elif tag == "insert":
            tambah += dialog(baru)[j1:j2]
        elif tag == "replace":
            ubah += list(zip(dialog(lama)[i1:i2], dialog(baru)[j1:j2]))
    print(f"dialog {len(a)} -> {len(b)}")
    for x in hilang[:args.maks]:
        print(f"  hilang: {x}")
    for x in tambah[:args.maks]:
        print(f"  tambah: {x}")
    for x, y in ubah[:args.maks]:
        print(f"  ubah: {x} -> {y}")

    gagal = bool(hilang or tambah or ubah)
    rasio = mb["kata"] / ml["kata"] if ml["kata"] else float("inf")
    if rasio < 0.9 or rasio > 1.1:
        gagal = True
    print("STATUS:", "gagal" if (args.ketat and gagal) else "ok")
    return 1 if (args.ketat and gagal) else 0


# ---------------------------------------------------------------- kit

def cmd_kit(args):
    cfg = muat(args.dir)
    path = cfg["_akar"] / cfg["chapters"] / f"bab-{int(args.bab):02d}.md"
    if not path.exists():
        sys.exit(f"Tidak ada {path}")
    teks = baca(path)
    judul = re.search(r"^# Bab \d+ — (.+)$", teks, re.M)
    judul = judul.group(1) if judul else "Tanpa Judul"
    dia = dialog(teks)
    pilih = [d for d in dia if 2 <= len(d.split()) <= 14]
    kunci = pilih[::max(1, len(pilih) // 12)][:12] if pilih else []
    angka = sorted(set(re.findall(r"(?<![\d.])\d{1,3}(?:\.\d{3})+(?!\d)", teks)))
    nama = sorted(set(re.findall(r"\b[A-Z][a-z]{2,}\b", teks)))
    nar = narasi(teks)
    par = [p for p in nar.split("\n\n") if p.strip()]
    n_beat = max(5, min(8, len(par) // 4 or 5))

    baris = [
        f"# Kit Bab {int(args.bab)} — {judul}", "",
        f"Target: {len(teks.split())} kata. Tulis dari kit ini, bukan dari naskah lama.", "",
        "## Peta adegan", "",
        "| # | Waktu dan tempat | Yang terjadi | Fungsi | Kata |",
        "|---|---|---|---|---|",
    ]
    for i in range(n_beat):
        baris.append(f"| {i+1} | [isi] | [isi] | [fungsi] | [kata] |")
    baris += ["", "## Kalimat kunci", ""]
    baris += [f'- "{k}"' for k in kunci] or ["- [isi]"]
    baris += ["", "## Daftar fakta", "", "### Waktu", "- [isi]", "", "### Uang",
              f"- {', '.join(angka) if angka else '[isi]'}", "", "### Benda",
              "- [isi]", "", "### Tokoh dan aturan",
              f"- Nama yang muncul: {', '.join(nama[:20]) if nama else '[isi]'}", "",
              "### Larangan", "- [isi]", "", "## Cara menulis", "",
              "- Tulis per beat, 300 sampai 450 kata sekali duduk.",
              "- Mulai dari gestur atau benda, bukan ringkasan perasaan.",
              "- Satu detail sensorik per beat.",
              "- Dialog disalin persis. Narasi bebas.",
              "- Jangan menyunting sambil menulis.", "",
              "## Setelah draf selesai", "",
              f"1. Jalankan `novel check`.",
              "2. Saya cek fakta, dialog, dan kontinuitas.", ""]
    out = cfg["_akar"] / "rewrite-kit" / f"bab-{int(args.bab):02d}.md"
    if out.exists() and not args.force:
        print(f"Sudah ada: {out}")
        print("Pakai --force untuk menimpa.")
        return 0
    tulis(out, "\n".join(baris))
    print(f"Kit ditulis ke {out}")
    print("Lengkapi tabel beat dan larangan sebelum dipakai.")


# ---------------------------------------------------------------- check

def parse_riset(path):
    teks = baca(path)

    def ambil(label):
        m = re.search(rf"^-\s*{re.escape(label)}\s*:\s*(.+)$", teks, re.M | re.I)
        return m.group(1).strip() if m else ""

    judul = re.search(r"^#\s+(.+)$", teks, re.M)
    return {
        "file": Path(path).name,
        "judul": judul.group(1).strip() if judul else Path(path).stem,
        "status": ambil("Status").lower(),
        "dipakai": ambil("Dipakai di"),
        "sumber": ambil("Sumber"),
        "keyakinan": ambil("Keyakinan"),
    }


def baca_riset(cfg):
    folder = cfg["_akar"] / "bible" / "riset"
    if not folder.exists():
        return []
    return [parse_riset(p) for p in sorted(folder.glob("*.md"))
            if p.name != "_template.md" and not p.name.startswith("bab-")]


def catatan_riset(cfg):
    catatan = []
    for item in baca_riset(cfg):
        status = item["status"]
        if status == "perlu cek":
            catatan.append(f"riset: {item['file']} perlu cek ({item['dipakai'] or 'bab belum dicatat'})")
        elif status == "terverifikasi" and not item["sumber"]:
            catatan.append(f"riset: {item['file']} terverifikasi tanpa sumber")
        elif not status:
            catatan.append(f"riset: {item['file']} status belum diisi")
    return catatan


def cmd_riset(args):
    cfg = muat(args.dir)
    folder = cfg["_akar"] / "bible" / "riset"
    folder.mkdir(parents=True, exist_ok=True)

    if args.bab is None:
        items = baca_riset(cfg)
        if not items:
            print("Belum ada entri riset. Buat brief dengan: novel riset <bab>")
            return 0
        hitung = {}
        for item in items:
            kunci = item["status"] or "belum diisi"
            hitung[kunci] = hitung.get(kunci, 0) + 1
        print("== Ledger riset")
        for kunci in ("terverifikasi", "perlu cek", "asumsi", "belum diisi"):
            if kunci in hitung:
                print(f"  {kunci}: {hitung[kunci]}")
        perlu = [x for x in items if x["status"] == "perlu cek"]
        if perlu:
            print("\nPerlu cek:")
            for x in perlu:
                print(f"  - {x['file']} ({x['dipakai'] or 'bab belum dicatat'})")
        return 0

    path = cfg["_akar"] / cfg["chapters"] / f"bab-{int(args.bab):02d}.md"
    if not path.exists():
        sys.exit(f"Tidak ada {path}")
    out = folder / f"bab-{int(args.bab):02d}.md"
    if out.exists() and not args.force:
        print(f"Sudah ada: {out}")
        print("Pakai --force untuk menimpa.")
        return 0

    teks = path.read_text(encoding="utf-8")
    judul = re.search(r"^# Bab \d+ — (.+)$", teks, re.M)
    judul = judul.group(1) if judul else "Tanpa Judul"
    angka = sorted(set(re.findall(r"(?<![\d.])\d{1,3}(?:\.\d{3})+(?!\d)", teks)))
    nama = sorted(set(re.findall(r"(?<=[a-z,] )[A-Z][a-z]{2,}", teks)))

    baris = [
        f"# Riset Bab {int(args.bab)} — {judul}", "",
        "Ini daftar hal yang perlu diverifikasi, bukan entri ledger.", "",
        "## Angka dan satuan", "",
    ]
    baris += [f"- [ ] {x}" for x in angka] or ["- [ ] tidak ada angka ribuan"]
    baris += ["", "## Nama dan tempat", ""]
    baris += [f"- [ ] {x}" for x in nama] or ["- [ ] tidak ada nama baru"]
    baris += ["", "## Catatan", "", "- [ ] ", "",
              "## Cara mengisi", "",
              "Buat entri di `bible/riset/<topik>.md` dengan format `_template.md`.", ""]
    tulis(out, "\n".join(baris))
    print(f"Brief riset ditulis ke {out}")
    return 0


SNAPSHOT_FOLDER = ("chapters", "bible", "scenes")


def _berkas_snapshot_cfg(akar):
    """Berkas konfigurasi yang ikut snapshot, sesuai mode tata letak.

    Di mode ``.ncw/`` ketiganya ada di dalam direktori itu; di mode lama
    keduanya di akar. ``history/`` dan ``workspace.json`` sengaja tidak ikut:
    keduanya lokal mesin dan bisa sangat besar.
    """
    jalur = project_paths.resolve_paths(akar)
    if jalur.has_ncw:
        kandidat = [jalur.project_file, jalur.codex_file, jalur.publishing_file]
    else:
        kandidat = [jalur.project_file, jalur.publishing_file]
    return [(p.relative_to(jalur.root).as_posix(), p) for p in kandidat if p.is_file()]


def _label_snapshot(label=None):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    if not label:
        return stamp
    bersih = re.sub(r"[^a-zA-Z0-9_-]+", "-", label).strip("-")[:40]
    return f"{stamp}-{bersih}" if bersih else stamp


def _berkas_snapshot(dasar):
    """Kumpulkan semua berkas yang dicakup snapshot beserta hash SHA-256."""
    dasar = Path(dasar)
    daftar = {}
    for sub in SNAPSHOT_FOLDER:
        folder = dasar / sub
        if not folder.exists():
            continue
        if not folder.is_dir():
            raise RuntimeError(f"Bukan folder valid di snapshot: {sub}")
        for p in sorted(folder.rglob("*")):
            if p.is_dir():
                continue
            if p.name.endswith(".novel-tmp"):
                raise RuntimeError(f"Berkas sementara belum selesai: {p.relative_to(dasar)}")
            rel = p.relative_to(dasar).as_posix()
            data = p.read_bytes()
            daftar[rel] = (len(data), hashlib.sha256(data).hexdigest())
    for rel, p in _berkas_snapshot_cfg(dasar):
        if not p.is_file():
            raise RuntimeError(f"Bukan berkas valid: {rel}")
        data = p.read_bytes()
        daftar[rel] = (len(data), hashlib.sha256(data).hexdigest())
    return daftar


def verifikasi_snapshot(akar, dest):
    """Pastikan snapshot di ``dest`` lengkap, tidak parsial, dan identik dengan ``akar``."""
    akar = Path(akar)
    dest = Path(dest)
    if not dest.is_dir():
        raise RuntimeError(f"Folder snapshot tidak ditemukan: {dest}")
    sumber = _berkas_snapshot(akar)
    if not sumber:
        raise RuntimeError("Tidak ada berkas proyek untuk dicadangkan.")
    salinan = _berkas_snapshot(dest)
    hilang = sorted(set(sumber) - set(salinan))
    if hilang:
        raise RuntimeError(f"Snapshot tidak lengkap; berkas hilang: {', '.join(hilang[:5])}")
    berlebih = sorted(set(salinan) - set(sumber))
    if berlebih:
        raise RuntimeError(f"Snapshot memuat berkas tak terduga: {', '.join(berlebih[:5])}")
    for rel, (ukuran_src, hash_src) in sumber.items():
        ukuran_dst, hash_dst = salinan[rel]
        if ukuran_src != ukuran_dst or hash_src != hash_dst:
            raise RuntimeError(f"Snapshot rusak atau tidak cocok pada berkas: {rel}")
    return True


def _validasi_sumber_restore(src):
    """Pastikan snapshot yang akan dipulihkan utuh dan bisa dibaca sebelum menimpa."""
    src = Path(src)
    if not src.is_dir():
        raise RuntimeError(f"Snapshot tidak ditemukan: {src}")
    ada_isi = any((src / sub).is_dir() for sub in SNAPSHOT_FOLDER) or bool(
        _berkas_snapshot_cfg(src)
    )
    if not ada_isi:
        raise RuntimeError(f"Snapshot kosong atau rusak: {src}")
    berkas = _berkas_snapshot(src)
    if not berkas:
        raise RuntimeError(f"Snapshot tidak berisi berkas yang dapat dipulihkan: {src}")
    for rel, p in _berkas_snapshot_cfg(src):
        try:
            json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise RuntimeError(f"Berkas {rel} di snapshot rusak: {e}") from e
    return True


def buat_snapshot(akar, label=None):
    akar = Path(akar)
    revisions = akar / "revisions"
    revisions.mkdir(parents=True, exist_ok=True)
    dasar = _label_snapshot(label)
    dest = revisions / dasar
    urutan = 2
    while dest.exists():
        dest = revisions / f"{dasar}-{urutan}"
        urutan += 1

    tmp = revisions / f".tmp-{dest.name}-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    try:
        tmp.mkdir(parents=True, exist_ok=False)
        for sub in SNAPSHOT_FOLDER:
            src = akar / sub
            if src.exists():
                shutil.copytree(src, tmp / sub)
        for rel, src in _berkas_snapshot_cfg(akar):
            tujuan = tmp / rel
            tujuan.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, tujuan)
        verifikasi_snapshot(akar, tmp)
        os.replace(tmp, dest)
        verifikasi_snapshot(akar, dest)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        if dest.exists():
            try:
                verifikasi_snapshot(akar, dest)
            except Exception:
                shutil.rmtree(dest, ignore_errors=True)
        raise
    return dest


def cmd_snapshot(args):
    cfg = muat(args.dir)
    akar = cfg["_akar"]
    folder = akar / "revisions"

    if args.list:
        if not folder.exists():
            print("Belum ada snapshot.")
            return 0
        for p in sorted((x for x in folder.iterdir()
                         if x.is_dir() and not x.name.startswith(".")), reverse=True):
            bab = len(list((p / "chapters").glob("bab-*.md"))) if (p / "chapters").exists() else 0
            print(f"{p.name}  ({bab} bab)")
        return 0

    if args.restore:
        src = folder / args.restore
        if not src.is_dir():
            sys.exit(f"Snapshot tidak ditemukan: {src}")
        if not args.force:
            sys.exit("Restore menimpa chapters/ dan bible/. Pakai --force bila yakin.")
        try:
            _validasi_sumber_restore(src)
        except Exception as e:
            sys.exit(f"Gagal memverifikasi snapshot sumber: {e}")
        try:
            cadangan = buat_snapshot(akar, "sebelum-restore")
            verifikasi_snapshot(akar, cadangan)
        except Exception as e:
            sys.exit(f"Gagal membuat snapshot cadangan sebelum restore: {e}")
        for sub in SNAPSHOT_FOLDER:
            if (src / sub).exists():
                shutil.copytree(src / sub, akar / sub, dirs_exist_ok=True)
        for rel, _ in _berkas_snapshot_cfg(src):
            tujuan = akar / rel
            tujuan.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / rel, tujuan)
        print(f"Dipulihkan dari {src.name}. Cadangan sebelumnya: {cadangan.name}")
        return 0

    try:
        dest = buat_snapshot(akar, args.label)
        verifikasi_snapshot(akar, dest)
    except Exception as e:
        sys.exit(f"Gagal membuat snapshot: {e}")
    print(f"Snapshot: {dest}")
    return 0


def cmd_cold_read(args):
    cfg = muat(args.dir)
    p = cfg["_akar"] / cfg["chapters"] / f"bab-{int(args.bab):02d}.md"
    if not p.exists():
        sys.exit(f"Tidak ada {p}")
    teks = p.read_text(encoding="utf-8").strip()
    judul = re.search(r"^# Bab \d+ — (.+)$", teks, re.M)
    judul = judul.group(1) if judul else "Tanpa Judul"

    isi = f"""# Cold Read — Bab {int(args.bab)} — {judul}

Berkas ini untuk pembaca baru. Jangan beri outline, bible, timeline, atau opini penulis.

## Teks

{teks}

## Pertanyaan

1. HOOK: Di mana kamu mulai tertarik? Kutip barisnya.
2. BOSAN: Di mana perhatianmu mulai pergi? Kutip barisnya.
3. BINGUNG: Di mana kamu tidak yakin siapa, di mana, kapan, atau kenapa?
4. RASA: Apa yang kamu rasakan, dan di bagian mana? Mana yang terasa diceritakan, bukan dialami?
5. PERCAYA: Di mana tokoh atau peristiwa berhenti terasa nyata?
6. SUARA: Kalau nama dan tag dialog dihapus, bisakah kamu membedakan siapa bicara?
7. KENAL: Baris mana yang terasa sudah sering kamu baca?
8. LANJUT: Apakah kamu mau membaca bab berikutnya? Pertanyaan apa yang menarikmu?

Kutip teks untuk setiap poin. Jangan menulis ulang atau menyarankan perbaikan. Sebutkan juga yang sudah bekerja. Jangan mengarang masalah.
"""
    out = cfg["_akar"] / "output" / "cold-reads" / f"bab-{int(args.bab):02d}.md"
    tulis(out, isi)
    print(f"Cold read: {out}")
    print("Beri berkas ini ke pembaca atau agent baru tanpa konteks lain.")
    return 0


def cmd_review(args):
    cfg = muat(args.dir)
    p = cfg["_akar"] / cfg["chapters"] / f"bab-{int(args.bab):02d}.md"
    if not p.exists():
        sys.exit(f"Tidak ada {p}")
    teks = p.read_text(encoding="utf-8")
    judul = re.search(r"^# Bab \d+ — (.+)$", teks, re.M)
    judul = judul.group(1) if judul else "Tanpa Judul"
    m = metrik(teks)
    dia = dialog(teks)
    par = [x for x in teks.split("\n\n") if x.strip() and not x.startswith("#")]
    adegan = hitung_adegan(teks)
    kata = len(teks.split())
    rasio = 100 * sum(len(x.split()) for x in dia) / kata if kata else 0

    baris = [
        f"# Review Bab {int(args.bab)} — {judul}", "",
        "## Metrik", "",
        "| Item | Nilai |", "|---|---:|",
        f"| Kata | {kata} |",
        f"| Kalimat narasi | {m.get('kalimat', 0)} |",
        f"| Rata-rata kata/kalimat | {m.get('rata', 0):.1f} |",
        f"| Stdev | {m.get('sd', 0):.1f} |",
        f"| Dialog | {len(dia)} baris ({rasio:.0f}% kata) |",
        f"| Paragraf | {len(par)} |",
        f"| Adegan (pemisah ***) | {adegan} |",
        "", "## Checklist struktur", "",
        "- [ ] Bab punya pembuka yang mengikat dalam satu paragraf.",
        "- [ ] Bab punya akhir yang menutup satu beat atau membuka loop.",
        "- [ ] Ada satu perubahan: plot, tokoh, tema, atau dunia.",
        "- [ ] Taruhan jelas. Pembaca tahu apa yang bisa hilang.",
        "- [ ] Tempo tidak terburu-buru dan tidak berhenti.",
        "", "## Checklist prosa", "",
        "- [ ] Ritme bervariasi. Tidak semua kalimat pendek.",
        "- [ ] Dialog terdengar berbeda antar tokoh.",
        "- [ ] Eksposisi masuk lewat tindakan, bukan penjelasan.",
        "- [ ] Tidak ada emosi yang dijelaskan setelah sudah terlihat.",
        "- [ ] Baca keras. Tidak ada kalimat yang tersandung.",
        "", "## Checklist kontinuitas", "",
        "- [ ] Tanggal, hari, dan usia cocok dengan bible.",
        "- [ ] Nama, benda, dan harga konsisten.",
        "- [ ] Tokoh tidak tahu hal yang belum terjadi.",
        "- [ ] Adegan sebelumnya tidak dilupakan.",
        "", "## Tension map", "",
        "| Adegan | Deskripsi | Skor 1-10 | Catatan |",
        "|---|---|---:|---|",
        "| 1 |  |  |  |",
        "| 2 |  |  |  |",
        "| 3 |  |  |  |",
        "",
        "Skor harus bergelombang, misalnya 3, 8, 4, 9. Jangan tiga adegan 8+ berturut-turut.",
        "",
    ]
    if int(args.bab) == 1:
        baris += [
            "## Checklist bab pembuka", "",
            "- [ ] Genre dan nada terbangun di halaman pertama.",
            "- [ ] Tokoh POV jelas dalam tiga paragraf.",
            "- [ ] Satu pertanyaan utama dibuka.",
            "- [ ] Aturan dunia tersirat, bukan info dump.",
            "- [ ] Baris pertama tidak mulai dengan cuaca, bangun tidur, atau deskripsi.",
            "- [ ] Halaman pertama punya tarikan ke halaman dua.",
            "- [ ] Keinginan atau luka tokoh terasa, bukan dikatakan.",
            "",
        ]
    out = cfg["_akar"] / "output" / "review" / f"bab-{int(args.bab):02d}.md"
    tulis(out, "\n".join(baris))
    print(f"Review: {out}")
    print(f"{kata} kata | {m.get('rata', 0):.1f} kata/kalimat | dialog {rasio:.0f}%")
    return 0


# ---------------------------------------------------------------- kartu adegan

PEMISAH = re.compile(r"^\s*(?:\*\s*){3,}\s*$|^\s*-{3,}\s*$", re.M)


def _nomor_bab(p):
    return publishing.chapter_number(p)


def _judul_bab(teks, p):
    m = re.search(r"^# Bab\s+\d+\s*[—–-]\s*(.+)$", teks, re.M)
    return m.group(1).strip() if m else Path(p).stem


def hitung_adegan(teks):
    return len([x for x in PEMISAH.split(teks) if x.strip()])


def _kutip(teks, awal=True, maks=28):
    teks = re.sub(r"^#.*$", "", teks, flags=re.M)
    teks = re.sub(r"\s+", " ", teks).strip()
    if not teks:
        return ""
    kal = kalimat(teks)
    if not kal:
        return ""
    s = kal[0] if awal else kal[-1]
    if len(s.split()) > maks:
        s = " ".join(s.split()[:maks]) + "…"
    return s


def _nama_judul(baris):
    return re.split(r"\s+[—–-]\s+", baris)[0].strip()


def _daftar_tokoh(cfg):
    folder = cfg["_akar"] / "bible" / "characters"
    nama = []
    if not folder.exists():
        return nama
    generik = {"karakter", "karakter pendukung", "index", "tokoh"}
    for p in sorted(folder.glob("*.md")):
        if p.name.startswith("_") or p.name == "index.md":
            continue
        teks = p.read_text(encoding="utf-8")
        h1 = re.search(r"^#\s+(.+?)\s*$", teks, re.M)
        judul = _nama_judul(h1.group(1)) if h1 else ""
        if judul and judul.lower() not in generik:
            kandidat = [judul]
        else:
            kandidat = [_nama_judul(x) for x in re.findall(r"^##\s+(.+?)\s*$", teks, re.M)]
        for x in kandidat:
            if x and x.lower() not in generik and x not in nama:
                nama.append(x)
    return nama


def _tokoh_adegan(teks, daftar):
    hasil = []
    for nama in daftar:
        bagian = nama.split()
        if not bagian:
            continue
        kunci = nama if bagian[0] in {"Pak", "Bu", "Mbak", "Mas"} else bagian[0]
        n = len(re.findall(r"\b" + re.escape(kunci) + r"\b", teks))
        if n:
            hasil.append((n, nama))
    hasil.sort(key=lambda x: (-x[0], x[1]))
    return [nama for _, nama in hasil]


def _kartu_bab(cfg, bab, force):
    p = cfg["_akar"] / cfg["chapters"] / f"bab-{bab:02d}.md"
    if not p.exists():
        return "hilang", p, 0, 0

    teks = p.read_text(encoding="utf-8")
    judul = _judul_bab(teks, p)
    adegan = [x.strip() for x in PEMISAH.split(teks) if x.strip()]
    tokoh = _daftar_tokoh(cfg)

    baris = [
        f"# Kartu Adegan — Bab {bab} — {judul}", "",
        f"Sumber: `{p.relative_to(cfg['_akar'])}`", "",
        f"{len(adegan)} adegan, {len(teks.split())} kata.", "",
        "| Adegan | Kata | Dialog | Tokoh terdeteksi |",
        "|---:|---:|---:|---|",
    ]
    for i, isi in enumerate(adegan, 1):
        d = dialog(isi)
        k = len(isi.split())
        rasio = 100 * sum(len(x.split()) for x in d) / k if k else 0
        nama = _tokoh_adegan(isi, tokoh)
        baris.append(f"| {i} | {k} | {len(d)} ({rasio:.0f}%) | {', '.join(nama) or '—'} |")

    baris += [
        "",
        "Tokoh terdeteksi hanya dari nama di `bible/characters/`. Periksa manual.",
        "",
    ]

    for i, isi in enumerate(adegan, 1):
        d = dialog(isi)
        k = len(isi.split())
        rasio = 100 * sum(len(x.split()) for x in d) / k if k else 0
        nama = _tokoh_adegan(isi, tokoh)
        baris += [
            f"## Adegan {i}", "",
            f"- Kata: {k}",
            f"- Dialog: {len(d)} baris ({rasio:.0f}% kata)",
            f"- Tokoh terdeteksi: {', '.join(nama) or '—'}",
            f"- Pembuka: “{_kutip(isi, True)}”",
            f"- Penutup: “{_kutip(isi, False)}”", "",
            "| Elemen | Isi |", "|---|---|",
            "| POV | |",
            "| Lokasi dan waktu | |",
            "| Keinginan | |",
            "| Konflik | |",
            "| Hasil (ya, tapi / tidak, dan) | |",
            "| Reaksi | |",
            "| Fungsi cerita | |",
            "| Hook ke adegan berikut | |",
            "| Skor tension 1-10 | |",
            "",
            "Catatan:", "", "",
        ]

    out = cfg["_akar"] / "output" / "scene-cards" / f"bab-{bab:02d}.md"
    if out.exists() and not force:
        return "ada", out, len(adegan), len(teks.split())
    tulis(out, "\n".join(baris))
    return "ok", out, len(adegan), len(teks.split())


def _kartu_rencana(cfg, bab, args):
    p = cfg["_akar"] / cfg["chapters"] / f"bab-{bab:02d}.md"
    if args.judul:
        judul = args.judul
    elif p.exists():
        judul = _judul_bab(p.read_text(encoding="utf-8"), p)
    else:
        judul = f"[Judul Bab {bab}]"

    baris = [
        f"# Rencana Adegan — Bab {bab} — {judul}", "",
        "Status: rencana. Naskah belum ditulis.", "",
        "Target kata bab: ____", "",
        "Satu kartu untuk satu adegan. Setiap adegan harus punya konflik dan perubahan.", "",
    ]
    for i in range(1, args.adegan + 1):
        baris += [
            f"## Adegan {i}", "",
            "- POV:",
            "- Lokasi dan waktu:",
            "- Pembuka (gambaran):",
            "- Keinginan:",
            "- Konflik:",
            "- Hasil (ya, tapi / tidak, dan):",
            "- Reaksi:",
            "- Fungsi cerita (plot / karakter / tema / dunia):",
            "- Hook ke adegan berikut:",
            "- Tension 1-10:",
            "- Target kata:",
            "",
            "Catatan:", "", "",
        ]

    baris += [
        "## Cek sebelum menulis", "",
        "- [ ] Setiap adegan punya konflik, bukan hanya informasi.",
        "- [ ] Hasil bukan kemenangan bersih; ada biaya atau komplikasi.",
        "- [ ] Tokoh keluar dari adegan dalam keadaan berbeda.",
        "- [ ] Hook antar adegan membentuk rantai, bukan daftar.",
        "- [ ] Skor tension bergelombang, tidak datar.",
        "- [ ] Total target kata masuk akal untuk posisi bab.",
        "",
    ]

    out = cfg["_akar"] / cfg.get("scenes", "scenes") / f"bab-{bab:02d}.md"
    if out.exists() and not args.force:
        return "ada", out, args.adegan, 0
    tulis(out, "\n".join(baris))
    return "ok", out, args.adegan, 0


def cmd_cards(args):
    cfg = muat(args.dir)
    if args.plan:
        if args.all:
            sys.exit("--plan butuh nomor bab; tidak bisa digabung dengan --all.")
        if args.bab is None:
            sys.exit("Sebutkan nomor bab untuk --plan.")
        if not 1 <= args.adegan <= 12:
            sys.exit("--adegan harus 1-12.")
        status, out, jml, _ = _kartu_rencana(cfg, int(args.bab), args)
        if status == "ada":
            print(f"Sudah ada: {out} (pakai --force untuk menimpa)")
        else:
            print(f"Rencana adegan: {out}")
            print(f"  {jml} adegan")
        return 0

    if args.all:
        nomor = [_nomor_bab(p) for p in berkas_bab(cfg)]
        if not nomor:
            sys.exit("Tidak ada chapters/bab-*.md")
    else:
        if args.bab is None:
            sys.exit("Sebutkan nomor bab atau pakai --all.")
        nomor = [int(args.bab)]

    dibuat = 0
    for bab in nomor:
        status, out, jml, kata = _kartu_bab(cfg, bab, args.force)
        if status == "hilang":
            if not args.all:
                sys.exit(f"Tidak ada {out}")
            print(f"Lewati: {out} tidak ada")
        elif status == "ada":
            print(f"Sudah ada: {out} (pakai --force untuk menimpa)")
        else:
            print(f"Kartu adegan: {out}")
            print(f"  {jml} adegan | {kata} kata")
            dibuat += 1

    if args.all:
        print(f"{dibuat} kartu dibuat.")
    return 0


# ---------------------------------------------------------------- outline

def _angka_kata(teks):
    m = re.search(r"\d[\d.,]*", str(teks))
    if not m:
        return 0
    angka = re.sub(r"[.,]", "", m.group(0))
    return int(angka) if angka else 0


def _angka_tension(teks):
    m = re.search(r"\d+(?:[.,]\d+)?", str(teks))
    return float(m.group(0).replace(",", ".")) if m else None


def _format_angka(n):
    return f"{n:,}".replace(",", ".")


def _kartu_dari_rencana(teks):
    bagian = re.split(r"^## Adegan\s+(\d+)\s*$", teks, flags=re.M)
    kartu = []
    for i in range(1, len(bagian), 2):
        nomor = int(bagian[i])
        isi = re.split(r"^## ", bagian[i + 1], maxsplit=1, flags=re.M)[0]
        data = {"nomor": nomor}
        for baris in isi.splitlines():
            m = re.match(r"^-\s*([^:]+):\s*(.*)$", baris)
            if not m:
                continue
            kunci = m.group(1).strip().lower()
            nilai = m.group(2).strip()
            if kunci == "pov":
                data["pov"] = nilai
            elif kunci.startswith("lokasi"):
                data["lokasi"] = nilai
            elif kunci.startswith("pembuka"):
                data["pembuka"] = nilai
            elif kunci.startswith("keinginan"):
                data["keinginan"] = nilai
            elif kunci.startswith("konflik"):
                data["konflik"] = nilai
            elif kunci.startswith("hasil"):
                data["hasil"] = nilai
            elif kunci.startswith("reaksi"):
                data["reaksi"] = nilai
            elif kunci.startswith("fungsi"):
                data["fungsi"] = nilai
            elif kunci.startswith("hook"):
                data["hook"] = nilai
            elif kunci.startswith("tension"):
                data["tension"] = _angka_tension(nilai)
            elif kunci.startswith("target"):
                data["target"] = _angka_kata(nilai)
        m = re.search(r"^Catatan:[ \t]*(.*)$", isi, re.M)
        if m:
            sisa = isi[m.end():].strip()
            data["catatan"] = " ".join(x for x in (m.group(1).strip(), sisa) if x)
        else:
            data["catatan"] = ""
        kartu.append(data)
    return kartu


def _judul_rencana(teks, bab):
    m = re.search(r"^# Rencana Adegan\s+—\s+Bab\s+\d+\s+—\s+(.+)$", teks, re.M)
    return m.group(1).strip() if m else f"Bab {bab}"


def _judul_kartu(cfg, bab, teks):
    judul = _judul_rencana(teks, bab)
    if judul.startswith("[Judul Bab"):
        p_ch = cfg["_akar"] / cfg["chapters"] / f"bab-{bab:02d}.md"
        if p_ch.exists():
            judul = _judul_bab(p_ch.read_text(encoding="utf-8"), p_ch)
    return judul


def _tanpa_titik(teks):
    return str(teks).strip().rstrip(".").rstrip()


def _tanpa_akhir(teks):
    return str(teks).strip().rstrip(".!?…").rstrip()


def _tanpa_awalan(teks, awalan):
    t = str(teks).strip()
    if t.lower().startswith(awalan.lower() + " "):
        return t[len(awalan):].strip()
    return t


def _akhiri(teks):
    teks = str(teks).strip()
    if not teks or teks.endswith((".", "!", "?", "…", '."', '!"', '?"', '.”', '!”', '?”')):
        return teks
    return teks + "."


def _baris_beat(kartu):
    baris = []
    for x in kartu:
        pov = x.get("pov") or "[POV]"
        lokasi = x.get("lokasi") or "[lokasi]"
        keinginan = _tanpa_akhir(_tanpa_awalan(x.get("keinginan") or "[keinginan]", "ingin"))
        konflik = _tanpa_akhir(_tanpa_awalan(x.get("konflik") or "[konflik]", "tetapi"))
        konflik = _tanpa_akhir(_tanpa_awalan(konflik, "tapi"))
        hasil = _tanpa_akhir(_tanpa_awalan(x.get("hasil") or "[hasil]", "hasil"))
        hook = _akhiri(x.get("hook") or "[hook]")
        pembuka = f" — *{_tanpa_akhir(x['pembuka'])}*" if x.get("pembuka") else ""
        baris.append(
            f"{x['nomor']}. **{pov}** di **{lokasi}**{pembuka}. "
            f"Ingin {keinginan}; tetapi {konflik}; hasil {hasil}. "
            f"Hook: {hook}"
        )
    return baris


def _peringatan_kartu(kartu):
    wajib = [("POV", "pov"), ("keinginan", "keinginan"), ("konflik", "konflik"), ("hasil", "hasil")]
    peringatan = []
    for x in kartu:
        kosong = [label for label, kunci in wajib if not x.get(kunci)]
        if kosong:
            peringatan.append(f"Adegan {x['nomor']}: {', '.join(kosong)} belum diisi.")
    tanpa_target = [x["nomor"] for x in kartu if not x.get("target")]
    if tanpa_target:
        peringatan.append(f"Target kata belum diisi: adegan {', '.join(map(str, tanpa_target))}.")
    return peringatan


def _teks_target(target, lengkap):
    if not target:
        return "target kata belum diisi"
    return f"target{' minimal' if not lengkap else ''} {_format_angka(target)} kata"


def _rentang_tension(nilai):
    if not nilai:
        return "—"
    if min(nilai) == max(nilai):
        return f"{min(nilai):g}"
    return f"{min(nilai):g} → {max(nilai):g}"


def _outline_bab(cfg, bab):
    p = cfg["_akar"] / cfg.get("scenes", "scenes") / f"bab-{bab:02d}.md"
    if not p.exists():
        return "hilang", p, 0, 0

    teks = p.read_text(encoding="utf-8")
    kartu = _kartu_dari_rencana(teks)
    if not kartu:
        return "kosong", p, 0, 0

    judul = _judul_kartu(cfg, bab, teks)

    target = sum(x.get("target", 0) for x in kartu)
    tension = [x["tension"] for x in kartu if x.get("tension") is not None]

    ringkas = [f"{len(kartu)} adegan"]
    ringkas.append(_teks_target(target, all(x.get("target") for x in kartu)))
    if tension:
        ringkas.append(f"tension {_rentang_tension(tension)}")

    baris = [
        f"# Outline Bab {bab} — {judul}", "",
        f"Sumber: `{_relatif(p, cfg['_akar'])}`", "",
        " | ".join(ringkas), "",
        "## Ringkasan", "",
        "| Adegan | POV | Lokasi / waktu | Konflik → hasil | Fungsi | T | Target |",
        "|---:|---|---|---|---|---:|---:|",
    ]
    for x in kartu:
        konflik = x.get("konflik", "")
        hasil = x.get("hasil", "")
        gabung = " → ".join(_tanpa_titik(v) for v in (konflik, hasil) if v) or "—"
        tension_txt = f"{x['tension']:g}" if x.get("tension") is not None else "—"
        target_txt = _format_angka(x["target"]) if x.get("target") else "—"
        baris.append(
            f"| {x['nomor']} | {_sel(x.get('pov') or '—')} | {_sel(x.get('lokasi') or '—')} | "
            f"{_sel(gabung)} | {_sel(x.get('fungsi') or '—')} | {tension_txt} | {target_txt} |"
        )

    baris += ["", "## Beat", ""] + _baris_beat(kartu)

    catatan = [x for x in kartu if x.get("catatan")]
    if catatan:
        baris += ["", "## Catatan", ""]
        for x in catatan:
            baris.append(f"- **Adegan {x['nomor']}:** {x['catatan']}")

    peringatan = _peringatan_kartu(kartu)
    if peringatan:
        baris += ["", "## Peringatan", ""] + [f"- {x}" for x in peringatan]

    baris.append("")

    out = cfg["_akar"] / cfg["output"] / "outline" / f"bab-{bab:02d}.md"
    tulis(out, "\n".join(baris))
    return "ok", out, len(kartu), target


def _outline_buku(cfg):
    folder = cfg["_akar"] / cfg.get("scenes", "scenes")
    berkas = (sorted(folder.glob("bab-*.md"), key=_nomor_bab)
              if folder.exists() else [])
    data = []
    for p in berkas:
        teks = p.read_text(encoding="utf-8")
        kartu = _kartu_dari_rencana(teks)
        if not kartu:
            continue
        bab = _nomor_bab(p)
        target = sum(x.get("target", 0) for x in kartu)
        tension = [x["tension"] for x in kartu if x.get("tension") is not None]
        pov = []
        for x in kartu:
            nama = (x.get("pov") or "").strip()
            if nama and nama not in pov:
                pov.append(nama)
        data.append({
            "bab": bab,
            "judul": _judul_kartu(cfg, bab, teks),
            "kartu": kartu,
            "target": target,
            "tension": tension,
            "pov": pov,
        })

    if not data:
        return "kosong", None, 0, 0, 0

    total = sum(x["target"] for x in data)
    adegan = sum(len(x["kartu"]) for x in data)
    semua_tension = [n for x in data for n in x["tension"]]

    ringkas = [f"{len(data)} bab", f"{adegan} adegan"]
    ringkas.append(_teks_target(total, all(k.get("target") for x in data for k in x["kartu"])))
    if semua_tension:
        ringkas.append(f"tension {_rentang_tension(semua_tension)}")

    baris = [
        f"# Outline Buku — {cfg['title']}", "",
        f"Penulis: {cfg['author']}", "",
        f"Sumber: `{_relatif(folder, cfg['_akar'])}/bab-*.md`", "",
        " | ".join(ringkas), "",
        "## Peta bab", "",
        "| Bab | Judul | Adegan | Target | Tension | POV |",
        "|---:|---|---:|---:|---:|---|",
    ]
    for x in data:
        target_txt = _format_angka(x["target"]) if x["target"] else "—"
        baris.append(
            f"| {x['bab']} | {_sel(x['judul'])} | {len(x['kartu'])} | {target_txt} | "
            f"{_rentang_tension(x['tension'])} | {_sel(', '.join(x['pov']) or '—')} |"
        )

    for x in data:
        target_txt = _teks_target(x["target"], all(k.get("target") for k in x["kartu"]))
        baris += [
            "", f"## Bab {x['bab']} — {x['judul']}", "",
            f"{len(x['kartu'])} adegan | {target_txt} | tension {_rentang_tension(x['tension'])}",
            "",
        ]
        baris += _baris_beat(x["kartu"])

    peringatan = []
    nomor = [x["bab"] for x in data]
    if nomor:
        hilang = sorted(set(range(min(nomor), max(nomor) + 1)) - set(nomor))
        if hilang:
            peringatan.append(f"Tidak ada kartu rencana untuk bab {', '.join(map(str, hilang))}.")
    for x in data:
        for pesan in _peringatan_kartu(x["kartu"]):
            peringatan.append(f"Bab {x['bab']} — {pesan}")
    if peringatan:
        baris += ["", "## Peringatan", ""] + [f"- {p}" for p in peringatan]

    baris.append("")
    out = cfg["_akar"] / cfg["output"] / "outline" / "buku.md"
    tulis(out, "\n".join(baris))
    return "ok", out, len(data), adegan, total


def cmd_outline(args):
    cfg = muat(args.dir)
    if args.book:
        if args.all or args.bab is not None:
            sys.exit("--book berdiri sendiri; jangan gabung dengan nomor bab atau --all.")
        status, out, jml_bab, jml_adegan, target = _outline_buku(cfg)
        if status == "kosong":
            sys.exit("Tidak ada kartu rencana. Jalankan novel cards N --plan dulu.")
        print(f"Outline buku: {out}")
        target_txt = f"target {_format_angka(target)} kata" if target else "target kata belum diisi"
        print(f"  {jml_bab} bab | {jml_adegan} adegan | {target_txt}")
        return 0

    if args.all:
        folder = cfg["_akar"] / cfg.get("scenes", "scenes")
        berkas = sorted(folder.glob("bab-*.md"), key=_nomor_bab) if folder.exists() else []
        if not berkas:
            sys.exit(f"Tidak ada kartu rencana di {folder}. Jalankan novel cards N --plan dulu.")
        nomor = [_nomor_bab(p) for p in berkas]
    else:
        if args.bab is None:
            sys.exit("Sebutkan nomor bab atau pakai --all.")
        nomor = [int(args.bab)]

    dibuat = 0
    for bab in nomor:
        status, out, jml, target = _outline_bab(cfg, bab)
        if status == "hilang":
            if not args.all:
                sys.exit(f"Tidak ada {out}. Jalankan: novel cards {bab} --plan")
            print(f"Lewati: {out} tidak ada")
        elif status == "kosong":
            if not args.all:
                sys.exit(f"{out} tidak punya kartu adegan.")
            print(f"Lewati: {out} tidak punya kartu adegan")
        else:
            print(f"Outline: {out}")
            target_txt = f"target {_format_angka(target)} kata" if target else "target kata belum diisi"
            print(f"  {jml} adegan | {target_txt}")
            dibuat += 1

    if args.all:
        print(f"{dibuat} outline dibuat.")
    return 0


# ---------------------------------------------------------------- pacing

def _skor_tension(cfg, path=None):
    if path:
        p = Path(path)
        if not p.is_absolute():
            p = cfg["_akar"] / p
    else:
        p = cfg["_akar"] / cfg.get("tension", "bible/tension.md")
    skor = {}
    if p.exists():
        for baris in p.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\s*(?:bab[-\s]*)?(\d+)\s*[:=]\s*(\d+(?:[.,]\d+)?)\s*$", baris, re.I)
            if not m:
                continue
            n = int(m.group(1))
            v = float(m.group(2).replace(",", "."))
            if 1 <= v <= 10:
                skor[n] = v
    return skor, p


def _relatif(p, akar):
    try:
        return Path(p).relative_to(akar)
    except ValueError:
        return Path(p)


def _sel(teks):
    return str(teks).replace("|", "\\|")


def _kurva(nilai):
    blok = "▁▂▃▄▅▆▇█"
    i = max(0, min(7, round((nilai - 1) / 9 * 7)))
    return blok[i]


def cmd_pacing(args):
    cfg = muat(args.dir)
    bab = berkas_bab(cfg)
    if not bab:
        sys.exit("Tidak ada chapters/bab-*.md")

    skor, sumber = _skor_tension(cfg, args.tension)
    data = []
    for p in bab:
        teks = p.read_text(encoding="utf-8")
        n = _nomor_bab(p)
        m = metrik(teks)
        d = dialog(teks)
        k = len(teks.split())
        rasio = 100 * sum(len(x.split()) for x in d) / k if k else 0
        data.append({
            "n": n,
            "judul": _judul_bab(teks, p),
            "kata": k,
            "adegan": hitung_adegan(teks),
            "dialog": rasio,
            "rata": m.get("rata", 0),
            "skor": skor.get(n),
        })

    total = sum(x["kata"] for x in data)
    angka = [x["kata"] for x in data]
    median = st.median(angka)
    maks = max(angka)
    adegan = sum(x["adegan"] for x in data)

    baris = [
        f"# Pacing Blueprint — {cfg['title']}", "",
        f"{len(data)} bab, {total} kata, {adegan} adegan. "
        f"Median {median:.0f} kata/bab, rentang {min(angka)}–{maks}.", "",
        "## Tabel bab", "",
        "| Bab | Judul | Kata | Adegan | Dialog | Rata kalimat | Tension |",
        "|---:|---|---:|---:|---:|---:|---:|",
    ]
    for x in data:
        skor_txt = f"{x['skor']:g}" if x["skor"] is not None else "—"
        baris.append(
            f"| {x['n']} | {_sel(x['judul'])} | {x['kata']} | {x['adegan']} | "
            f"{x['dialog']:.0f}% | {x['rata']:.1f} | {skor_txt} |"
        )

    baris += ["", "## Panjang bab", "", "```text"]
    for x in data:
        lebar = max(1, round(x["kata"] / maks * 30)) if maks else 0
        baris.append(f"Bab {x['n']:>2} {'█' * lebar:<30} {x['kata']:>6}")
    baris += ["```", ""]

    baris += [
        "## Kurva tension", "",
    ]
    if skor:
        baris += ["| Bab | Skor | Kurva |", "|---:|---:|---|"]
        for x in data:
            if x["skor"] is None:
                baris.append(f"| {x['n']} | — | |")
            else:
                baris.append(f"| {x['n']} | {x['skor']:g} | {_kurva(x['skor'])} |")
        hilang = [x["n"] for x in data if x["skor"] is None]
        if hilang:
            baris += ["", f"Skor belum diisi: {', '.join(f'bab {n}' for n in hilang)}."]
    else:
        baris += [
            f"Belum ada skor tension di `{_relatif(sumber, cfg['_akar'])}`.",
            "",
            "Isi satu baris per bab, skala 1-10:",
            "",
            "```text",
            "bab-01: 3",
            "bab-02: 4",
            "```",
        ]

    baris += ["", "## Grid struktur (perkiraan)", "",
              "| Posisi | Perkiraan bab | Kata | Peran (isi sendiri) |",
              "|---|---:|---:|---|"]
    posisi = [
        ("Pembuka", 0.00),
        ("Pemicu", 0.10),
        ("Ambang pertama", 0.15),
        ("Komplikasi naik", 0.25),
        ("Midpoint", 0.50),
        ("Titik terendah", 0.72),
        ("Malam tergelap", 0.78),
        ("Klimaks", 0.93),
        ("Resolusi", 1.00),
    ]
    for label, pct in posisi:
        i = len(data) - 1 if pct >= 1 else min(len(data) - 1, round(pct * (len(data) - 1)))
        x = data[i]
        baris.append(f"| {label} | {x['n']} | {x['kata']} | |")

    catatan = []
    if len(data) >= 3:
        for x in data:
            if x["kata"] < 0.65 * median:
                catatan.append(f"Bab {x['n']} pendek: {x['kata']} kata (median {median:.0f}).")
            elif x["kata"] > 1.5 * median:
                catatan.append(f"Bab {x['n']} panjang: {x['kata']} kata (median {median:.0f}).")
    if skor:
        nilai = [x["skor"] for x in data if x["skor"] is not None]
        if len(nilai) >= 3 and st.pstdev(nilai) < 0.8:
            catatan.append("Kurva tension relatif datar. Variasikan tekanan antar bab.")
        if len(nilai) >= 3 and all(v >= 8 for v in nilai):
            catatan.append("Semua skor tension 8+. Pembaca tidak mendapat jeda.")
        for i in range(len(data) - 3):
            jendela = [data[i + j]["skor"] for j in range(3)]
            if all(v is not None for v in jendela) and len(set(jendela)) == 1:
                catatan.append(
                    f"Bab {data[i]['n']}–{data[i + 2]['n']} punya skor tension sama ({jendela[0]:g})."
                )
    if not catatan:
        catatan.append("Tidak ada anomali panjang atau tension yang mencolok.")

    baris += ["", "## Catatan", ""] + [f"- {x}" for x in catatan]
    baris += [
        "",
        "Posisi grid hanya patokan persentase. Sesuaikan dengan struktur dan genre novel.",
        "",
    ]

    out = cfg["_akar"] / cfg["output"] / "pacing.md"
    tulis(out, "\n".join(baris))
    print(f"Pacing: {out}")
    print(f"{len(data)} bab | {total} kata | median {median:.0f} | {adegan} adegan")
    return 0


def check_draft(cfg, path, nomor_bab=None, strict_voice=False):
    """Check one manuscript file.

    Returns ``{"ok", "masalah", "tinjau", "dialog_pendek", "kata", "hash",
    "isi"}``. Only fact, KBBI, and heading errors block; style notes go to
    "tinjau" unless ``strict_voice`` asks for the 2.30 behaviour.

    Raises ``RuntimeError`` when the file is missing, unreadable, not UTF-8,
    or empty.
    """
    path = Path(path)
    try:
        raw = path.read_bytes()
    except FileNotFoundError as e:
        raise RuntimeError(f"Berkas tidak ditemukan: {path}") from e
    except OSError as e:
        raise RuntimeError(f"Gagal membaca berkas {path}: {e}") from e
    try:
        teks = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise RuntimeError(f"Berkas {path.name} bukan teks UTF-8 yang valid: {e}") from e
    if not teks.strip():
        raise RuntimeError(f"Berkas {path.name} kosong.")

    g1, c1 = check_style(cfg, path)
    g2, t2 = cmd_fakta(cfg, path)
    g3, c3 = check_spelling(cfg, path)
    gagal = g1 + g2 + g3

    if nomor_bab is not None:
        judul = re.search(r"^# Bab (\d+) — (.+)$", teks, re.M)
        if judul and int(judul.group(1)) != int(nomor_bab):
            pesan_nomor = "nomor judul tidak cocok dengan nama berkas"
            if pesan_nomor not in gagal:
                gagal.append(pesan_nomor)

    dialog_pendek = "dialog pendek" in c1
    c1 = [x for x in c1 if x != "dialog pendek"]
    tinjau = c1 + t2 + c3
    if strict_voice:
        gagal += c1
        tinjau = t2 + c3
    return {
        "ok": len(gagal) == 0,
        "masalah": gagal,
        "tinjau": tinjau,
        "dialog_pendek": dialog_pendek,
        "kata": len(teks.split()),
        "hash": hashlib.sha256(raw).hexdigest(),
        "isi": teks,
    }


# Name used before 2.31; kept because webui.py and plugins import it.
periksa_berkas = check_draft


def cmd_check(args):
    cfg = muat(args.dir)
    if not DATA.exists():
        print(messages.t("check.no_data"))
    total = 0
    dialog_pendek = 0
    semua = berkas_bab(cfg)
    for nomor, nama in publishing.duplicate_chapters(semua):
        print(messages.t("check.dup_heading", berkas=nama[0]))
        print(messages.t("check.dup_line", nomor=nomor, daftar=", ".join(nama)))
        print(messages.t("check.dup_note", pertama=nama[0]))
        total += 1
    for p in semua:
        hasil = check_draft(cfg, p)
        gagal = hasil["masalah"]
        total += len(gagal)
        if hasil["dialog_pendek"]:
            dialog_pendek += 1
        if args.ringkas and not gagal:
            continue
        status = messages.t("check.ok") if not gagal else messages.t(
            "check.problems", jumlah=len(gagal))
        print(messages.t("check.heading", berkas=p.name, status=status))
        for g in gagal:
            print(f"  - {g}")
        if not args.ringkas:
            for t in hasil["tinjau"]:
                print(f"  tinjau: {t}")
    bolong = publishing.missing_chapters(semua)
    if not args.ringkas and bolong:
        print(messages.t("check.gap",
                         daftar=", ".join(f"bab-{n:02d}" for n in bolong)))

    if not args.ringkas and dialog_pendek:
        print(messages.t("check.short_dialog", jumlah=dialog_pendek))

    if not args.ringkas:
        catatan = catatan_riset(cfg)
        if catatan:
            print(messages.t("check.riset"))
            for x in catatan:
                print(f"  - {x}")

    print("\n" + messages.t("check.total", jumlah=total))
    return 1 if total else 0


def cmd_promote(args):
    cfg = muat(args.dir)
    akar = cfg["_akar"]
    bab = int(args.bab)
    if not (1 <= bab <= 999):
        sys.exit(messages.t("promote.bad_range"))
    draf = akar / "drafts" / f"bab-{bab:02d}.md"
    if not draf.exists():
        sys.exit(messages.t("promote.no_draft", path=draf))

    target = akar / cfg["chapters"] / f"bab-{bab:02d}.md"
    kembar = sorted(p for p in publishing.berkas_bab(cfg)
                    if publishing.chapter_number(p) == bab and p != target)
    if kembar:
        nama = ", ".join(p.name for p in kembar)
        sys.exit(messages.t("promote.duplicate", nomor=bab, daftar=nama))

    try:
        hasil = check_draft(cfg, draf, nomor_bab=bab,
                            strict_voice=getattr(args, "strict_voice", False))
    except RuntimeError as e:
        sys.exit(messages.t("promote.read_failed", pesan=e))

    print(f"== {draf.name} | {'OK' if hasil['ok'] else str(len(hasil['masalah'])) + ' masalah'}")
    for g in hasil["masalah"]:
        print(f"  - {g}")
    for t in hasil["tinjau"]:
        print(f"  tinjau: {t}")

    if hasil["dialog_pendek"]:
        print("  tinjau: dialog pendek (bukan kegagalan)")

    if not hasil["ok"] and not getattr(args, "force", False):
        sys.exit(messages.t("promote.cancelled", jumlah=len(hasil["masalah"]),
                            berkas=draf.name))

    _, hash_kini, _ = publishing.baca_berkas(draf)
    if hash_kini != hasil["hash"]:
        sys.exit(messages.t("promote.changed"))

    try:
        cadangan = buat_snapshot(akar, "sebelum-promote")
        verifikasi_snapshot(akar, cadangan)
    except Exception as e:
        sys.exit(messages.t("promote.snapshot_failed", pesan=e))

    _, hash_akhir, _ = publishing.baca_berkas(draf)
    if hash_akhir != hasil["hash"]:
        sys.exit(messages.t("promote.changed_after"))

    tulis(target, hasil["isi"])
    print(messages.t("promote.done", path=target.relative_to(akar),
                     kata=hasil["kata"], snapshot=cadangan.name))
    return 0


# ---------------------------------------------------------------- konteks

def _potong_kata(teks, maks):
    """Potong teks ke jumlah kata pada batas baris; kembalikan (teks, terpotong)."""
    teks = (teks or "").strip()
    if maks <= 0 or len(teks.split()) <= maks:
        return teks, False
    hasil, kata = [], 0
    for baris in teks.splitlines():
        n = len(baris.split())
        if kata + n > maks:
            break
        hasil.append(baris)
        kata += n
    if not hasil:
        return " ".join(teks.split()[:maks]) + " …", True
    return "\n".join(hasil).rstrip() + "\n\n… dipotong karena anggaran kata.", True


def _bagian_teks(teks, nama, berikut):
    m = re.search(rf"###\s*{nama}\s*\n(.*?)(?=###\s*{berikut}|\Z)", teks, re.S | re.I)
    return m.group(1).strip() if m else ""


def _timeline_sampai(teks, bab):
    """Baris timeline untuk bab <= bab, plus bagian 'Sebelum Bab 1'."""
    hasil = []
    for baris in teks.splitlines():
        m = re.search(r"\bBab\s+(\d+)\b", baris)
        if m and int(m.group(1)) > bab:
            continue
        hasil.append(baris)
    return "\n".join(hasil).strip()


def _benang_terbuka(teks):
    hasil = []
    for baris in teks.splitlines():
        b = baris.strip()
        if not b.startswith("|"):
            continue
        sel = [x.strip() for x in b.strip("|").split("|")]
        if len(sel) < 4 or set("".join(sel)) <= set("-: "):
            continue
        status = sel[-1].lower()
        if any(k in status for k in ("tutup", "selesai", "closed", "done")):
            continue
        hasil.append(b)
    return "\n".join(hasil)


def _nama_glosarium(teks):
    nama = []
    m = re.search(r"^## Nama Tokoh.*?$(.*?)(?=^## |\Z)", teks, re.S | re.M | re.I)
    if not m:
        return nama
    for baris in m.group(1).splitlines():
        if not baris.strip().startswith("-"):
            continue
        isi = baris.strip().lstrip("-").strip()
        isi = re.split(r"\s+[—–-]\s+|\s+\(", isi)[0].strip()
        if isi and isi not in nama:
            nama.append(isi)
    return nama


def _angka_ribuan(teks):
    return sorted(set(re.findall(r"(?<![\d.])\d{1,3}(?:\.\d{3})+(?!\d)", teks)))


def cmd_context(args):
    cfg = muat(args.dir)
    akar = cfg["_akar"]
    bab = int(args.bab)
    if bab < 1:
        sys.exit("Nomor bab harus 1 atau lebih.")

    semua = berkas_bab(cfg)
    sebelum = [p for p in semua if _nomor_bab(p) < bab]
    teks_sebelum = "\n\n".join(baca(p) for p in sebelum)

    rencana_p = akar / cfg.get("scenes", "scenes") / f"bab-{bab:02d}.md"
    bab_p = akar / cfg["chapters"] / f"bab-{bab:02d}.md"
    judul = ""
    if rencana_p.exists():
        judul = _judul_kartu(cfg, bab, baca(rencana_p))
    elif bab_p.exists():
        judul = _judul_bab(baca(bab_p), bab_p)

    def berkas_bible(kunci):
        p = akar / cfg.get(kunci, "")
        return baca(p) if cfg.get(kunci) and p.exists() else ""

    glos = berkas_bible("glossary")
    tim = berkas_bible("timeline")
    threads = baca(akar / "bible" / "plot-threads.md") if (akar / "bible" / "plot-threads.md").exists() else ""
    vcard = berkas_bible("voice_card")
    v = cfg["voice"]

    # Bagian bernomor, masing-masing punya jatah kata.
    bagian = [
        ("Kanon — ejaan, istilah, dan angka tetap",
         glos or "_bible/canon-glossary.md belum ada._", 340),
        ("Timeline sampai bab ini",
         _timeline_sampai(tim, bab) or "_bible/timeline.md belum ada._", 220),
        ("Voice Card — larangan dan batasan",
         "\n".join(x for x in (
             ("Kata dilarang, jangan dipakai sama sekali:\n"
              + _bagian_teks(vcard, "Dilarang", "Dibatasi"))
             if _bagian_teks(vcard, "Dilarang", "Dibatasi") else "",
             (f"Kata dibatasi, maksimal {v['kata_batas']} per 1.000 kata:\n"
              + _bagian_teks(vcard, "Dibatasi", "Bebas"))
             if _bagian_teks(vcard, "Dibatasi", "Bebas") else "",
             f"Ambang mesin: rata-rata {v['rata_min']}-{v['rata_maks']} kata/kalimat, "
             f"stdev minimal {v['sd_min']}, kalimat 30+ kata {v['p30_min']}-{v['p30_maks']}%, "
             f"pembuka unik minimal {v['pembuka_min']}%.",
         ) if x) or "_bible/voice-penulis.md belum ada._", 200),
        ("Benang yang masih terbuka",
         _benang_terbuka(threads) or "_Tidak ada benang terbuka yang tercatat._", 140),
    ]

    if rencana_p.exists():
        kartu = _kartu_dari_rencana(baca(rencana_p))
        baris = []
        for k in kartu:
            ket = " | ".join(x for x in (
                k.get("pov"), k.get("lokasi"), k.get("keinginan"),
                k.get("konflik"), k.get("hasil")) if x)
            target = f" ({k['target']} kata)" if k.get("target") else ""
            baris.append(f"{k['nomor']}. {ket or '[isi]'}{target}")
        isi_rencana = "\n".join(baris) or "_Rencana ada tetapi kartunya kosong._"
    else:
        isi_rencana = (f"_Belum ada rencana untuk bab {bab}._ "
                       f"Buat dengan `novel cards {bab} --plan`.")

    jejak = []
    for p in sebelum:
        t = baca(p)
        jejak.append(
            f"- Bab {_nomor_bab(p)} — {_judul_bab(t, p)} ({len(t.split())} kata) — "
            f"buka: “{_kutip(t, awal=True)}” | tutup: “{_kutip(t, awal=False)}”"
        )
    isi_jejak = "\n".join(jejak) or f"_Belum ada bab sebelum bab {bab}._"

    nama = _daftar_tokoh(cfg) or _nama_glosarium(glos)
    nama_ada = [(n, len(re.findall(r"\b" + re.escape(n.split()[0]) + r"\b", teks_sebelum)))
                for n in nama]
    nama_ada = [(n, c) for n, c in sorted(nama_ada, key=lambda x: (-x[1], x[0])) if c]
    angka_sebelum = _angka_ribuan(teks_sebelum)
    acuan = set(_angka_ribuan(glos + "\n" + tim))
    angka_baris = [f"- {n}" + ("" if n in acuan else "  (belum ada di bible)") for n in angka_sebelum]
    isi_pakai = "\n".join(x for x in (
        ("Nama yang sudah muncul: " + ", ".join(f"{n} ({c}x)" for n, c in nama_ada[:12])) if nama_ada else "",
        "Angka ribuan yang sudah dipakai:\n" + "\n".join(angka_baris) if angka_baris else "",
    ) if x) or "_Belum ada nama atau angka yang tercatat di bab sebelumnya._"

    bagian += [
        (f"Rencana bab {bab}", isi_rencana, 180),
        ("Jejak bab sebelumnya", isi_jejak, 220),
        ("Nama dan angka yang sudah dipakai", isi_pakai, 140),
    ]

    judul_baris = f" — {judul}" if judul else ""
    kepala = [
        f"# Konteks Bab {bab}{judul_baris}", "",
        "Paket konteks untuk menulis bab ini. Semua fakta di bawah diambil dari berkas proyek.",
        "Tulis hanya dari bahan ini dan bible; jangan mengarang fakta di luar itu.", "",
        f"- Novel: {cfg['title']} — {cfg['author']}",
        f"- Bahasa: {cfg['language']}",
        f"- Judul bab: {judul or 'belum ada'}",
        f"- Bab ini: {bab}; bab yang sudah ada: {len(semua)}",
        "- Sumber terakhir diperbarui: "
        + (f"`{sebelum[-1].relative_to(akar)}`" if sebelum else "belum ada bab"),
        "",
    ]
    ekor = [
        "## Sebelum mulai", "",
        f"1. Tulis bab {bab} hanya dengan fakta di atas.",
        "2. Jangan mengubah ejaan nama, istilah, atau angka dari Kanon.",
        "3. Setelah selesai: `novel check` dan perbaiki sampai bersih.",
        "4. Kalau menemukan fakta baru, tambahkan ke bible dulu, baru dipakai di bab.",
        "",
    ]

    # Anggaran kata dihitung dari sisa setelah kepala dan instruksi, supaya
    # total berkas tidak jauh melewati --maks-kata.
    overhead = len("\n".join(kepala + ekor).split())
    sisa = max(args.maks_kata - overhead, 120)
    total_jatah = sum(j for _, _, j in bagian)
    skala = (sisa / total_jatah) if total_jatah > sisa else 1.0
    dipotong = []

    baris = list(kepala)
    for judul_bagian, isi, jatah in bagian:
        isi, kena = _potong_kata(isi, max(30, int(jatah * skala)))
        if kena:
            dipotong.append(judul_bagian)
        baris += [f"## {judul_bagian}", "", isi, ""]
    baris += ekor

    teks = "\n".join(baris).rstrip() + "\n"
    jumlah_kata = len(teks.split())

    if args.cetak:
        print(teks, end="")
    else:
        out = akar / args.out / f"bab-{bab:02d}.md"
        tulis(out, teks)
        print(f"Konteks bab {bab}: {out} ({jumlah_kata} kata)")
        if jumlah_kata > args.maks_kata:
            print(f"Catatan: {jumlah_kata} kata, di atas anggaran {args.maks_kata} "
                  "karena tiap bagian minimal 30 kata.")
        if dipotong:
            print("Dipotong karena anggaran: " + ", ".join(dipotong))
            print(f"Naikkan dengan --maks-kata (sekarang {args.maks_kata}).")
    return 0


# ---------------------------------------------------------------- doctor

def cmd_doctor(args):
    ok = True
    for alat in ("pandoc",):
        if shutil.which(alat):
            print(f"ok   {alat}")
        else:
            print(f"GAGAL {alat} tidak ditemukan")
            ok = False
    print(f"{'ok  ' if DATA.exists() else 'WARN'} kbbi: {DATA.name}")
    try:
        cfg = muat(args.dir)
        jalur_aktif = cfg.get("_paths") or project_paths.resolve_paths(cfg["_akar"])
        label_cfg = jalur_aktif.project_file.relative_to(cfg["_akar"]).as_posix()
        print(f"ok   {label_cfg}: {cfg['title']}")
        for k in ("glossary", "timeline", "voice_card"):
            p = cfg["_akar"] / cfg[k]
            print(f"{'ok  ' if p.exists() else 'WARN'} {k}: {p.name}")
        print(f"ok   {len(berkas_bab(cfg))} bab")
        publishing.cek(cfg)
    except SystemExit:
        ok = False
    print("Siap." if ok else "Perbaiki item di atas.")
    return 0 if ok else 1


# ---------------------------------------------------------------- main

# Perintah yang menulis ke folder proyek: dijalankan di bawah kunci_proyek supaya
# Web UI dan CLI tidak saling menimpa. Perintah baca dan perintah jaringan
# (detect) sengaja tidak dikunci karena bisa berjalan lama.
PERINTAH_MENULIS = frozenset({
    # menulis ke output/, snapshot, atau drafts/. "check" hanya membaca.
    # "write" menulis drafts/bab-NN.md lalu memanggil context; lock reentrant
    # membuat context (yang juga mengunci bila berdiri sendiri) aman di dalamnya.
    "build", "cards", "cold-read", "context", "kit", "outline", "package",
    "migrate-ncw", "pacing", "pdf", "pitch", "promote", "report", "review",
    "riset", "serial",
    "sinopsis", "snapshot", "write",
})


def _jalankan(args):
    """Jalankan satu perintah yang sudah diparse, dengan lock bila perlu."""
    akar = Path(str(Path(getattr(args, "dir", ".")).resolve()))
    # `init` and `adopsi` have their own --lang for the book, so only the
    # global flag counts for terminal messages (stored as message_lang).
    messages.select(getattr(args, "message_lang", None), messages.project_language(akar))
    nama = getattr(args, "cmd", "")
    pakai_lock = nama in PERINTAH_MENULIS and project_paths.projects_present(akar)
    if not pakai_lock:
        hasil = args.func(args)
        return hasil if isinstance(hasil, int) else 0
    tunggu = float(os.environ.get("NOVEL_LOCK_TIMEOUT", "30"))
    with publishing.kunci_proyek(akar, tunggu=tunggu):
        hasil = args.func(args)
    return hasil if isinstance(hasil, int) else 0


def _lang_global(argumen):
    """Read --lang only when it comes before the subcommand.

    `init` and `adopsi` reuse the name for the book language, so a `--lang`
    after the subcommand must not change terminal messages.
    """
    nilai = []
    i = 0
    while i < len(argumen):
        a = argumen[i]
        if a.startswith("--lang="):
            nilai.append(a.split("=", 1)[1])
        elif a == "--lang" and i + 1 < len(argumen):
            nilai.append(argumen[i + 1])
            i += 1
        elif a.startswith("-"):
            if a == "--dir" and i + 1 < len(argumen):
                i += 1
        else:
            return nilai[0] if nilai else None
        i += 1
    return nilai[0] if nilai else None


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="novel",
        description="Novel Co-Writer: bible, pemeriksa suara dan fakta, kit, dan ekspor.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Contoh:\n"
            "  novel init ./buku --title \"Judul\" --author \"Nama\"\n"
            "  novel check\n"
            "  novel build\n"
            "  novel report"
        ),
    )
    ap.add_argument("--dir", default=".", help="akar proyek novel (default: direktori saat ini)")
    ap.add_argument("--lang", help="bahasa pesan terminal: id atau en "
                                   "(default: NOVEL_LANG, lalu language di .ncw/project.json atau novel.json)")
    ap.add_argument("--version", action="version", version=f"novel-co-writer {VERSI}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser(
        "init",
        help="buat proyek novel baru",
        description="Membuat struktur proyek, .ncw/ berisi konfigurasi, dan template bible.",
        epilog="Contoh: novel init ./buku --title \"Judul\" --author \"Nama\" --lang id",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("folder", help="folder tujuan; harus kosong atau belum ada")
    p.add_argument("--title", required=True, help="judul novel")
    p.add_argument("--author", required=True, help="nama penulis")
    p.add_argument("--lang", default="id", help="kode bahasa (default: id)")
    p.add_argument("--date", default="2026-01-01", help="tanggal mulai atau terbit (YYYY-MM-DD)")
    p.add_argument("--vendored", action="store_true",
                   help="salin kode dan data ke proyek agar bisa jalan tanpa pemasangan")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser(
        "adopsi",
        help="pakai folder proyek lama tanpa konfigurasi",
        description=("Membuat .ncw/ (project.json, codex.json, publishing.json) untuk "
                     "folder yang sudah berisi chapters/ atau bible/, tanpa mengubah naskah."),
        epilog='Contoh: novel adopsi ~/novel/buku-lama --author "Nama"',
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("folder", nargs="?", default=".",
                   help="folder proyek lama (default: direktori saat ini)")
    p.add_argument("--title", help="judul; default dibaca dari outline.md atau nama folder")
    p.add_argument("--author", help="penulis; default dari skrip build atau 'Penulis'")
    p.add_argument("--lang", default="id", help="kode bahasa (default: id)")
    p.add_argument("--date", help="tanggal ISO (default: hari ini)")
    p.set_defaults(func=cmd_adopsi)

    p = sub.add_parser(
        "migrate-ncw",
        help="pindahkan proyek lama ke direktori .ncw/",
        description=("Memindahkan novel.json, publishing.json, dan riwayat ke dalam "
                     ".ncw/ agar konfigurasi ikut pindah bersama folder buku. "
                     "Proyek yang sudah memakai .ncw/ ditolak."),
        epilog="Contoh: novel migrate-ncw   |   novel migrate-ncw ~/novel/buku --dry-run",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("folder", nargs="?", default=".",
                   help="akar proyek lama (default: direktori saat ini)")
    p.add_argument("--dry-run", action="store_true",
                   help="tampilkan rencana migrasi tanpa menulis apa pun")
    p.set_defaults(func=cmd_migrate_ncw)

    p = sub.add_parser(
        "build",
        help="bangun md, docx, epub",
        description="Menghasilkan output/buku.md, buku.docx, dan buku.epub dari chapters/.",
        epilog="Butuh pandoc. Sampul dan materi depan diambil dari publishing.json.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.set_defaults(func=cmd_build)

    p = sub.add_parser(
        "check",
        help="cek voice dan fakta",
        description="Memeriksa ritme, kata terlarang, KBBI/EYD, dan fakta di semua bab.",
        epilog="Kode keluar 1 bila ada kegagalan. Catatan tidak menggagalkan.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--ringkas", action="store_true", help="hanya tampilkan bab yang bermasalah")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser(
        "compare",
        help="bandingkan dua versi",
        description="Membandingkan kata, metrik, dialog, angka, dan nama antara dua berkas.",
        epilog="Contoh: novel compare chapters/bab-06.md drafts/bab-06-baru.md --ketat",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("lama", help="berkas versi lama")
    p.add_argument("baru", help="berkas versi baru")
    p.add_argument("--ketat", action="store_true", help="gagal bila dialog berubah atau panjang di luar 90-110%%")
    p.add_argument("--maks", type=int, default=12, help="batas baris yang ditampilkan (default: 12)")
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser(
        "kit",
        help="buat kerangka kit menulis ulang",
        description="Membuat rewrite-kit/bab-N.md berisi beat kosong, dialog, angka, dan nama.",
        epilog="Lengkapi beat dan larangan sebelum diberikan ke penulis.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", type=int, help="nomor bab, misalnya 6")
    p.add_argument("--force", action="store_true", help="timpa kit yang sudah ada")
    p.set_defaults(func=cmd_kit)

    p = sub.add_parser(
        "doctor",
        help="cek prasyarat",
        description="Memeriksa pandoc, novel.json, bible, sampul, epubcheck, dan mesin PDF.",
        epilog="Peringatan tidak menggagalkan. Hanya pandoc dan novel.json yang wajib.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser(
        "riset",
        help="ledger dan brief riset",
        description="Menampilkan ringkasan ledger riset, atau membuat brief untuk satu bab.",
        epilog="Contoh: novel riset 13   |   novel riset",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", nargs="?", type=int, help="nomor bab untuk membuat brief")
    p.add_argument("--force", action="store_true", help="timpa brief yang sudah ada")
    p.set_defaults(func=cmd_riset)

    p = sub.add_parser(
        "snapshot",
        help="snapshot dan restore",
        description="Menyimpan salinan chapters/ dan bible/ ke revisions/, atau memulihkannya.",
        epilog="Contoh: novel snapshot --label sebelum-revisi   |   novel snapshot --list",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--list", action="store_true", help="tampilkan daftar snapshot")
    p.add_argument("--restore", metavar="NAMA", help="pulihkan snapshot berdasarkan nama")
    p.add_argument("--force", action="store_true", help="izinkan restore menimpa berkas")
    p.add_argument("--label", help="label tambahan untuk nama snapshot")
    p.set_defaults(func=cmd_snapshot)

    p = sub.add_parser(
        "cold-read",
        help="siapkan bacaan untuk pembaca baru",
        description="Membuat berkas berisi teks bab dan pertanyaan untuk pembaca tanpa konteks.",
        epilog="Contoh: novel cold-read 13",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", type=int, help="nomor bab")
    p.set_defaults(func=cmd_cold_read)

    p = sub.add_parser(
        "review",
        help="checklist dan metrik review bab",
        description="Membuat checklist struktur, prosa, kontinuitas, dan tension map untuk satu bab.",
        epilog="Contoh: novel review 13",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", type=int, help="nomor bab")
    p.set_defaults(func=cmd_review)

    p = sub.add_parser(
        "cards",
        help="kartu adegan untuk naskah atau rencana",
        description="Memecah bab menjadi adegan, atau membuat kartu rencana sebelum bab ditulis.",
        epilog="Contoh: novel cards 13   |   novel cards 13 --plan --adegan 4 --judul \"Hujan\"",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", nargs="?", type=int, help="nomor bab")
    p.add_argument("--all", action="store_true", help="buat kartu untuk semua bab")
    p.add_argument("--plan", action="store_true", help="buat kartu rencana di scenes/, tanpa naskah")
    p.add_argument("--adegan", type=int, default=3, help="jumlah kartu rencana (default: 3)")
    p.add_argument("--judul", help="judul bab untuk kartu rencana")
    p.add_argument("--force", action="store_true", help="timpa kartu yang sudah ada")
    p.set_defaults(func=cmd_cards)

    p = sub.add_parser(
        "outline",
        help="ringkas kartu rencana menjadi outline bab",
        description="Menggabungkan kartu di scenes/bab-NN.md menjadi satu halaman outline.",
        epilog="Contoh: novel outline 13   |   novel outline --all",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", nargs="?", type=int, help="nomor bab")
    p.add_argument("--all", action="store_true", help="buat outline untuk semua kartu rencana")
    p.add_argument("--book", action="store_true", help="gabungkan semua kartu menjadi outline buku")
    p.set_defaults(func=cmd_outline)

    p = sub.add_parser(
        "pacing",
        help="blueprint pacing seluruh buku",
        description="Membuat tabel panjang bab, adegan, dialog, kurva tension, dan grid struktur.",
        epilog="Contoh: novel pacing   |   novel pacing --tension bible/tension.md",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--tension", metavar="BERKAS", help="berkas skor tension (default: bible/tension.md)")
    p.set_defaults(func=cmd_pacing)

    p = sub.add_parser(
        "context",
        help="paket konteks untuk menulis satu bab",
        description=(
            "Menyusun satu berkas konteks untuk bab N: kanon, timeline sampai N, voice card, "
            "benang terbuka, rencana bab, dan jejak bab sebelumnya."
        ),
        epilog=(
            "Contoh: novel context 13\n"
            "        novel context 13 --maks-kata 2000\n"
            "        novel context 13 --cetak"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", type=int, help="nomor bab yang akan ditulis")
    p.add_argument("--maks-kata", type=int, default=1200,
                   help="anggaran kata paket konteks (default: 1200)")
    p.add_argument("--out", default="output/konteks",
                   help="folder keluaran (default: output/konteks)")
    p.add_argument("--cetak", action="store_true", help="cetak ke layar, tanpa menulis berkas")
    p.set_defaults(func=cmd_context)

    p = sub.add_parser(
        "promote",
        help="validasi dan promosikan draf ke chapters/",
        description=(
            "Memeriksa fakta dan KBBI pada drafts/bab-NN.md, membuat snapshot "
            "terverifikasi, lalu mempromosikannya ke chapters/bab-NN.md. Saran gaya "
            "hanya ditampilkan; pakai --strict-voice untuk menjadikannya gerbang."
        ),
        epilog="Contoh: novel promote 13   |   novel promote 13 --strict-voice   |   "
               "novel promote 13 --force",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", type=int, help="nomor bab yang akan dipromosikan")
    p.add_argument("--strict-voice", action="store_true",
                   help="perlakukan saran gaya (ritme, em dash, kurung, kapital) sebagai galat")
    p.add_argument("--force", action="store_true",
                   help="tetap promosikan meski ada temuan check (tidak disarankan)")
    p.set_defaults(func=cmd_promote)

    publishing.register(sub)
    detect.register(sub)
    writer.register(sub)

    args = ap.parse_args(argv)
    args.message_lang = messages.begin(
        _lang_global(sys.argv[1:] if argv is None else argv))
    return _jalankan(args)

def run(argv=None):
    """Jalankan CLI di dalam proses, tanpa mematikan pemanggil.

    Kembalikan ``(kode, stdout, stderr)``. Web UI memakai ini supaya pesan,
    kode keluar, dan efek sampingnya identik dengan terminal. ``SystemExit``
    dari ``sys.exit("...")`` dan argparse ditangkap, bukan dibiarkan mematikan
    proses server.
    """
    argumen = list(sys.argv[1:] if argv is None else argv)
    keluar, galat = io.StringIO(), io.StringIO()
    kode = 0
    with contextlib.redirect_stdout(keluar), contextlib.redirect_stderr(galat):
        try:
            kode = main(argumen)
        except SystemExit as e:
            pesan = e.code
            if isinstance(pesan, int) or pesan is None:
                kode = int(pesan or 0)
            else:
                print(pesan, file=sys.stderr)
                kode = 1
        except TimeoutError as e:
            print(f"Gagal: {e}", file=sys.stderr)
            kode = 1
        except BrokenPipeError:
            kode = 2
        except (OSError, shutil.Error, RuntimeError) as e:
            print(f"Gagal: {e}", file=sys.stderr)
            kode = 1
    return int(kode or 0), keluar.getvalue(), galat.getvalue()


if __name__ == "__main__":
    sys.exit(main())
