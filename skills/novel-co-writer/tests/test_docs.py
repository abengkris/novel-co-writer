#!/usr/bin/env python3
"""Documentation stays in step with the code.

Three inventories that drift silently: the CLI subcommands listed in
`docs/commands.md`, the `/api/` routes listed in `docs/webui/serve.md`, and the
relative links inside the docs. The test reads the code as text — no parser
needed — so it stays fast and dependency free.

Run from the repo root:  python3 tests/test_docs.py
"""

import re
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
MODUL = ("novel.py", "publishing.py", "detect.py", "writer.py", "tui.py")


class DokumentasiTest(unittest.TestCase):
    def test_semua_subperintah_terdokumentasi(self):
        nama = set()
        for berkas in MODUL:
            teks = (AKAR / berkas).read_text(encoding="utf-8")
            nama |= set(re.findall(r'add_parser\(\s*"([a-z0-9-]+)"', teks))
        self.assertTrue(nama, "tidak ada subperintah terbaca")
        doc = (AKAR / "docs" / "commands.md").read_text(encoding="utf-8")
        kepala = set(re.findall(r"^## `([a-z0-9-]+)`", doc, re.M))
        self.assertEqual(sorted(nama - kepala), [],
                         "subperintah belum ada di docs/commands.md")

    def test_semua_rute_api_terdokumentasi(self):
        teks = (AKAR / "webui.py").read_text(encoding="utf-8")
        rute = set(re.findall(r'"(/api/[a-z0-9/_-]+)"', teks))
        self.assertTrue(rute, "tidak ada rute /api/ terbaca")
        doc = (AKAR / "docs" / "webui" / "serve.md").read_text(encoding="utf-8")
        hilang = sorted(r for r in rute if r not in doc)
        self.assertEqual(hilang, [], "rute /api/ belum ada di docs/webui/serve.md")

    def test_tautan_lokal_dokumen_ada(self):
        berkas = list((AKAR / "docs").rglob("*.md"))
        berkas += [AKAR / nama for nama in ("README.md", "CONTRIBUTING.md", "SKILL.md")]
        rusak = []
        for p in berkas:
            if not p.is_file():
                continue
            for m in re.finditer(r"\[[^\]]*\]\(([^)]+)\)", p.read_text(encoding="utf-8")):
                target = m.group(1).split("#")[0].strip()
                if not target or target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                if not (p.parent / target).exists():
                    rusak.append((p.relative_to(AKAR).as_posix(), target))
        self.assertEqual(rusak, [], "tautan dokumen tidak menemukan berkasnya")

    def test_ledger_nostr_satu_tabel_dan_kebijakan_v2(self):
        teks = (AKAR / "docs" / "operations" / "NOSTR_ANNOUNCEMENTS.md").read_text(encoding="utf-8")
        baris = teks.splitlines()
        i_rules = next(i for i, b in enumerate(baris) if b.startswith("## Rules"))
        data = [i for i, b in enumerate(baris) if re.match(r"^\| \d+ \|", b)]
        self.assertTrue(data)
        self.assertLess(max(data), i_rules, "baris tabel ada setelah ## Rules")
        self.assertEqual(data, list(range(data[0], data[-1] + 1)), "tabel nostr berlubang")
        for jenis in ("`release`", "`milestone`", "`security`", "`feature`"):
            self.assertIn(jenis, teks)
        self.assertIn("PR opened", teks.split("Do not announce", 1)[1])
        agents = (AKAR / "AGENTS.md").read_text(encoding="utf-8")
        self.assertNotIn("Every meaningful GitHub event", agents)
        self.assertIn("low-volume", agents)


if __name__ == "__main__":
    unittest.main()
