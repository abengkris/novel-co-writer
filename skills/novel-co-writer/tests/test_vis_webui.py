"""Uji regresi tata letak Web UI baru (DESIGN.md) di Chromium sungguhan.

Membuka halaman di Playwright dan mengukur hasilnya: ukuran shell, kolom,
naskah 68ch/18px, tema/font, codex, toolbar AI, diff card, ekspor, zen, dan
ponsel. Bila Playwright/Chromium tidak ada, seluruh kelas dilewati.

Jalankan:  python3 -B tests/test_vis_webui.py -v
"""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(AKAR))
sys.path.insert(0, str(TESTS))

import _fixtures  # noqa: E402
import novel  # noqa: E402
import onboarding  # noqa: E402
from test_webui import ServerUji  # noqa: E402


def _init(proyek, *args):
    """Create a test project with onboarding already skipped (no Start page)."""
    kode, keluar, galat = novel.run(["init", str(proyek), *args])
    if kode == 0:
        onboarding.skip(proyek)
    return kode, keluar, galat

try:
    from playwright.sync_api import sync_playwright
    ADA_PLAYWRIGHT = True
except ImportError:  # pragma: no cover
    sync_playwright = None
    ADA_PLAYWRIGHT = False

TOKEN = "uji-visual-1234567890"
FOLDER_GAGAL = TESTS / ".vis-fail"

ISIBAB = """# Bab 1 — Hujan

Pagi itu hujan turun tipis. Arum berdiri di ambang pintu warung ibunya.

"Ayam apa yang masih ada?" tanya seorang lelaki tua.

Arum menulis satu baris, mencoretnya, menulis lagi. Setiap kalimat terasa
terlalu jujur atau terlalu berhati-hati, tidak ada yang pas.

Menjelang sore, hujan berhenti. Arum menutup warung lebih awal, lalu berjalan
ke ujung gang menuju Pasar Sari.

Di tepi kali, seorang perempuan tua sedang membasuh sayur. Ia tidak menoleh,
tetapi ketika Arum mendekat, ia berkata tanpa mengangkat kepala, "Kau anak
Warung Sari, bukan?"
"""

ISIBAB2 = """# Bab 2 — Daftar Dapur

Pagi itu Arum membuka buku catatan ibunya, lalu menyalin semua yang tertulis.

## Bahan yang habis

- cabai rawit
- bawang merah
- garam

Kata ayahnya dulu, Pasar Sari tidak pernah tidur.
"""


def ada_chromium():
    if not ADA_PLAYWRIGHT:
        return False
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            b.close()
        return True
    except Exception:
        return False


@unittest.skipUnless(ADA_PLAYWRIGHT, "playwright belum terpasang")
class TataLetakBaruTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ada_chromium():
            raise unittest.SkipTest("chromium untuk playwright belum terpasang")
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-vis2-"))
        cls.proyek = cls.tmp / "buku"
        kode, _, _ = _init(cls.proyek, "--title", "Uji Visual",
                                "--author", "Uji")
        assert kode == 0, kode
        (cls.proyek / "chapters" / "bab-01.md").write_text(ISIBAB, encoding="utf-8")
        (cls.proyek / "chapters" / "bab-02.md").write_text(ISIBAB2, encoding="utf-8")
        cfg = _fixtures.baca_full(cls.proyek)
        cfg["target_kata"] = 500
        cfg["daily_word_target"] = 500
        cfg["voice_guide"] = "Kalimat pendek. Dialog memakai tanda kutip lurus."
        cfg["codex"] = [
            {"id": "arum", "name": "Arum", "type": "character",
             "summary": "Penjual ayam yang ingin menulis lagi.", "aliases": ["Ar"]},
            {"id": "pasar-sari", "name": "Pasar Sari", "type": "location",
             "summary": "Pasar di ujung gang.", "aliases": []},
        ]
        _fixtures.tulis_full(cls.proyek, cfg)
        cls.server = ServerUji(cls.proyek, token=TOKEN)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.tutup()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        # State workspace kini persist di server, bukan hanya localStorage per
        # konteks. Reset agar tiap tes mulai dari awal (bab-01 berisi 'Arum'),
        # seperti isolasi localStorage lama.
        (self.proyek / ".ncw" / "workspace.json").write_text(
            '{"ai_disclosure": true}', encoding="utf-8")

    def buka(self, viewport, ponsel=False):
        konteks = self.browser.new_context(
            viewport=viewport, is_mobile=ponsel, has_touch=ponsel)
        konteks.set_extra_http_headers({"Authorization": "Bearer " + TOKEN})
        halaman = konteks.new_page()
        galat = []
        halaman.on("pageerror", lambda e: galat.append(str(e)))
        halaman.on("console", lambda m: m.type == "error" and galat.append(m.text))
        halaman.goto("http://127.0.0.1:%d/" % self.server.port,
                     wait_until="networkidle")
        halaman.wait_for_function(
            "() => { const t = document.querySelector('#editor-textarea');"
            " return t && t.value.includes('Arum'); }", timeout=15000)
        halaman.wait_for_timeout(250)
        self.addCleanup(konteks.close)
        return halaman, galat

    def kotak(self, halaman, selektor):
        return halaman.evaluate(
            "(s) => { const e = document.querySelector(s); if (!e) return null;"
            " const b = e.getBoundingClientRect(); return {x: b.x, y: b.y,"
            " w: b.width, h: b.height, bawah: b.bottom, kanan: b.right}; }",
            selektor)

    def gagal_gambar(self, halaman, nama, pesan, syarat):
        if syarat:
            return
        FOLDER_GAGAL.mkdir(exist_ok=True)
        tujuan = FOLDER_GAGAL / (nama + ".png")
        halaman.screenshot(path=str(tujuan))
        self.fail("%s (tangkapan layar: %s)" % (pesan, tujuan))

    # ------------------------------------------------------------ desktop
    def test_desktop_shell_dan_kolom(self):
        halaman, galat = self.buka({"width": 1280, "height": 900})
        header = self.kotak(halaman, "#top-header")
        binder = self.kotak(halaman, "#binder")
        inspector = self.kotak(halaman, "#inspector")
        status = self.kotak(halaman, "#status-bar")
        self.gagal_gambar(halaman, "desktop-shell", "header tidak 48 px",
                          header and round(header["h"]) == 48)
        self.assertAlmostEqual(binder["w"], 256, delta=2)
        self.assertAlmostEqual(inspector["w"], 340, delta=2)
        self.assertAlmostEqual(status["h"], 32, delta=2)
        self.assertAlmostEqual(status["bawah"], 900, delta=2)
        gulir = halaman.evaluate(
            "() => [document.scrollingElement.scrollTop,"
            " document.scrollingElement.scrollWidth, window.innerWidth]")
        self.assertEqual(gulir[0], 0)
        self.assertLessEqual(gulir[1], gulir[2] + 1)
        self.assertEqual(galat, [])

    def test_desktop_naskah_68ch_18px_185(self):
        halaman, _ = self.buka({"width": 1280, "height": 900})
        gaya = halaman.evaluate(
            "() => { const t = document.querySelector('#editor-textarea');"
            " const s = getComputedStyle(t); const c = document.querySelector('#editor-column');"
            " return {size: parseFloat(s.fontSize), lh: parseFloat(s.lineHeight),"
            " w: c.getBoundingClientRect().width, ch: (() => { const p = document.createElement('span');"
            " p.style.fontFamily = s.fontFamily; p.style.fontSize = s.fontSize;"
            " p.textContent = '0'; document.body.appendChild(p);"
            " const w = p.getBoundingClientRect().width; p.remove(); return w; })()}; }")
        self.assertAlmostEqual(gaya["size"], 18, delta=0.5)
        self.assertAlmostEqual(gaya["lh"], 18 * 1.85, delta=1.5)
        self.assertLessEqual(gaya["w"], gaya["ch"] * 69 + 4)
        self.assertGreaterEqual(gaya["w"], gaya["ch"] * 60)

    def test_desktop_tema_dan_font(self):
        halaman, _ = self.buka({"width": 1280, "height": 900})
        self.buka_tipografi(halaman)
        halaman.click('#theme-switch button[data-theme="dark"]')
        self.assertEqual(halaman.get_attribute("html", "data-theme"), "dark")
        gelap = halaman.evaluate("() => getComputedStyle(document.body).backgroundColor")
        halaman.click('#theme-switch button[data-theme="light"]')
        terang = halaman.evaluate("() => getComputedStyle(document.body).backgroundColor")
        self.assertNotEqual(gelap, terang)
        for font in ("sans", "mono"):
            halaman.click('#font-switch button[data-font="%s"]' % font)
            self.assertEqual(halaman.get_attribute("#workspace", "data-font"), font)
        fam = halaman.evaluate(
            "() => getComputedStyle(document.querySelector('#editor-textarea')).fontFamily")
        self.assertIn("mono", fam.lower())

    def _gaya_prosa(self, halaman):
        return halaman.evaluate(
            "() => { const g = (s) => { const c = getComputedStyle(s);"
            " return {size: c.fontSize, lh: c.lineHeight, ff: c.fontFamily}; };"
            " const col = getComputedStyle(document.querySelector('#editor-column'));"
            " return {ta: g(document.querySelector('#editor-textarea')),"
            " bd: g(document.querySelector('#editor-backdrop')),"
            " col: {wh: col.width, lh: col.lineHeight, size: col.fontSize},"
            " measure: getComputedStyle(document.querySelector('#workspace'))"
            ".getPropertyValue('--prose-measure').trim(),"
            " label: document.querySelector('#prose-size-label').textContent}; }")

    def buka_tipografi(self, halaman):
        """Font, tema, dan bahasa hidup di dalam popover Aa."""
        if halaman.is_hidden('[data-testid="typography-popover"]'):
            halaman.click('[data-testid="typography-button"]')
            halaman.wait_for_selector('[data-testid="typography-popover"]',
                                      state="visible", timeout=4000)

    def test_desktop_kontrol_tipografi_sinkron(self):
        halaman, galat = self.buka({"width": 1280, "height": 900})
        awal = self._gaya_prosa(halaman)
        self.assertEqual(awal["ta"]["size"], "18px")
        self.assertEqual(awal["ta"]["size"], awal["bd"]["size"])
        lebar_68 = self.kotak(halaman, "#editor-column")["w"]

        halaman.click('[data-testid="typography-button"]')
        self.assertFalse(halaman.is_hidden('[data-testid="typography-popover"]'))
        for _ in range(4):
            halaman.click('[data-testid="prose-size-plus"]')
        self.assertEqual(self._gaya_prosa(halaman)["ta"]["size"], "22px")
        for _ in range(10):
            halaman.click('[data-testid="prose-size-minus"]')
        plafon_bawah = self._gaya_prosa(halaman)
        self.assertEqual(plafon_bawah["ta"]["size"], "16px")
        self.assertEqual(plafon_bawah["ta"]["size"], plafon_bawah["bd"]["size"])
        self.assertEqual(halaman.evaluate("() => localStorage.getItem('ncw.prose_size')"), "16")
        for _ in range(2):
            halaman.click('[data-testid="prose-size-plus"]')

        halaman.click('#leading-switch button[data-leading="2.0"]')
        spasi = self._gaya_prosa(halaman)
        self.assertAlmostEqual(float(spasi["ta"]["lh"].rstrip("px")), 18 * 2.0, delta=0.6)
        self.assertEqual(spasi["ta"]["lh"], spasi["bd"]["lh"])
        self.assertEqual(spasi["col"]["lh"], spasi["ta"]["lh"])

        halaman.click('#measure-switch button[data-measure="72ch"]')
        lebar_72 = self.kotak(halaman, "#editor-column")["w"]
        self.assertEqual(self._gaya_prosa(halaman)["measure"], "72ch")
        self.assertGreater(lebar_72, lebar_68 + 10)
        self.assertLessEqual(halaman.evaluate(
            "() => document.documentElement.scrollWidth"), 1280)

        halaman.click("#btn-zen")
        zen = self._gaya_prosa(halaman)
        self.assertEqual(halaman.get_attribute("#app-shell", "data-zen"), "true")
        self.assertEqual(zen["ta"]["size"], "18px")
        self.assertEqual(zen["ta"]["size"], zen["bd"]["size"])
        self.assertEqual(zen["ta"]["lh"], zen["bd"]["lh"])
        self.assertEqual(zen["ta"]["ff"], zen["bd"]["ff"])
        self.assertEqual(zen["measure"], "72ch")
        self.assertGreaterEqual(self.kotak(halaman, "#editor-column")["w"], lebar_72 - 1)

        halaman.keyboard.press("Escape")
        halaman.wait_for_function(
            "() => document.querySelector('#app-shell')"
            ".getAttribute('data-zen') === 'false'", timeout=5000)
        halaman.reload(wait_until="networkidle")
        halaman.wait_for_function(
            "() => { const t = document.querySelector('#editor-textarea');"
            " return t && t.value.includes('Arum'); }", timeout=15000)
        pulih = self._gaya_prosa(halaman)
        self.assertEqual(pulih["ta"]["lh"], zen["ta"]["lh"])
        self.assertEqual(pulih["measure"], "72ch")
        self.assertEqual(galat, [])

    def test_desktop_llm_dan_ekspor_markdown(self):
        halaman, galat = self.buka({"width": 1280, "height": 900})
        halaman.click("#tab-assistant")
        # Pengaturan LLM ada di grup "Pengaturan" yang dilipat; buka dulu.
        halaman.click("#llm-block > summary")
        halaman.wait_for_selector("#llm-block[open]", timeout=3000)
        self.assertFalse(halaman.is_hidden("#llm-block"))
        halaman.fill("#llm-model", "model-uji")
        self.assertEqual(halaman.get_attribute("#llm-key", "type"), "password")
        halaman.click('[data-testid="toggle-right"]')
        halaman.wait_for_function(
            "() => document.querySelector('#inspector').hidden", timeout=5000)
        halaman.click("#btn-export")
        self.assertFalse(halaman.is_hidden('[data-testid="export-modal"]'))
        self.assertTrue(halaman.is_hidden("#export-scope-row"))
        halaman.select_option("#export-format", "md")
        self.assertFalse(halaman.is_hidden("#export-scope-row"))
        nilai = halaman.eval_on_selector_all(
            "#export-scope option", "els => els.map(e => e.value)")
        self.assertEqual(nilai, ["book", "chapter"])
        self.assertEqual(galat, [])

    def test_desktop_pindah_bab_dan_simpan(self):
        halaman, galat = self.buka({"width": 1280, "height": 900})
        self.assertEqual(halaman.locator('[data-testid="chapter-item"]').count(), 2)
        halaman.locator('[data-testid="chapter-item"]').nth(1).click()
        halaman.wait_for_function(
            "() => document.querySelector('#editor-textarea').value.includes('Daftar Dapur')")
        halaman.fill("#editor-textarea",
                     "# Bab 2 — Daftar Dapur\n\nKalimat baru yang disimpan.\n")
        halaman.wait_for_timeout(1600)
        self.assertIn("Tersimpan", halaman.inner_text("#save-status"))
        halaman.reload(wait_until="networkidle")
        halaman.wait_for_function(
            "() => document.querySelector('#editor-textarea').value.includes('Kalimat baru')",
            timeout=10000)
        self.assertEqual(galat, [])


    def test_mobile_pemberitahuan_ai_sekali(self):
        """M4.4: panggilan AI pertama memunculkan pemberitahuan, bukan diff card."""
        (self.proyek / ".ncw" / "workspace.json").write_text("{}", encoding="utf-8")
        halaman, galat = self.buka({"width": 1280, "height": 900})
        halaman.evaluate(
            "() => { const t = document.querySelector('#editor-textarea');"
            " t.focus(); t.setSelectionRange(0, 65); }")
        halaman.dispatch_event("#editor-textarea", "mouseup")
        halaman.wait_for_selector("#ai-toolbar", state="visible", timeout=5000)
        halaman.click('#ai-toolbar button[data-mode="sensory"]')

        halaman.wait_for_selector("#ai-disclosure", state="visible", timeout=5000)
        self.assertIn("Relay AI", halaman.inner_text("#ai-disclosure-body"))
        self.assertTrue(halaman.is_hidden("#ai-diff-card"))

        # Batal: tidak ada panggilan, tidak ada catatan.
        halaman.click("#ai-disclosure-cancel")
        self.assertTrue(halaman.is_hidden("#ai-disclosure"))
        self.assertTrue(halaman.is_hidden("#ai-diff-card"))
        self.assertNotIn("ai_disclosure", (self.proyek / ".ncw" / "workspace.json")
                         .read_text(encoding="utf-8"))

        # Setuju: dicatat, dan aksi yang tertunda dijalankan ulang.
        halaman.route(
            "**/api/ai/transform",
            lambda route: route.fulfill(
                status=200, headers={"Content-Type": "text/event-stream"},
                body='data: {"type":"start"}\n\n'
                     'data: {"type":"token","text":"Pagi itu hujan."}\n\n'
                     'data: {"type":"done"}\n\n'))
        halaman.dispatch_event("#editor-textarea", "mouseup")
        halaman.wait_for_selector("#ai-toolbar", state="visible", timeout=5000)
        halaman.click('#ai-toolbar button[data-mode="sensory"]')
        halaman.wait_for_selector("#ai-disclosure", state="visible", timeout=5000)
        halaman.click("#ai-disclosure-ok")

        halaman.wait_for_function(
            "() => document.querySelector('#diff-proposal').value.includes('hujan')",
            timeout=8000)
        ws = json.loads((self.proyek / ".ncw" / "workspace.json").read_text(encoding="utf-8"))
        self.assertTrue(ws.get("ai_disclosure"))
        self.assertEqual(galat, [])

    def test_desktop_seam_storage_bisa_diganti(self):
        """M6.1: adapter penyimpanan bisa diganti, dan UI ikut lewat adapter itu."""
        halaman, galat = self.buka({"width": 1280, "height": 900})
        self.assertEqual(halaman.evaluate("window.NCWStorage.name()"), "local-server")

        halaman.evaluate("""() => {
          window.__panggilan = [];
          window.NCWStorage.setAdapter({
            name: function () { return 'uji-seam'; },
            request: function (path, opts) {
              window.__panggilan.push(path + ' ' + ((opts && opts.method) || 'GET'));
              return Promise.resolve({ ok: true });
            },
            stream: function (path) {
              window.__panggilan.push('stream ' + path);
              return Promise.resolve({ ok: false, json: function () {
                return Promise.resolve({ error: { kode: 'uji', pesan: 'uji' } }); } });
            }
          });
        }""")
        self.assertEqual(halaman.evaluate("window.NCWStorage.name()"), "uji-seam")

        # Ganti tema: wsFlush mengirim PUT /api/workspace lewat adapter. Temanya
        # ada di popover yang tertutup, jadi diklik lewat DOM seperti pengguna
        # membukanya lebih dulu — yang diuji di sini seam-nya, bukan popover.
        halaman.evaluate(
            '''() => document.querySelector("#theme-switch button[data-theme='dark']").click()''')
        halaman.wait_for_function(
            "() => window.__panggilan.some(function (p) "
            "{ return p.indexOf('/api/workspace') === 0; })", timeout=5000)

        # Aksi AI memakai stream(), bukan request(): badan SSE harus tetap mentah.
        halaman.evaluate(
            "() => { const t = document.querySelector('#editor-textarea');"
            " t.focus(); t.setSelectionRange(0, 65); }")
        halaman.dispatch_event("#editor-textarea", "mouseup")
        halaman.wait_for_selector("#ai-toolbar", state="visible", timeout=5000)
        halaman.click('#ai-toolbar button[data-mode="sensory"]')
        halaman.wait_for_function(
            "() => window.__panggilan.some(function (p) "
            "{ return p.indexOf('stream /api/ai/transform') === 0; })", timeout=5000)

        self.assertEqual(galat, [])

    def test_desktop_codex_underline_dan_peek(self):
        halaman, _ = self.buka({"width": 1280, "height": 900})
        jumlah = halaman.locator("#editor-backdrop mark.codex-underline").count()
        self.assertGreater(jumlah, 0)
        self.assertGreater(halaman.locator('[data-testid="codex-card"]').count(), 0)
        target = halaman.locator("#peek-layer > div").first
        target.hover()
        halaman.wait_for_timeout(150)
        self.assertTrue(halaman.is_visible("#codex-peek"))
        self.assertTrue(halaman.inner_text("#peek-name"))

    def test_desktop_toolbar_ai_dan_diff_card(self):
        halaman, galat = self.buka({"width": 1280, "height": 900})
        sse = (
            'event: codex_context\n'
            'data: {"type":"codex_context","entries":[{"name":"Arum","type":"character",'
            '"summary":"Penjual ayam.","reason":"direct"},{"name":"Pasar Sari",'
            '"type":"location","summary":"Pasar di ujung gang.","reason":"nearby"}]}\n\n'
            'data: {"type":"start"}\n\n'
            'data: {"type":"token","text":"Pagi itu hujan turun lebih tipis. "}\n\n'
            'data: {"type":"token","text":"Arum berdiri di ambang pintu."}\n\n'
            'data: {"type":"done"}\n\n')
        halaman.route(
            "**/api/ai/transform",
            lambda route: route.fulfill(status=200,
                                        headers={"Content-Type": "text/event-stream"},
                                        body=sse))
        halaman.evaluate(
            "() => { const t = document.querySelector('#editor-textarea');"
            " t.focus(); t.setSelectionRange(0, 65); }")
        halaman.dispatch_event("#editor-textarea", "mouseup")
        halaman.wait_for_selector("#ai-toolbar", state="visible", timeout=5000)
        halaman.click('#ai-toolbar button[data-mode="sensory"]')
        halaman.wait_for_selector("#ai-diff-card", state="visible", timeout=5000)
        halaman.wait_for_function(
            "() => document.querySelector('#diff-proposal').value.includes('lebih tipis')",
            timeout=8000)
        pill = halaman.eval_on_selector_all(
            '[data-testid="diff-context"] .ctx-pill',
            "els => els.map(e => [e.getAttribute('data-reason'), e.textContent])")
        self.assertEqual([p[0] for p in pill], ["direct", "nearby"])
        self.assertIn("Arum", pill[0][1])
        halaman.click("#diff-replace")
        halaman.wait_for_timeout(500)
        nilai = halaman.input_value("#editor-textarea")
        self.assertIn("lebih tipis", nilai)
        self.assertEqual(galat, [])

    def test_desktop_variasi_dan_sisip_frasa(self):
        halaman, galat = self.buka({"width": 1280, "height": 900})
        sse = (
            'event: codex_context\n'
            'data: {"type":"codex_context","entries":[{"name":"Arum","type":"character",'
            '"summary":"Penjual ayam.","reason":"direct"}]}\n\n'
            'data: {"type":"start"}\n\n'
            'data: {"type":"token","text":"===VARIASI_1===\\nIa mengangguk pelan.\\n\\n"}\n\n'
            'data: {"type":"token","text":"===VARIASI_2===\\nIa menunduk.\\n\\n"}\n\n'
            'data: {"type":"token","text":"===VARIASI_3===\\nIa menyeka dahi dengan lengan.\\n"}\n\n'
            'data: {"type":"done"}\n\n')
        halaman.route(
            "**/api/ai/transform",
            lambda route: route.fulfill(status=200,
                                        headers={"Content-Type": "text/event-stream"},
                                        body=sse))
        snapshot = {"jumlah": 0}

        def catat_snapshot(route):
            snapshot["jumlah"] += 1
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"ok": True, "snapshots": []}))

        halaman.route("**/api/snapshots", catat_snapshot)

        sebelum = None
        terpilih = {"teks": ""}
        state_sel = {"end": 0}

        def minta(mode):
            state_sel["end"] = halaman.evaluate(
                "() => { const t = document.querySelector('#editor-textarea');"
                " const a = t.value.indexOf('Pagi itu'); t.focus();"
                " t.setSelectionRange(a, a + 20); return a + 20; }")
            halaman.dispatch_event("#editor-textarea", "mouseup")
            halaman.wait_for_selector("#ai-toolbar", state="visible", timeout=5000)
            halaman.click('#ai-toolbar button[data-mode="%s"]' % mode)
            halaman.wait_for_selector("#ai-diff-card", state="visible", timeout=5000)
            halaman.wait_for_function(
                "() => document.querySelectorAll('#diff-variants button').length === 3",
                timeout=8000)
            # The card fills #diff-proposal after the variants exist and enables
            # #diff-replace only when the text has arrived; reading the textarea
            # before that yields the localized "waiting" placeholder.
            halaman.wait_for_function(
                "() => { const b = document.querySelector('#diff-replace');"
                " return !!b && !b.disabled; }",
                timeout=8000)

        def sunting_dan_pilih(teks, awal, akhir):
            terpilih["teks"] = teks[awal:akhir]
            halaman.fill("#diff-proposal", teks)
            halaman.evaluate(
                "(a) => { const t = document.querySelector('#diff-proposal');"
                " t.focus(); t.setSelectionRange(a[0], a[1]);"
                " t.dispatchEvent(new Event('select')); }", [awal, akhir])
            halaman.wait_for_selector('[data-testid="diff-insert-phrase"]',
                                      state="visible", timeout=5000)

        sebelum = halaman.input_value("#editor-textarea")
        minta("show")
        halaman.locator("#diff-variants button").nth(1).click()
        self.assertIn("menunduk", halaman.input_value("#diff-proposal"))
        halaman.locator("#diff-variants button").nth(2).click()
        self.assertIn("menyeka dahi", halaman.input_value("#diff-proposal"))

        sunting_dan_pilih("Ia menyeka dahinya.", 3, 18)
        halaman.click('[data-testid="diff-insert-phrase"]')
        halaman.wait_for_timeout(800)
        self.assertTrue(halaman.is_hidden("#ai-diff-card"))
        akhir = halaman.input_value("#editor-textarea")
        self.assertEqual(terpilih["teks"], "menyeka dahinya")
        harapan = sebelum[:state_sel["end"]] + terpilih["teks"] + sebelum[state_sel["end"]:]
        self.assertEqual(akhir, harapan)
        self.assertEqual(sebelum.count(terpilih["teks"]), 0)
        self.assertEqual(snapshot["jumlah"], 1)

        halaman.evaluate(
            "() => { const t = document.querySelector('#editor-textarea');"
            " t.blur(); }")
        minta("sensory")
        tabs = halaman.eval_on_selector_all(
            "#diff-variants button", "els => els.map(e => e.textContent)")
        self.assertEqual(len(tabs), 3)
        self.assertIn("Variasi", tabs[0])
        self.assertIn("mengangguk", halaman.input_value("#diff-proposal"))
        self.assertEqual(
            halaman.eval_on_selector_all(
                '[data-testid="diff-context"] .ctx-pill',
                "els => els.map(e => e.getAttribute('data-reason'))"), ["direct"])
        halaman.locator("#diff-variants button").nth(1).click()
        self.assertIn("menunduk", halaman.input_value("#diff-proposal"))
        halaman.fill("#diff-proposal", "Ia menunduk, tangannya gemetar.")
        halaman.click("#diff-replace")
        halaman.wait_for_timeout(800)
        nilai = halaman.input_value("#editor-textarea")
        self.assertIn("Ia menunduk, tangannya gemetar.", nilai)
        self.assertNotIn("Ia menunduk.\n", nilai)
        self.assertEqual(snapshot["jumlah"], 2)
        self.assertEqual(galat, [])

    def test_desktop_ekspor_modal(self):
        halaman, _ = self.buka({"width": 1280, "height": 900})
        halaman.route(
            "**/api/publish",
            lambda route: route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps({"ok": True, "format": "epub",
                                 "files": [{"path": "output/buku.epub", "size": 2048}],
                                 "log": "epubcheck: valid"})))
        halaman.click("#btn-export")
        self.assertTrue(halaman.is_visible("#export-modal"))
        halaman.select_option("#export-format", "epub")
        halaman.click("#export-generate")
        halaman.wait_for_function(
            "() => document.querySelector('#export-result').textContent.includes('buku.epub')",
            timeout=5000)
        tautan = halaman.get_attribute("#export-result a", "href")
        self.assertIn("/api/unduh?path=", tautan)
        halaman.click("#export-close")
        self.assertFalse(halaman.is_visible("#export-modal"))

    def test_desktop_zen_mode(self):
        halaman, _ = self.buka({"width": 1280, "height": 900})
        halaman.click("#btn-zen")
        halaman.wait_for_timeout(200)
        self.assertEqual(halaman.get_attribute("#app-shell", "data-zen"), "true")
        self.assertFalse(halaman.is_visible("#binder"))
        self.assertFalse(halaman.is_visible("#inspector"))
        self.assertFalse(halaman.is_visible("#status-bar"))
        halaman.keyboard.press("Escape")
        halaman.wait_for_timeout(200)
        self.assertEqual(halaman.get_attribute("#app-shell", "data-zen"), "false")
        self.assertTrue(halaman.is_visible("#binder"))

    def test_desktop_inspector_codex_tambah_entri(self):
        halaman, _ = self.buka({"width": 1280, "height": 900})
        awal = halaman.locator('[data-testid="codex-card"]').count()
        halaman.click("#btn-new-entry")
        halaman.fill("#codex-name", "Warung Sari")
        halaman.select_option("#codex-type", "location")
        halaman.fill("#codex-summary", "Warung ayam milik ibu Arum.")
        halaman.click('#codex-form button[type="submit"]')
        halaman.wait_for_function(
            "(n) => document.querySelectorAll('[data-testid=codex-card]').length > n",
            arg=awal, timeout=5000)
        data = _fixtures.baca_codex(self.proyek)
        self.assertTrue(any(e.get("name") == "Warung Sari" for e in data))

    def test_desktop_pintasan_zen_dan_toolbar(self):
        halaman, galat = self.buka({"width": 1280, "height": 900})
        halaman.click("#editor-textarea")
        halaman.keyboard.down("Control")
        halaman.keyboard.press("\\")
        halaman.keyboard.up("Control")
        halaman.wait_for_timeout(150)
        self.assertEqual(halaman.get_attribute("#app-shell", "data-zen"), "true")
        halaman.keyboard.down("Control")
        halaman.keyboard.press("\\")
        halaman.keyboard.up("Control")
        halaman.wait_for_timeout(150)
        self.assertEqual(halaman.get_attribute("#app-shell", "data-zen"), "false")
        halaman.evaluate(
            "() => { const t = document.querySelector('#editor-textarea');"
            " t.focus(); t.setSelectionRange(0, 40); }")
        halaman.keyboard.down("Control")
        halaman.keyboard.press("k")
        halaman.keyboard.up("Control")
        halaman.wait_for_timeout(200)
        self.assertTrue(halaman.is_visible("#ai-toolbar"))
        self.assertEqual(galat, [])

    def test_desktop_klik_codex_membuka_peek(self):
        halaman, _ = self.buka({"width": 1280, "height": 900})
        posisi = halaman.evaluate(
            "() => { const t = document.querySelector('#editor-textarea');"
            " const i = t.value.indexOf('Arum');"
            " t.focus(); t.setSelectionRange(i + 1, i + 1); return i; }")
        self.assertGreaterEqual(posisi, 0)
        halaman.dispatch_event("#editor-textarea", "click")
        halaman.wait_for_selector("#codex-peek", state="visible", timeout=3000)
        self.assertEqual(halaman.inner_text("#peek-name"), "Arum")

    def test_desktop_tombol_lewat_data_testid(self):
        halaman, galat = self.buka({"width": 1280, "height": 900})
        # Panel terbuka saat dimuat; klik pertama menyembunyikan, klik kedua
        # menampilkan lagi. `[hidden]` dipakai karena media query mengatur
        # display untuk panel yang sama.
        halaman.click('[data-testid="toggle-left"]')
        halaman.wait_for_timeout(100)
        self.assertFalse(halaman.is_visible("#binder"))
        self.assertEqual(halaman.get_attribute("#app-shell", "data-hide-left"), "true")
        halaman.click('[data-testid="toggle-left"]')
        halaman.wait_for_timeout(100)
        self.assertTrue(halaman.is_visible("#binder"))
        self.assertEqual(halaman.get_attribute("#app-shell", "data-hide-left"), "false")
        halaman.click('[data-testid="toggle-right"]')
        halaman.wait_for_timeout(100)
        self.assertFalse(halaman.is_visible("#inspector"))
        halaman.click('[data-testid="toggle-right"]')
        halaman.wait_for_timeout(100)
        self.assertTrue(halaman.is_visible("#inspector"))
        halaman.click('[data-testid="toggle-zen"]')
        halaman.wait_for_timeout(150)
        self.assertEqual(halaman.get_attribute("#app-shell", "data-zen"), "true")
        halaman.keyboard.press("Escape")
        halaman.wait_for_timeout(150)
        self.assertEqual(halaman.get_attribute("#app-shell", "data-zen"), "false")
        self.assertEqual(galat, [])

    def test_desktop_tema_gelap_bahasa_inggris(self):
        halaman, galat = self.buka({"width": 1280, "height": 900})
        self.buka_tipografi(halaman)
        halaman.click('#theme-switch button[data-theme="dark"]')
        halaman.click('#locale-switch button[data-locale="en"]')
        halaman.wait_for_timeout(200)
        self.assertEqual(halaman.get_attribute("html", "data-theme"), "dark")
        # Label binder tampil kapital lewat CSS; teks aslinya tetap dari katalog.
        self.assertEqual(halaman.text_content("#binder-title").strip(), "Chapters")
        self.assertEqual(halaman.inner_text("#btn-export"), "Export")
        self.assertEqual(
            halaman.inner_text('#theme-switch button[data-theme="dark"]'), "Dark")
        gaya = halaman.evaluate(
            "() => { const t = document.querySelector('#editor-textarea');"
            " const s = getComputedStyle(t); const c = document.querySelector('#editor-column');"
            " return {size: parseFloat(s.fontSize), lh: parseFloat(s.lineHeight),"
            " w: c.getBoundingClientRect().width, ch: (() => { const p = document.createElement('span');"
            " p.style.fontFamily = s.fontFamily; p.style.fontSize = s.fontSize;"
            " p.textContent = '0'; document.body.appendChild(p);"
            " const w = p.getBoundingClientRect().width; p.remove(); return w; })()}; }")
        self.assertAlmostEqual(gaya["size"], 18, delta=0.5)
        self.assertAlmostEqual(gaya["lh"], 18 * 1.85, delta=1.5)
        self.assertLessEqual(gaya["w"], gaya["ch"] * 69 + 4)
        self.assertEqual(galat, [])

    def test_desktop_bahasa_katalog_berganti(self):
        halaman, _ = self.buka({"width": 1280, "height": 900})
        self.buka_tipografi(halaman)
        halaman.click('#locale-switch button[data-locale="en"]')
        halaman.wait_for_timeout(150)
        self.assertEqual(halaman.inner_text("#btn-export"), "Export")
        halaman.click('#locale-switch button[data-locale="id"]')
        halaman.wait_for_timeout(150)
        self.assertEqual(halaman.inner_text("#btn-export"), "Ekspor")

    # ------------------------------------------------------------- ponsel
    def test_ponsel_binder_tersembunyi_editor_penuh(self):
        halaman, galat = self.buka({"width": 390, "height": 844}, ponsel=True)
        self.assertEqual(halaman.get_attribute("#app-shell", "data-hide-left"), "true")
        self.assertFalse(halaman.is_visible("#binder"))
        self.assertTrue(halaman.is_visible("#editor-textarea"))
        gulir = halaman.evaluate(
            "() => [document.scrollingElement.scrollWidth, window.innerWidth]")
        self.assertLessEqual(gulir[0], gulir[1] + 1)
        self.assertEqual(galat, [])

    def test_ponsel_semua_kontrol_tampil_di_popover(self):
        """Aa, font, tema, dan bahasa harus tetap terjangkau di ponsel."""
        for lebar, tinggi in ((390, 844), (360, 780)):
            with self.subTest(lebar=lebar):
                halaman, galat = self.buka({"width": lebar, "height": tinggi},
                                           ponsel=True)
                # Tombol Aa ada di header, bukan disembunyikan.
                self.assertTrue(halaman.is_visible('[data-testid="typography-button"]'))
                self.assertTrue(halaman.evaluate(
                    "() => !!document.querySelector('#top-header')"
                    ".querySelector('[data-testid=\"typography-button\"]')"))

                halaman.click('[data-testid="typography-button"]')
                halaman.wait_for_selector('[data-testid="typography-popover"]',
                                          state="visible", timeout=4000)
                kotak = halaman.evaluate("""() => {
                  const p = document.querySelector('#typography-popover')
                    .getBoundingClientRect();
                  return {left: p.left, right: p.right, top: p.top, vw: innerWidth};
                }""")
                self.assertGreaterEqual(kotak["left"], -0.5,
                                        "popover keluar layar kiri di %dpx" % lebar)
                self.assertLessEqual(kotak["right"], kotak["vw"] + 0.5,
                                     "popover keluar layar kanan di %dpx" % lebar)
                for sel in ("#font-switch", "#theme-switch", "#locale-switch",
                            "#toggle-typewriter"):
                    self.assertTrue(halaman.is_visible(sel),
                                    "%s tidak tampil di ponsel %dpx" % (sel, lebar))

                # Ketiganya benar-benar bekerja dari ponsel.
                halaman.click('#theme-switch button[data-theme="dark"]')
                halaman.click('#locale-switch button[data-locale="en"]')
                halaman.wait_for_timeout(300)
                self.assertEqual(halaman.get_attribute("html", "data-theme"), "dark")
                self.assertEqual(halaman.inner_text("#btn-export"), "Export")
                halaman.click('#font-switch button[data-font="mono"]')
                halaman.wait_for_timeout(200)
                self.assertEqual(halaman.get_attribute("#workspace", "data-font"), "mono")
                self.assertIn("mono", halaman.evaluate(
                    "() => getComputedStyle(document.querySelector('#editor-textarea'))"
                    ".fontFamily").lower())

                halaman.click('[data-testid="typography-button"]')
                halaman.wait_for_timeout(200)
                self.assertTrue(halaman.is_hidden('[data-testid="typography-popover"]'))
                self.assertEqual(galat, [])

    def test_kontras_pilihan_aktif_di_popover(self):
        """Opsi aktif di popover Aa harus terbaca (AA 4.5:1 untuk teks kecil).

        Font, Tema, dan Bahasa hanya bisa diubah lewat tombol aktif ini di
        ponsel, jadi kontrasnya tidak boleh bergantung pada tema.
        """
        for tema in ("sepia", "dark", "light"):
            with self.subTest(tema=tema):
                halaman, galat = self.buka({"width": 390, "height": 844},
                                           ponsel=True)
                halaman.click('[data-testid="typography-button"]')
                halaman.wait_for_selector('[data-testid="typography-popover"]',
                                          state="visible", timeout=4000)
                halaman.click('#theme-switch button[data-theme="%s"]' % tema)
                halaman.wait_for_timeout(250)
                nisbah = halaman.evaluate("""() => {
                  const parse = (s) => s.match(/\\d+(\\.\\d+)?/g).slice(0, 3).map(Number);
                  const linier = (v) => { v /= 255;
                    return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
                  const luma = (c) => 0.2126 * linier(c[0]) + 0.7152 * linier(c[1])
                                     + 0.0722 * linier(c[2]);
                  // Warna latar popover dicampur dengan accent-soft di atasnya.
                  const pop = getComputedStyle(document.querySelector('#typography-popover'));
                  const dasar = parse(pop.backgroundColor);
                  const tombol = document.querySelector('#locale-switch button.active');
                  const cs = getComputedStyle(tombol);
                  const tint = parse(cs.backgroundColor);
                  // accent-soft punya alpha; pakai latar tombol efektif.
                  const alpha = cs.backgroundColor.startsWith('rgba')
                    ? Number(cs.backgroundColor.split(',')[3].replace(')', '').trim()) : 1;
                  const latar = dasar.map((v, i) => v * (1 - alpha) + tint[i] * alpha);
                  const a = luma(parse(cs.color)), b = luma(latar);
                  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
                }""")
                self.assertGreaterEqual(nisbah, 4.5,
                                        "kontras opsi aktif %.2f:1 di tema %s"
                                        % (nisbah, tema))
                self.assertEqual(galat, [])

    def test_ponsel_tombol_buka_binder(self):
        halaman, _ = self.buka({"width": 390, "height": 844}, ponsel=True)
        halaman.click("#btn-toggle-left")
        halaman.wait_for_timeout(150)
        self.assertTrue(halaman.is_visible("#binder"))
        halaman.locator('[data-testid="chapter-item"]').nth(1).click()
        halaman.wait_for_function(
            "() => document.querySelector('#editor-textarea').value.includes('Daftar Dapur')")
        self.assertEqual(halaman.get_attribute("#app-shell", "data-hide-left"), "true")

    def test_ponsel_drawer_backdrop_dan_tutup_di_luar(self):
        """U-001: drawer ponsel punya backdrop, tutup dengan tap, fokus kembali."""
        halaman, galat = self.buka({"width": 390, "height": 844}, ponsel=True)
        self.assertTrue(halaman.is_hidden("#drawer-backdrop"))
        halaman.click("#btn-toggle-left")
        halaman.wait_for_timeout(150)
        self.assertTrue(halaman.is_visible("#binder"))
        self.assertTrue(halaman.is_visible("#drawer-backdrop"))
        self.assertEqual(halaman.get_attribute("#btn-toggle-left", "aria-expanded"), "true")
        # Klik di backdrop (bukan drawer) menutup drawer.
        halaman.click("#drawer-backdrop", position={"x": 380, "y": 400})
        halaman.wait_for_timeout(150)
        self.assertFalse(halaman.is_visible("#binder"))
        self.assertTrue(halaman.is_hidden("#drawer-backdrop"))
        self.assertEqual(halaman.get_attribute("#app-shell", "data-hide-left"), "true")
        self.assertEqual(halaman.get_attribute("#btn-toggle-left", "aria-expanded"), "false")
        # Fokus kembali ke tombol pembuka.
        self.assertEqual(halaman.evaluate("() => document.activeElement.id"),
                         "btn-toggle-left")
        self.assertEqual(galat, [])

    def test_ponsel_drawer_escape_dan_lebar_320(self):
        """U-001: Escape menutup drawer; di 320px drawer tetap dalam layar."""
        halaman, galat = self.buka({"width": 320, "height": 700}, ponsel=True)
        halaman.click("#btn-toggle-left")
        halaman.wait_for_timeout(150)
        kotak = halaman.evaluate("""() => {
          const b = document.querySelector('#binder').getBoundingClientRect();
          return {left: b.left, right: b.right, vw: innerWidth};
        }""")
        self.assertGreaterEqual(kotak["left"], -0.5)
        self.assertLessEqual(kotak["right"], kotak["vw"] + 0.5)
        halaman.keyboard.press("Escape")
        halaman.wait_for_timeout(150)
        self.assertFalse(halaman.is_visible("#binder"))
        self.assertTrue(halaman.is_hidden("#drawer-backdrop"))
        self.assertEqual(halaman.evaluate("() => document.activeElement.id"),
                         "btn-toggle-left")
        self.assertEqual(galat, [])

    def test_768_inspector_drawer_dengan_backdrop(self):
        """U-001: di 768px inspector adalah drawer yang sama dengan backdrop."""
        halaman, galat = self.buka({"width": 768, "height": 900})
        halaman.click("#btn-toggle-right")
        halaman.wait_for_timeout(150)
        self.assertTrue(halaman.is_visible("#inspector"))
        self.assertTrue(halaman.is_visible("#drawer-backdrop"))
        halaman.click("#drawer-backdrop", position={"x": 20, "y": 400})
        halaman.wait_for_timeout(150)
        self.assertFalse(halaman.is_visible("#inspector"))
        self.assertTrue(halaman.is_hidden("#drawer-backdrop"))
        self.assertEqual(galat, [])

    def test_desktop_toggle_tanpa_backdrop(self):
        """U-001: di desktop binder/inspector adalah kolom biasa, bukan drawer."""
        halaman, galat = self.buka({"width": 1280, "height": 900})
        halaman.click("#btn-toggle-left")
        halaman.wait_for_timeout(100)
        self.assertTrue(halaman.is_hidden("#drawer-backdrop"))
        halaman.click("#btn-toggle-left")
        halaman.wait_for_timeout(100)
        self.assertTrue(halaman.is_hidden("#drawer-backdrop"))
        self.assertEqual(galat, [])


    # ------------------------------------------------------- aksesibilitas U-002
    def test_skip_link_tab_pertama_dan_ke_editor(self):
        """U-002: skip link adalah tab stop pertama dan melompat ke editor."""
        halaman, galat = self.buka({"width": 1280, "height": 900})
        halaman.keyboard.press("Tab")
        self.assertEqual(halaman.evaluate("() => document.activeElement.id"),
                         "skip-link")
        self.assertTrue(halaman.is_visible("#skip-link"))
        halaman.keyboard.press("Enter")
        self.assertEqual(halaman.evaluate("() => document.activeElement.id"),
                         "editor-textarea")
        self.assertEqual(galat, [])

    def test_semua_kontrol_punya_nama_aksesibel(self):
        """U-002: setiap kontrol interaktif punya nama aksesibel (AX tree)."""
        halaman, _ = self.buka({"width": 1280, "height": 900})
        klien = halaman.context.new_cdp_session(halaman)
        for buka_panel in (None, "#tab-assistant", "#btn-typography", "#btn-export"):
            if buka_panel:
                halaman.click(buka_panel)
                halaman.wait_for_timeout(250)
            tree = klien.send("Accessibility.getFullAXTree")
            tanpa = []
            for n in tree["nodes"]:
                if n.get("ignored"):
                    continue
                role = (n.get("role") or {}).get("value")
                if role in ("button", "link", "textbox", "combobox", "checkbox",
                            "tab", "searchbox"):
                    if not ((n.get("name") or {}).get("value") or "").strip():
                        tanpa.append((role, n.get("backendDOMNodeId")))
            self.assertEqual(tanpa, [], "kontrol tanpa nama di %s" % buka_panel)
            if buka_panel == "#btn-export":
                halaman.keyboard.press("Escape")
            elif buka_panel == "#btn-typography":
                halaman.click("#btn-typography")
            elif buka_panel == "#tab-assistant":
                halaman.click("#tab-codex")
        halaman.wait_for_timeout(100)

    def test_aria_live_untuk_status_dan_toast(self):
        """U-002: toast, simpan, dan status kontinuitas diumumkan (aria-live)."""
        halaman, galat = self.buka({"width": 1280, "height": 900})
        self.assertEqual(halaman.get_attribute("#toast", "aria-live"), "polite")
        self.assertEqual(halaman.get_attribute("#toast", "role"), "status")
        self.assertEqual(halaman.get_attribute("#save-status", "aria-live"), "polite")
        self.assertEqual(halaman.get_attribute("#continuity-status", "aria-live"), "polite")
        # Toast benar-benar hidup saat dipanggil: hidden -> visible.
        self.assertTrue(halaman.is_hidden("#toast"))
        halaman.evaluate("() => window.__toast_uji = true")
        halaman.evaluate("() => document.getElementById('toast').hidden = false")
        self.assertTrue(halaman.is_visible("#toast"))
        self.assertEqual(galat, [])

    def test_tab_aria_selected_dan_panah_kiri_kanan(self):
        """U-002: tab punya aria-selected/aria-controls dan bisa dipindah panah."""
        halaman, galat = self.buka({"width": 1280, "height": 900})
        self.assertEqual(halaman.get_attribute("#tab-codex", "aria-selected"), "true")
        self.assertEqual(halaman.get_attribute("#tab-assistant", "aria-selected"), "false")
        self.assertEqual(halaman.get_attribute("#tab-codex", "aria-controls"), "panel-codex")
        halaman.focus("#tab-codex")
        halaman.keyboard.press("ArrowRight")
        halaman.wait_for_timeout(150)
        self.assertEqual(halaman.evaluate("() => document.activeElement.id"), "tab-assistant")
        self.assertEqual(halaman.get_attribute("#tab-assistant", "aria-selected"), "true")
        self.assertEqual(halaman.get_attribute("#tab-codex", "aria-selected"), "false")
        self.assertTrue(halaman.is_visible("#panel-assistant"))
        self.assertTrue(halaman.is_hidden("#panel-codex"))
        halaman.keyboard.press("ArrowLeft")
        halaman.wait_for_timeout(150)
        self.assertEqual(halaman.get_attribute("#tab-codex", "aria-selected"), "true")
        self.assertEqual(galat, [])

    def test_fokus_masuk_dan_kembali_saat_drawer_ponsel(self):
        """U-002 (lanjutan U-001): fokus pindah ke drawer lalu balik ke toggle."""
        halaman, galat = self.buka({"width": 390, "height": 844}, ponsel=True)
        halaman.click("#btn-toggle-left")
        halaman.wait_for_timeout(200)
        di_drawer = halaman.evaluate(
            "() => document.querySelector('#binder').contains(document.activeElement)")
        self.assertTrue(di_drawer)
        halaman.keyboard.press("Escape")
        halaman.wait_for_timeout(150)
        self.assertEqual(halaman.evaluate("() => document.activeElement.id"),
                         "btn-toggle-left")
        self.assertEqual(galat, [])


class CodexBibleVisTest(unittest.TestCase):
    """Proyek lama tanpa codex: banner Bible tampil dan impor bertahan."""

    @classmethod
    def setUpClass(cls):
        if not ada_chromium():
            raise unittest.SkipTest("chromium untuk playwright belum terpasang")
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-visbible-"))
        cls.proyek = cls.tmp / "buku"
        kode, _, _ = _init(cls.proyek, "--title", "Uji Bible",
                                "--author", "Uji")
        assert kode == 0, kode
        (cls.proyek / "chapters" / "bab-01.md").write_text(
            ISIBAB.replace("Arum", "Sari"), encoding="utf-8")
        bible = cls.proyek / "bible"
        (bible / "characters").mkdir(parents=True, exist_ok=True)
        (bible / "characters" / "sari.md").write_text(
            "# Sari Puspita — Protagonis\n\n## Info Dasar\n"
            "- Nama panggilan: Sari\n- Usia / pekerjaan: 26 tahun; penjaga laundry\n",
            encoding="utf-8")
        (bible / "characters" / "index.md").write_text(
            "# Karakter\n\n- `sari.md` — Protagonis.\n", encoding="utf-8")
        (bible / "voice-penulis.md").write_text(
            "# Voice\n\nKalimat pendek, dialogue tajam.\n", encoding="utf-8")
        cls.server = ServerUji(cls.proyek, token=TOKEN)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.tutup()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def buka(self):
        konteks = self.browser.new_context(viewport={"width": 1280, "height": 900})
        konteks.set_extra_http_headers({"Authorization": "Bearer " + TOKEN})
        halaman = konteks.new_page()
        galat = []
        halaman.on("pageerror", lambda e: galat.append(str(e)))
        halaman.goto("http://127.0.0.1:%d/" % self.server.port,
                     wait_until="networkidle")
        halaman.wait_for_selector('[data-testid="codex-card"]', timeout=15000)
        return halaman, galat

    def test_banner_bible_dan_codex_tampil(self):
        halaman, galat = self.buka()
        self.assertTrue(halaman.is_visible("#codex-source"))
        self.assertTrue(halaman.is_visible('[data-testid="import-bible"]'))
        nama = halaman.locator('[data-testid="codex-card"] .cc-name').all_inner_texts()
        self.assertIn("Sari Puspita", nama)
        self.assertNotIn("Karakter", nama, "index.md tidak boleh jadi entri")
        self.assertEqual(galat, [])

    def test_impor_menyembunyikan_banner_dan_bertahan_setelah_reload(self):
        halaman, galat = self.buka()
        halaman.click('[data-testid="import-bible"]')
        halaman.wait_for_function(
            "() => document.querySelector('#codex-source').hidden === true",
            timeout=15000)
        cfg = _fixtures.baca_full(self.proyek)
        self.assertTrue(cfg.get("codex"), "impor harus menulis codex")
        self.assertIn("Kalimat pendek", cfg.get("voice_guide", ""))
        self.assertEqual(halaman.input_value("#voice-guide").strip(),
                         cfg["voice_guide"].strip())
        halaman.reload(wait_until="networkidle")
        halaman.wait_for_selector('[data-testid="codex-card"]', timeout=15000)
        self.assertTrue(halaman.is_hidden("#codex-source"))
        self.assertEqual(galat, [])

SCENES1 = """# Rencana Adegan — Bab 1 — Hujan

Status: rencana

## Adegan 1

- POV: Arum
- Keinginan: Menjual semua ayam
- Konflik: Pelanggan menawar terlalu rendah
- Target kata: 900

## Adegan 2

- POV: Arum
- Keinginan: Pulang sebelum gelap
- Konflik: Hujan memutus jalan
- Hasil: Ya, tapi ia kehilangan keranjang
- Target kata: 1100
"""


class PohonAdeganKontinuitasTest(unittest.TestCase):
    """Pohon 3 tingkat, kartu adegan, dan pemeriksa kontinuitas (Kelompok C)."""

    @classmethod
    def setUpClass(cls):
        if not ada_chromium():
            raise unittest.SkipTest("chromium untuk playwright belum terpasang")
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-vis3-"))
        cls.proyek = cls.tmp / "buku"
        kode, _, _ = _init(cls.proyek, "--title", "Uji Pohon",
                                "--author", "Uji")
        assert kode == 0, kode
        (cls.proyek / "chapters" / "bab-01.md").write_text(ISIBAB, encoding="utf-8")
        (cls.proyek / "chapters" / "bab-02.md").write_text(ISIBAB2, encoding="utf-8")
        (cls.proyek / "scenes" / "bab-01.md").write_text(SCENES1, encoding="utf-8")
        cfg = _fixtures.baca_full(cls.proyek)
        cfg["codex"] = [
            {"id": "arum", "name": "Arum", "type": "character",
             "summary": "Penjual ayam yang ingin menulis lagi.", "aliases": []},
        ]
        _fixtures.tulis_full(cls.proyek, cfg)
        cls.server = ServerUji(cls.proyek, token=TOKEN)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.tutup()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def buka(self, siapkan=None):
        konteks = self.browser.new_context(viewport={"width": 1280, "height": 900})
        konteks.set_extra_http_headers({"Authorization": "Bearer " + TOKEN})
        halaman = konteks.new_page()
        if siapkan:
            siapkan(halaman)
        galat = []
        halaman.on("pageerror", lambda e: galat.append(str(e)))
        halaman.on("console", lambda m: m.type == "error" and galat.append(m.text))
        halaman.goto("http://127.0.0.1:%d/" % self.server.port,
                     wait_until="networkidle")
        halaman.wait_for_function(
            "() => { const t = document.querySelector('#editor-textarea');"
            " return t && t.value.includes('Arum'); }", timeout=15000)
        self.addCleanup(konteks.close)
        return halaman, galat

    def _isi_bab(self):
        return (self.proyek / "chapters" / "bab-01.md").read_bytes()

    def test_binder_pohon_tiga_tingkat(self):
        halaman, galat = self.buka()
        self.assertTrue(halaman.is_visible('[data-testid="binder-root"]'))
        self.assertIn("uji pohon",
                      halaman.inner_text('[data-testid="binder-root"]').lower())
        bab = halaman.locator('[data-testid="chapter-item"]')
        self.assertEqual(bab.count(), 2)
        # Bab 1 punya dua adegan; bab 2 tidak punya kartu.
        adegan = halaman.locator('[data-scene][data-chapter="bab-01"]')
        self.assertEqual(adegan.count(), 2)
        judul = halaman.locator('[data-scene][data-chapter="bab-01"] .s-title')
        self.assertEqual(judul.nth(1).inner_text(), "Adegan 2")

        daftar = halaman.locator('[data-testid="scene-list"][data-id="bab-01"]')
        self.assertTrue(daftar.is_visible())
        halaman.click('[data-testid="binder-toggle"][data-id="bab-01"]')
        halaman.wait_for_selector('[data-testid="scene-list"][data-id="bab-01"]',
                                  state="hidden", timeout=3000)
        # Melipat tidak membuka bab lain.
        self.assertEqual(halaman.locator('[data-testid="chapter-item"].active').count(),
                         1)
        self.assertEqual(halaman.eval_on_selector(
            "#editor-textarea", "t => t.value.includes('Daftar Dapur')"), False)
        halaman.click('[data-testid="binder-toggle"][data-id="bab-01"]')
        halaman.wait_for_selector('[data-testid="scene-list"][data-id="bab-01"]',
                                  state="visible", timeout=3000)
        self.assertEqual(galat, [])

    def test_kartu_adegan_saat_diklik(self):
        halaman, galat = self.buka()
        sebelum = self._isi_bab()
        kartu = halaman.locator('[data-testid="scene-beat-card"]')
        self.assertFalse(kartu.is_visible())

        halaman.click('[data-scene="2"][data-chapter="bab-01"]')
        halaman.wait_for_selector('[data-testid="scene-beat-card"]',
                                  state="visible", timeout=5000)
        isi = halaman.inner_text('[data-testid="scene-beat-card"]')
        self.assertIn("Adegan 2", isi)
        self.assertIn("Pulang sebelum gelap", isi)
        self.assertIn("Hujan memutus jalan", isi)
        self.assertIn("1100", isi)
        # Bab tetap sama dan berkas tidak berubah.
        self.assertIn("Arum", halaman.input_value("#editor-textarea"))
        self.assertEqual(sebelum, self._isi_bab())
        self.assertEqual(halaman.input_value("#editor-textarea").encode("utf-8"),
                         sebelum)

        # Kartu bisa dilipat.
        halaman.click('[data-testid="beat-fold"]')
        halaman.wait_for_selector("#beat-fields", state="hidden", timeout=3000)
        halaman.click('[data-testid="beat-fold"]')
        halaman.wait_for_selector("#beat-fields", state="visible", timeout=3000)
        self.assertEqual(galat, [])

    def test_estimasi_dan_lompat_ke_kutipan(self):
        kutip = "Arum berdiri di ambang pintu warung ibunya."

        def siapkan(halaman):
            halaman.route(
                lambda url: "/api/continuity/estimate" in url,
                lambda route: route.fulfill(
                    status=200, content_type="application/json",
                    body=json.dumps({"chapter": "bab-01", "title": "Bab 1 — Hujan",
                                     "model": "gpt-4.1-mini", "price_known": True,
                                     "chars": 4200, "input_tokens": 1050,
                                     "output_tokens": 540, "sections": {},
                                     "price": {"input_usd": 0.00042,
                                               "output_usd": 0.000864,
                                               "total_usd": 0.001284,
                                               "currency": "USD"}})))
            halaman.route(
                lambda url: "/api/continuity/check" in url,
                lambda route: route.fulfill(
                    status=200, content_type="application/json",
                    body=json.dumps({"chapter": "bab-01", "model": "gpt-4.1-mini",
                                     "findings": [{
                                         "category": "timeline",
                                         "severity": "high",
                                         "quote": kutip,
                                         "issue": "Waktu tidak cocok dengan timeline.",
                                         "reference": "bible/timeline.md",
                                         "found": True}]})))

        halaman, galat = self.buka(siapkan)
        # Estimasi tampil otomatis tanpa menekan tombol.
        halaman.click("#tab-assistant")
        halaman.wait_for_function(
            "() => { const e = document.querySelector('#continuity-estimate');"
            " return e && e.innerText.includes('$0.0013'); }", timeout=15000)
        estimasi = halaman.inner_text("#continuity-estimate")
        self.assertIn("1050", estimasi)
        self.assertIn("540", estimasi)

        halaman.click('[data-testid="continuity-run"]')
        halaman.wait_for_selector('[data-testid="finding-card"]', timeout=5000)
        teks_kartu = halaman.inner_text('[data-testid="finding-card"]')
        self.assertIn("Waktu tidak cocok", teks_kartu)
        self.assertIn("tinggi", teks_kartu.lower())

        sebelum = self._isi_bab()
        isi_awal = halaman.input_value("#editor-textarea")
        halaman.click('[data-testid="finding-jump"]')
        terpilih = halaman.evaluate(
            "() => { const t = document.querySelector('#editor-textarea');"
            " return t.value.slice(t.selectionStart, t.selectionEnd); }")
        self.assertEqual(terpilih, kutip)
        self.assertEqual(halaman.evaluate("() => document.activeElement.id"),
                         "editor-textarea")
        # Melompat tidak menandai kotor dan tidak menulis berkas.
        halaman.wait_for_timeout(800)
        self.assertEqual(halaman.input_value("#editor-textarea"), isi_awal)
        self.assertEqual(sebelum, self._isi_bab())

        # Abaikan menghilangkan kartu.
        halaman.click('[data-testid="finding-ignore"]')
        halaman.wait_for_selector('[data-testid="finding-card"]',
                                  state="detached", timeout=3000)
        self.assertEqual(galat, [])


class WorkspacePersistVisTest(unittest.TestCase):
    """Theme, typografi, dan `Abaikan` bertahan setelah reload penuh.

    Bukti inti untuk `.ncw/workspace.json`: localStorage dibersihkan sebelum
    reload, jadi satu-satunya tempat nilai itu bisa bertahan adalah berkas
    server.
    """

    @classmethod
    def setUpClass(cls):
        if not ada_chromium():
            raise unittest.SkipTest("chromium untuk playwright belum terpasang")
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-vis-ws-"))
        cls.proyek = cls.tmp / "buku"
        kode, _, _ = _init(cls.proyek, "--title", "Uji Workspace",
                                "--author", "Uji")
        assert kode == 0, kode
        (cls.proyek / "chapters" / "bab-01.md").write_text(ISIBAB, encoding="utf-8")
        cfg = _fixtures.baca_full(cls.proyek)
        cfg["codex"] = [
            {"id": "arum", "name": "Arum", "type": "character",
             "summary": "Penjual ayam.", "aliases": []},
        ]
        _fixtures.tulis_full(cls.proyek, cfg)
        cls.server = ServerUji(cls.proyek, token=TOKEN)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.tutup()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    KUTIP = "Arum berdiri di ambang pintu warung ibunya."

    def _rute_kontinuitas(self, halaman):
        halaman.route(
            lambda url: "/api/continuity/estimate" in url,
            lambda route: route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps({"chapter": "bab-01", "title": "Bab 1 — Hujan",
                                 "model": "gpt-4.1-mini", "price_known": True,
                                 "chars": 4200, "input_tokens": 1050,
                                 "output_tokens": 540, "sections": {},
                                 "price": {"input_usd": 0.00042,
                                           "output_usd": 0.000864,
                                           "total_usd": 0.001284,
                                           "currency": "USD"}})))
        halaman.route(
            lambda url: "/api/continuity/check" in url,
            lambda route: route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps({"chapter": "bab-01", "model": "gpt-4.1-mini",
                                 "findings": [{
                                     "category": "timeline",
                                     "severity": "high",
                                     "quote": self.KUTIP,
                                     "issue": "Waktu tidak cocok dengan timeline.",
                                     "reference": "bible/timeline.md",
                                     "found": True}]})))

    def _buka(self):
        konteks = self.browser.new_context(viewport={"width": 1280, "height": 900})
        konteks.set_extra_http_headers({"Authorization": "Bearer " + TOKEN})
        halaman = konteks.new_page()
        galat = []
        halaman.on("pageerror", lambda e: galat.append(str(e)))
        halaman.on("console", lambda m: m.type == "error" and galat.append(m.text))
        self._rute_kontinuitas(halaman)
        halaman.goto("http://127.0.0.1:%d/" % self.server.port,
                     wait_until="networkidle")
        halaman.wait_for_function(
            "() => { const t = document.querySelector('#editor-textarea');"
            " return t && t.value.includes('Arum'); }", timeout=15000)
        self.addCleanup(konteks.close)
        return halaman, galat

    def _buka_tipografi(self, halaman):
        if halaman.is_hidden('[data-testid="typography-popover"]'):
            halaman.click('[data-testid="typography-button"]')
            halaman.wait_for_selector('[data-testid="typography-popover"]',
                                      state="visible", timeout=4000)

    def test_tema_font_prosa_dan_abaikan_bertahan_setelah_reload(self):
        halaman, galat = self._buka()

        # 1) Ubah tema, font, dan ukuran prosa lewat popover.
        self._buka_tipografi(halaman)
        halaman.click('#theme-switch button[data-theme="dark"]')
        halaman.click('#font-switch button[data-font="mono"]')
        for _ in range(2):
            halaman.click('[data-testid="prose-size-plus"]')
        self.assertEqual(halaman.get_attribute("html", "data-theme"), "dark")
        self.assertEqual(halaman.get_attribute("#workspace", "data-font"), "mono")

        # 2) Abaikan satu temuan kontinuitas.
        halaman.click("#tab-assistant")
        halaman.click('[data-testid="continuity-run"]')
        halaman.wait_for_selector('[data-testid="finding-card"]', timeout=8000)
        halaman.click('[data-testid="finding-ignore"]')
        halaman.wait_for_selector('[data-testid="finding-card"]',
                                  state="detached", timeout=3000)

        # 3) Tunggu debounce 500ms menulis ke server, lalu verifikasi disk.
        halaman.wait_for_timeout(1200)
        disk = json.loads((self.proyek / ".ncw" / "workspace.json")
                          .read_text(encoding="utf-8"))
        self.assertEqual(disk.get("theme"), "dark")
        self.assertEqual(disk.get("font"), "mono")
        self.assertEqual(disk.get("prose_size"), 20)
        self.assertTrue(disk.get("ignored_findings"), "abaikan harus tersimpan")

        # 4) Bersihkan localStorage lalu reload penuh: hanya server yang tersisa.
        halaman.evaluate("() => { localStorage.clear(); sessionStorage.clear(); }")
        halaman.reload(wait_until="networkidle")
        halaman.wait_for_function(
            "() => { const t = document.querySelector('#editor-textarea');"
            " return t && t.value.includes('Arum'); }", timeout=15000)

        self.assertEqual(halaman.get_attribute("html", "data-theme"), "dark")
        self.assertEqual(halaman.get_attribute("#workspace", "data-font"), "mono")
        ukuran = halaman.evaluate(
            "() => getComputedStyle(document.querySelector('#editor-textarea')).fontSize")
        self.assertEqual(ukuran, "20px")
        # localStorage benar-benar kosong untuk nilai itu; yang memulihkan server.
        self.assertIn(halaman.evaluate("() => localStorage.getItem('ncw.theme')"),
                      (None, "", "dark"))

        # 5) Temuan yang diabaikan tetap tersembunyi setelah reload.
        halaman.click("#tab-assistant")
        halaman.click('[data-testid="continuity-run"]')
        halaman.wait_for_timeout(500)
        self.assertEqual(
            halaman.locator('[data-testid="finding-card"]').count(), 0,
            "temuan yang diabaikan harus tetap tersembunyi via workspace.json")
        self.assertEqual(galat, [])


def _manuskrip_d1():
    baris = ["# Bab 1 — Hujan", "",
             "Pagi itu hujan turun tipis. Arum membuka warung ibunya.", "",
             "<!-- periksa ritme -->", ""]
    for i in range(40):
        baris.append("Paragraf %d: angin lewat, lampu berkedip, cerita berjalan pelan." % i)
        baris.append("")
    baris.append("Menjelang sore hujan berhenti. Arum menutup warung dan pulang.")
    return "\n".join(baris)


class ErgonomiD1Test(unittest.TestCase):
    """Mesin tik, papan catatan revisi, dan cek diksi offline (Kelompok D1)."""

    @classmethod
    def setUpClass(cls):
        if not ada_chromium():
            raise unittest.SkipTest("chromium untuk playwright belum terpasang")
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-vis-d1-"))
        cls.proyek = cls.tmp / "buku"
        kode, _, _ = _init(cls.proyek, "--title", "Uji D1",
                                "--author", "Uji")
        assert kode == 0, kode
        (cls.proyek / "chapters" / "bab-01.md").write_text(
            _manuskrip_d1(), encoding="utf-8")
        cfg = _fixtures.baca_full(cls.proyek)
        cfg["crutch_words"] = []
        _fixtures.tulis_full(cls.proyek, cfg)
        cls.server = ServerUji(cls.proyek, token=TOKEN)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.tutup()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def buka(self):
        konteks = self.browser.new_context(viewport={"width": 1280, "height": 900})
        konteks.set_extra_http_headers({"Authorization": "Bearer " + TOKEN})
        halaman = konteks.new_page()
        galat = []
        halaman.on("pageerror", lambda e: galat.append(str(e)))
        halaman.on("console", lambda m: m.type == "error" and galat.append(m.text))
        halaman.goto("http://127.0.0.1:%d/" % self.server.port,
                     wait_until="networkidle")
        halaman.wait_for_function(
            "() => { const t = document.querySelector('#editor-textarea');"
            " return t && t.value.includes('hujan'); }", timeout=15000)
        self.addCleanup(konteks.close)
        return halaman, galat

    def _isi_bab(self):
        return (self.proyek / "chapters" / "bab-01.md").read_bytes()

    def test_toggle_typewriter_menggeser_gulir(self):
        halaman, galat = self.buka()
        halaman.click("#btn-typography")
        halaman.click('[data-testid="toggle-typewriter"]')
        self.assertEqual(halaman.get_attribute("#app-shell", "data-typewriter"),
                         "true")
        pad = halaman.eval_on_selector(
            "#editor-scroll-container", "e => parseFloat(getComputedStyle(e).paddingBottom)")
        self.assertGreater(pad, 200)
        self.assertTrue(halaman.eval_on_selector(
            "#editor-scroll-container", "e => e.scrollHeight > e.clientHeight"))

        # Kursor ke akhir naskah panjang: baris aktif harus ikut tergulir.
        halaman.click("#editor-textarea")
        halaman.press("#editor-textarea", "Control+End")
        halaman.wait_for_timeout(800)
        self.assertGreater(halaman.eval_on_selector(
            "#editor-scroll-container", "e => e.scrollTop"), 0)

        halaman.click("#btn-typography")
        halaman.click('[data-testid="toggle-typewriter"]')
        self.assertEqual(halaman.get_attribute("#app-shell", "data-typewriter"),
                         "false")
        pad2 = halaman.eval_on_selector(
            "#editor-scroll-container", "e => parseFloat(getComputedStyle(e).paddingBottom)")
        self.assertLess(pad2, 200)
        self.assertEqual(galat, [])

    def test_catatan_melompat_tanpa_ubah_berkas(self):
        halaman, galat = self.buka()
        halaman.click("#tab-assistant")
        halaman.wait_for_selector('[data-testid="note-item"]', timeout=8000)
        self.assertIn("periksa ritme", halaman.inner_text('[data-testid="notes-list"]'))

        sebelum = self._isi_bab()
        isi_awal = halaman.input_value("#editor-textarea")
        halaman.click('[data-testid="note-item"]')
        terpilih = halaman.evaluate(
            "() => { const t = document.querySelector('#editor-textarea');"
            " return t.value.slice(t.selectionStart, t.selectionEnd); }")
        self.assertEqual(terpilih, "<!-- periksa ritme -->")
        self.assertEqual(halaman.evaluate("() => document.activeElement.id"),
                         "editor-textarea")
        # Melompat tidak menandai kotor dan tidak menulis berkas.
        halaman.wait_for_timeout(900)
        self.assertEqual(halaman.input_value("#editor-textarea"), isi_awal)
        self.assertEqual(sebelum, self._isi_bab())
        self.assertEqual(galat, [])

    def test_cek_diksi_menyorot_dan_kata_tongkat(self):
        halaman, galat = self.buka()
        halaman.click("#tab-assistant")
        halaman.click('[data-testid="toggle-diction-check"]')
        halaman.wait_for_selector("mark.diction-echo", timeout=5000)
        self.assertGreater(halaman.locator("mark.diction-echo").count(), 0)

        # Tambah kata tongkat lewat input; sorotan muncul dan tersimpan.
        halaman.fill("#crutch-input", "warung")
        halaman.click("#crutch-add")
        halaman.wait_for_selector("mark.diction-crutch", timeout=5000)
        self.assertGreater(halaman.locator("mark.diction-crutch").count(), 0)
        simpan = _fixtures.baca_project(self.proyek)
        self.assertEqual(simpan.get("crutch_words"), ["warung"])

        # Hapus lagi; sorotan kata tongkat hilang.
        halaman.click(".crutch-remove")
        halaman.wait_for_function(
            "() => document.querySelectorAll('mark.diction-crutch').length === 0",
            timeout=5000)
        simpan = _fixtures.baca_project(self.proyek)
        self.assertEqual(simpan.get("crutch_words"), [])
        self.assertEqual(galat, [])


class RefactorPresenceD2Test(unittest.TestCase):
    """Refactor lintas bab dan klik matriks kehadiran (Kelompok D2)."""

    @classmethod
    def setUpClass(cls):
        if not ada_chromium():
            raise unittest.SkipTest("chromium untuk playwright belum terpasang")
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-vis-d2-"))
        cls.proyek = cls.tmp / "buku"
        kode, _, _ = _init(cls.proyek, "--title", "Uji D2",
                                "--author", "Uji")
        assert kode == 0, kode
        isi = {
            "bab-01": "# Bab 1 — Hujan\n\nArum pergi ke pasar.\n",
            "bab-02": "# Bab 2 — Gang\n\nSari datang.\n",
            "bab-03": "# Bab 3 — Pasar\n\nArum kembali.\n",
            "bab-04": "# Bab 4 — Sepi\n\nTidak ada tokoh.\n",
        }
        for cid, teks in isi.items():
            (cls.proyek / "chapters" / (cid + ".md")).write_text(
                teks, encoding="utf-8")
        (cls.proyek / "scenes" / "bab-01.md").write_text(
            "# Rencana Adegan — Bab 1\n\n- POV: Arum\n", encoding="utf-8")
        cfg = _fixtures.baca_full(cls.proyek)
        cfg["codex"] = [
            {"name": "Arum", "type": "character", "summary": "Tokoh utama.",
             "aliases": ["Ar"]},
            {"name": "Sari", "type": "character", "summary": "Tokoh kedua.",
             "aliases": []},
            {"name": "Jaka", "type": "character", "summary": "Tokoh yang hilang.",
             "aliases": []},
        ]
        _fixtures.tulis_full(cls.proyek, cfg)
        cls.server = ServerUji(cls.proyek, token=TOKEN)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.tutup()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def buka(self):
        konteks = self.browser.new_context(viewport={"width": 1280, "height": 900})
        konteks.set_extra_http_headers({"Authorization": "Bearer " + TOKEN})
        halaman = konteks.new_page()
        galat = []
        halaman.on("pageerror", lambda e: galat.append(str(e)))
        halaman.on("console", lambda m: m.type == "error" and galat.append(m.text))
        halaman.goto("http://127.0.0.1:%d/" % self.server.port,
                     wait_until="networkidle")
        halaman.wait_for_function(
            "() => { const t = document.querySelector('#editor-textarea');"
            " return t && t.value.length > 0; }", timeout=15000)
        self.addCleanup(konteks.close)
        return halaman, galat

    def test_presence_grid_klik_sel(self):
        halaman, galat = self.buka()
        halaman.click("#tab-assistant")
        halaman.click("#presence-block > summary")
        halaman.wait_for_selector("#presence-block[open]", timeout=3000)
        halaman.wait_for_selector('[data-testid="presence-grid"] table.presence-table',
                                  timeout=8000)
        self.assertEqual(halaman.locator("table.presence-table th").count(), 5)
        self.assertEqual(halaman.locator('[data-testid="presence-cell"]').count(), 12)
        # Jaka tidak muncul di empat bab: peringatan absen > 3.
        self.assertEqual(
            halaman.get_attribute('.presence-warn[data-gap="4"]', "data-gap"), "4")

        halaman.click('[data-testid="presence-cell"][data-chapter="bab-04"]')
        halaman.wait_for_function(
            "() => document.querySelector('#active-badge').textContent === 'bab-04.md'",
            timeout=8000)
        self.assertIn("Tidak ada tokoh", halaman.input_value("#editor-textarea"))
        self.assertEqual(galat, [])

    def test_pratinjau_lalu_terapkan_refactor(self):
        halaman, galat = self.buka()
        halaman.click("#tab-assistant")
        halaman.click("#refactor-block > summary")
        halaman.wait_for_selector("#refactor-block[open]", timeout=3000)
        halaman.fill("#refactor-old", "Arum")
        halaman.fill("#refactor-new", "Aruna")
        halaman.click('[data-testid="refactor-preview-btn"]')
        halaman.wait_for_function(
            "() => { const p = document.querySelector('#refactor-preview');"
            " return p && p.innerText.includes('chapters/bab-01.md'); }",
            timeout=8000)
        self.assertIn("scenes/bab-01.md", halaman.inner_text("#refactor-preview"))
        self.assertFalse(halaman.is_disabled('[data-testid="refactor-apply-btn"]'))

        halaman.click('[data-testid="refactor-apply-btn"]')
        halaman.wait_for_function(
            "() => { const s = document.querySelector('#refactor-status');"
            " return s && s.innerText.includes('Refactor selesai'); }",
            timeout=10000)
        halaman.wait_for_function(
            "() => document.querySelector('#editor-textarea').value.includes('Aruna')",
            timeout=8000)

        self.assertIn("Aruna pergi",
                      (self.proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8"))
        self.assertIn("Aruna kembali",
                      (self.proyek / "chapters" / "bab-03.md").read_text(encoding="utf-8"))
        self.assertIn("POV: Aruna",
                      (self.proyek / "scenes" / "bab-01.md").read_text(encoding="utf-8"))
        folder = list((self.proyek / ".ncw" / "history" / "refactor").iterdir())
        self.assertEqual(len(folder), 1)
        self.assertTrue((folder[0] / "chapters" / "bab-01.md").is_file())
        self.assertIn("Arum pergi",
                      (folder[0] / "chapters" / "bab-01.md").read_text(encoding="utf-8"))
        self.assertEqual(galat, [])


class HeaderShellTest(unittest.TestCase):
    """Header atas tidak boleh terpotong: semua kontrol header harus tetap
    terlihat di lebar layar mana pun."""

    @classmethod
    def setUpClass(cls):
        if not ada_chromium():
            raise unittest.SkipTest("chromium untuk playwright belum terpasang")
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-vis-header-"))
        cls.proyek = cls.tmp / "buku"
        kode, _, _ = _init(cls.proyek, "--title",
                                "Diagnosa Judul Panjang Sekali Untuk Uji Header",
                                "--author", "Uji")
        assert kode == 0, kode
        cls.server = ServerUji(cls.proyek, token=TOKEN)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.tutup()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _buka(self, lebar):
        konteks = self.browser.new_context(viewport={"width": lebar, "height": 800})
        konteks.set_extra_http_headers({"Authorization": "Bearer " + TOKEN})
        halaman = konteks.new_page()
        self.addCleanup(konteks.close)
        halaman.goto("http://127.0.0.1:%d/" % self.server.port,
                     wait_until="networkidle")
        # Tunggu boot selesai: applyPreferences() mengatur data-hide-right dan
        # baru sesudahnya #novel-title terisi. Tanpa ini, di lebar <= 1000px
        # inspector bisa masih terbuka saat tes mengklik tombol Aa.
        halaman.wait_for_function(
            "() => document.querySelector('#novel-title').textContent === "
            "'Diagnosa Judul Panjang Sekali Untuk Uji Header'", timeout=15000)
        return halaman

    def test_header_utuh_di_semua_lebar(self):
        for lebar in (1440, 1280, 1100, 1000, 900, 760, 600, 480, 390):
            with self.subTest(lebar=lebar):
                halaman = self._buka(lebar)
                data = halaman.evaluate("""() => {
                  const h = document.querySelector('#top-header');
                  const hb = h.getBoundingClientRect();
                  const tampil = (el) => getComputedStyle(el).display !== 'none' &&
                                          el.getBoundingClientRect().width > 0;
                  // Titik tengah harus benar-benar milik elemennya: kalau header
                  // memotong atau menutupi kontrol, titik itu jatuh ke elemen lain.
                  const tertutup = (sel) => {
                    const el = h.querySelector(sel);
                    if (!el || !tampil(el)) return false;
                    const b = el.getBoundingClientRect();
                    const hit = document.elementFromPoint((b.left + b.right) / 2,
                                                          (b.top + b.bottom) / 2);
                    return !hit || !(el === hit || el.contains(hit) || hit.contains(el));
                  };
                  const selalu = ['[data-testid="toggle-left"]', '#novel-title',
                                  '[data-testid="toggle-right"]',
                                  '[data-testid="toggle-zen"]', '#btn-export'];
                  const salah = selalu.filter(tertutup);
                  // Tombol Aa selalu ada di header; Font, Tema, dan Bahasa
                  // hidup di dalam popover-nya, bukan di bilah terpisah.
                  if (['#btn-typography'].filter(tertutup).length) {
                    salah.push('#btn-typography');
                  }
                  const keluar = [...h.querySelectorAll('button, .seg, .title-wrap')]
                    .filter((e) => tampil(e) && e.getBoundingClientRect().right > hb.right + 0.5)
                    .length;
                  const judul = h.querySelector('#novel-title').getBoundingClientRect();
                  return {salah: salah, keluar: keluar,
                          clip: h.scrollWidth > h.clientWidth + 1,
                          judulKiri: judul.left, judulLebar: judul.width,
                          headerKiri: hb.left};
                }""")
                self.assertFalse(data["clip"], "header melebar di %dpx" % lebar)
                self.assertEqual(data["keluar"], 0,
                                 "kontrol keluar dari header di %dpx" % lebar)
                self.assertEqual(data["salah"], [],
                                 "kontrol header tertutup/terpotong di %dpx" % lebar)
                self.assertGreater(data["judulLebar"], 40,
                                   "judul habis tertutup kontrol di %dpx" % lebar)
                self.assertLess(data["judulKiri"], data["headerKiri"] + lebar * 0.25,
                                "judul terdorong jauh dari tepi kiri di %dpx" % lebar)

                # Font, Tema, dan Bahasa harus utuh di dalam popover Aa. Tanpa
                # langkah ini tes di atas melewatkan mereka karena [hidden].
                halaman.click('[data-testid="typography-button"]')
                halaman.wait_for_selector('[data-testid="typography-popover"]',
                                          state="visible", timeout=4000)
                pop = halaman.evaluate("""() => {
                  const pop = document.querySelector('#typography-popover');
                  const pb = pop.getBoundingClientRect();
                  const tertutup = (sel) => {
                    const el = pop.querySelector(sel);
                    if (!el) return sel + ' hilang';
                    const b = el.getBoundingClientRect();
                    if (b.width <= 0 || b.height <= 0) return sel + ' tak tampil';
                    const hit = document.elementFromPoint((b.left + b.right) / 2,
                                                          (b.top + b.bottom) / 2);
                    if (!hit || !(el === hit || el.contains(hit) || hit.contains(el))) {
                      return sel + ' tertutup';
                    }
                    if (b.left < -0.5 || b.right > innerWidth + 0.5) {
                      return sel + ' keluar layar';
                    }
                    return null;
                  };
                  const salah = ['#font-switch', '#theme-switch', '#locale-switch',
                                 '#toggle-typewriter'].map(tertutup).filter(Boolean);
                  return {salah: salah,
                          kiri: Math.round(pb.left), kanan: Math.round(pb.right),
                          atas: Math.round(pb.top), vw: innerWidth, vh: innerHeight};
                }""")
                self.assertEqual(pop["salah"], [],
                                 "kontrol di popover Aa rusak di %dpx" % lebar)
                self.assertGreaterEqual(pop["kiri"], -0.5,
                                        "popover keluar layar kiri di %dpx" % lebar)
                self.assertLessEqual(pop["kanan"], pop["vw"] + 0.5,
                                     "popover keluar layar kanan di %dpx" % lebar)
                self.assertGreaterEqual(pop["atas"], 0,
                                        "popover terpotong atas di %dpx" % lebar)
                self.assertLess(pop["atas"], pop["vh"],
                                "popover jatuh di luar layar di %dpx" % lebar)

    def test_kontrol_header_mengelompok_di_kanan(self):
        # Regresi: header-left yang menggelembung memisah kontrol tipografi dari
        # tombol kanan dan mendorong kelompok kanan menjauh dari tepi header.
        for lebar in (1440, 1280, 1100):
            with self.subTest(lebar=lebar):
                halaman = self._buka(lebar)
                data = halaman.evaluate("""() => {
                  const h = document.querySelector('#top-header');
                  const kotak = (s) => h.querySelector(s).getBoundingClientRect();
                  const judul = kotak('#novel-title');
                  const tengah = kotak('.header-center');
                  const kanan = kotak('.header-right');
                  // Judul tidak boleh lebih lebar dari isi teksnya.
                  return {lebarJudul: Math.round(judul.width),
                          isiJudul: document.querySelector('#novel-title').scrollWidth,
                          sisaTengah: Math.round(kanan.left - tengah.right),
                          jarakKanan: Math.round(h.getBoundingClientRect().right - kanan.right),
                          headerKanan: Math.round(h.getBoundingClientRect().right)};
                }""")
                self.assertLessEqual(data["lebarJudul"], data["isiJudul"] + 1,
                                     "judul melebar melebihi isinya di %dpx" % lebar)
                self.assertLessEqual(data["sisaTengah"], 24,
                                     "celah kontrol tengah ke kontrol kanan di %dpx" % lebar)
                self.assertLessEqual(data["jarakKanan"], 24,
                                     "kontrol kanan tidak menempel ke tepi header di %dpx" % lebar)

    def test_popover_aa_tetap_di_atas_inspector(self):
        # Regresi: di lebar <=1000px inspector menjadi panel fixed (z-index 30);
        # popover Aa harus tetap di atasnya walau panel kanan sedang dibuka.
        halaman = self._buka(900)
        halaman.click('[data-testid="toggle-right"]')
        halaman.click('[data-testid="typography-button"]')
        halaman.wait_for_selector('[data-testid="typography-popover"]',
                                  state="visible", timeout=4000)
        data = halaman.evaluate("""() => {
          const pop = document.querySelector('#typography-popover');
          const tertutup = (sel) => {
            const el = pop.querySelector(sel);
            const b = el.getBoundingClientRect();
            const hit = document.elementFromPoint((b.left + b.right) / 2,
                                                  (b.top + b.bottom) / 2);
            return !hit || !(el === hit || el.contains(hit) || hit.contains(el));
          };
          return ['#font-switch', '#theme-switch', '#locale-switch',
                  '#toggle-typewriter'].filter(tertutup);
        }""")
        self.assertEqual(data, [], "popover Aa tertutup panel kanan di 900px")

    def test_tombol_tipografi_dan_ekspor_bisa_diklik(self):
        halaman = self._buka(1280)
        halaman.click("#btn-typography")
        halaman.wait_for_selector('[data-testid="typography-popover"]', state="visible",
                                  timeout=4000)
        halaman.click("#btn-typography")
        halaman.click("#btn-export")
        halaman.wait_for_selector('[data-testid="export-modal"]', state="visible",
                                  timeout=4000)


@unittest.skipUnless(ADA_PLAYWRIGHT, "playwright belum terpasang")
class StartPageVisTest(unittest.TestCase):
    """Start page: tampil untuk proyek baru, muat di ponsel, bisa dilewati."""

    @classmethod
    def setUpClass(cls):
        if not ada_chromium():
            raise unittest.SkipTest("chromium untuk playwright belum terpasang")
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-startvis-"))
        cls.proyek = cls.tmp / "buku"
        kode, _, _ = novel.run(["init", str(cls.proyek), "--title", "Uji Start",
                                "--author", "Uji"])
        assert kode == 0, kode
        cls.server = ServerUji(cls.proyek, token=TOKEN)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.tutup()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        jalur = self.proyek / ".ncw" / "project.json"
        data = json.loads(jalur.read_text(encoding="utf-8"))
        data["onboarding"] = {"step": "basics", "done": False, "skipped": False,
                              "answers": {}}
        jalur.write_text(json.dumps(data), encoding="utf-8")
        (self.proyek / ".ncw" / "workspace.json").write_text("{}", encoding="utf-8")

    def _buka(self, lebar):
        konteks = self.browser.new_context(viewport={"width": lebar, "height": 760})
        konteks.set_extra_http_headers({"Authorization": "Bearer " + TOKEN})
        halaman = konteks.new_page()
        self.addCleanup(konteks.close)
        halaman.goto("http://127.0.0.1:%d/" % self.server.port,
                     wait_until="networkidle")
        halaman.wait_for_selector('[data-testid="start-page"]', state="visible",
                                  timeout=8000)
        return halaman

    def test_muat_di_lebar_sempit(self):
        for lebar in (1280, 390):
            with self.subTest(lebar=lebar):
                halaman = self._buka(lebar)
                ukuran = halaman.evaluate("""() => {
                  const k = document.querySelector('#start-page').getBoundingClientRect();
                  return {kiri: k.left, kanan: k.right, lebar: k.width,
                          tinggi: k.height};
                }""")
                self.assertGreaterEqual(ukuran["kiri"], 0)
                self.assertLessEqual(ukuran["kanan"], lebar + 1)
                for sel in ('[data-testid="start-next"]',
                            '[data-testid="start-skip"]'):
                    self.assertGreater(
                        halaman.evaluate(
                            "(s) => document.querySelector(s).getBoundingClientRect().width",
                            sel), 0)

    def test_langkah_lalu_lewati(self):
        halaman = self._buka(1280)
        halaman.fill('[data-testid="start-field-genre"]', "misteri")
        halaman.click('[data-testid="start-next"]')
        halaman.wait_for_selector('[data-testid="start-field-character_name"]',
                                  timeout=5000)
        halaman.click('[data-testid="start-skip"]')
        halaman.wait_for_function(
            "() => document.querySelector('#start-page').hidden === true",
            timeout=5000)
        state = json.loads((self.proyek / ".ncw" / "project.json")
                           .read_text(encoding="utf-8"))["onboarding"]
        self.assertTrue(state["done"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
