"""Alur publikasi ke PyPI tetap utuh dan tidak membuka lubang keamanan.

Tiga hal yang paling mudah rusak tanpa ketahuan: penjaga versi tag, kewajiban
OIDC (bukan token tersimpan), dan kesepakatan nama proyek antara workflow,
dokumen, dan metadata paket.
"""

import re
import unittest
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.9/3.10: read the one field with a regex
    tomllib = None

AKAR = Path(__file__).resolve().parent.parent
WORKFLOW = AKAR / ".github" / "workflows" / "publish.yml"
PYPROJECT = AKAR / "pyproject.toml"


def _teks_workflow():
    return WORKFLOW.read_text(encoding="utf-8")


class PublikasiTest(unittest.TestCase):
    def setUp(self):
        self.teks = _teks_workflow()

    def test_workflow_ada_dan_dipicu_tag_rilis(self):
        self.assertTrue(WORKFLOW.is_file())
        self.assertRegex(self.teks, r"(?m)^on:\s*$")
        self.assertIn('- "v*"', self.teks)

    def test_memakai_trusted_publishing_bukan_token(self):
        # Trusted Publishing butuh id-token: write dan tidak boleh memuat
        # rahasia token: kalau token masuk repo, ia bisa bocor lewat log.
        self.assertIn("id-token: write", self.teks)
        self.assertNotIn("PYPI_API_TOKEN", self.teks)
        self.assertNotIn("password:", self.teks)

    def test_aksi_dipaten_bukan_tag_mengambang(self):
        # Semua `uses:` harus dipaten: baik ke tag versi (`@v1.14.3`) maupun ke
        # SHA penuh. Branch mengambang seperti `@main`/`@release/v1` ditolak,
        # dan `@v1`/`@v2` juga ditolak karena bergerak antar rilis.
        for baris in self.teks.splitlines():
            if "uses:" in baris:
                rujukan = baris.split("uses:", 1)[1].strip()
                with self.subTest(rujukan=rujukan):
                    self.assertRegex(
                        rujukan,
                        r"@([0-9a-f]{40}|v\d+\.\d+\.\d+)$",
                        f"{rujukan} harus dipaten ke SHA atau tag versi penuh")

    def test_nama_proyek_cocok_dengan_metadata(self):
        teks = PYPROJECT.read_text(encoding="utf-8")
        if tomllib is not None:
            nama = tomllib.loads(teks)["project"]["name"]
        else:
            m = re.search(r'(?ms)^\[project\].*?^name\s*=\s*"([^"]+)"', teks)
            self.assertIsNotNone(m, "nama proyek tidak ditemukan di pyproject.toml")
            nama = m.group(1)
        self.assertIn(f"https://pypi.org/p/{nama}", self.teks)
        docs = (AKAR / "docs" / "publish.md").read_text(encoding="utf-8")
        self.assertIn(nama, docs)

    def test_menjaga_tag_cocok_dengan_versi(self):
        # Rilis salah nomor tidak boleh sampai ke PyPI: nomor versi tidak bisa
        # dipakai ulang, jadi salah unggah berarti harus naik versi lagi.
        self.assertIn("GITHUB_REF_NAME", self.teks)
        self.assertIn("tomllib", self.teks)
        self.assertIn("twine check --strict", self.teks)

    def test_runbook_memuat_penjaga_paket_terpasang(self):
        # `python -m` menaruh cwd di sys.path[0], sehingga uji yang dijalankan dari
        # akar repo mengimpor modul lokal dan bisa melaporkan "paket rilis lulus"
        # untuk kode yang tidak pernah dipasang. Runbook harus menyuruh memeriksa
        # bahwa jalur modul ada di site-packages.
        docs = (AKAR / "docs" / "publish.md").read_text(encoding="utf-8")
        self.assertIn("site-packages", docs)
        self.assertIn("PYTHONPATH", docs)
        self.assertIn("__file__", docs)
        # Perintahnya harus dijalankan dari luar repo, bukan dari akarnya.
        self.assertNotIn("cd . && python3 -m venv", docs)


if __name__ == "__main__":
    unittest.main()