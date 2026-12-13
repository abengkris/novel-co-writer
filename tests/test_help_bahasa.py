#!/usr/bin/env python3
"""Terminal --help follows the same language switch as every other message."""

import ast
import io
import contextlib
import sys
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))

import novel  # noqa: E402

MODUL = ("novel.py", "publishing.py", "detect.py", "writer.py", "webui.py")


def help_text(argv):
    keluar = io.StringIO()
    with contextlib.redirect_stdout(keluar), contextlib.redirect_stderr(keluar):
        try:
            novel.main(argv + ["--help"])
        except SystemExit:
            pass
    return keluar.getvalue()


class HelpBahasaTest(unittest.TestCase):
    def test_help_id_dan_en_berbeda(self):
        id_teks = help_text(["--lang", "id"])
        en_teks = help_text(["--lang", "en"])
        self.assertIn("Perintah", id_teks)
        self.assertIn("Commands", en_teks)
        self.assertNotEqual(id_teks, en_teks)

    def test_subperintah_ikut_bahasa(self):
        id_teks = help_text(["--lang", "id", "check"])
        en_teks = help_text(["--lang", "en", "check"])
        self.assertNotEqual(id_teks, en_teks)
        self.assertIn("Check", en_teks)


class HelpTidakHardcodedTest(unittest.TestCase):
    def test_semua_teks_argparse_lewat_katalog(self):
        salah = []
        for nama in MODUL:
            pohon = ast.parse((AKAR / nama).read_text(encoding="utf-8"))
            for node in ast.walk(pohon):
                if not isinstance(node, ast.Call):
                    continue
                for kw in node.keywords:
                    if kw.arg not in ("help", "description", "epilog"):
                        continue
                    nilai = kw.value
                    if isinstance(nilai, ast.Call):
                        continue          # messages.t(...)
                    if isinstance(nilai, ast.Constant) and nilai.value is None:
                        continue          # help=None / description=None
                    salah.append((nama, node.lineno, kw.arg))
        self.assertEqual(salah, [], f"teks argparse masih hardcoded: {salah[:5]}")


if __name__ == "__main__":
    unittest.main()
