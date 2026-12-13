#!/usr/bin/env python3
"""sync_client speaks the same language as every other terminal message."""

import ast
import os
import subprocess
import sys
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
SKRIP = AKAR / "sync_client.py"
# Cleared so a failing run never reaches the network, and so the message
# under test is the missing-env one.
ENV_BERSIH = (
    "NCW_API_BASE",
    "NCW_API_TOKEN",
    "NCW_PROJECT_ID",
    "NCW_SYNC_PASSPHRASE",
    "NCW_SYNC_NEW_PASSPHRASE",
)


def jalankan(argv, bahasa):
    env = {k: v for k, v in os.environ.items() if k not in ENV_BERSIH}
    env["NOVEL_LANG"] = bahasa
    return subprocess.run(
        [sys.executable, str(SKRIP)] + argv,
        capture_output=True,
        text=True,
        env=env,
        cwd=str(AKAR),
    )


class SyncBahasaTest(unittest.TestCase):
    def test_help_id_dan_en_berbeda(self):
        id_hasil = jalankan(["--help"], "id")
        en_hasil = jalankan(["--help"], "en")
        self.assertIn("Sinkronisasi", id_hasil.stdout)
        self.assertIn("push", en_hasil.stdout)
        self.assertNotEqual(id_hasil.stdout, en_hasil.stdout)

    def test_pesan_gagal_ikut_bahasa(self):
        id_hasil = jalankan(["push", "--project", str(AKAR)], "id")
        en_hasil = jalankan(["push", "--project", str(AKAR)], "en")
        self.assertEqual(id_hasil.returncode, 2)
        self.assertEqual(en_hasil.returncode, 2)
        self.assertIn("variabel lingkungan", id_hasil.stderr)
        self.assertIn("environment variables not set", en_hasil.stderr)


class SyncTidakHardcodedTest(unittest.TestCase):
    def test_semua_teks_argparse_lewat_katalog(self):
        pohon = ast.parse(SKRIP.read_text(encoding="utf-8"))
        salah = []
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
                salah.append((node.lineno, kw.arg))
        self.assertEqual(salah, [], f"teks argparse masih hardcoded: {salah[:5]}")


if __name__ == "__main__":
    unittest.main()
