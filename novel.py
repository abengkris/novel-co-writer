#!/usr/bin/env python3
# language: en
"""Novel Co-Writer: one tool for writing a novel consistently.

Commands:
    python3 novel.py init <folder> --title "..." --author "..." [--lang id]
    python3 novel.py doctor
    python3 novel.py build
    python3 novel.py check [--ringkas]
    python3 novel.py compare lama.md baru.md [--ketat]
    python3 novel.py kit 6

Every command runs from the novel project root (the folder that holds .ncw/,
or novel.json for legacy projects).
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
import shlex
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
import tui
import onboarding
import story
import findings as contract
import arc as arcs
import dialogue as dialogs
import scene as scenes_mod
import timeline as timeline_mod
import voice as voice_mod
import emotion as emotion_mod
import revision as revision_mod
import context as context_mod
import tokens as tokens_mod
import usage as usage_mod

AKAR = Path(__file__).resolve().parent
VERSION = "2.42.0"
# A hung external tool must not hold the CLI or an HTTP thread forever.
PANDOC_TIMEOUT = 300


def _aset(name):
    kandidat = [
        Path(__file__).resolve().parent / name,
    ]
    for akar in project_paths.data_share_dirs():
        kandidat.append(akar / name)
    for k in kandidat:
        if k.exists():
            return k
    return kandidat[0]


TEMPLATE = _aset("templates")
DATA = _aset("data") / "kbbi-wordlist.json"

BAWAAN = publishing.PROJECT_DEFAULTS  # satu sumber dengan publishing/detect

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


# ---------------------------------------------------------------- utilities

def baca(path):
    return Path(path).read_text(encoding="utf-8")


def write(path, teks):
    # One atomic-write implementation for the CLI and Web UI (see publishing.write_atomic).
    publishing.write_atomic(path, teks)


def load(project="."):
    akar = Path(project).resolve()
    jalur = project_paths.resolve_paths(akar)
    # Direct callers (Web UI, tests) do not go through the CLI, so the project
    # language is chosen here; --lang/NOVEL_LANG still wins in messages.use_project.
    messages.use_project(messages.project_language(akar))
    if not jalur.project_file.is_file():
        sys.exit(messages.t("common.no_novel"))
    # `publishing.load_json` gives an error that names the file and line, so
    # broken JSON in `.ncw/project.json` is as clear as in novel.json.
    data = publishing.load_json(jalur.project_file)
    if not isinstance(data, dict):
        sys.exit(messages.t("common.no_novel"))
    if jalur.has_ncw:
        # `.ncw/` mode keeps the codex in its own file.
        codex = publishing.load_json(jalur.codex_file) if jalur.codex_file.is_file() else []
    else:
        codex = data.pop("codex", None)
    cfg = publishing.merge(BAWAAN, data)
    # Merge it back so older callers still see `cfg["codex"]` without knowing
    # the layout. Legacy mode already carries it inside novel.json.
    if isinstance(codex, list) and codex:
        cfg["codex"] = codex
    cfg["_akar"] = akar
    cfg["_paths"] = jalur
    return cfg


def words(s):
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
        content = m.group(0)[1:-1]
        if m.group(0)[0] == "'":
            if not (content and content[-1] in ".,!?…—-" and _is_sentence_start(t, m.start())):
                return m.group(0)
        d.append(content.strip())
        return " "

    n = QUOTE_RE.sub(dialogue, t)
    return t, n, [x for x in d if x]


def chapter_files(cfg):
    return publishing.chapter_files(cfg)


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

    value = {
        "{{TITLE}}": args.title,
        "{{AUTHOR}}": args.author,
        "{{LANG}}": args.lang,
        "{{DATE}}": args.date,
    }
    for src in sorted(TEMPLATE.rglob("*")):
        if src.is_dir():
            continue
        rel = src.relative_to(TEMPLATE)
        if rel.as_posix() == "publishing.json":
            continue  # written to .ncw/publishing.json below, not to the root
        teks = src.read_text(encoding="utf-8")
        for a, b in value.items():
            teks = teks.replace(a, b)
        write(dest / rel, teks)

    cfg = dict(BAWAAN)
    cfg.update({
        "title": args.title,
        "author": args.author,
        "language": args.lang,
        "date": args.date,
        "uuid": f"urn:uuid:{uuid.uuid4()}",
        # Fresh projects offer the guided Start flow until it is finished or skipped.
        "onboarding": {"step": "basics", "done": False, "skipped": False, "answers": {}},
    })
    # New projects use `.ncw/` from the start. An empty codex is written as `[]`
    # so its location is clear and need not be guessed on first fill.
    codex_awal = cfg.pop("codex", [])
    if not isinstance(codex_awal, list):
        codex_awal = []
    jalur = project_paths.init_ncw(dest)
    project_paths.write_json(jalur / project_paths.PROJECT_FILE, cfg)
    project_paths.write_json(jalur / project_paths.CODEX_FILE, codex_awal)
    sumber_pub = TEMPLATE / "publishing.json"
    if sumber_pub.is_file():
        teks = sumber_pub.read_text(encoding="utf-8")
        for a, b in value.items():
            teks = teks.replace(a, b)
        write(jalur / project_paths.PUBLISHING_FILE, teks)
    project_paths.write_json(jalur / project_paths.WORKSPACE_FILE, {})

    write(dest / ".gitignore",
          "output/\ndrafts/\nrewrite/\nrevisions/\n"
          ".novel.lock\n.novel.lock.hold\n*.novel-tmp\n")
    if args.vendored:
        for name in ("novel.py", "publishing.py", "detect.py", "writer.py",
                     "messages.py", "project_paths.py", "tui.py", "onboarding.py",
                     "story.py", "findings.py",
                     "arc.py", "dialogue.py",
                     "scene.py", "timeline.py",
                     "voice.py", "emotion.py",
                     "revision.py", "context.py",
                     "tokens.py", "retry.py",
                     "usage.py", "dashboard.py"):
            src = AKAR / name
            if src.exists():
                shutil.copy2(src, dest / name)
        if (AKAR / "data").exists():
            shutil.copytree(AKAR / "data", dest / "data", dirs_exist_ok=True)
    print(messages.t("init.done", path=dest))
    print(messages.t("init.ncw"))
    print(messages.t("init.next"))
    perintah = "python3 novel.py"
    for i in range(1, 3):
        print(messages.t(f"init.step{i}"))
    for i in (3, 4):
        print(messages.t(f"init.step{i}", perintah=perintah))


def cmd_start(args):
    folder = Path(args.folder).resolve()
    jalur = project_paths.resolve_paths(folder)
    if not jalur.project_file.is_file():
        if not (args.title and args.author):
            sys.exit(messages.t("cli.start_needs_project", path=folder))
        cmd_init(argparse.Namespace(
            folder=str(folder), title=args.title, author=args.author,
            lang=args.lang or "id", date=args.date or "2026-01-01",
            vendored=False))
    st = onboarding.state(folder)
    if args.skip:
        onboarding.skip(folder)
        print(messages.t("cli.start_skipped"))
        return 0
    if st["done"]:
        print(messages.t("cli.start_already"))
        return 0
    answers = {
        "title": args.title, "author": args.author, "genre": args.genre,
        "target_words": args.target, "premise": args.premise,
        "character_name": args.character, "character_desire": args.desire,
        "character_flaw": args.flaw, "conflict": args.conflict,
        "chapter_title": args.chapter_title, "opening_line": args.opening,
    }
    try:
        st, written = onboarding.run(folder, answers)
    except onboarding.OnboardingError as e:
        print(messages.t("cli.start_invalid", galat=e.code))
        return 2
    if written:
        print(messages.t("cli.start_written", daftar=", ".join(written)))
    if st["done"]:
        print(messages.t("cli.start_done"))
    else:
        print(messages.t("cli.start_step",
                         step=messages.t("onboard.step." + st["step"])))
        print(messages.t("cli.start_next", path=folder))
    return 0


def _deteksi_metadata(akar):
    """Read the title/author/uuid already mentioned in outline.md or the build scripts."""
    title = penulis = uuid_ada = ""
    outline = akar / "outline.md"
    if outline.is_file():
        for line in outline.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"^#\s+(.+)$", line)
            if m:
                title = re.sub(r"^Outline\s*[—–-]\s*", "", m.group(1).strip())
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
    return title, penulis, uuid_ada


def _tambah_gitignore(akar):
    jalur = akar / ".gitignore"
    butuh = ["output/", "drafts/", "rewrite/", "revisions/",
             ".novel.lock", ".novel.lock.hold", "*.novel-tmp"]
    old = jalur.read_text(encoding="utf-8").splitlines() if jalur.is_file() else []
    baru = [b for b in butuh if b not in old]
    if not baru and jalur.is_file():
        return
    content = "\n".join(old + baru).strip() + "\n"
    write(jalur, content)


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
        write(ncw / project_paths.PUBLISHING_FILE,
              (TEMPLATE / "publishing.json").read_text(encoding="utf-8"))
    for name in ("output", "drafts", "scenes"):
        (akar / name).mkdir(exist_ok=True)
    _tambah_gitignore(akar)

    bab = sorted((akar / "chapters").glob("bab-*.md"))
    print(messages.t("adopsi.done", path=akar))
    print(messages.t("adopsi.title", nilai=cfg["title"]))
    print(messages.t("adopsi.author", nilai=cfg["author"]))
    print(messages.t("adopsi.uuid", nilai=cfg["uuid"])
          + (messages.t("adopsi.uuid_src") if uuid_ada else ""))
    print(messages.t("adopsi.chapters", jumlah=len(bab)))
    print(messages.t("adopsi.next"))
    perintah = "python3 novel.py"
    print(messages.t("cli.next_check", perintah=perintah))
    print(messages.t("cli.next_build", perintah=perintah))


# ---------------------------------------------------------------- migrate

def _copy_verified(sumber, tujuan):
    """Copy a file, then confirm the contents are identical before the source is removed."""
    tujuan.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(sumber, tujuan)
    if sumber.read_bytes() != tujuan.read_bytes():
        raise RuntimeError(f"Salinan tidak cocok: {sumber} -> {tujuan}")
    return tujuan


def _copy_tree(sumber, tujuan):
    """Copy a whole directory with verification, without removing the source.

    The caller removes the source only after the directory swap succeeds, so a
    midway failure never loses the old history data.
    """
    if not sumber.is_dir():
        return 0
    jumlah = 0
    for p in sorted(sumber.rglob("*")):
        if p.is_dir():
            continue
        rel = p.relative_to(sumber)
        _copy_verified(p, tujuan / rel)
        jumlah += 1
    return jumlah


def cmd_migrate_ncw(args):
    """Move a legacy-mode project to the ``.ncw/`` layout without losing data."""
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
        print(messages.t("cli.migrate_project"))
        if sumber.legacy_publishing_file.is_file():
            print(messages.t("cli.migrate_publishing"))
        if sumber.legacy_history_dir.is_dir():
            jumlah = sum(1 for p in sumber.legacy_history_dir.rglob("*") if p.is_file())
            print(messages.t("cli.migrate_history", jumlah=jumlah))
        print(messages.t("migrate.preview_next"))
        return 0

    # Write to a temporary folder first: if an error happens midway, the old
    # project stays intact and keeps running as usual.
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
            _copy_verified(sumber.legacy_publishing_file,
                                 sementara / project_paths.PUBLISHING_FILE)
        if sumber.legacy_history_dir.is_dir():
            _copy_tree(sumber.legacy_history_dir,
                          sementara / project_paths.HISTORY_DIR)

        # Final verification before announcing success.
        for name in (project_paths.PROJECT_FILE, project_paths.CODEX_FILE,
                     project_paths.WORKSPACE_FILE):
            if not (sementara / name).is_file():
                raise RuntimeError(f"Berkas hasil migrasi hilang: {name}")
        project_paths.read_json(sementara / project_paths.PROJECT_FILE, {})
        if json.loads((sementara / project_paths.PROJECT_FILE).read_text(
                encoding="utf-8")) != meta:
            raise RuntimeError("project.json hasil migrasi tidak cocok")

        tujuan = akar / project_paths.NCW_DIR
        os.replace(sementara, tujuan)
    except Exception as e:
        shutil.rmtree(sementara, ignore_errors=True)
        sys.exit(messages.t("migrate.gagal", galat=e))

    # Only now may the old files be removed: `.ncw/` already holds everything.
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
    cfg = load(args.dir)
    akar = cfg["_akar"]
    bab = chapter_files(cfg)
    if not bab:
        sys.exit(messages.t("cli.no_chapters"))
    if not shutil.which("pandoc"):
        print(messages.t("cli.build_needs_pandoc"))
        print(messages.t("cli.build_install_pandoc"))
        return 2

    pub = publishing.load_publishing(cfg)
    gagal, saran = publishing.check_images(cfg, pub)
    for line in saran:
        print(line)
    if gagal:
        for line in gagal:
            print(messages.t("cli.failed"), line)
        print(messages.t("cli.build_fix_images"))
        return 1
    parts = publishing.assemble_parts(cfg, pub)
    content = publishing.assemble_body(cfg, pub)

    out = akar / cfg["output"]
    out.mkdir(exist_ok=True)
    name = cfg.get("basename", "buku")
    md_path = out / f"{name}.md"
    write(md_path, f"# {cfg['title']}\n\n\n" + content + "\n")

    cover = akar / pub.get("cover", "assets/cover.jpg")
    with tempfile.TemporaryDirectory() as tmp:
        # One input file per chapter: pandoc splits the EPUB at every H1, so the
        # navigation gets one entry per chapter instead of one giant document.
        part_files = []
        for urutan, (nama_berkas, teks) in enumerate(parts):
            path = Path(tmp) / f"{urutan:02d}-{nama_berkas}"
            path.write_text(teks + "\n", encoding="utf-8")
            part_files.append(str(path))
        masukan = part_files or [str(Path(tmp) / "isi.md")]

        docx_masukan = masukan
        if cover.exists():
            docx_cover = Path(tmp) / "00-cover.md"
            docx_cover.write_text(f"![]({cover}){{width=12cm}}\n", encoding="utf-8")
            docx_masukan = [str(docx_cover)] + masukan

        docx = out / f"{name}.docx"
        docx_cmd = [
            "pandoc", *docx_masukan, "-o", str(docx),
            "--metadata", f"title={cfg['title']}",
            "--metadata", f"author={cfg['author']}",
            "--metadata", f"date={cfg['date']}",
            "--metadata", f"lang={cfg['language']}",
        ]
        try:
            subprocess.run(docx_cmd, check=True, capture_output=True, text=True,
                           timeout=PANDOC_TIMEOUT)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
            return _pandoc_failed(out, name, docx_cmd, e)
        tambah_pagebreak(docx)

        epub = out / f"{name}.epub"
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
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True,
                           timeout=PANDOC_TIMEOUT)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
            return _pandoc_failed(out, name, cmd, e)
        publishing.add_epub_metadata(epub, pub)

    valid, keluaran = publishing.validate_epub(epub)
    if valid is None:
        print(messages.t("cli.epubcheck_absent"))
    elif valid:
        print(messages.t("cli.epubcheck_valid"))
    else:
        print(keluaran[-2000:])
        print(messages.t("cli.epubcheck_problem"))
        return 1

    print(messages.t("cli.build_size", label="md  ", ukuran=md_path.stat().st_size))
    print(messages.t("cli.build_size", label="docx", ukuran=docx.stat().st_size))
    print(messages.t("cli.build_size", label="epub", ukuran=epub.stat().st_size))
    print(messages.t("cli.build_total", bab=len(bab),
                     kata=sum(len(p.read_text(encoding='utf-8').split()) for p in bab)))


def _pandoc_failed(out, name, cmd, exc):
    """Write the failed pandoc command and its output to a log; return 1."""
    log_path = out / f"{name}.build.log"
    log = "$ " + " ".join(shlex.quote(x) for x in cmd) + "\n\n"
    log += (getattr(exc, "stdout", "") or "") + "\n"
    log += (getattr(exc, "stderr", "") or "") + "\n"
    write(log_path, log)
    kode = getattr(exc, "returncode", None)
    if kode is None:
        kode = messages.t("cli.build_pandoc_timeout", detik=PANDOC_TIMEOUT)
    print(messages.t("cli.build_pandoc_failed", kode=kode))
    print(messages.t("cli.build_pandoc_log", path=log_path))
    return 1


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

def card_section(teks, name, berikut):
    m = re.search(rf"### {name}\s*(.*?)(?=### {berikut}|\Z)", teks, re.S | re.I)
    if not m:
        return []
    content = re.sub(r"[`*]", "", m.group(1))
    raw_words = [k.strip().lower() for k in re.split(r"[,\n]", content)]
    return [k for k in raw_words if k and not k.startswith("-") and "." not in k and len(k.split()) <= 3]


def check_spelling(cfg, path):
    if not DATA.exists():
        return [], []
    data = json.loads(DATA.read_text(encoding="utf-8"))
    allow = set()
    p_allow = cfg["_akar"] / cfg.get("allowlist", "allowlist.txt")
    if p_allow.exists():
        for line in p_allow.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                allow.add(line.split("|")[0].strip().lower())

    teks = baca(path)
    _, nar, dia = split_text(teks)
    gagal, catatan = [], []
    for salah, benar in data.items():
        if salah in allow:
            continue
        for m in re.finditer(r"\b" + re.escape(salah) + r"\b", nar, re.I):
            line = nar.count("\n", 0, m.start()) + 1
            kutip = teks.splitlines()[line - 1].strip() if line <= len(teks.splitlines()) else ""
            gagal.append(f"KBBI: '{salah}' -> '{benar}'"
                         + (messages.t("check.kbbi_narasi", nomor=line, kutip=kutip[:72])
                            if kutip else messages.t("check.kbbi_narasi_saja", nomor=line)))
        for d in dia:
            if re.search(r"\b" + re.escape(salah) + r"\b", d, re.I):
                catatan.append(messages.t("check.note.kbbi_dialog", salah=salah, benar=benar))
                break
    return gagal, catatan


def _where(teks, m, sumber=None):
    """Location suffix for a finding: ' — line N: the text of that line'."""
    if not m:
        return ""
    dasar = sumber if sumber is not None else teks
    nomor = dasar.count("\n", 0, m.start()) + 1
    original_lines = teks.splitlines()
    kutip = original_lines[nomor - 1].strip() if nomor <= len(original_lines) else ""
    if len(kutip) > 72:
        s = max(0, m.start() - dasar.rfind("\n", 0, m.start()) - 20)
        kutip = kutip[s:s + 72].strip()
    return (messages.t("check.lokasi", nomor=nomor, kutip=kutip) if kutip
            else messages.t("check.lokasi_saja", nomor=nomor))


def _style_findings(nar, teks):
    """Return advisory notes about prose style. Nothing here blocks a draft."""
    catatan = []

    def note(key, pola, sumber=nar):
        m = re.search(pola, sumber, re.I)
        if m:
            catatan.append(messages.t(key) + _where(teks, m, sumber))

    note("check.note.saya", r"\bsaya\b")
    note("check.note.em_dash", r"—")
    note("check.note.brackets", r"[()]")
    m = CAPITAL_TAG.search(teks)
    if m:
        catatan.append(messages.t("check.note.capital_tag") + _where(teks, m))
    return catatan


def check_style(cfg, path, ringkas=False):
    """Return (blocking errors, design notes) for one manuscript file.

    Only missing narration blocks here. Voice-card bans, rhythm, dashes,
    brackets, capitalised tags, and "saya" in narration are design choices
    that belong in the notes list; see docs/audit-validasi.md for why.
    """
    cards = cfg["_akar"] / cfg["voice_card"]
    dilarang, dibatasi = ([], [])
    if cards.exists():
        teks = cards.read_text(encoding="utf-8")
        dilarang = card_section(teks, "Dilarang", "Dibatasi")
        dibatasi = card_section(teks, "Dibatasi", "Bebas")

    teks = baca(path)
    _, nar, dia = split_text(teks)
    S = kalimat(nar)
    total = len(teks.split())
    v = cfg["voice"]
    gagal, catatan = [], []

    if not S:
        return [messages.t("check.note.no_narration")], []

    W = [len(s.split()) for s in S]
    rata, sd = st.mean(W), st.pstdev(W) if len(W) > 1 else 0
    p30 = 100 * sum(1 for x in W if x >= 30) / len(W)
    pembuka = []
    for s in S:
        m = re.search(r"[A-Za-zÀ-ÿ']+", s)
        if m:
            pembuka.append(m.group(0))
    keragaman = 100 * len(set(pembuka)) / len(pembuka) if pembuka else 0

    for k in dilarang:
        hits = list(re.finditer(r"\b" + re.escape(k) + r"\b", nar, re.I))
        if hits:
            catatan.append(messages.t("check.note.voice_ban", kata=k, n=len(hits))
                           + _where(teks, hits[0], nar))
    for k in dibatasi:
        hits = list(re.finditer(r"\b" + re.escape(k) + r"\b", nar, re.I))
        if total and len(hits) / total * 1000 > v["kata_batas"]:
            catatan.append(messages.t("check.note.voice_limit", kata=k, n=len(hits))
                           + _where(teks, hits[0], nar))

    catatan += _style_findings(nar, teks)

    kbbi_keys = set()
    if DATA.exists():
        try:
            kbbi_keys = set(json.loads(DATA.read_text(encoding="utf-8")))
        except ValueError:
            pass
    for k in DI_LEKAT + [x for x in EYD_LEKAT if x not in kbbi_keys]:
        hits = list(re.finditer(r"\b" + re.escape(k) + r"\b", teks, re.I))
        if hits:
            catatan.append(messages.t("check.note.spelling", kata=k, n=len(hits))
                           + _where(teks, hits[0]))

    if not (v["rata_min"] <= rata <= v["rata_maks"]):
        catatan.append(messages.t("check.note.avg", rata=f"{rata:.1f}",
                                   min=v["rata_min"], maks=v["rata_maks"]))
    if sd < v["sd_min"]:
        catatan.append(messages.t("check.note.sd", sd=f"{sd:.1f}", min=v["sd_min"]))

    if p30 < v["p30_min"]:
        catatan.append(messages.t("check.note.p30", p30=f"{p30:.1f}"))
    if p30 > v["p30_maks"]:
        catatan.append(messages.t("check.note.p30_high", p30=f"{p30:.1f}"))
    if keragaman < v["pembuka_min"]:
        catatan.append(messages.t("check.note.opener", persen=f"{keragaman:.0f}"))
    if dia and st.mean([len(d.split()) for d in dia]) < 4:
        catatan.append(messages.t("check.note.short_dialog"))

    return gagal, catatan


# Kept for callers outside this module; use split_text in new code.
def pisah_teks(teks):
    return split_text(teks)


# ---------------------------------------------------------------- facts

def cmd_fakta(cfg, path):
    glos = baca(cfg["_akar"] / cfg["glossary"]) if (cfg["_akar"] / cfg["glossary"]).exists() else ""
    tim = baca(cfg["_akar"] / cfg["timeline"]) if (cfg["_akar"] / cfg["timeline"]).exists() else ""
    teks = baca(path)
    _, nar, _ = split_text(teks)
    gagal, tinjau = [], []

    for m in re.finditer(r'bukan\s+"([^"]+)"', glos, re.I):
        varian = m.group(1).strip().lower()
        for hit in re.finditer(r"\b" + re.escape(varian) + r"\b", nar, re.I):
            line = nar.count("\n", 0, hit.start()) + 1
            gagal.append(messages.t("check.note.glossary", varian=varian, baris=line))

    title = publishing.CHAPTER_HEADING_RE.search(teks)
    nomor = re.search(r"bab-(\d+)(?:[-_.][^/\\]*)?\.md$", str(path))
    if not title:
        gagal.append(messages.t("check.note.heading"))
    elif nomor and int(title.group(1)) != int(nomor.group(1)):
        gagal.append(messages.t("check.note.heading_number"))

    # The template ships a placeholder body; an untouched chapter must not read as
    # "OK" just because a bracketed sentence has plausible rhythm.
    if "Tulis adegan pertama" in teks:
        gagal.append(messages.t("check.note.placeholder"))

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
        tinjau.append(messages.t("check.note.number", angka=n) + lokasi)

    return gagal, tinjau


# ---------------------------------------------------------------- compare

def cmd_compare(args):
    old, baru = baca(args.lama), baca(args.baru)
    ml, mb = metrik(old), metrik(baru)
    if ml["kata"]:
        print(messages.t("cli.compare_words", lama=ml["kata"], baru=mb["kata"],
                         rasio=f"{mb['kata']/ml['kata']:.2f}"))
    else:
        print(messages.t("cli.compare_words_empty", baru=mb["kata"]))
    if ml.get("kalimat") and mb.get("kalimat"):
        print(messages.t("cli.compare_stats",
                         rl=f"{ml['rata']:.1f}", rb=f"{mb['rata']:.1f}",
                         sl=f"{ml['sd']:.1f}", sb=f"{mb['sd']:.1f}"))

    a = [tuple(words(x)) for x in dialog(old)]
    b = [tuple(words(x)) for x in dialog(baru)]
    hilang, tambah, ubah = [], [], []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b).get_opcodes():
        if tag == "delete":
            hilang += dialog(old)[i1:i2]
        elif tag == "insert":
            tambah += dialog(baru)[j1:j2]
        elif tag == "replace":
            ubah += list(zip(dialog(old)[i1:i2], dialog(baru)[j1:j2]))
    print(messages.t("cli.compare_dialog", lama=len(a), baru=len(b)))
    for x in hilang[:args.maks]:
        print(messages.t("cli.compare_removed", teks=x))
    for x in tambah[:args.maks]:
        print(messages.t("cli.compare_added", teks=x))
    for x, y in ubah[:args.maks]:
        print(messages.t("cli.compare_changed", x=x, y=y))

    gagal = bool(hilang or tambah or ubah)
    rasio = mb["kata"] / ml["kata"] if ml["kata"] else float("inf")
    if rasio < 0.9 or rasio > 1.1:
        gagal = True
    print(messages.t("cli.status_label",
                     status=messages.t("cli.status_fail") if (args.ketat and gagal)
                     else messages.t("cli.status_ok")))
    return 1 if (args.ketat and gagal) else 0


# ---------------------------------------------------------------- kit

def cmd_kit(args):
    cfg = load(args.dir)
    path = cfg["_akar"] / cfg["chapters"] / f"bab-{int(args.bab):02d}.md"
    if not path.exists():
        sys.exit(messages.t("cli.no_file", path=path))
    teks = baca(path)
    m = publishing.CHAPTER_HEADING_RE.search(teks)
    title = m.group(2) if m else "Tanpa Judul"
    dia = dialog(teks)
    picked = [d for d in dia if 2 <= len(d.split()) <= 14]
    key = picked[::max(1, len(picked) // 12)][:12] if picked else []
    angka = sorted(set(re.findall(r"(?<![\d.])\d{1,3}(?:\.\d{3})+(?!\d)", teks)))
    name = sorted(set(re.findall(r"\b[A-Z][a-z]{2,}\b", teks)))
    nar = narasi(teks)
    par = [p for p in nar.split("\n\n") if p.strip()]
    n_beat = max(5, min(8, len(par) // 4 or 5))

    line = [
        f"# Kit Bab {int(args.bab)} — {title}", "",
        f"Target: {len(teks.split())} kata. Tulis dari kit ini, bukan dari naskah lama.", "",
        "## Peta adegan", "",
        "| # | Waktu dan tempat | Yang terjadi | Fungsi | Kata |",
        "|---|---|---|---|---|",
    ]
    for i in range(n_beat):
        line.append(f"| {i+1} | [isi] | [isi] | [fungsi] | [kata] |")
    line += ["", "## Kalimat kunci", ""]
    line += [f'- "{k}"' for k in key] or ["- [isi]"]
    line += ["", "## Daftar fakta", "", "### Waktu", "- [isi]", "", "### Uang",
              f"- {', '.join(angka) if angka else '[isi]'}", "", "### Benda",
              "- [isi]", "", "### Tokoh dan aturan",
              f"- Nama yang muncul: {', '.join(name[:20]) if name else '[isi]'}", "",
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
        print(messages.t("cli.exists", path=out))
        print(messages.t("cli.use_force"))
        return 0
    write(out, "\n".join(line))
    print(messages.t("cli.kit_written", path=out))
    print(messages.t("cli.kit_finish"))


# ---------------------------------------------------------------- check

def parse_riset(path):
    teks = baca(path)

    def field(label):
        m = re.search(rf"^-\s*{re.escape(label)}\s*:\s*(.+)$", teks, re.M | re.I)
        return m.group(1).strip() if m else ""

    title = re.search(r"^#\s+(.+)$", teks, re.M)
    return {
        "file": Path(path).name,
        "judul": title.group(1).strip() if title else Path(path).stem,
        "status": field("Status").lower(),
        "dipakai": field("Dipakai di"),
        "sumber": field("Sumber"),
        "keyakinan": field("Keyakinan"),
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
    cfg = load(args.dir)
    folder = cfg["_akar"] / "bible" / "riset"
    folder.mkdir(parents=True, exist_ok=True)

    if args.bab is None:
        items = baca_riset(cfg)
        if not items:
            print(messages.t("cli.riset_empty"))
            return 0
        counts = {}
        for item in items:
            key = item["status"] or "belum diisi"
            counts[key] = counts.get(key, 0) + 1
        print(messages.t("cli.riset_ledger"))
        for key in ("terverifikasi", "perlu cek", "asumsi", "belum diisi"):
            if key in counts:
                print(messages.t("cli.riset_count", status=key, jumlah=counts[key]))
        perlu = [x for x in items if x["status"] == "perlu cek"]
        if perlu:
            print(messages.t("cli.needs_check"))
            for x in perlu:
                print(messages.t("cli.riset_item", berkas=x["file"],
                                 lokasi=x["dipakai"] or messages.t("cli.chapter_undocumented")))
        return 0

    path = cfg["_akar"] / cfg["chapters"] / f"bab-{int(args.bab):02d}.md"
    if not path.exists():
        sys.exit(messages.t("cli.no_file", path=path))
    out = folder / f"bab-{int(args.bab):02d}.md"
    if out.exists() and not args.force:
        print(messages.t("cli.exists", path=out))
        print(messages.t("cli.use_force"))
        return 0

    teks = path.read_text(encoding="utf-8")
    m = publishing.CHAPTER_HEADING_RE.search(teks)
    title = m.group(2) if m else "Tanpa Judul"
    angka = sorted(set(re.findall(r"(?<![\d.])\d{1,3}(?:\.\d{3})+(?!\d)", teks)))
    name = sorted(set(re.findall(r"(?<=[a-z,] )[A-Z][a-z]{2,}", teks)))

    line = [
        f"# Riset Bab {int(args.bab)} — {title}", "",
        "Ini daftar hal yang perlu diverifikasi, bukan entri ledger.", "",
        "## Angka dan satuan", "",
    ]
    line += [f"- [ ] {x}" for x in angka] or ["- [ ] tidak ada angka ribuan"]
    line += ["", "## Nama dan tempat", ""]
    line += [f"- [ ] {x}" for x in name] or ["- [ ] tidak ada nama baru"]
    line += ["", "## Catatan", "", "- [ ] ", "",
              "## Cara mengisi", "",
              "Buat entri di `bible/riset/<topik>.md` dengan format `_template.md`.", ""]
    write(out, "\n".join(line))
    print(messages.t("cli.riset_written", path=out))
    return 0


SNAPSHOT_FOLDER = ("chapters", "bible", "scenes")


def _snapshot_config_files(akar):
    """Config files included in a snapshot, per layout mode.

    In ``.ncw/`` mode all three live inside that directory; in legacy mode
    both live at the root. ``history/`` and ``workspace.json`` are deliberately
    excluded: they are machine-local and can be very large.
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


def _snapshot_files(dasar):
    """Collect every file a snapshot covers, with its SHA-256 hash."""
    dasar = Path(dasar)
    entries = {}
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
            entries[rel] = (len(data), hashlib.sha256(data).hexdigest())
    for rel, p in _snapshot_config_files(dasar):
        if not p.is_file():
            raise RuntimeError(f"Bukan berkas valid: {rel}")
        data = p.read_bytes()
        entries[rel] = (len(data), hashlib.sha256(data).hexdigest())
    return entries


def verifikasi_snapshot(akar, dest):
    """Ensure the snapshot at ``dest`` is complete, not partial, and identical to ``akar``."""
    akar = Path(akar)
    dest = Path(dest)
    if not dest.is_dir():
        raise RuntimeError(f"Folder snapshot tidak ditemukan: {dest}")
    sumber = _snapshot_files(akar)
    if not sumber:
        raise RuntimeError("Tidak ada berkas proyek untuk dicadangkan.")
    copy = _snapshot_files(dest)
    hilang = sorted(set(sumber) - set(copy))
    if hilang:
        raise RuntimeError(f"Snapshot tidak lengkap; berkas hilang: {', '.join(hilang[:5])}")
    berlebih = sorted(set(copy) - set(sumber))
    if berlebih:
        raise RuntimeError(f"Snapshot memuat berkas tak terduga: {', '.join(berlebih[:5])}")
    for rel, (ukuran_src, hash_src) in sumber.items():
        ukuran_dst, hash_dst = copy[rel]
        if ukuran_src != ukuran_dst or hash_src != hash_dst:
            raise RuntimeError(f"Snapshot rusak atau tidak cocok pada berkas: {rel}")
    return True


def _validasi_sumber_restore(src):
    """Ensure the snapshot to restore is intact and readable before overwriting."""
    src = Path(src)
    if not src.is_dir():
        raise RuntimeError(f"Snapshot tidak ditemukan: {src}")
    has_content = any((src / sub).is_dir() for sub in SNAPSHOT_FOLDER) or bool(
        _snapshot_config_files(src)
    )
    if not has_content:
        raise RuntimeError(f"Snapshot kosong atau rusak: {src}")
    files = _snapshot_files(src)
    if not files:
        raise RuntimeError(f"Snapshot tidak berisi berkas yang dapat dipulihkan: {src}")
    for rel, p in _snapshot_config_files(src):
        try:
            json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise RuntimeError(f"Berkas {rel} di snapshot rusak: {e}") from e
    return True


def make_snapshot(akar, label=None):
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
        for rel, src in _snapshot_config_files(akar):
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


RESTORE_JOURNAL = ".restore-journal.json"


def _restore_journal(akar):
    return akar / "revisions" / RESTORE_JOURNAL


def restore_snapshot(akar, src, backup):
    """Restore ``src`` into ``akar`` through a staged, verified swap.

    The snapshot is copied into a hidden staging folder and verified byte for
    byte first. Each restored directory is then swapped by rename (live ->
    ``.restore-old-*``, staged -> live) and each project file is written
    atomically; if any step fails, the previous directories and files are put
    back. This is recoverable per directory, not one filesystem transaction:
    the ``.restore-journal.json`` marker records the swap so an interrupted
    run blocks the next restore instead of stacking on a half-swapped project.
    """
    akar = Path(akar)
    src = Path(src)
    revisions = akar / "revisions"
    stage = revisions / f".restore-tmp-{uuid.uuid4().hex[:8]}"
    old = revisions / f".restore-old-{uuid.uuid4().hex[:8]}"
    journal = _restore_journal(akar)
    swapped = []
    old_config = {}
    try:
        stage.mkdir(parents=True)
        for sub in SNAPSHOT_FOLDER:
            if (src / sub).is_dir():
                shutil.copytree(src / sub, stage / sub)
        for rel, _ in _snapshot_config_files(src):
            target = stage / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / rel, target)
        verifikasi_snapshot(src, stage)

        journal.write_text(json.dumps({
            "source": src.name, "backup": backup.name, "old": old.name,
        }), encoding="utf-8")
        old.mkdir(parents=True)
        for sub in SNAPSHOT_FOLDER:
            if not (stage / sub).is_dir():
                continue
            target = akar / sub
            if target.exists():
                os.replace(target, old / sub)
            swapped.append(sub)
            os.replace(stage / sub, target)
        for rel, _ in _snapshot_config_files(src):
            target = akar / rel
            old_config[rel] = target.read_bytes() if target.is_file() else None
            target.parent.mkdir(parents=True, exist_ok=True)
            publishing.write_atomic(target, (stage / rel).read_text(encoding="utf-8"))
        journal.unlink()
    except Exception:
        for sub in reversed(swapped):
            target = akar / sub
            if target.exists():
                shutil.rmtree(target)
            if (old / sub).exists():
                os.replace(old / sub, target)
        for rel, body in old_config.items():
            target = akar / rel
            if body is None:
                if target.exists():
                    target.unlink()
            else:
                publishing.write_atomic(target, body.decode("utf-8"))
        try:
            journal.unlink()
        except OSError:
            pass
        raise
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)


def cmd_snapshot(args):
    cfg = load(args.dir)
    akar = cfg["_akar"]
    folder = akar / "revisions"

    if args.list:
        if not folder.exists():
            print(messages.t("cli.no_snapshot"))
            return 0
        for p in sorted((x for x in folder.iterdir()
                         if x.is_dir() and not x.name.startswith(".")), reverse=True):
            bab = len(list((p / "chapters").glob("bab-*.md"))) if (p / "chapters").exists() else 0
            print(messages.t("cli.snapshot_item", nama=p.name, bab=bab))
        return 0

    if args.restore:
        src = folder / args.restore
        if not src.is_dir():
            sys.exit(messages.t("cli.snapshot_missing", src=src))
        if not args.force:
            sys.exit(messages.t("cli.restore_needs_force"))
        journal = _restore_journal(akar)
        if journal.exists():
            try:
                data = json.loads(journal.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                data = {}
            sys.exit(messages.t(
                "cli.restore_interrupted",
                cadangan=data.get("backup", "?"),
                jurnal=journal.relative_to(akar).as_posix()))
        try:
            _validasi_sumber_restore(src)
        except Exception as e:
            sys.exit(messages.t("cli.restore_verify_failed", galat=e))
        try:
            cadangan = make_snapshot(akar, "sebelum-restore")
            verifikasi_snapshot(akar, cadangan)
        except Exception as e:
            sys.exit(messages.t("cli.restore_backup_failed", galat=e))
        try:
            restore_snapshot(akar, src, cadangan)
        except Exception as e:
            sys.exit(messages.t("cli.restore_failed", galat=e))
        print(messages.t("cli.restore_done", sumber=src.name, cadangan=cadangan.name))
        return 0

    try:
        dest = make_snapshot(akar, args.label)
        verifikasi_snapshot(akar, dest)
    except Exception as e:
        sys.exit(messages.t("cli.snapshot_failed", galat=e))
    print(messages.t("cli.snapshot_written", path=dest))
    return 0


def cmd_cold_read(args):
    cfg = load(args.dir)
    p = cfg["_akar"] / cfg["chapters"] / f"bab-{int(args.bab):02d}.md"
    if not p.exists():
        sys.exit(messages.t("cli.no_file", path=p))
    teks = p.read_text(encoding="utf-8").strip()
    m = publishing.CHAPTER_HEADING_RE.search(teks)
    title = m.group(2) if m else "Tanpa Judul"

    content = f"""# Cold Read — Bab {int(args.bab)} — {title}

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
    write(out, content)
    print(messages.t("cli.cold_read_written", path=out))
    print(messages.t("cli.cold_read_hint"))
    return 0


REVIEW_SCHEMA = "novel-co-writer/review@1"
REVIEW_SEVERITY = {"info": 0, "warning": 1, "error": 2}


def _finding_id(kind, line, seen, tag=None):
    parts = [kind] + ([tag] if tag else []) + ([str(line)] if line else [])
    base = ":".join(parts)
    n = seen.get(base, 0) + 1
    seen[base] = n
    return base if n == 1 else "%s#%d" % (base, n)


def review_findings(cfg, path, chapter_number=None):
    """Deterministic findings for one chapter: evidence, location, severity.

    Reads only; the manuscript is never modified. ``line`` is 1-based and
    ``quote`` is that line of the original file.
    """
    lang = cfg.get("language") or messages.DEFAULT

    def say(key, **kw):
        return messages.render(lang, key, **kw)

    path = Path(path)
    teks = baca(path)
    _, nar, dia = split_text(teks)
    src_lines = teks.splitlines()
    found = []
    seen = {}

    def add(kind, severity, confidence, start, evidence, action, tag=None):
        line = nar.count("\n", 0, start) + 1 if start is not None else None
        quote = src_lines[line - 1].strip() if line and line <= len(src_lines) else ""
        found.append({
            "id": _finding_id(kind, line or 0, seen, tag),
            "kind": kind,
            "severity": severity,
            "confidence": confidence,
            "location": {"chapter": path.stem, "line": line},
            "quote": quote,
            "evidence": evidence,
            "action": action,
            "source": "deterministic",
        })

    title = publishing.CHAPTER_HEADING_RE.search(teks)
    if not title:
        add("heading", "error", 1.0, None, say("review.evidence.heading"),
            say("review.action.heading", bab=chapter_number or "N"))
    elif chapter_number is not None and int(title.group(1)) != int(chapter_number):
        add("number", "error", 1.0, title.start(),
            say("review.evidence.number", judul=title.group(1), berkas=chapter_number),
            say("review.action.number"))

    glos = cfg["_akar"] / cfg["glossary"]
    if glos.exists():
        for m in re.finditer(r'bukan\s+"([^"]+)"', baca(glos), re.I):
            variant = m.group(1).strip()
            for hit in re.finditer(r"\b" + re.escape(variant) + r"\b", nar, re.I):
                add("glossary", "error", 0.9, hit.start(),
                    say("review.evidence.glossary", varian=variant),
                    say("review.action.glossary"), tag=variant.lower())

    allow = set()
    p_allow = cfg["_akar"] / cfg.get("allowlist", "allowlist.txt")
    if p_allow.exists():
        for row in p_allow.read_text(encoding="utf-8").splitlines():
            row = row.strip()
            if row and not row.startswith("#"):
                allow.add(row.split("|")[0].strip().lower())
    kbbi = {}
    if DATA.exists():
        try:
            kbbi = json.loads(DATA.read_text(encoding="utf-8"))
        except ValueError:
            kbbi = {}
    for wrong, right in kbbi.items():
        if wrong in allow:
            continue
        for hit in re.finditer(r"\b" + re.escape(wrong) + r"\b", nar, re.I):
            add("spelling", "error", 0.95, hit.start(),
                say("review.evidence.spelling", salah=wrong, benar=right),
                say("review.action.spelling", salah=wrong, benar=right), tag=wrong)

    cards = cfg["_akar"] / cfg["voice_card"]
    banned, limited = [], []
    if cards.exists():
        card_text = cards.read_text(encoding="utf-8")
        banned = card_section(card_text, "Dilarang", "Dibatasi")
        limited = card_section(card_text, "Dibatasi", "Bebas")
    total = len(teks.split())
    v = cfg["voice"]
    for word in banned:
        hits = list(re.finditer(r"\b" + re.escape(word) + r"\b", nar, re.I))
        for hit in hits:
            add("voice-ban", "warning", 0.8, hit.start(),
                say("review.evidence.voice_ban", kata=word, n=len(hits)),
                say("review.action.voice_ban", kata=word), tag=word.lower())
    for word in limited:
        hits = list(re.finditer(r"\b" + re.escape(word) + r"\b", nar, re.I))
        if hits and total and len(hits) / total * 1000 > v["kata_batas"]:
            add("voice-limit", "warning", 0.7, hits[0].start(),
                say("review.evidence.voice_limit", kata=word, batas=v["kata_batas"],
                    n=len(hits)),
                say("review.action.voice_limit", kata=word), tag=word.lower())

    for kind, pattern, key in (
            ("saya", r"\bsaya\b", "review.evidence.saya"),
            ("em-dash", r"—", "review.evidence.em_dash"),
            ("brackets", r"[()]", "review.evidence.brackets")):
        m = re.search(pattern, nar, re.I)
        if m:
            add(kind, "info", 0.6, m.start(), say(key), say("review.action.style"))
    m = CAPITAL_TAG.search(teks)
    if m:
        add("capital-tag", "info", 0.6, m.start(), say("review.evidence.capital_tag"),
            say("review.action.style"))

    S = kalimat(nar)
    if S:
        W = [len(s.split()) for s in S]
        rata = st.mean(W)
        sd = st.pstdev(W) if len(W) > 1 else 0.0
        p30 = 100 * sum(1 for x in W if x >= 30) / len(W)
        opener = [re.findall(r"[A-Za-zÀ-ÿ']+", s)[0] for s in S
                  if re.findall(r"[A-Za-zÀ-ÿ']+", s)]
        variety = 100 * len(set(opener)) / len(opener) if opener else 0
        if not (v["rata_min"] <= rata <= v["rata_maks"]):
            add("rhythm", "info", 0.5, None,
                say("review.evidence.avg", rata="%.1f" % rata,
                    min=v["rata_min"], maks=v["rata_maks"]),
                say("review.action.metric"))
        if sd < v["sd_min"]:
            add("rhythm", "info", 0.5, None,
                say("review.evidence.sd", sd="%.1f" % sd, min=v["sd_min"]),
                say("review.action.metric"))
        if p30 < v["p30_min"]:
            add("rhythm", "info", 0.5, None,
                say("review.evidence.p30_low", p30="%.1f" % p30, min=v["p30_min"]),
                say("review.action.metric"))
        elif p30 > v["p30_maks"]:
            add("rhythm", "info", 0.5, None,
                say("review.evidence.p30_high", p30="%.1f" % p30, maks=v["p30_maks"]),
                say("review.action.metric"))
        if variety < v["pembuka_min"]:
            add("openers", "info", 0.5, None,
                say("review.evidence.opener", persen="%.0f" % variety,
                    min=v["pembuka_min"]),
                say("review.action.metric"))
        if dia and st.mean([len(d.split()) for d in dia]) < 4:
            add("dialogue", "info", 0.5, None,
                say("review.evidence.short_dialogue",
                    rata="%.1f" % st.mean([len(d.split()) for d in dia])),
                say("review.action.metric"))

    return found


def _review_dispositions(akar, chapter):
    """Finding ids the author dismissed, keyed like the Web UI map."""
    jalur = project_paths.resolve_paths(akar)
    data = project_paths.read_json(jalur.workspace_file, {})
    peta = data.get("ignored_findings") if isinstance(data, dict) else None
    if not isinstance(peta, dict):
        return set()
    listed = peta.get("%s::%s" % (akar, chapter))
    return set(str(x) for x in listed) if isinstance(listed, list) else set()


def _review_dismiss(akar, chapter, finding_id, dismissed):
    """Record or clear one dismissal; False when the project has no .ncw/."""
    jalur = project_paths.resolve_paths(akar)
    if not jalur.has_ncw:
        return False
    data = project_paths.read_json(jalur.workspace_file, {})
    data = data if isinstance(data, dict) else {}
    peta = data.get("ignored_findings")
    peta = dict(peta) if isinstance(peta, dict) else {}
    key = "%s::%s" % (akar, chapter)
    listed = peta.get(key)
    listed = [str(x) for x in listed] if isinstance(listed, list) else []
    if dismissed and finding_id not in listed:
        listed.append(finding_id)
    elif not dismissed:
        listed = [x for x in listed if x != finding_id]
    peta[key] = listed
    data["ignored_findings"] = peta
    project_paths.write_json(jalur.workspace_file, data)
    return True


def review_ai_prompt(teks):
    """The prompt used by the optional AI review (shared with ai_eval)."""
    return (
        "Read this chapter and return JSON only: "
        '{"findings": [{"quote": "...", "issue": "...", "severity": "high|medium|low", '
        '"action": "..."}]}. Quote the chapter verbatim; at most 8 findings.\n\n'
        + teks
    )


def review_ai_findings(reply, teks, chapter):
    """Canonical AI findings from a model reply (quote-verified, kept apart)."""
    found = []
    seen = {}
    for item in writer.parse_temuan(reply, teks):
        quote = str(item.get("quote") or "").strip()
        if not quote:
            continue
        # A fabricated quote is kept but marked uncertain: hiding it would hide
        # the model's mistakes.
        found.append(contract.normalise({
            "id": _finding_id("ai:" + (item.get("category") or "note"),
                              item.get("line") or 0, seen),
            "kind": "ai",
            "severity": item.get("severity"),
            "confidence": 0.5 if item.get("found") else 0.25,
            "location": {"chapter": chapter, "line": item.get("line")},
            "quote": quote,
            "evidence": item.get("issue") or "",
            "action": item.get("reference") or "",
            "source": "ai",
        }, teks, chapter, source="ai"))
    return found


def _review_ai(cfg, teks, chapter):
    """Optional LLM suggestions, kept apart from the deterministic findings."""
    konf = writer.konfigurasi(cfg["_akar"], include_project=False)
    if not konf["key"]:
        sys.exit(messages.t("cli.review_ai_unavailable"))
    chat = {"model": konf["model"], "temperature": 0.2,
            "messages": [{"role": "user", "content": review_ai_prompt(teks)}]}
    try:
        reply = writer.complete(chat, konf)
    except Exception as e:
        sys.exit(messages.t("cli.review_ai_failed", galat=e))
    return review_ai_findings(reply, teks, chapter)


def cmd_review(args):
    cfg = load(args.dir)
    akar = cfg["_akar"]
    bab = int(args.bab)
    p = akar / cfg["chapters"] / f"bab-{bab:02d}.md"
    if not p.exists():
        sys.exit(messages.t("cli.no_file", path=p))
    teks = p.read_text(encoding="utf-8")
    m = publishing.CHAPTER_HEADING_RE.search(teks)
    title = m.group(2) if m else "Tanpa Judul"
    m = metrik(teks)
    dia = dialog(teks)
    par = [x for x in teks.split("\n\n") if x.strip() and not x.startswith("#")]
    adegan = count_scenes(teks)
    words = len(teks.split())
    rasio = 100 * sum(len(x.split()) for x in dia) / words if words else 0

    findings = review_findings(cfg, p, chapter_number=bab)
    known = {f["id"] for f in findings}
    for fid in (args.dismiss or []):
        if fid not in known:
            sys.exit(messages.t("cli.review_unknown_finding", id=fid))
        if not _review_dismiss(akar, p.stem, fid, True):
            sys.exit(messages.t("cli.review_dismiss_no_ncw"))
        print(messages.t("cli.review_dismissed", id=fid))
    for fid in (args.undismiss or []):
        if fid not in known:
            sys.exit(messages.t("cli.review_unknown_finding", id=fid))
        if not _review_dismiss(akar, p.stem, fid, False):
            sys.exit(messages.t("cli.review_dismiss_no_ncw"))
        print(messages.t("cli.review_undismissed", id=fid))

    dismissed = _review_dispositions(akar, p.stem)
    for f in findings:
        f["disposition"] = "dismissed" if f["id"] in dismissed else "open"
    if getattr(args, "ai", False):
        for f in _review_ai(cfg, teks, p.stem):
            f["disposition"] = "open"
            findings.append(f)
    story.link_findings(findings, story.story_index(akar, cfg))
    findings = sorted(contract.dedupe([contract.normalise(f, teks, p.stem)
                                      for f in findings]),
                      key=contract.sort_key)

    floor = REVIEW_SEVERITY[getattr(args, "severity", None) or "info"]
    shown = [f for f in findings if REVIEW_SEVERITY[f["severity"]] >= floor]
    counts = {s: sum(1 for f in shown if f["severity"] == s) for s in REVIEW_SEVERITY}
    hidden = sum(1 for f in shown if f["disposition"] == "dismissed")

    def cell(text):
        return str(text or "").replace("|", "\\|").replace("\n", " ")

    rows = []
    for f in shown:
        at = f["location"].get("line")
        rows.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            f["id"], f["severity"], at if at else "—", cell(f["quote"]),
            cell(f["evidence"]), cell(f["action"]), f["disposition"]))
    if not rows:
        rows = ["| — | — | — | — | — | — | — |"]

    say = lambda key, **kw: messages.render(cfg.get("language") or messages.DEFAULT, key, **kw)  # noqa: E731
    line = [
        say("doc.review.title", bab=bab, title=title), "",
        say("doc.review.metrics"), "",
        say("doc.review.metrics_head"), "|---|---:|",
        say("doc.review.words", n=words),
        say("doc.review.narration_sentences", n=m.get("kalimat", 0)),
        say("doc.review.avg_sentence", n=f"{m.get('rata', 0):.1f}"),
        say("doc.review.stdev", n=f"{m.get('sd', 0):.1f}"),
        say("doc.review.dialogue", n=len(dia), persen=f"{rasio:.0f}"),
        say("doc.review.paragraphs", n=len(par)),
        say("doc.review.scenes", n=adegan),
        "", say("doc.review.findings"), "",
        say("doc.review.findings_head"),
        "|---|---|---:|---|---|---|---|",
        *rows,
        "", say("doc.review.checklist_structure"),
        "", say("doc.review.checklist_prose"),
        "", say("doc.review.checklist_continuity"),
        "", say("doc.review.tension_map"), "",
        say("doc.review.tension_head"),
        "|---|---|---:|---|",
        "| 1 |  |  |  |",
        "| 2 |  |  |  |",
        "| 3 |  |  |  |",
        "",
        say("doc.review.tension_note"),
        "",
    ]
    if bab == 1:
        line += [say("doc.review.checklist_opening"), ""]
    out = akar / "output" / "review" / f"bab-{bab:02d}.md"
    write(out, "\n".join(line))
    doc = {
        "schema": REVIEW_SCHEMA,
        "chapter": p.stem,
        "chapter_number": bab,
        "title": title,
        "language": cfg.get("language") or messages.DEFAULT,
        "metrics": {
            "words": words,
            "sentences": m.get("kalimat", 0),
            "average": round(m.get("rata", 0), 1),
            "stdev": round(m.get("sd", 0), 1),
            "dialogue_lines": len(dia),
            "dialogue_words_percent": round(rasio),
            "paragraphs": len(par),
            "scenes": adegan,
        },
        "findings": shown,
        "summary": {"total": len(shown), "error": counts["error"],
                    "warning": counts["warning"], "info": counts["info"],
                    "dismissed": hidden},
    }
    out_json = akar / "output" / "review" / f"bab-{bab:02d}.json"
    project_paths.write_json(out_json, doc)
    if getattr(args, "json", False):
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        return 0
    print(messages.t("cli.review_written", path=out))
    print(messages.t("cli.review_json", path=out_json))
    print(messages.t("cli.review_summary", kata=words, rata=f"{m.get('rata', 0):.1f}",
                     dialog=f"{rasio:.0f}"))
    print(messages.t("cli.review_findings", total=len(shown), error=counts["error"],
                     warning=counts["warning"], info=counts["info"], dismissed=hidden))
    return 0


FINALIZE_SCHEMA = "novel-co-writer/finalize@1"
_THREAD_DONE = ("tertutup", "selesai", "tutup", "closed", "done")


def _finalize_report(cfg):
    """Readiness report: blocking problems, warnings, and outstanding findings."""
    akar = cfg["_akar"]
    bab = chapter_files(cfg)
    blocking, warnings = [], []
    for kunci in ("title", "author", "uuid", "language"):
        if not str(cfg.get(kunci) or "").strip():
            blocking.append({"code": "metadata", "detail": kunci})
    if not bab:
        blocking.append({"code": "no_chapters", "detail": ""})
    for _nomor, names in publishing.duplicate_chapters(bab):
        blocking.append({"code": "duplicate_heading", "detail": ", ".join(names)})
    bolong = publishing.missing_chapters(bab)
    if bolong:
        blocking.append({"code": "chapter_gap",
                         "detail": ", ".join("bab-%02d" % n for n in bolong)})
    if not shutil.which("pandoc"):
        blocking.append({"code": "pandoc", "detail": ""})
    temuan = []
    for p in bab:
        temuan.extend(review_findings(cfg, p, publishing.chapter_number(p)))
    for f in temuan:
        # A metric finding has no quoted line; its evidence is the only text there is.
        item = {"code": "finding", "severity": f["severity"], "kind": f["kind"],
                "line": f["location"]["line"],
                "detail": " ".join(str(f.get("quote") or f.get("evidence") or "").split())[:60]}
        if f["severity"] == "error":
            blocking.append(item)
        else:
            warnings.append(item)
    for benang in story.threads(akar):
        if str(benang.get("status") or "").strip().lower() not in _THREAD_DONE:
            warnings.append({"code": "open_thread", "severity": "warning",
                             "detail": benang["name"]})
    return {
        "schema": FINALIZE_SCHEMA,
        "ready": not blocking,
        "chapters": len(bab),
        "counts": {s: sum(1 for f in temuan if f["severity"] == s)
                   for s in ("error", "warning", "info")},
        "blocking": blocking,
        "warnings": warnings,
        "snapshot": None,
        "exports": [],
    }


def _finalize_item(item):
    key = "cli.finalize_code." + item["code"]
    if item["code"] == "finding":
        if item["line"] is None:
            return messages.t("cli.finalize_finding_noline", severity=item["severity"],
                              kind=item["kind"], detail=item["detail"])
        return messages.t("cli.finalize_finding", severity=item["severity"],
                          kind=item["kind"], line=item["line"],
                          detail=item["detail"])
    return messages.t(key, detail=item.get("detail") or "")


def _show_finalize(laporan):
    print(messages.t("cli.finalize_summary", bab=laporan["chapters"],
                     error=laporan["counts"]["error"],
                     warning=laporan["counts"]["warning"],
                     info=laporan["counts"]["info"]))
    if laporan["blocking"]:
        print(messages.t("cli.finalize_blocking_title"))
        for item in laporan["blocking"]:
            print("  - " + _finalize_item(item))
    if laporan["warnings"]:
        print(messages.t("cli.finalize_warning_title", jumlah=len(laporan["warnings"])))
        for item in laporan["warnings"]:
            print("  - " + _finalize_item(item))
    if laporan["snapshot"]:
        print(messages.t("cli.finalize_snapshot", nama=laporan["snapshot"]))
    if laporan["exports"]:
        print(messages.t("cli.finalize_exports", daftar=", ".join(laporan["exports"])))
    print(messages.t("cli.finalize_ready") if laporan["ready"]
          else messages.t("cli.finalize_blocked", jumlah=len(laporan["blocking"])))


def cmd_finalize(args):
    cfg = load(args.dir)
    akar = cfg["_akar"]
    laporan = _finalize_report(cfg)
    if laporan["ready"] and not args.no_export:
        cadangan = make_snapshot(akar, args.snapshot or "sebelum-terbit")
        verifikasi_snapshot(akar, cadangan)
        laporan["snapshot"] = cadangan.name
        kode = cmd_build(argparse.Namespace(dir=str(akar)))
        if kode:
            laporan["ready"] = False
            laporan["blocking"].append({"code": "export_failed",
                                        "detail": str(kode)})
        else:
            base = cfg.get("basename", "buku")
            laporan["exports"] = [base + ".md", base + ".docx", base + ".epub"]
            if args.pdf:
                kode_pdf = publishing.cmd_pdf(argparse.Namespace(dir=str(akar)))
                if kode_pdf:
                    laporan["warnings"].append({"code": "pdf_skipped",
                                                "severity": "warning",
                                                "detail": str(kode_pdf)})
                else:
                    laporan["exports"].append(base + ".pdf")
    if args.json:
        print(json.dumps(laporan, ensure_ascii=False, indent=2))
    else:
        _show_finalize(laporan)
    if laporan["blocking"]:
        return 1
    return 0


def cmd_usage(args):
    cfg = load(args.dir)
    data = usage_mod.summary(cfg["_akar"])
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    print(messages.t("cli.usage_summary", calls=data["calls"],
                     masuk=data["tokens"]["input"], keluar=data["tokens"]["output"],
                     biaya="%.4f" % data["cost_usd"],
                     unknown=data["unknown_cost_calls"], errors=data["errors"]))
    for model, row in sorted(data["by_model"].items()):
        print(messages.t("cli.usage_model", model=model, calls=row["calls"],
                         biaya="%.4f" % row["cost_usd"]))
    return 0


def cmd_tokens(args):
    if args.file:
        try:
            teks = Path(args.file).read_text(encoding="utf-8")
        except OSError as e:
            print(messages.t("cli.tokens_file_error", galat=e))
            return 2
    else:
        teks = " ".join(args.text or [])
    d = tokens_mod.detail(teks, args.model or "")
    if args.json:
        print(json.dumps(d, ensure_ascii=False))
        return 0
    print(messages.t("cli.tokens_line", tokens=d["tokens"], low=d["low"],
                     high=d["high"], method=d["method"], provider=d["provider"]))
    return 0


def cmd_retrieve(args):
    cfg = load(args.dir)
    doc = context_mod.build(cfg["_akar"], cfg, "bab-%02d" % args.bab, args.budget)
    if args.json:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        return 0
    print(context_mod.render(doc, cfg.get("language") or messages.DEFAULT), end="")
    for c in doc["conflicts"]:
        print(messages.t("cli.retrieve_conflict", kind=c["kind"], detail=c["detail"]))
    return 0


def cmd_revision(args):
    cfg = load(args.dir)
    akar = cfg["_akar"]
    aksi = args.action
    if aksi == "list":
        records = revision_mod.list_records(akar)
        if not records:
            print(messages.t("cli.revision_empty"))
            return 0
        for r in records:
            print(messages.t("cli.revision_item", id=r["id"], chapter=r["chapter"],
                             state=r["state"], model=r.get("model") or "-"))
        return 0
    if aksi == "draft":
        bab = int(args.bab)
        konf = writer.konfigurasi(akar)
        if not konf.get("key"):
            sys.exit(messages.t("cli.revision_no_key"))
        rec = revision_mod.draft(akar, cfg, "bab-%02d" % bab,
                                 instruction=args.instruction or "",
                                 konf=konf, model=args.model or "")
        if rec["state"] == "failed":
            print(messages.t("cli.revision_failed", galat=rec.get("error") or ""))
            return 1
        print(messages.t("cli.revision_drafted", id=rec["id"], chapter=rec["chapter"]))
        return 0
    rec = revision_mod.load(akar, args.id or "")
    if rec is None:
        sys.exit(messages.t("cli.revision_unknown", id=args.id or ""))
    if aksi == "show":
        print("\n".join(revision_mod.diff_lines(
            (akar / cfg["chapters"] / (rec["chapter"] + ".md")).read_text(encoding="utf-8"),
            revision_mod.text_of(akar, rec["id"]))))
        return 0
    if aksi == "critique":
        p = akar / "chapters" / (rec["chapter"] + ".md")
        draft_path = akar / "revisions" / "proposals" / (rec["id"] + ".md")
        crit = review_findings(cfg, draft_path, chapter_number=int(rec["chapter"].split("-")[1]))
        revision_mod.record_critique(akar, rec, crit)
        print(messages.t("cli.revision_critique", jumlah=len(crit)))
        return 0
    if aksi == "approve":
        try:
            revision_mod.approve(akar, rec, snapshot_fn=make_snapshot,
                                 verify_fn=verifikasi_snapshot)
        except RuntimeError as e:
            print(messages.t("cli.revision_refused", galat=e))
            return 1
        print(messages.t("cli.revision_applied", id=rec["id"], chapter=rec["chapter"]))
        return 0
    if aksi == "reject":
        revision_mod.mark(akar, rec, "rejected")
        print(messages.t("cli.revision_rejected", id=rec["id"]))
        return 0
    return 1


def cmd_emotion(args):
    cfg = load(args.dir)
    laporan = emotion_mod.analyse(cfg["_akar"], cfg)
    if args.json:
        print(json.dumps(laporan, ensure_ascii=False, indent=2))
        return 0
    if not laporan["characters"]:
        print(messages.t("cli.emotion_empty"))
        return 0
    for name, items in laporan["characters"].items():
        print(messages.t("cli.emotion_line", nama=name,
                         garis=emotion_mod.sparkline(items)))
    for f in laporan["findings"]:
        print(messages.t("cli.emotion_finding", kind=f["kind"],
                         chapter=f["location"]["chapter"], detail=f["evidence"]))
    return 0


def cmd_voice(args):
    cfg = load(args.dir)
    akar = cfg["_akar"]
    if args.build:
        samples = []
        for path in args.sample or []:
            p = Path(path)
            if not p.is_file():
                sys.exit(messages.t("cli.voice_sample_missing", path=path))
            samples.append((path, p.read_text(encoding="utf-8")))
        if not samples:
            sys.exit(messages.t("cli.voice_no_samples"))
        profile = voice_mod.build(samples)
        voice_mod.save_profile(akar, profile)
        print(messages.t("cli.voice_built", sampel=len(samples), kata=profile["words"],
                         path=voice_mod._path(akar).relative_to(akar).as_posix()))
        if profile["uncertain"]:
            print(messages.t("cli.voice_uncertain", minimum=voice_mod.MIN_SAMPLE_WORDS))
        return 0
    profile = voice_mod.load_profile(akar)
    if profile is None:
        print(messages.t("cli.voice_no_profile"))
        return 1
    for chapter in args.allow or []:
        voice_mod.allow(profile, chapter, "author: intentional")
    for chapter in args.unallow or []:
        voice_mod.unallow(profile, chapter)
    if args.allow or args.unallow:
        voice_mod.save_profile(akar, profile)
    folder = akar / cfg["chapters"]
    paths = sorted(folder.glob("bab-*.md"))
    if args.bab:
        paths = [p for p in paths if p.stem == "bab-%02d" % args.bab]
    compared = []
    for p in paths:
        text = p.read_text(encoding="utf-8")
        drift, findings = voice_mod.compare(profile, text, p.stem)
        compared.append({"chapter": p.stem, "drift": drift, "findings": findings})
    if args.json:
        print(json.dumps({"schema": voice_mod.SCHEMA, "profile": profile,
                          "chapters": compared}, ensure_ascii=False, indent=2))
        return 0
    print(messages.t("cli.voice_summary", bab=len(compared),
                     temuan=sum(len(h["findings"]) for h in compared)))
    for h in compared:
        for f in h["findings"]:
            print(messages.t("cli.voice_finding", kind=f["kind"],
                             chapter=f["location"]["chapter"], detail=f["evidence"]))
    return 0


def cmd_timeline(args):
    cfg = load(args.dir)
    akar = cfg["_akar"]
    bab = int(args.bab) if args.bab else None
    laporan = timeline_mod.analyse(akar, cfg, "bab-%02d" % bab if bab else None)
    if args.json:
        print(json.dumps(laporan, ensure_ascii=False, indent=2))
    else:
        print(messages.t("cli.timeline_summary", entri=len(laporan["entries"]),
                         temuan=len(laporan["findings"]),
                         ragu=len(laporan["unknowns"])))
        for f in laporan["findings"]:
            print(messages.t("cli.timeline_finding", severity=f["severity"],
                             kind=f["kind"], chapter=f["location"]["chapter"],
                             detail=f["evidence"]))
        for u in laporan["unknowns"]:
            print(messages.t("cli.timeline_unknown", chapter=u["chapter"],
                             reason=u["reason"]))
    return 0


def cmd_scene(args):
    cfg = load(args.dir)
    akar = cfg["_akar"]
    bab = int(args.bab) if args.bab else None
    laporan = scenes_mod.analyse(akar, cfg, "bab-%02d" % bab if bab else None)
    known = {f["id"] for f in laporan["findings"]}
    for fid in (args.dismiss or []):
        if fid not in known:
            sys.exit(messages.t("cli.review_unknown_finding", id=fid))
        _review_dismiss(akar, "bab-%02d" % bab if bab else "", fid, True)
        print(messages.t("cli.review_dismissed", id=fid))
    for fid in (args.undismiss or []):
        if fid not in known:
            sys.exit(messages.t("cli.review_unknown_finding", id=fid))
        _review_dismiss(akar, "bab-%02d" % bab if bab else "", fid, False)
        print(messages.t("cli.review_undismissed", id=fid))
    dismissed = _review_dispositions(akar, "bab-%02d" % bab if bab else "")
    for f in laporan["findings"]:
        f["disposition"] = "dismissed" if f["id"] in dismissed else "open"
    if args.json:
        print(json.dumps(laporan, ensure_ascii=False, indent=2))
    else:
        print(messages.t("cli.scene_summary", jumlah=len(laporan["chapters"]),
                         temuan=len(laporan["findings"])))
        for ch in laporan["chapters"]:
            print(messages.t("cli.scene_chapter", bab=ch["chapter"],
                             adegan=len(ch["scenes"]), judul=ch["title"] or "-"))
        for f in laporan["findings"]:
            print(messages.t("cli.scene_finding", severity=f["severity"],
                             kind=f["kind"], chapter=f["location"]["chapter"],
                             detail=f["evidence"]))
    return 0


def cmd_dialogue(args):
    cfg = load(args.dir)
    akar = cfg["_akar"]
    bab = int(args.bab)
    p = akar / cfg["chapters"] / f"bab-{bab:02d}.md"
    if not p.exists():
        sys.exit(messages.t("cli.no_file", path=p))
    laporan = dialogs.analyse(akar, cfg, p.stem)
    known = {f["id"] for f in laporan["findings"]}
    for fid in (args.dismiss or []):
        if fid not in known:
            sys.exit(messages.t("cli.review_unknown_finding", id=fid))
        _review_dismiss(akar, p.stem, fid, True)
        print(messages.t("cli.review_dismissed", id=fid))
    for fid in (args.undismiss or []):
        if fid not in known:
            sys.exit(messages.t("cli.review_unknown_finding", id=fid))
        _review_dismiss(akar, p.stem, fid, False)
        print(messages.t("cli.review_undismissed", id=fid))
    dismissed = _review_dispositions(akar, p.stem)
    for f in laporan["findings"]:
        f["disposition"] = "dismissed" if f["id"] in dismissed else "open"
    if args.json:
        print(json.dumps(laporan, ensure_ascii=False, indent=2))
    else:
        print(messages.t("cli.dialogue_summary", bab=p.stem,
                         baris=laporan["chapters"][0]["lines"] if laporan["chapters"] else 0,
                         temuan=len(laporan["findings"])))
        for f in laporan["findings"]:
            print(messages.t("cli.dialogue_finding", severity=f["severity"],
                             kind=f["kind"], line=f["location"].get("line") or 0,
                             quote=f["quote"], evidence=f["evidence"]))
    return 0


def cmd_arc(args):
    cfg = load(args.dir)
    data = arcs.summary(arcs.analyse(cfg["_akar"], cfg), args.character)
    if args.character and not data["characters"]:
        print(messages.t("cli.arc_unknown", nama=args.character))
        return 1
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    for item in data["characters"]:
        print(messages.t("cli.arc_head", nama=item["name"],
                         status=messages.t("cli.arc_declared" if item["declared"]
                                           else "cli.arc_undeclared")))
        if item["chapters"]:
            print(messages.t("cli.arc_chapters", daftar=", ".join(item["chapters"])))
        for f in item["findings"]:
            print(messages.t("cli.arc_finding", severity=f["severity"],
                             kind=f["kind"], bab=f["location"]["chapter"],
                             detail=f["evidence"]))
    if not data["characters"]:
        print(messages.t("cli.arc_empty"))
    return 0


def cmd_story(args):
    cfg = load(args.dir)
    index = story.story_index(cfg["_akar"], cfg)
    if args.json:
        print(json.dumps(index, ensure_ascii=False, indent=2))
        return 0
    print(messages.t("cli.story_summary", entitas=len(index["entities"]),
                     timeline=len(index["timeline"]), threads=len(index["threads"]),
                     scenes=len(index["scenes"])))
    for ent in index["entities"]:
        print(messages.t("cli.story_entity", id=ent["id"], kind=ent["kind"],
                         name=ent["name"]))
    return 0


def cmd_dashboard(args):
    import dashboard  # lazy: dashboard imports novel for the functions that own the numbers

    cfg = load(args.dir)
    doc = dashboard.build(cfg["_akar"], cfg)
    if args.json:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        return 0
    out = cfg["_akar"] / cfg["output"] / "dasbor.md"
    write(out, dashboard.render(doc, cfg.get("language") or messages.DEFAULT))
    print(messages.t("cli.dashboard_written", path=out))
    return 0


CONTINUITY_SCHEMA = "novel-co-writer/continuity@1"
_CONTINUITY_ERRORS = {
    "bab_tidak_valid": "cli.continuity_bab_invalid",
    "path_di_luar_proyek": "cli.continuity_bab_invalid",
    "bab_tidak_ada": "cli.continuity_bab_missing",
    "audit_kosong": "cli.continuity_empty",
    "kunci_llm": "cli.continuity_no_key",
    "audit_gagal": "cli.continuity_failed",
}


def cmd_continuity(args):
    cfg = load(args.dir)
    akar = cfg["_akar"]
    konf = writer.konfigurasi(akar)
    try:
        if args.estimate:
            data = writer.continuity_estimate(akar, args.bab, model=args.model or "",
                                              cfg=cfg, konf=konf)
            if args.json:
                print(json.dumps(data, ensure_ascii=False, indent=2))
            else:
                print(messages.t("cli.continuity_estimate", chapter=data["chapter"],
                                 chars=data["chars"], masuk=data["input_tokens"],
                                 keluar=data["output_tokens"], model=data["model"]))
                if data["price"] is not None:
                    print(messages.t("cli.continuity_price",
                                     total="%.4f" % data["price"]["total_usd"]))
            return 0
        data = writer.continuity_check(akar, args.bab, model=args.model or "",
                                       cfg=cfg, konf=konf,
                                       max_tokens=args.max_tokens)
    except writer.ContinuityError as e:
        key = _CONTINUITY_ERRORS.get(e.code, "cli.continuity_failed")
        print(messages.t(key, cid=e.detail or "", galat=e.message or e.code))
        return 2
    doc = dict(data)
    doc["schema"] = CONTINUITY_SCHEMA
    out = akar / "output" / "continuity" / (data["chapter"] + ".json")
    project_paths.write_json(out, doc)
    found = sum(1 for f in data["findings"] if f.get("found"))
    if args.json:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    else:
        print(messages.t("cli.continuity_written", path=out))
        print(messages.t("cli.continuity_found", total=len(data["findings"]),
                         found=found))
        for f in data["findings"]:
            line = f.get("line")
            print(messages.t("cli.continuity_item", severity=f.get("severity"),
                             category=f.get("category") or "-",
                             baris=messages.t("cli.continuity_line", line=line)
                             if line else "",
                             issue=f.get("issue")))
    return 1 if found else 0


# ---------------------------------------------------------------- scene cards

PEMISAH = re.compile(r"^\s*(?:\*\s*){3,}\s*$|^\s*-{3,}\s*$", re.M)


def _chapter_number(p):
    return publishing.chapter_number(p)


def _chapter_title(teks, p):
    m = publishing.CHAPTER_HEADING_RE.search(teks)
    return m.group(2).strip() if m else Path(p).stem


def count_scenes(teks):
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


def _title_head(line):
    return re.split(r"\s+[—–-]\s+", line)[0].strip()


def _character_list(cfg):
    folder = cfg["_akar"] / "bible" / "characters"
    name = []
    if not folder.exists():
        return name
    generik = {"karakter", "karakter pendukung", "index", "tokoh"}
    for p in sorted(folder.glob("*.md")):
        if p.name.startswith("_") or p.name == "index.md":
            continue
        teks = p.read_text(encoding="utf-8")
        h1 = re.search(r"^#\s+(.+?)\s*$", teks, re.M)
        title = _title_head(h1.group(1)) if h1 else ""
        if title and title.lower() not in generik:
            kandidat = [title]
        else:
            kandidat = [_title_head(x) for x in re.findall(r"^##\s+(.+?)\s*$", teks, re.M)]
        for x in kandidat:
            if x and x.lower() not in generik and x not in name:
                name.append(x)
    return name


def _scene_characters(teks, entries):
    result = []
    for name in entries:
        parts = name.split()
        if not parts:
            continue
        key = name if parts[0] in {"Pak", "Bu", "Mbak", "Mas"} else parts[0]
        n = len(re.findall(r"\b" + re.escape(key) + r"\b", teks))
        if n:
            result.append((n, name))
    result.sort(key=lambda x: (-x[0], x[1]))
    return [name for _, name in result]


def _chapter_cards(cfg, bab, force):
    p = cfg["_akar"] / cfg["chapters"] / f"bab-{bab:02d}.md"
    if not p.exists():
        return "hilang", p, 0, 0

    teks = p.read_text(encoding="utf-8")
    title = _chapter_title(teks, p)
    adegan = [x.strip() for x in PEMISAH.split(teks) if x.strip()]
    characters = _character_list(cfg)

    line = [
        f"# Kartu Adegan — Bab {bab} — {title}", "",
        f"Sumber: `{p.relative_to(cfg['_akar'])}`", "",
        f"{len(adegan)} adegan, {len(teks.split())} kata.", "",
        "| Adegan | Kata | Dialog | Tokoh terdeteksi |",
        "|---:|---:|---:|---|",
    ]
    for i, content in enumerate(adegan, 1):
        d = dialog(content)
        k = len(content.split())
        rasio = 100 * sum(len(x.split()) for x in d) / k if k else 0
        name = _scene_characters(content, characters)
        line.append(f"| {i} | {k} | {len(d)} ({rasio:.0f}%) | {', '.join(name) or '—'} |")

    line += [
        "",
        "Tokoh terdeteksi hanya dari nama di `bible/characters/`. Periksa manual.",
        "",
    ]

    for i, content in enumerate(adegan, 1):
        d = dialog(content)
        k = len(content.split())
        rasio = 100 * sum(len(x.split()) for x in d) / k if k else 0
        name = _scene_characters(content, characters)
        line += [
            f"## Adegan {i}", "",
            f"- Kata: {k}",
            f"- Dialog: {len(d)} baris ({rasio:.0f}% kata)",
            f"- Tokoh terdeteksi: {', '.join(name) or '—'}",
            f"- Pembuka: “{_kutip(content, True)}”",
            f"- Penutup: “{_kutip(content, False)}”", "",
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
    write(out, "\n".join(line))
    return "ok", out, len(adegan), len(teks.split())


def _plan_cards(cfg, bab, args):
    p = cfg["_akar"] / cfg["chapters"] / f"bab-{bab:02d}.md"
    if args.judul:
        title = args.judul
    elif p.exists():
        title = _chapter_title(p.read_text(encoding="utf-8"), p)
    else:
        title = f"[Judul Bab {bab}]"

    line = [
        f"# Rencana Adegan — Bab {bab} — {title}", "",
        "Status: rencana. Naskah belum ditulis.", "",
        "Target kata bab: ____", "",
        "Satu kartu untuk satu adegan. Setiap adegan harus punya konflik dan perubahan.", "",
    ]
    for i in range(1, args.adegan + 1):
        line += [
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

    line += [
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
    write(out, "\n".join(line))
    return "ok", out, args.adegan, 0


def cmd_cards(args):
    cfg = load(args.dir)
    if args.plan:
        if args.all:
            sys.exit(messages.t("cli.plan_needs_chapter"))
        if args.bab is None:
            sys.exit(messages.t("cli.give_chapter_plan"))
        if not 1 <= args.adegan <= 12:
            sys.exit(messages.t("cli.scenes_range"))
        status, out, jml, _ = _plan_cards(cfg, int(args.bab), args)
        if status == "ada":
            print(messages.t("cli.exists_force", path=out))
        else:
            print(messages.t("cli.plan_written", path=out))
            print(messages.t("cli.plan_scenes", jml=jml))
        return 0

    if args.all:
        nomor = [_chapter_number(p) for p in chapter_files(cfg)]
        if not nomor:
            sys.exit(messages.t("cli.no_chapters"))
    else:
        if args.bab is None:
            sys.exit(messages.t("cli.give_chapter_or_all"))
        nomor = [int(args.bab)]

    dibuat = 0
    for bab in nomor:
        status, out, jml, kata = _chapter_cards(cfg, bab, args.force)
        if status == "hilang":
            if not args.all:
                sys.exit(messages.t("cli.no_file", path=out))
            print(messages.t("cli.skip_missing", path=out))
        elif status == "ada":
            print(messages.t("cli.exists_force", path=out))
        else:
            print(messages.t("cli.cards_written", path=out))
            print(messages.t("cli.cards_detail", jml=jml, kata=kata))
            dibuat += 1

    if args.all:
        print(messages.t("cli.cards_count", jumlah=dibuat))
    return 0


# ---------------------------------------------------------------- outline

def _number_value(teks):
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


def _cards_from_plan(teks):
    parts = re.split(r"^## Adegan\s+(\d+)\s*$", teks, flags=re.M)
    cards = []
    for i in range(1, len(parts), 2):
        nomor = int(parts[i])
        content = re.split(r"^## ", parts[i + 1], maxsplit=1, flags=re.M)[0]
        data = {"nomor": nomor}
        for line in content.splitlines():
            m = re.match(r"^-\s*([^:]+):\s*(.*)$", line)
            if not m:
                continue
            key = m.group(1).strip().lower()
            value = m.group(2).strip()
            if key == "pov":
                data["pov"] = value
            elif key.startswith("lokasi"):
                data["lokasi"] = value
            elif key.startswith("pembuka"):
                data["pembuka"] = value
            elif key.startswith("keinginan"):
                data["keinginan"] = value
            elif key.startswith("konflik"):
                data["konflik"] = value
            elif key.startswith("hasil"):
                data["hasil"] = value
            elif key.startswith("reaksi"):
                data["reaksi"] = value
            elif key.startswith("fungsi"):
                data["fungsi"] = value
            elif key.startswith("hook"):
                data["hook"] = value
            elif key.startswith("tension"):
                data["tension"] = _angka_tension(value)
            elif key.startswith("target"):
                data["target"] = _number_value(value)
        m = re.search(r"^Catatan:[ \t]*(.*)$", content, re.M)
        if m:
            sisa = content[m.end():].strip()
            data["catatan"] = " ".join(x for x in (m.group(1).strip(), sisa) if x)
        else:
            data["catatan"] = ""
        cards.append(data)
    return cards


def _plan_title(teks, bab):
    m = re.search(r"^# Rencana Adegan\s+—\s+Bab\s+\d+\s+—\s+(.+)$", teks, re.M)
    return m.group(1).strip() if m else f"Bab {bab}"


def _card_title(cfg, bab, teks):
    title = _plan_title(teks, bab)
    if title.startswith("[Judul Bab"):
        p_ch = cfg["_akar"] / cfg["chapters"] / f"bab-{bab:02d}.md"
        if p_ch.exists():
            title = _chapter_title(p_ch.read_text(encoding="utf-8"), p_ch)
    return title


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


def _beat_rows(cards):
    line = []
    for x in cards:
        pov = x.get("pov") or "[POV]"
        lokasi = x.get("lokasi") or "[lokasi]"
        keinginan = _tanpa_akhir(_tanpa_awalan(x.get("keinginan") or "[keinginan]", "ingin"))
        konflik = _tanpa_akhir(_tanpa_awalan(x.get("konflik") or "[konflik]", "tetapi"))
        konflik = _tanpa_akhir(_tanpa_awalan(konflik, "tapi"))
        result = _tanpa_akhir(_tanpa_awalan(x.get("hasil") or "[hasil]", "hasil"))
        hook = _akhiri(x.get("hook") or "[hook]")
        pembuka = f" — *{_tanpa_akhir(x['pembuka'])}*" if x.get("pembuka") else ""
        line.append(
            f"{x['nomor']}. **{pov}** di **{lokasi}**{pembuka}. "
            f"Ingin {keinginan}; tetapi {konflik}; hasil {result}. "
            f"Hook: {hook}"
        )
    return line


def _card_warning(cards):
    wajib = [("POV", "pov"), ("keinginan", "keinginan"), ("konflik", "konflik"), ("hasil", "hasil")]
    peringatan = []
    for x in cards:
        missing = [label for label, key in wajib if not x.get(key)]
        if missing:
            peringatan.append(f"Adegan {x['nomor']}: {', '.join(missing)} belum diisi.")
    tanpa_target = [x["nomor"] for x in cards if not x.get("target")]
    if tanpa_target:
        peringatan.append(f"Target kata belum diisi: adegan {', '.join(map(str, tanpa_target))}.")
    return peringatan


def _teks_target(target, lengkap):
    if not target:
        return "target kata belum diisi"
    return f"target{' minimal' if not lengkap else ''} {_format_angka(target)} kata"


def _rentang_tension(value):
    if not value:
        return "—"
    if min(value) == max(value):
        return f"{min(value):g}"
    return f"{min(value):g} → {max(value):g}"


def _chapter_outline(cfg, bab):
    p = cfg["_akar"] / cfg.get("scenes", "scenes") / f"bab-{bab:02d}.md"
    if not p.exists():
        return "hilang", p, 0, 0

    teks = p.read_text(encoding="utf-8")
    cards = _cards_from_plan(teks)
    if not cards:
        return "kosong", p, 0, 0

    title = _card_title(cfg, bab, teks)

    target = sum(x.get("target", 0) for x in cards)
    tension = [x["tension"] for x in cards if x.get("tension") is not None]

    ringkas = [f"{len(cards)} adegan"]
    ringkas.append(_teks_target(target, all(x.get("target") for x in cards)))
    if tension:
        ringkas.append(f"tension {_rentang_tension(tension)}")

    line = [
        f"# Outline Bab {bab} — {title}", "",
        f"Sumber: `{_relatif(p, cfg['_akar'])}`", "",
        " | ".join(ringkas), "",
        "## Ringkasan", "",
        "| Adegan | POV | Lokasi / waktu | Konflik → hasil | Fungsi | T | Target |",
        "|---:|---|---|---|---|---:|---:|",
    ]
    for x in cards:
        konflik = x.get("konflik", "")
        result = x.get("hasil", "")
        gabung = " → ".join(_tanpa_titik(v) for v in (konflik, result) if v) or "—"
        tension_txt = f"{x['tension']:g}" if x.get("tension") is not None else "—"
        target_txt = _format_angka(x["target"]) if x.get("target") else "—"
        line.append(
            f"| {x['nomor']} | {_sel(x.get('pov') or '—')} | {_sel(x.get('lokasi') or '—')} | "
            f"{_sel(gabung)} | {_sel(x.get('fungsi') or '—')} | {tension_txt} | {target_txt} |"
        )

    line += ["", "## Beat", ""] + _beat_rows(cards)

    catatan = [x for x in cards if x.get("catatan")]
    if catatan:
        line += ["", "## Catatan", ""]
        for x in catatan:
            line.append(f"- **Adegan {x['nomor']}:** {x['catatan']}")

    peringatan = _card_warning(cards)
    if peringatan:
        line += ["", "## Peringatan", ""] + [f"- {x}" for x in peringatan]

    line.append("")

    out = cfg["_akar"] / cfg["output"] / "outline" / f"bab-{bab:02d}.md"
    write(out, "\n".join(line))
    return "ok", out, len(cards), target


def _outline_buku(cfg):
    folder = cfg["_akar"] / cfg.get("scenes", "scenes")
    files = (sorted(folder.glob("bab-*.md"), key=_chapter_number)
              if folder.exists() else [])
    data = []
    for p in files:
        teks = p.read_text(encoding="utf-8")
        cards = _cards_from_plan(teks)
        if not cards:
            continue
        bab = _chapter_number(p)
        target = sum(x.get("target", 0) for x in cards)
        tension = [x["tension"] for x in cards if x.get("tension") is not None]
        pov = []
        for x in cards:
            name = (x.get("pov") or "").strip()
            if name and name not in pov:
                pov.append(name)
        data.append({
            "bab": bab,
            "judul": _card_title(cfg, bab, teks),
            "kartu": cards,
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

    line = [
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
        line.append(
            f"| {x['bab']} | {_sel(x['judul'])} | {len(x['kartu'])} | {target_txt} | "
            f"{_rentang_tension(x['tension'])} | {_sel(', '.join(x['pov']) or '—')} |"
        )

    for x in data:
        target_txt = _teks_target(x["target"], all(k.get("target") for k in x["kartu"]))
        line += [
            "", f"## Bab {x['bab']} — {x['judul']}", "",
            f"{len(x['kartu'])} adegan | {target_txt} | tension {_rentang_tension(x['tension'])}",
            "",
        ]
        line += _beat_rows(x["kartu"])

    peringatan = []
    nomor = [x["bab"] for x in data]
    if nomor:
        hilang = sorted(set(range(min(nomor), max(nomor) + 1)) - set(nomor))
        if hilang:
            peringatan.append(f"Tidak ada kartu rencana untuk bab {', '.join(map(str, hilang))}.")
    for x in data:
        for message in _card_warning(x["kartu"]):
            peringatan.append(f"Bab {x['bab']} — {message}")
    if peringatan:
        line += ["", "## Peringatan", ""] + [f"- {p}" for p in peringatan]

    line.append("")
    out = cfg["_akar"] / cfg["output"] / "outline" / "buku.md"
    write(out, "\n".join(line))
    return "ok", out, len(data), adegan, total


def cmd_outline(args):
    cfg = load(args.dir)
    if args.book:
        if args.all or args.bab is not None:
            sys.exit(messages.t("cli.book_standalone"))
        status, out, jml_bab, jml_adegan, target = _outline_buku(cfg)
        if status == "kosong":
            sys.exit(messages.t("cli.no_plan_cards"))
        print(messages.t("cli.outline_book", path=out))
        target_txt = (messages.t("cli.target_words", nilai=_format_angka(target)) if target
                      else messages.t("cli.target_missing"))
        print(messages.t("cli.outline_book_detail", bab=jml_bab, adegan=jml_adegan, target=target_txt))
        return 0

    if args.all:
        folder = cfg["_akar"] / cfg.get("scenes", "scenes")
        files = sorted(folder.glob("bab-*.md"), key=_chapter_number) if folder.exists() else []
        if not files:
            sys.exit(messages.t("cli.no_plan_in", folder=folder))
        nomor = [_chapter_number(p) for p in files]
    else:
        if args.bab is None:
            sys.exit(messages.t("cli.give_chapter_or_all"))
        nomor = [int(args.bab)]

    dibuat = 0
    for bab in nomor:
        status, out, jml, target = _chapter_outline(cfg, bab)
        if status == "hilang":
            if not args.all:
                sys.exit(messages.t("cli.missing_plan_hint", path=out, bab=bab))
            print(messages.t("cli.skip_missing", path=out))
        elif status == "kosong":
            if not args.all:
                sys.exit(messages.t("cli.no_scene_cards", path=out))
            print(messages.t("cli.no_scene_cards_skip", path=out))
        else:
            print(messages.t("cli.outline_written", path=out))
            target_txt = (messages.t("cli.target_words", nilai=_format_angka(target)) if target
                          else messages.t("cli.target_missing"))
            print(messages.t("cli.outline_detail", adegan=jml, target=target_txt))
            dibuat += 1

    if args.all:
        print(messages.t("cli.outline_count", jumlah=dibuat))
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
        for line in p.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\s*(?:bab[-\s]*)?(\d+)\s*[:=]\s*(\d+(?:[.,]\d+)?)\s*$", line, re.I)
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


def _kurva(value):
    blok = "▁▂▃▄▅▆▇█"
    i = max(0, min(7, round((value - 1) / 9 * 7)))
    return blok[i]


def cmd_pacing(args):
    cfg = load(args.dir)
    bab = chapter_files(cfg)
    if not bab:
        sys.exit(messages.t("cli.no_chapters"))

    skor, sumber = _skor_tension(cfg, args.tension)
    data = []
    for p in bab:
        teks = p.read_text(encoding="utf-8")
        n = _chapter_number(p)
        m = metrik(teks)
        d = dialog(teks)
        k = len(teks.split())
        rasio = 100 * sum(len(x.split()) for x in d) / k if k else 0
        data.append({
            "n": n,
            "judul": _chapter_title(teks, p),
            "kata": k,
            "adegan": count_scenes(teks),
            "dialog": rasio,
            "rata": m.get("rata", 0),
            "skor": skor.get(n),
        })

    total = sum(x["kata"] for x in data)
    angka = [x["kata"] for x in data]
    median = st.median(angka)
    maks = max(angka)
    adegan = sum(x["adegan"] for x in data)

    line = [
        f"# Pacing Blueprint — {cfg['title']}", "",
        f"{len(data)} bab, {total} kata, {adegan} adegan. "
        f"Median {median:.0f} kata/bab, rentang {min(angka)}–{maks}.", "",
        "## Tabel bab", "",
        "| Bab | Judul | Kata | Adegan | Dialog | Rata kalimat | Tension |",
        "|---:|---|---:|---:|---:|---:|---:|",
    ]
    for x in data:
        skor_txt = f"{x['skor']:g}" if x["skor"] is not None else "—"
        line.append(
            f"| {x['n']} | {_sel(x['judul'])} | {x['kata']} | {x['adegan']} | "
            f"{x['dialog']:.0f}% | {x['rata']:.1f} | {skor_txt} |"
        )

    line += ["", "## Panjang bab", "", "```text"]
    for x in data:
        lebar = max(1, round(x["kata"] / maks * 30)) if maks else 0
        line.append(f"Bab {x['n']:>2} {'█' * lebar:<30} {x['kata']:>6}")
    line += ["```", ""]

    line += [
        "## Kurva tension", "",
    ]
    if skor:
        line += ["| Bab | Skor | Kurva |", "|---:|---:|---|"]
        for x in data:
            if x["skor"] is None:
                line.append(f"| {x['n']} | — | |")
            else:
                line.append(f"| {x['n']} | {x['skor']:g} | {_kurva(x['skor'])} |")
        hilang = [x["n"] for x in data if x["skor"] is None]
        if hilang:
            line += ["", f"Skor belum diisi: {', '.join(f'bab {n}' for n in hilang)}."]
    else:
        line += [
            f"Belum ada skor tension di `{_relatif(sumber, cfg['_akar'])}`.",
            "",
            "Isi satu baris per bab, skala 1-10:",
            "",
            "```text",
            "bab-01: 3",
            "bab-02: 4",
            "```",
        ]

    line += ["", "## Grid struktur (perkiraan)", "",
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
        line.append(f"| {label} | {x['n']} | {x['kata']} | |")

    catatan = []
    if len(data) >= 3:
        for x in data:
            if x["kata"] < 0.65 * median:
                catatan.append(f"Bab {x['n']} pendek: {x['kata']} kata (median {median:.0f}).")
            elif x["kata"] > 1.5 * median:
                catatan.append(f"Bab {x['n']} panjang: {x['kata']} kata (median {median:.0f}).")
    if skor:
        value = [x["skor"] for x in data if x["skor"] is not None]
        if len(value) >= 3 and st.pstdev(value) < 0.8:
            catatan.append("Kurva tension relatif datar. Variasikan tekanan antar bab.")
        if len(value) >= 3 and all(v >= 8 for v in value):
            catatan.append("Semua skor tension 8+. Pembaca tidak mendapat jeda.")
        for i in range(len(data) - 3):
            jendela = [data[i + j]["skor"] for j in range(3)]
            if all(v is not None for v in jendela) and len(set(jendela)) == 1:
                catatan.append(
                    f"Bab {data[i]['n']}–{data[i + 2]['n']} punya skor tension sama ({jendela[0]:g})."
                )
    if not catatan:
        catatan.append("Tidak ada anomali panjang atau tension yang mencolok.")

    line += ["", "## Catatan", ""] + [f"- {x}" for x in catatan]
    line += [
        "",
        "Posisi grid hanya patokan persentase. Sesuaikan dengan struktur dan genre novel.",
        "",
    ]

    out = cfg["_akar"] / cfg["output"] / "pacing.md"
    write(out, "\n".join(line))
    print(messages.t("cli.pacing_written", path=out))
    print(messages.t("cli.pacing_detail", bab=len(data), kata=total,
                     median=f"{median:.0f}", adegan=adegan))
    return 0


def check_draft(cfg, path, chapter_number=None, strict_voice=False):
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

    if chapter_number is not None:
        title = publishing.CHAPTER_HEADING_RE.search(teks)
        if title and int(title.group(1)) != int(chapter_number):
            number_message = messages.t("check.note.heading_number")
            if number_message not in gagal:
                gagal.append(number_message)

    pendek = messages.t("check.note.short_dialog")
    dialog_pendek = pendek in c1
    c1 = [x for x in c1 if x != pendek]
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
check_file = check_draft


def cmd_check(args):
    cfg = load(args.dir)
    if not DATA.exists():
        print(messages.t("check.no_data"))
    total = 0
    dialog_pendek = 0
    semua = chapter_files(cfg)
    for nomor, name in publishing.duplicate_chapters(semua):
        print(messages.t("check.dup_heading", berkas=name[0]))
        print(messages.t("check.dup_line", nomor=nomor, daftar=", ".join(name)))
        print(messages.t("check.dup_note", pertama=name[0]))
        total += 1
    for p in semua:
        result = check_draft(cfg, p)
        gagal = result["masalah"]
        total += len(gagal)
        if result["dialog_pendek"]:
            dialog_pendek += 1
        if args.ringkas and not gagal:
            continue
        status = messages.t("check.ok") if not gagal else messages.t(
            "check.problems", jumlah=len(gagal))
        print(messages.t("check.heading", berkas=p.name, status=status))
        for g in gagal:
            print(messages.t("cli.check_item", teks=g))
        if not args.ringkas:
            for t in result["tinjau"]:
                print(messages.t("cli.check_review_item", teks=t))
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
                print(messages.t("cli.check_item", teks=x))

    print("\n" + messages.t("check.total", jumlah=total))
    return 1 if total else 0


def cmd_promote(args):
    cfg = load(args.dir)
    akar = cfg["_akar"]
    bab = int(args.bab)
    if not (1 <= bab <= 999):
        sys.exit(messages.t("promote.bad_range"))
    draft = akar / "drafts" / f"bab-{bab:02d}.md"
    if not draft.exists():
        sys.exit(messages.t("promote.no_draft", path=draft))

    target = akar / cfg["chapters"] / f"bab-{bab:02d}.md"
    kembar = sorted(p for p in publishing.chapter_files(cfg)
                    if publishing.chapter_number(p) == bab and p != target)
    if kembar:
        name = ", ".join(p.name for p in kembar)
        sys.exit(messages.t("promote.duplicate", nomor=bab, daftar=name))

    try:
        result = check_draft(cfg, draft, chapter_number=bab,
                            strict_voice=getattr(args, "strict_voice", False))
    except RuntimeError as e:
        sys.exit(messages.t("promote.read_failed", pesan=e))

    print(messages.t("cli.promote_heading", berkas=draft.name,
                     status=(messages.t("cli.promote_ok") if result["ok"]
                             else messages.t("cli.promote_problems", jumlah=len(result["masalah"])))))
    for g in result["masalah"]:
        print(messages.t("cli.check_item", teks=g))
    for t in result["tinjau"]:
        print(messages.t("cli.check_review_item", teks=t))

    if result["dialog_pendek"]:
        print(messages.t("cli.short_dialog_note"))

    if not result["ok"] and not getattr(args, "force", False):
        sys.exit(messages.t("promote.cancelled", jumlah=len(result["masalah"]),
                            berkas=draft.name))

    _, hash_kini, _ = publishing.read_file(draft)
    if hash_kini != result["hash"]:
        sys.exit(messages.t("promote.changed"))

    try:
        cadangan = make_snapshot(akar, "sebelum-promote")
        verifikasi_snapshot(akar, cadangan)
    except Exception as e:
        sys.exit(messages.t("promote.snapshot_failed", pesan=e))

    _, hash_akhir, _ = publishing.read_file(draft)
    if hash_akhir != result["hash"]:
        sys.exit(messages.t("promote.changed_after"))

    write(target, result["isi"])
    print(messages.t("promote.done", path=target.relative_to(akar),
                     kata=result["kata"], snapshot=cadangan.name))
    return 0


# ---------------------------------------------------------------- context

def _trim_words(teks, maks):
    """Trim text to a word count on line boundaries; return (text, trimmed)."""
    teks = (teks or "").strip()
    if maks <= 0 or len(teks.split()) <= maks:
        return teks, False
    result, words = [], 0
    for line in teks.splitlines():
        n = len(line.split())
        if words + n > maks:
            break
        result.append(line)
        words += n
    if not result:
        return " ".join(teks.split()[:maks]) + " …", True
    return "\n".join(result).rstrip() + "\n\n… dipotong karena anggaran kata.", True


def _text_parts(teks, name, berikut):
    m = re.search(rf"###\s*{name}\s*\n(.*?)(?=###\s*{berikut}|\Z)", teks, re.S | re.I)
    return m.group(1).strip() if m else ""


def _benang_terbuka(teks):
    result = []
    for line in teks.splitlines():
        b = line.strip()
        if not b.startswith("|"):
            continue
        sel = [x.strip() for x in b.strip("|").split("|")]
        if len(sel) < 4 or set("".join(sel)) <= set("-: "):
            continue
        status = sel[-1].lower()
        if any(k in status for k in ("tutup", "selesai", "closed", "done")):
            continue
        result.append(b)
    return "\n".join(result)


def _glossary_names(teks):
    name = []
    m = re.search(r"^## Nama Tokoh.*?$(.*?)(?=^## |\Z)", teks, re.S | re.M | re.I)
    if not m:
        return name
    for line in m.group(1).splitlines():
        if not line.strip().startswith("-"):
            continue
        content = line.strip().lstrip("-").strip()
        content = re.split(r"\s+[—–-]\s+|\s+\(", content)[0].strip()
        if content and content not in name:
            name.append(content)
    return name


def _angka_ribuan(teks):
    return sorted(set(re.findall(r"(?<![\d.])\d{1,3}(?:\.\d{3})+(?!\d)", teks)))


def cmd_context(args):
    cfg = load(args.dir)
    akar = cfg["_akar"]
    bab = int(args.bab)
    if bab < 1:
        sys.exit(messages.t("cli.bab_invalid"))

    semua = chapter_files(cfg)
    sebelum = [p for p in semua if _chapter_number(p) < bab]
    teks_sebelum = "\n\n".join(baca(p) for p in sebelum)

    rencana_p = akar / cfg.get("scenes", "scenes") / f"bab-{bab:02d}.md"
    chapter_path = akar / cfg["chapters"] / f"bab-{bab:02d}.md"
    title = ""
    if rencana_p.exists():
        title = _card_title(cfg, bab, baca(rencana_p))
    elif chapter_path.exists():
        title = _chapter_title(baca(chapter_path), chapter_path)

    def bible_file(key):
        p = akar / cfg.get(key, "")
        return baca(p) if cfg.get(key) and p.exists() else ""

    glos = bible_file("glossary")
    tim = bible_file("timeline")
    threads = baca(akar / "bible" / "plot-threads.md") if (akar / "bible" / "plot-threads.md").exists() else ""
    vcard = bible_file("voice_card")
    v = cfg["voice"]
    doc = lambda key, **kw: messages.render(cfg.get("language") or messages.DEFAULT, key, **kw)  # noqa: E731

    # Numbered sections, each with its own word budget.
    parts = [
        (doc("doc.context.sec_canon"),
         glos or doc("doc.context.no_canon"), 340),
        (doc("doc.context.sec_timeline"),
         writer.timeline_up_to(tim, bab) or doc("doc.context.no_timeline"), 220),
        (doc("doc.context.sec_voice"),
         "\n".join(x for x in (
             (doc("doc.context.voice_ban", daftar=_text_parts(vcard, "Dilarang", "Dibatasi"))
              if _text_parts(vcard, "Dilarang", "Dibatasi") else ""),
             (doc("doc.context.voice_limit", batas=v['kata_batas'],
                  daftar=_text_parts(vcard, "Dibatasi", "Bebas"))
              if _text_parts(vcard, "Dibatasi", "Bebas") else ""),
             doc("doc.context.thresholds", rata_min=v['rata_min'], rata_maks=v['rata_maks'],
                 sd_min=v['sd_min'], p30_min=v['p30_min'], p30_maks=v['p30_maks'],
                 pembuka_min=v['pembuka_min']),
         ) if x) or doc("doc.context.no_voice"), 200),
        (doc("doc.context.sec_threads"),
         _benang_terbuka(threads) or doc("doc.context.no_threads"), 140),
    ]

    if rencana_p.exists():
        cards = _cards_from_plan(baca(rencana_p))
        line = []
        for k in cards:
            ket = " | ".join(x for x in (
                k.get("pov"), k.get("lokasi"), k.get("keinginan"),
                k.get("konflik"), k.get("hasil")) if x)
            target = doc("doc.context.plan_target", n=k["target"]) if k.get("target") else ""
            line.append(doc("doc.context.plan_line", nomor=k["nomor"], isi=ket or "[isi]",
                            target=target))
        plan_content = "\n".join(line) or doc("doc.context.plan_empty")
    else:
        plan_content = doc("doc.context.no_plan", bab=bab)

    jejak = []
    for p in sebelum:
        t = baca(p)
        jejak.append(doc("doc.context.trace_line", nomor=_chapter_number(p),
                         judul=_chapter_title(t, p), kata=len(t.split()),
                         buka=_kutip(t, awal=True), tutup=_kutip(t, awal=False)))
    trace_content = "\n".join(jejak) or doc("doc.context.no_trace", bab=bab)

    name = _character_list(cfg) or _glossary_names(glos)
    name_counts = [(n, len(re.findall(r"\b" + re.escape(n.split()[0]) + r"\b", teks_sebelum)))
                for n in name]
    name_counts = [(n, c) for n, c in sorted(name_counts, key=lambda x: (-x[1], x[0])) if c]
    angka_sebelum = _angka_ribuan(teks_sebelum)
    acuan = set(_angka_ribuan(glos + "\n" + tim))
    number_lines = [f"- {n}" + ("" if n in acuan else doc("doc.context.not_in_bible"))
                    for n in angka_sebelum]
    used_content = "\n".join(x for x in (
        (doc("doc.context.names_seen",
             daftar=", ".join(f"{n} ({c}x)" for n, c in name_counts[:12])) if name_counts else ""),
        (doc("doc.context.numbers_used", daftar="\n".join(number_lines))
         if number_lines else ""),
    ) if x) or doc("doc.context.no_used")

    parts += [
        (doc("doc.context.sec_plan", bab=bab), plan_content, 180),
        (doc("doc.context.sec_trace"), trace_content, 220),
        (doc("doc.context.sec_used"), used_content, 140),
    ]

    title_suffix = f" — {title}" if title else ""
    kepala = [
        doc("doc.context.title", bab=bab, suffix=title_suffix), "",
        doc("doc.context.intro"),
        doc("doc.context.rule"), "",
        doc("doc.context.novel", judul=cfg['title'], penulis=cfg['author']),
        doc("doc.context.language", bahasa=cfg['language']),
        doc("doc.context.chapter_title", judul=title or doc("doc.context.no_title")),
        doc("doc.context.this_chapter", bab=bab, jumlah=len(semua)),
        doc("doc.context.last_source",
            path=(f"`{sebelum[-1].relative_to(akar)}`" if sebelum
                  else doc("doc.context.no_previous"))),
        "",
    ]
    ekor = [
        doc("doc.context.before_start"), "",
        doc("doc.context.step1", bab=bab),
        doc("doc.context.step2"),
        doc("doc.context.step3"),
        doc("doc.context.step4"),
        "",
    ]

    # The word budget is computed from what is left after the header and
    # instructions, so the file total stays close to --maks-kata.
    overhead = len("\n".join(kepala + ekor).split())
    sisa = max(args.max_words - overhead, 120)
    total_jatah = sum(j for _, _, j in parts)
    skala = (sisa / total_jatah) if total_jatah > sisa else 1.0
    dipotong = []

    line = list(kepala)
    for judul_bagian, content, jatah in parts:
        content, kena = _trim_words(content, max(30, int(jatah * skala)))
        if kena:
            dipotong.append(judul_bagian)
        line += [f"## {judul_bagian}", "", content, ""]
    line += ekor

    teks = "\n".join(line).rstrip() + "\n"
    word_count = len(teks.split())

    if args.cetak:
        print(teks, end="")
    else:
        out = akar / args.out / f"bab-{bab:02d}.md"
        write(out, teks)
        print(messages.t("cli.context_written", bab=bab, path=out, kata=word_count))
        if word_count > args.max_words:
            print(messages.t("cli.context_over_budget", kata=word_count, maks=args.max_words))
        if dipotong:
            print(messages.t("cli.context_cut", daftar=", ".join(dipotong)))
            print(messages.t("cli.context_raise", maks=args.max_words))
    return 0


# ---------------------------------------------------------------- doctor

def cmd_doctor(args):
    ok = True
    for alat in ("pandoc",):
        if shutil.which(alat):
            print(messages.t("cli.tool_ok", alat=alat))
        else:
            print(messages.t("cli.tool_missing", alat=alat))
            ok = False
    print(messages.t("cli.kbbi_line",
                     tanda=messages.t("pub.status_ok") if DATA.exists() else messages.t("pub.status_warn"),
                     nama=DATA.name))
    try:
        cfg = load(args.dir)
        active_paths = cfg.get("_paths") or project_paths.resolve_paths(cfg["_akar"])
        label_cfg = active_paths.project_file.relative_to(cfg["_akar"]).as_posix()
        print(messages.t("cli.project_line", label=label_cfg, judul=cfg["title"]))
        for k in ("glossary", "timeline", "voice_card"):
            p = cfg["_akar"] / cfg[k]
            print(messages.t("cli.file_line",
                             tanda=messages.t("pub.status_ok") if p.exists() else messages.t("pub.status_warn"),
                             kunci=k, nama=p.name))
        print(messages.t("cli.chapters_count", jumlah=len(chapter_files(cfg))))
        publishing.check(cfg)
    except SystemExit:
        ok = False
    print(messages.t("cli.ready") if ok else messages.t("cli.fix_items"))
    return 0 if ok else 1


# ---------------------------------------------------------------- main

# Commands that write to the project folder: run under project_lock so the
# Web UI and CLI do not clobber each other. Read and network commands
# (detect) are deliberately unlocked because they can run long.
PERINTAH_MENULIS = frozenset({
    # write to output/, snapshots, or drafts/. "check" only reads.
    # "write" writes drafts/bab-NN.md then calls context; the reentrant lock
    # makes context (which also locks on its own) safe inside it.
    "build", "cards", "cold-read", "context", "kit", "outline", "package",
    "continuity", "finalize", "migrate-ncw", "pacing", "pdf", "pitch", "promote",
    "report", "review", "riset", "serial", "start",
    "sinopsis", "snapshot", "write", "revision",
})


def _jalankan(args):
    """Run one parsed command, under a lock when needed."""
    akar = Path(str(Path(getattr(args, "dir", ".")).resolve()))
    # `init` and `adopsi` have their own --lang for the book, so only the
    # global flag counts for terminal messages (stored as message_lang).
    messages.select(getattr(args, "message_lang", None), messages.project_language(akar))
    name = getattr(args, "cmd", "")
    pakai_lock = name in PERINTAH_MENULIS and project_paths.projects_present(akar)
    if not pakai_lock:
        result = args.func(args)
        return result if isinstance(result, int) else 0
    tunggu = float(os.environ.get("NOVEL_LOCK_TIMEOUT", "30"))
    with publishing.project_lock(akar, tunggu=tunggu):
        result = args.func(args)
    return result if isinstance(result, int) else 0


def _global_opts(argumen):
    """Read --lang and --dir only when they come before the subcommand.

    `init` and `adopsi` reuse `--lang` for the book language, so a `--lang`
    after the subcommand must not change terminal messages.
    """
    bahasa, folder, i = None, None, 0
    while i < len(argumen):
        a = argumen[i]
        if a.startswith("--lang="):
            bahasa = a.split("=", 1)[1]
        elif a.startswith("--dir="):
            folder = a.split("=", 1)[1]
        elif a in ("--lang", "--dir") and i + 1 < len(argumen):
            if a == "--lang":
                bahasa = argumen[i + 1]
            else:
                folder = argumen[i + 1]
            i += 1
        elif not a.startswith("-"):
            break
        i += 1
    return bahasa, folder


def main(argv=None):
    argumen = list(sys.argv[1:] if argv is None else argv)
    bahasa, folder = _global_opts(argumen)
    messages.begin(bahasa)
    messages.use_project(messages.project_language(folder or "."))
    ap = _bangun_parser()
    args = ap.parse_args(argumen)
    args.message_lang = bahasa
    return _jalankan(args)


def _bangun_parser():
    """The argparse tree for every subcommand (order matters: --help)."""
    ap = argparse.ArgumentParser(
        prog="novel",
        description=messages.t("help.main.description"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            messages.t("help.main.epilog")
        ),
    )
    ap.add_argument("--dir", default=".", help=messages.t("help.main.dir"))
    ap.add_argument("--lang", help=messages.t("help.main.lang"))
    ap.add_argument("--version", action="version", version=f"novel-co-writer {VERSION}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    # ponytail: rename the default positional group so section order is unchanged.
    ap._positionals.title = messages.t("help.main.commands")

    p = sub.add_parser(
        "init",
        help=messages.t("help.init.help"),
        description=messages.t("help.init.description"),
        epilog=messages.t("help.init.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("folder", help=messages.t("help.init.folder"))
    p.add_argument("--title", required=True, help=messages.t("help.init.title"))
    p.add_argument("--author", required=True, help=messages.t("help.init.author"))
    p.add_argument("--lang", default="id", help=messages.t("help.init.lang"))
    p.add_argument("--date", default="2026-01-01", help=messages.t("help.init.date"))
    p.add_argument("--vendored", action="store_true",
                   help=messages.t("help.init.vendored"))
    p.set_defaults(func=cmd_init)

    p = sub.add_parser(
        "adopsi",
        help=messages.t("help.adopsi.help"),
        description=(messages.t("help.adopsi.description")),
        epilog=messages.t("help.adopsi.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("folder", nargs="?", default=".",
                   help=messages.t("help.adopsi.folder"))
    p.add_argument("--title", help=messages.t("help.adopsi.title"))
    p.add_argument("--author", help=messages.t("help.adopsi.author"))
    p.add_argument("--lang", default="id", help=messages.t("help.adopsi.lang"))
    p.add_argument("--date", help=messages.t("help.adopsi.date"))
    p.set_defaults(func=cmd_adopsi)

    p = sub.add_parser(
        "migrate-ncw",
        help=messages.t("help.migrate-ncw.help"),
        description=(messages.t("help.migrate-ncw.description")),
        epilog=messages.t("help.migrate-ncw.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("folder", nargs="?", default=".",
                   help=messages.t("help.migrate-ncw.folder"))
    p.add_argument("--dry-run", action="store_true",
                   help=messages.t("help.migrate-ncw.dry-run"))
    p.set_defaults(func=cmd_migrate_ncw)

    p = sub.add_parser(
        "build",
        help=messages.t("help.build.help"),
        description=messages.t("help.build.description"),
        epilog=messages.t("help.build.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.set_defaults(func=cmd_build)

    p = sub.add_parser(
        "check",
        help=messages.t("help.check.help"),
        description=messages.t("help.check.description"),
        epilog=messages.t("help.check.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--ringkas", action="store_true", help=messages.t("help.check.ringkas"))
    p.set_defaults(func=cmd_check)

    p = sub.add_parser(
        "compare",
        help=messages.t("help.compare.help"),
        description=messages.t("help.compare.description"),
        epilog=messages.t("help.compare.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("lama", help=messages.t("help.compare.lama"))
    p.add_argument("baru", help=messages.t("help.compare.baru"))
    p.add_argument("--ketat", action="store_true", help=messages.t("help.compare.ketat"))
    p.add_argument("--maks", type=int, default=12, help=messages.t("help.compare.maks"))
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser(
        "kit",
        help=messages.t("help.kit.help"),
        description=messages.t("help.kit.description"),
        epilog=messages.t("help.kit.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", type=int, help=messages.t("help.kit.bab"))
    p.add_argument("--force", action="store_true", help=messages.t("help.kit.force"))
    p.set_defaults(func=cmd_kit)

    p = sub.add_parser(
        "doctor",
        help=messages.t("help.doctor.help"),
        description=messages.t("help.doctor.description"),
        epilog=messages.t("help.doctor.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser(
        "riset",
        help=messages.t("help.riset.help"),
        description=messages.t("help.riset.description"),
        epilog=messages.t("help.riset.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", nargs="?", type=int, help=messages.t("help.riset.bab"))
    p.add_argument("--force", action="store_true", help=messages.t("help.riset.force"))
    p.set_defaults(func=cmd_riset)

    p = sub.add_parser(
        "snapshot",
        help=messages.t("help.snapshot.help"),
        description=messages.t("help.snapshot.description"),
        epilog=messages.t("help.snapshot.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--list", action="store_true", help=messages.t("help.snapshot.list"))
    p.add_argument("--restore", metavar="NAMA", help=messages.t("help.snapshot.restore"))
    p.add_argument("--force", action="store_true", help=messages.t("help.snapshot.force"))
    p.add_argument("--label", help=messages.t("help.snapshot.label"))
    p.set_defaults(func=cmd_snapshot)

    p = sub.add_parser(
        "cold-read",
        help=messages.t("help.cold-read.help"),
        description=messages.t("help.cold-read.description"),
        epilog=messages.t("help.cold-read.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", type=int, help=messages.t("help.cold-read.bab"))
    p.set_defaults(func=cmd_cold_read)

    p = sub.add_parser(
        "review",
        help=messages.t("help.review.help"),
        description=messages.t("help.review.description"),
        epilog=messages.t("help.review.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", type=int, help=messages.t("help.review.bab"))
    p.add_argument("--json", action="store_true", help=messages.t("help.review.json"))
    p.add_argument("--severity", choices=("info", "warning", "error"), default="info",
                   help=messages.t("help.review.severity"))
    p.add_argument("--dismiss", action="append", default=[], metavar="ID",
                   help=messages.t("help.review.dismiss"))
    p.add_argument("--undismiss", action="append", default=[], metavar="ID",
                   help=messages.t("help.review.undismiss"))
    p.add_argument("--ai", action="store_true", help=messages.t("help.review.ai"))
    p.set_defaults(func=cmd_review)

    p = sub.add_parser(
        "usage",
        help=messages.t("help.usage.help"),
        description=messages.t("help.usage.description"),
        epilog=messages.t("help.usage.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--json", action="store_true", help=messages.t("help.usage.json"))
    p.set_defaults(func=cmd_usage)

    p = sub.add_parser(
        "tokens",
        help=messages.t("help.tokens.help"),
        description=messages.t("help.tokens.description"),
        epilog=messages.t("help.tokens.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("text", nargs="*", help=messages.t("help.tokens.text"))
    p.add_argument("--file", help=messages.t("help.tokens.file"))
    p.add_argument("--model", default="", help=messages.t("help.tokens.model"))
    p.add_argument("--json", action="store_true", help=messages.t("help.tokens.json"))
    p.set_defaults(func=cmd_tokens)

    p = sub.add_parser(
        "retrieve",
        help=messages.t("help.retrieve.help"),
        description=messages.t("help.retrieve.description"),
        epilog=messages.t("help.retrieve.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", type=int, help=messages.t("help.retrieve.bab"))
    p.add_argument("--budget", type=int, default=context_mod.DEFAULT_BUDGET,
                   help=messages.t("help.retrieve.budget"))
    p.add_argument("--json", action="store_true", help=messages.t("help.retrieve.json"))
    p.set_defaults(func=cmd_retrieve)

    p = sub.add_parser(
        "revision",
        help=messages.t("help.revision.help"),
        description=messages.t("help.revision.description"),
        epilog=messages.t("help.revision.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("action", choices=("draft", "list", "show", "critique",
                                      "approve", "reject"))
    p.add_argument("id", nargs="?", help=messages.t("help.revision.id"))
    p.add_argument("--bab", type=int, help=messages.t("help.revision.bab"))
    p.add_argument("--instruction", help=messages.t("help.revision.instruction"))
    p.add_argument("--model", help=messages.t("help.revision.model"))
    p.set_defaults(func=cmd_revision)

    p = sub.add_parser(
        "emotion",
        help=messages.t("help.emotion.help"),
        description=messages.t("help.emotion.description"),
        epilog=messages.t("help.emotion.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--json", action="store_true", help=messages.t("help.emotion.json"))
    p.set_defaults(func=cmd_emotion)

    p = sub.add_parser(
        "voice",
        help=messages.t("help.voice.help"),
        description=messages.t("help.voice.description"),
        epilog=messages.t("help.voice.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--build", action="store_true", help=messages.t("help.voice.build"))
    p.add_argument("--sample", action="append", default=[], metavar="FILE",
                   help=messages.t("help.voice.sample"))
    p.add_argument("bab", nargs="?", type=int, help=messages.t("help.voice.bab"))
    p.add_argument("--json", action="store_true", help=messages.t("help.voice.json"))
    p.add_argument("--allow", action="append", default=[], metavar="BAB",
                   help=messages.t("help.voice.allow"))
    p.add_argument("--unallow", action="append", default=[], metavar="BAB",
                   help=messages.t("help.voice.unallow"))
    p.set_defaults(func=cmd_voice)

    p = sub.add_parser(
        "timeline",
        help=messages.t("help.timeline.help"),
        description=messages.t("help.timeline.description"),
        epilog=messages.t("help.timeline.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", nargs="?", type=int, help=messages.t("help.timeline.bab"))
    p.add_argument("--json", action="store_true", help=messages.t("help.timeline.json"))
    p.set_defaults(func=cmd_timeline)

    p = sub.add_parser(
        "scene",
        help=messages.t("help.scene.help"),
        description=messages.t("help.scene.description"),
        epilog=messages.t("help.scene.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", nargs="?", type=int, help=messages.t("help.scene.bab"))
    p.add_argument("--json", action="store_true", help=messages.t("help.scene.json"))
    p.add_argument("--dismiss", action="append", default=[], metavar="ID",
                   help=messages.t("help.review.dismiss"))
    p.add_argument("--undismiss", action="append", default=[], metavar="ID",
                   help=messages.t("help.review.undismiss"))
    p.set_defaults(func=cmd_scene)

    p = sub.add_parser(
        "dialogue",
        help=messages.t("help.dialogue.help"),
        description=messages.t("help.dialogue.description"),
        epilog=messages.t("help.dialogue.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", type=int, help=messages.t("help.dialogue.bab"))
    p.add_argument("--json", action="store_true", help=messages.t("help.dialogue.json"))
    p.add_argument("--dismiss", action="append", default=[], metavar="ID",
                   help=messages.t("help.review.dismiss"))
    p.add_argument("--undismiss", action="append", default=[], metavar="ID",
                   help=messages.t("help.review.undismiss"))
    p.set_defaults(func=cmd_dialogue)

    p = sub.add_parser(
        "arc",
        help=messages.t("help.arc.help"),
        description=messages.t("help.arc.description"),
        epilog=messages.t("help.arc.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--character", help=messages.t("help.arc.character"))
    p.add_argument("--json", action="store_true", help=messages.t("help.arc.json"))
    p.set_defaults(func=cmd_arc)

    p = sub.add_parser(
        "finalize",
        help=messages.t("help.finalize.help"),
        description=messages.t("help.finalize.description"),
        epilog=messages.t("help.finalize.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--json", action="store_true", help=messages.t("help.finalize.json"))
    p.add_argument("--no-export", dest="no_export", action="store_true",
                   help=messages.t("help.finalize.no_export"))
    p.add_argument("--pdf", action="store_true", help=messages.t("help.finalize.pdf"))
    p.add_argument("--snapshot", help=messages.t("help.finalize.snapshot"))
    p.set_defaults(func=cmd_finalize)

    p = sub.add_parser(
        "story",
        help=messages.t("help.story.help"),
        description=messages.t("help.story.description"),
        epilog=messages.t("help.story.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--json", action="store_true", help=messages.t("help.story.json"))
    p.set_defaults(func=cmd_story)

    p = sub.add_parser(
        "dashboard",
        help=messages.t("help.dashboard.help"),
        description=messages.t("help.dashboard.description"),
        epilog=messages.t("help.dashboard.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--json", action="store_true", help=messages.t("help.dashboard.json"))
    p.set_defaults(func=cmd_dashboard)

    p = sub.add_parser(
        "start",
        help=messages.t("help.start.help"),
        description=messages.t("help.start.description"),
        epilog=messages.t("help.start.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("folder", nargs="?", default=".",
                   help=messages.t("help.start.folder"))
    p.add_argument("--title", help=messages.t("help.start.title"))
    p.add_argument("--author", help=messages.t("help.start.author"))
    p.add_argument("--lang", help=messages.t("help.start.lang"))
    p.add_argument("--date", help=messages.t("help.start.date"))
    p.add_argument("--genre", help=messages.t("help.start.genre"))
    p.add_argument("--target", type=int, help=messages.t("help.start.target"))
    p.add_argument("--premise", help=messages.t("help.start.premise"))
    p.add_argument("--character", help=messages.t("help.start.character"))
    p.add_argument("--desire", help=messages.t("help.start.desire"))
    p.add_argument("--flaw", help=messages.t("help.start.flaw"))
    p.add_argument("--conflict", help=messages.t("help.start.conflict"))
    p.add_argument("--chapter-title", dest="chapter_title",
                   help=messages.t("help.start.chapter-title"))
    p.add_argument("--opening", help=messages.t("help.start.opening"))
    p.add_argument("--skip", action="store_true", help=messages.t("help.start.skip"))
    p.set_defaults(func=cmd_start)

    p = sub.add_parser(
        "continuity",
        help=messages.t("help.continuity.help"),
        description=messages.t("help.continuity.description"),
        epilog=messages.t("help.continuity.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", type=int, help=messages.t("help.continuity.bab"))
    p.add_argument("--json", action="store_true", help=messages.t("help.continuity.json"))
    p.add_argument("--model", help=messages.t("help.continuity.model"))
    p.add_argument("--estimate", action="store_true",
                   help=messages.t("help.continuity.estimate"))
    p.add_argument("--max-tokens", dest="max_tokens", type=int,
                   help=messages.t("help.continuity.max_tokens"))
    p.set_defaults(func=cmd_continuity)

    p = sub.add_parser(
        "cards",
        help=messages.t("help.cards.help"),
        description=messages.t("help.cards.description"),
        epilog=messages.t("help.cards.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", nargs="?", type=int, help=messages.t("help.cards.bab"))
    p.add_argument("--all", action="store_true", help=messages.t("help.cards.all"))
    p.add_argument("--plan", action="store_true", help=messages.t("help.cards.plan"))
    p.add_argument("--adegan", type=int, default=3, help=messages.t("help.cards.adegan"))
    p.add_argument("--judul", help=messages.t("help.cards.judul"))
    p.add_argument("--force", action="store_true", help=messages.t("help.cards.force"))
    p.set_defaults(func=cmd_cards)

    p = sub.add_parser(
        "outline",
        help=messages.t("help.outline.help"),
        description=messages.t("help.outline.description"),
        epilog=messages.t("help.outline.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", nargs="?", type=int, help=messages.t("help.outline.bab"))
    p.add_argument("--all", action="store_true", help=messages.t("help.outline.all"))
    p.add_argument("--book", action="store_true", help=messages.t("help.outline.book"))
    p.set_defaults(func=cmd_outline)

    p = sub.add_parser(
        "pacing",
        help=messages.t("help.pacing.help"),
        description=messages.t("help.pacing.description"),
        epilog=messages.t("help.pacing.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--tension", metavar="BERKAS", help=messages.t("help.pacing.tension"))
    p.set_defaults(func=cmd_pacing)

    p = sub.add_parser(
        "context",
        help=messages.t("help.context.help"),
        description=(
            messages.t("help.context.description")
        ),
        epilog=(
            messages.t("help.context.epilog")
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", type=int, help=messages.t("help.context.bab"))
    p.add_argument("--maks-kata", dest="max_words", type=int, default=1200,
                   help=messages.t("help.context.maks-kata"))
    p.add_argument("--out", default="output/konteks",
                   help=messages.t("help.context.out"))
    p.add_argument("--cetak", action="store_true", help=messages.t("help.context.cetak"))
    p.set_defaults(func=cmd_context)

    p = sub.add_parser(
        "promote",
        help=messages.t("help.promote.help"),
        description=(
            messages.t("help.promote.description")
        ),
        epilog=messages.t("help.promote.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", type=int, help=messages.t("help.promote.bab"))
    p.add_argument("--strict-voice", action="store_true",
                   help=messages.t("help.promote.strict-voice"))
    p.add_argument("--force", action="store_true",
                   help=messages.t("help.promote.force"))
    p.set_defaults(func=cmd_promote)

    publishing.register(sub)
    detect.register(sub)
    writer.register(sub)
    tui.register(sub)

    return ap


def run(argv=None):
    """Run the CLI in-process, without terminating the caller.

    Return ``(code, stdout, stderr)``. The Web UI uses this so messages,
    exit codes, and side effects match the terminal. ``SystemExit`` from
    ``sys.exit("...")`` and argparse is caught rather than left to kill the
    server process.
    """
    argumen = list(sys.argv[1:] if argv is None else argv)
    keluar, galat = io.StringIO(), io.StringIO()
    kode = 0
    with contextlib.redirect_stdout(keluar), contextlib.redirect_stderr(galat):
        try:
            kode = main(argumen)
        except SystemExit as e:
            message = e.code
            if isinstance(message, int) or message is None:
                kode = int(message or 0)
            else:
                print(message, file=sys.stderr)
                kode = 1
        except TimeoutError as e:
            print(messages.t("cli.error_prefix", galat=e), file=sys.stderr)
            kode = 1
        except BrokenPipeError:
            kode = 2
        except (OSError, shutil.Error, RuntimeError) as e:
            print(messages.t("cli.error_prefix", galat=e), file=sys.stderr)
            kode = 1
    return int(kode or 0), keluar.getvalue(), galat.getvalue()


if __name__ == "__main__":
    sys.exit(main())
