"""Helper bersama untuk tes: baca/tulis konfigurasi proyek di mode aktif.

Sejak `novel init` membuat `.ncw/`, berkas yang dulu bernama `novel.json` kini
tinggal di `.ncw/project.json` (dan codex di `.ncw/codex.json`). Helper ini
memilih lokasi yang benar otomatis supaya tes tidak perlu tahu tata letaknya,
tetapi proyek lama yang memang belum punya `.ncw/` tetap terbaca.

Hanya standard library, sama seperti tes lain.
"""

import json
from pathlib import Path


def _ncw(akar):
    return Path(akar) / ".ncw"


def path_project(akar):
    """Lokasi metadata proyek: `.ncw/project.json` atau `novel.json` lama."""
    return _ncw(akar) / "project.json" if _ncw(akar).is_dir() else Path(akar) / "novel.json"


def path_codex(akar):
    return _ncw(akar) / "codex.json" if _ncw(akar).is_dir() else Path(akar) / "novel.json"


def path_publishing(akar):
    return _ncw(akar) / "publishing.json" if _ncw(akar).is_dir() else Path(akar) / "publishing.json"


def history_dir(akar):
    """Folder riwayat/snapshot: `.ncw/history` atau `.novel_history` lama."""
    return _ncw(akar) / "history" if _ncw(akar).is_dir() else Path(akar) / ".novel_history"


def baca_project(akar):
    return json.loads(path_project(akar).read_text(encoding="utf-8"))


def tulis_project(akar, data):
    p = path_project(akar)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return p


def tulis_project_raw(akar, teks):
    """Tulis metadata mentah (dipakai untuk menguji JSON rusak)."""
    p = path_project(akar)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(teks, encoding="utf-8")
    return p


def baca_codex(akar):
    akar = Path(akar)
    if _ncw(akar).is_dir() and (_ncw(akar) / "codex.json").is_file():
        return json.loads((_ncw(akar) / "codex.json").read_text(encoding="utf-8"))
    return json.loads((akar / "novel.json").read_text(encoding="utf-8")).get("codex", [])


def tulis_codex(akar, codex):
    akar = Path(akar)
    if _ncw(akar).is_dir():
        p = _ncw(akar) / "codex.json"
        p.write_text(json.dumps(codex, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    else:
        data = baca_project(akar)
        data["codex"] = codex
        tulis_project(akar, data)


def baca_full(akar):
    """Metadata + ``codex`` sebagai satu dict (cermin `webui._novel_raw`)."""
    akar = Path(akar)
    data = baca_project(akar)
    if _ncw(akar).is_dir():
        data["codex"] = baca_codex(akar)
    return data


def tulis_full(akar, data):
    """Tulis dict gabungan; kunci ``codex`` diarahkan ke berkas yang benar."""
    akar = Path(akar)
    data = dict(data)
    codex = data.pop("codex", None)
    tulis_project(akar, data)
    if codex is not None:
        tulis_codex(akar, codex)
