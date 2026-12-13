#!/usr/bin/env python3
"""The Web UI theme tokens must pass WCAG AA against the surfaces they sit on.

A token is reused everywhere, so one failing value fails every label at once and
no Python test notices. This reads the three theme blocks out of
``webui_assets/index.html`` and checks the text tokens against every background
they can land on: canvas, sidebar, elevated panel, and the hover chip.
"""

import re
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
HTML = AKAR / "webui_assets" / "index.html"

#: Text tokens that must clear 4.5:1 (normal text) on each surface.
TEKS = ("--text-primary", "--text-secondary", "--text-muted",
        "--accent-on-soft", "--codex-character", "--codex-location",
        "--codex-lore")
#: Backgrounds a label can sit on, lightest first per theme.
PERMUKAAN = ("--bg-elevated", "--bg-canvas", "--bg-sidebar", "--bg-hover")
MINIMUM = 4.5


def blok(teks, tema):
    """Token dict for one theme block."""
    pola = r":root\[data-theme=\"%s\"\]\s*\{(.*?)\n\}" % tema
    if tema == "sepia":
        pola = r":root,\s*\n:root\[data-theme=\"sepia\"\]\s*\{(.*?)\n\}"
    m = re.search(pola, teks, re.S)
    if not m:
        raise AssertionError(f"blok token tema {tema} tidak ditemukan")
    return dict(re.findall(r"(--[\w-]+):\s*(#[0-9A-Fa-f]{6})", m.group(1)))


def luminansi(warna):
    komponen = [int(warna[i:i + 2], 16) / 255 for i in (1, 3, 5)]

    def lin(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (lin(c) for c in komponen)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def kontras(satu, dua):
    a, b = luminansi(satu), luminansi(dua)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


class KontrasWebUITest(unittest.TestCase):
    def setUp(self):
        self.teks = HTML.read_text(encoding="utf-8")
        self.tema = {nama: blok(self.teks, nama)
                     for nama in ("sepia", "dark", "light")}

    def test_setiap_token_teks_lolos_aa(self):
        gagal = []
        for nama, token in self.tema.items():
            for kunci in TEKS:
                if kunci not in token:
                    gagal.append((nama, kunci, "tidak ada"))
                    continue
                for latar in PERMUKAAN:
                    if latar not in token:
                        gagal.append((nama, latar, "tidak ada"))
                        continue
                    rasio = kontras(token[kunci], token[latar])
                    if rasio < MINIMUM:
                        gagal.append((nama, kunci, latar, round(rasio, 2)))
        self.assertEqual(gagal, [], f"kontras di bawah {MINIMUM}:1: {gagal}")

    def test_blok_tema_hanya_menempel_di_root(self):
        """A bare [data-theme] rule also repaints elements that use it as a value."""
        liar = re.findall(r"^\[data-theme=\"(\w+)\"]", self.teks, re.M)
        self.assertEqual(liar, [], f"blok token tanpa :root: {liar}")

    def test_tombol_tema_tidak_mewarisi_tema_lain(self):
        tombol = re.findall(r'<button data-theme="(\w+)"', self.teks)
        self.assertEqual(sorted(tombol), ["dark", "light", "sepia"])


if __name__ == "__main__":
    unittest.main()
