#!/usr/bin/env python3
"""Code language check (decision K-1).

A Python file that starts with ``# language: en`` must use English public
identifiers. Contract names are allowed to stay Indonesian: CLI commands and
flags, ``novel.json``/``publishing.json`` keys, ``/api/`` paths, CSS classes,
DOM ids, ``localStorage`` keys, and ``bab-NN.md``.

The check covers only marked files. The rest of the tree is translated when a
phase touches it, and F7.7 finishes the cleanup.

Run from the repo root:

    python3 -B tests/test_bahasa.py -v
"""

import ast
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MARKER = re.compile(r"^\s*#\s*language:\s*en\s*$", re.MULTILINE)

# Distinctive Indonesian words, not ambiguous English ones such as "data",
# "token", "format", "target", or "status".
INDONESIAN = {
    "aktif", "alamat", "ambil", "bab", "bagian", "baris", "berkas", "buat",
    "buka", "cari", "cek", "daftar", "dapat", "draf", "gambar", "hapus",
    "hasil", "hitung", "isi", "istilah", "jalan", "judul", "kartu", "kata",
    "kecil", "kirim", "kolom", "kosong", "kunci", "lama", "masalah", "muat",
    "mulai", "nama", "nilai", "panggil", "periksa", "pesan", "pilih", "pohon",
    "proyek", "riwayat", "salin", "salinan", "saring", "selesai", "simpan",
    "susun", "tautan", "tempat", "tokoh", "tulis", "tutup", "ubah", "unduh",
    "versi", "waktu",
}

# Contract names that may appear as Python identifiers without translation.
ALLOWED = {
    "bab", "target_kata", "publishing_json", "novel_json", "allowlist_txt",
    "status_kata", "status_simpan", "daftar_cek", "mode_tulis",
}

TOKEN = re.compile(r"[A-Z]+(?=[A-Z][a-z]|\b)|[A-Z]?[a-z]+|\d+")


def is_marked(path):
    try:
        head = path.read_text(encoding="utf-8")[:1000]
    except (OSError, UnicodeDecodeError):
        return False
    return bool(MARKER.search(head))


def tokens(name):
    parts = []
    for part in name.split("_"):
        parts.extend(TOKEN.findall(part))
    return [part.lower() for part in parts]


def public_names(path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not node.name.startswith("_"):
                names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and not target.id.startswith("_"):
                    names.add(target.id)
        elif isinstance(node, ast.AnnAssign):
            target = node.target
            if isinstance(target, ast.Name) and not target.id.startswith("_"):
                names.add(target.id)
    return sorted(names)


def private_names(path):
    """Private functions, classes, and module constants.

    Dunder methods are excluded: they are dictated by the language.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = node.name
            if name.startswith("_") and not (name.startswith("__") and name.endswith("__")):
                names.add(name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id.startswith("_"):
                    names.add(target.id)
    return sorted(names)


def parameter_names(path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return sorted({node.arg for node in ast.walk(tree)
                   if isinstance(node, ast.arg)
                   and node.arg not in ("self", "cls", "args", "kwargs")})


def indonesian_names(path, allowed=ALLOWED):
    return [name for name in public_names(path)
            if name not in allowed
            and any(token in INDONESIAN for token in tokens(name))]


def _flagged(names, allowed=ALLOWED):
    return [name for name in names
            if name not in allowed
            and any(token in INDONESIAN for token in tokens(name))]


def indonesian_private_names(path, allowed=ALLOWED):
    return _flagged(private_names(path), allowed)


def indonesian_parameter_names(path, allowed=ALLOWED):
    return _flagged(parameter_names(path), allowed)


class BahasaTest(unittest.TestCase):
    def test_marked_files_use_english_names(self):
        marked = sorted(p for p in ROOT.rglob("*.py") if is_marked(p))
        self.assertTrue(marked, "no file carries the '# language: en' marker")
        for path in marked:
            found = indonesian_names(path)
            self.assertEqual(
                found, [],
                f"{path.relative_to(ROOT)} has Indonesian public names: {found}")

    def test_rejects_an_indonesian_example(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "contoh.py"
            path.write_text(
                "# language: en\n"
                "def ambil_data():\n"
                "    return 1\n",
                encoding="utf-8")
            self.assertEqual(indonesian_names(path), ["ambil_data"])

    def test_contract_allowlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "kontrak.py"
            path.write_text(
                "# language: en\n"
                "def bab():\n"
                "    return 1\n",
                encoding="utf-8")
            self.assertEqual(indonesian_names(path, allowed={"bab"}), [])

    def test_setiap_modul_akhirnya_bertanda(self):
        """F7.7 is done when every module carries the marker."""
        belum = sorted(p.name for p in ROOT.glob("*.py")
                       if not is_marked(p) and p.name != "messages.py")
        self.assertEqual(belum, [])

    def test_private_names_ikut_inggris(self):
        """Private helpers are code too: they carry the same rule."""
        marked = sorted(p for p in ROOT.rglob("*.py") if is_marked(p))
        for path in marked:
            found = indonesian_private_names(path)
            self.assertEqual(
                found, [],
                f"{path.relative_to(ROOT)} has Indonesian private names: {found}")

    def test_parameter_ikut_inggris(self):
        """A parameter is a keyword at every call site, so it is code as well."""
        marked = sorted(p for p in ROOT.rglob("*.py") if is_marked(p))
        for path in marked:
            found = indonesian_parameter_names(path)
            self.assertEqual(
                found, [],
                f"{path.relative_to(ROOT)} has Indonesian parameters: {found}")

    def test_private_checker_rejects_an_example(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "contoh.py"
            path.write_text(
                "# language: en\n"
                "def _ambil_data(berkas):\n"
                "    return 1\n",
                encoding="utf-8")
            self.assertEqual(indonesian_private_names(path), ["_ambil_data"])
            self.assertEqual(indonesian_parameter_names(path), ["berkas"])


if __name__ == "__main__":
    unittest.main()
