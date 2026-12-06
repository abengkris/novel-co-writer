"""Uji regresi tata letak Web UI di peramban sungguhan.

Uji statis (token CSS, id, string JS) tidak menangkap tata letak yang runtuh:
kolom yang menyusut ke tinggi isinya, editor yang disembunyikan aturan ponsel,
atau galat JS yang hanya muncul saat mengetik. Uji ini membuka halaman di
Chromium lewat Playwright dan mengukur hasilnya.

Butuh Playwright:

    pip install playwright && python3 -m playwright install chromium

Bila Playwright atau Chromium tidak ada, seluruh kelas dilewati, bukan gagal,
supaya `python3 -B tests/test_webui.py` tetap berjalan di mesin tanpa
peramban. Untuk menjalankan hanya berkas ini:

    python3 -B tests/test_vis_webui.py -v

Kegagalan menyimpan tangkapan layar ke `tests/.vis-fail/` supaya bisa dilihat
tanpa menjalankan ulang.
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

import novel  # noqa: E402
from test_webui import ServerUji  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
    ADA_PLAYWRIGHT = True
except ImportError:  # pragma: no cover - bergantung mesin
    sync_playwright = None
    ADA_PLAYWRIGHT = False


TOKEN = "uji-visual-1234567890"
FOLDER_GAGAL = TESTS / ".vis-fail"

ISIBAB = """# Bab 1, Hujan

Pagi itu hujan turun tipis. Arum berdiri di ambang pintu warung ibunya.

"Ayam apa yang masih ada?" tanya seorang lelaki tua.

Lelaki itu tersenyum tipis, lalu memilih tiga potong terkecil. Ia membayar
dengan uang logam yang dihitung dua kali, dan sebelum pergi ia berkata,
"Kata ayahmu dulu, pasar ini tidak pernah tidur."

Menjelang sore, hujan berhenti. Arum menutup warung lebih awal, sesuatu yang
belum pernah ia lakukan selama lima tahun. Ia berjalan ke ujung gang, tempat
jalan setapak menurun ke tepi kali.

Senja merambat pelan di dinding-dinding tua. Lampu-lampu mulai menyala satu
per satu, oranye dan ragu, seperti mata yang baru terbangun.

Di tepi kali, seorang perempuan tua sedang membasuh sayur. Ia tidak menoleh,
tetapi ketika Arum mendekat, ia berkata tanpa mengangkat kepala, "Kau anak
Warung Sari, bukan? Ayahmu dulu juga begitu, selalu pulang setelah gelap."

Arum tidak menjawab. Ia duduk di batu besar yang permukaannya masih hangat,
lalu membuka buku catatan yang selalu dibawanya. Halaman terakhir hanya berisi
satu kalimat, ditulis setahun lalu dan belum pernah diselesaikan.

Air kali mengalir tenang. Beberapa daun pisang hanyut perlahan, tersangkut di
akar, lalu lepas lagi. Arum menulis satu baris, mencoretnya, menulis lagi.
Setiap kalimat terasa terlalu jujur atau terlalu berhati-hati, tidak ada yang
pas.

"Nanti kau terbiasa," kata perempuan tua itu, seolah membaca pikirannya.
"Menulis dan berdagang sama saja. Yang penting jangan berhenti di tengah."

Malam itu Arum pulang lewat jalan yang lebih panjang. Ia menghitung jendela
yang masih berpijak, dan menemukan bahwa hampir semuanya sudah berubah, kecuali
pagar rumah tua di ujung gang, yang catnya mengelupas dengan cara yang sama
seperti lima tahun lalu.

Ia tidur tanpa mimpi, dan pagi berikutnya bangun sebelum ayam tetangga. Di
dapur, ibunya sudah menyalakan tungku, diam-diam menyiapkan dua cangkir kopi,
seolah tahu bahwa hari itu Arum akan mulai menulis lagi.

"Ayamnya sudah habis?" tanya ibunya.

"Belum," jawab Arum. "Tapi besok aku buka lebih pagi."

Ibunya tersenyum, lalu menyerahkan sebuah buku kecil bersampul kain yang sudah
lama disimpan di lemari. Di halaman pertama ada nama ayahnya, ditulis dengan
tinta biru yang sudah memudar.

"Bawa ini," katanya. "Kalau kau bingung harus mulai dari mana."

Arum membuka halaman kedua. Di sana, dengan tulisan yang sama, tertulis satu
kalimat: *Pasar ini tidak pernah tidur, dan cerita tidak pernah selesai.* Ia
membaca kalimat itu berkali-kali sampai kopinya dingin, dan untuk pertama kali
dalam setahun, ia tahu harus menulis apa."""

# Markdown yang memakai semua aturan tipografi pratinjau sekaligus: judul,
# daftar bersarang, kode panjang, tabel lebar, dan tautan. Tidak dibuka uji fokus.
ISIKAYA = """# Bab 2, Daftar Dapur

Pagi itu Arum membuka buku catatan ibunya, lalu menyalin semua yang tertulis di
halaman pertama. Ia menulis [tautan catatan](https://contoh.id/catatan) di
pinggir, karena tidak ingin kehilangan sumbernya.

## Bahan yang habis

- cabai rawit, dibeli sebelum pasar ramai
- bawang merah, dipilih yang kulitnya masih kering
  - bawang merah kecil untuk acar
  - bawang merah besar untuk tumis
- garam, satu bungkus cukup untuk seminggu

## Urutan memasak

1. nyalakan tungku, api kecil saja
2. tumis bawang sampai wangi
3. masukkan cabai, aduk sebentar

> Kata ayahmu dulu, pasar ini tidak pernah tidur.

---

### Catatan pinggir

| bahan | jumlah | catatan |
|---|---|---|
| cabai rawit | 250 gram | dibeli pagi, sebelum pasar ramai dan sebelum warung sebelah buka |
| bawang merah | 500 gram | pilih yang kulitnya masih kering dan tidak berair |
| garam | 1 bungkus | cukup untuk seminggu, sisanya disimpan di kaleng |

```txt
catatan dapur: api kecil, tungku jangan ditinggal, cabai jangan sampai gosong
```
"""

# Semua kotak dibaca dalam satu putaran supaya berasal dari tata letak yang sama.
UKUR = """() => {
  const r = (s) => { const e = document.querySelector(s); if (!e) return null;
    const b = e.getBoundingClientRect();
    return {y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height),
            bawah: Math.round(b.bottom), x: Math.round(b.x)}; };
  const t = document.querySelector('#tulis');
  const lapis = document.querySelector('#fokus-lapis');
  return {
    layar: {w: innerWidth, h: innerHeight},
    gulirBody: document.scrollingElement.scrollTop,
    lebarBody: document.scrollingElement.scrollWidth,
    fokus: document.body.dataset.fokus || null,
    header: r('header'), main: r('main'), editor: r('section.editor'),
    area: r('#tulis'), lapis: r('#fokus-lapis'), kursor: r('#kursor-semu'),
    kursorTampil: (() => { const k = document.querySelector('#kursor-semu');
      return k ? getComputedStyle(k).display : 'tidak ada'; })(),
    caretTextarea: getComputedStyle(t).caretColor,
    gulirArea: {atas: Math.round(t.scrollTop), tinggi: Math.round(t.scrollHeight),
                tampak: t.clientHeight},
    gulirLapis: {atas: Math.round(lapis ? lapis.scrollTop : -1),
                 tinggi: lapis ? Math.round(lapis.scrollHeight) : -1},
  };
}"""

# Lapis hanya menampilkan isi textarea; keduanya harus identik.
CEK_LAPIS = """() => {
  const t = document.querySelector('#tulis'), l = document.querySelector('#fokus-lapis');
  const akt = l.querySelector('.aktif');
  return {sama: l.textContent === t.value, aktif: akt ? akt.textContent : null,
          jumlahAktif: l.querySelectorAll('.aktif').length,
          seleksi: [t.selectionStart, t.selectionEnd]};
}"""

# Pratinjau: ukuran tiap peran tipografi dan apakah isinya mendorong kertas.
UKUR_PRATINJAU = """() => {
  const pv = document.querySelector('#pratinjau');
  const px = (s) => { const e = pv.querySelector(s);
    return e ? parseFloat(getComputedStyle(e).fontSize) : null; };
  return {
    tampil: !pv.hidden,
    badan: parseFloat(getComputedStyle(pv).fontSize),
    tinggiBaris: parseFloat(getComputedStyle(pv).lineHeight),
    h1: px('h1'), h2: px('h2'), h3: px('h3'), kode: px('code'),
    lebar: pv.clientWidth, gulir: pv.scrollWidth,
    adaTabel: !!pv.querySelector('table'),
    adaTautan: !!pv.querySelector('a[href]'),
  };
}"""


def ada_chromium():
    """True bila Playwright bisa meluncurkan Chromium sungguhan."""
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
class TataLetakPerambanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ada_chromium():
            raise unittest.SkipTest("chromium untuk playwright belum terpasang")
        cls.tmp = Path(tempfile.mkdtemp(prefix="ncw-vis-"))
        cls.proyek = cls.tmp / "buku"
        kode, _, _ = novel.run(["init", str(cls.proyek), "--title", "Uji Visual",
                                "--author", "Uji"])
        assert kode == 0, kode
        (cls.proyek / "chapters" / "bab-01.md").write_text(ISIBAB, encoding="utf-8")
        (cls.proyek / "chapters" / "bab-02.md").write_text(ISIKAYA, encoding="utf-8")
        (cls.proyek / "bible" / "characters" / "arum.md").write_text(
            "# Arum\n\n- Peran: penjual ayam.\n- Keinginan: menulis lagi.\n",
            encoding="utf-8")
        (cls.proyek / "bible" / "world" / "pasar-sari.md").write_text(
            "# Pasar Sari\n\n- Letak: ujung gang.\n- Suasana: ramai sebelum subuh.\n",
            encoding="utf-8")
        with (cls.proyek / "bible" / "canon-glossary.md").open(
                "a", encoding="utf-8") as f:
            f.write('\n## Istilah Khusus\n- "cuci kering" (bukan "cuci bersih")\n')
        cfg = json.loads((cls.proyek / "novel.json").read_text(encoding="utf-8"))
        cfg["target_kata"] = 1500
        (cls.proyek / "novel.json").write_text(
            json.dumps(cfg, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")
        cls.server = ServerUji(cls.proyek, token=TOKEN)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.tutup()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # ------------------------------------------------------------ bantu
    def buka(self, viewport, ponsel=False, fokus_tersimpan=None):
        """Buka halaman baru yang sudah masuk ke bab 1 dan siap menulis."""
        konteks = self.browser.new_context(
            viewport=viewport, is_mobile=ponsel, has_touch=ponsel)
        konteks.set_extra_http_headers({"Authorization": f"Bearer {TOKEN}"})
        if fokus_tersimpan:
            konteks.add_init_script(
                "try{localStorage.setItem('ncw-fokus', %r)}catch(e){}"
                % fokus_tersimpan)
        halaman = konteks.new_page()
        galat = []
        halaman.on("pageerror", lambda e: galat.append(str(e)))
        halaman.on("console", lambda m: m.type == "error" and galat.append(m.text))
        halaman.goto(f"http://127.0.0.1:{self.server.port}/", wait_until="networkidle")
        if ponsel:
            # Di ponsel layar awal adalah pohon berkas; buka bab lewat API
            # supaya uji tidak bergantung pada keadaan tutup/buka folder.
            halaman.evaluate("() => bukaBerkas('chapters/bab-01.md')")
        else:
            halaman.locator('#pohon a[data-path$="bab-01.md"]').first.click()
        halaman.wait_for_function(
            "() => document.querySelector('#tulis').value.includes('Arum')",
            timeout=15000)
        halaman.wait_for_timeout(300)
        self.addCleanup(konteks.close)
        return halaman, galat

    def ukur(self, halaman):
        return halaman.evaluate(UKUR)

    def gagal_dengan_gambar(self, halaman, nama, pesan, syarat):
        """assertTrue; bila gagal, simpan tangkapan layar lalu gagal."""
        if syarat:
            return
        FOLDER_GAGAL.mkdir(exist_ok=True)
        tujuan = FOLDER_GAGAL / f"{nama}.png"
        halaman.screenshot(path=str(tujuan))
        self.fail(f"{pesan} (tangkapan layar: {tujuan})")

    def pilih(self, halaman, teks, mulai=0):
        """Pilih teks di textarea seperti pengguna menyeret seleksi."""
        return halaman.evaluate(
            """([teks, mulai]) => {
              const t = document.querySelector('#tulis');
              const i = t.value.indexOf(teks, mulai);
              if (i < 0) throw new Error('teks tidak ditemukan: ' + teks);
              t.focus();
              t.setSelectionRange(i, i + teks.length);
              return i;
            }""", [teks, mulai])

    def teks_editor(self, halaman):
        return halaman.evaluate("() => document.querySelector('#tulis').value")

    def pasang_fokus(self, halaman, mode):
        """Masuk mode fokus lewat fungsi UI, bukan pintasan keyboard.

        Pintasan hanya memutar kalimat, paragraf, layar, keluar, jadi satu
        mode tertentu tidak bisa dipilih langsung dengan tombol.
        """
        halaman.evaluate("(m) => setFokus(m)", mode)
        halaman.wait_for_timeout(250)

    # ------------------------------------------------------------ desktop
    def test_desktop_fokus_penuh_layar(self):
        halaman, galat = self.buka({"width": 1280, "height": 800})
        for mode in ("kalimat", "paragraf", "layar"):
            self.pasang_fokus(halaman, mode)
            u = self.ukur(halaman)
            nama = f"desktop-fokus-{mode}"
            self.gagal_dengan_gambar(halaman, nama, f"mode {mode} runtuh",
                                     u["fokus"] == mode)
            self.assertEqual(u["header"]["h"], 0, "header tidak tersembunyi di fokus")
            self.assertEqual(u["main"]["h"], 800, "main tidak setinggi layar")
            self.assertEqual(u["editor"]["h"], u["main"]["h"],
                             "kolom editor menyusut dari main")
            self.assertEqual(u["editor"]["y"], 0, "kolom editor tidak mulai di atas")
            self.assertGreaterEqual(u["area"]["h"], 700, "textarea terlalu pendek")
            self.assertEqual(u["area"]["bawah"], 800,
                             "textarea tidak sampai tepi bawah layar")
            self.assertEqual(u["gulirBody"], 0,
                             "badan halaman bergeser, chrome akan tertutup")
        self.assertEqual(galat, [])
        halaman.click("#btn-fokus")
        halaman.wait_for_timeout(250)
        u = self.ukur(halaman)
        self.assertIsNone(u["fokus"])
        self.assertEqual(u["header"]["h"], 63, "header tidak pulih setelah keluar")
        self.assertEqual(u["gulirBody"], 0)

    def test_desktop_gulir_sampai_bawah_tidak_memotong(self):
        halaman, _ = self.buka({"width": 1280, "height": 800})
        self.pasang_fokus(halaman, "layar")
        halaman.evaluate(
            "() => { const t = document.querySelector('#tulis');"
            " t.scrollTop = t.scrollHeight; }")
        halaman.wait_for_timeout(200)
        u = self.ukur(halaman)
        self.assertEqual(u["main"]["h"], 800)
        self.assertEqual(u["editor"]["h"], 800)
        self.assertEqual(u["area"]["bawah"], 800, "baris terakhir terpotong di bawah")
        self.assertEqual(u["gulirBody"], 0)

    def test_desktop_lapis_dan_kursor_sejajar_textarea(self):
        halaman, galat = self.buka({"width": 1280, "height": 800})
        self.pasang_fokus(halaman, "kalimat")
        u = self.ukur(halaman)
        self.assertEqual(u["caretTextarea"], "rgba(0, 0, 0, 0)",
                         "kursor asli textarea masih terlihat")
        self.assertEqual(u["kursorTampil"], "block", "kursor semu tidak dibuat")
        # Lapis menutup kotak textarea persis, selisih maksimal 1 px pembulatan.
        for sisi in ("x", "y", "w", "h"):
            self.assertAlmostEqual(u["lapis"][sisi], u["area"][sisi], delta=1,
                                   msg=f"lapis.{sisi} tidak sejajar textarea")
        # Kursor semu di dalam kotak textarea, bukan melayang di luarnya.
        k = u["kursor"]
        self.assertGreaterEqual(k["y"], u["area"]["y"])
        self.assertLessEqual(k["bawah"], u["area"]["bawah"])
        self.assertGreaterEqual(k["x"], u["area"]["x"] + 16, "kursor di tepi kiri")
        self.assertEqual(galat, [])

    def test_desktop_mengetik_di_mode_kalimat(self):
        halaman, galat = self.buka({"width": 1280, "height": 800})
        self.pasang_fokus(halaman, "kalimat")
        sebelum = self.ukur(halaman)
        halaman.click("#tulis")
        halaman.keyboard.press("Control+End")
        halaman.wait_for_timeout(250)
        halaman.keyboard.type(" Lanjut menulis.")
        halaman.wait_for_timeout(250)
        self.gagal_dengan_gambar(halaman, "desktop-ketik", "mengetik memicu galat JS",
                                 not galat)
        l = halaman.evaluate(CEK_LAPIS)
        self.assertTrue(l["sama"], "isi lapis tidak ikut berubah saat mengetik")
        self.assertEqual(l["jumlahAktif"], 1, "kalimat aktif harus satu")
        self.assertIn("Lanjut menulis.", halaman.evaluate(
            "() => document.querySelector('#tulis').value"))
        # Kursor semu ikut bergerak bersama kalimat aktif, tidak tertinggal.
        sesudah = self.ukur(halaman)
        self.assertEqual(sesudah["kursorTampil"], "block")
        self.assertNotEqual((sesudah["kursor"]["x"], sesudah["kursor"]["y"]),
                            (sebelum["kursor"]["x"], sebelum["kursor"]["y"]),
                            "kursor semu tidak mengikuti ketikan")

    def test_desktop_typewriter_baris_aktif_di_sepertiga_atas(self):
        halaman, galat = self.buka({"width": 1280, "height": 800})
        self.pasang_fokus(halaman, "paragraf")
        halaman.evaluate(
            """() => {
              const t = document.querySelector('#tulis');
              const i = t.value.indexOf('Senja merambat');
              if (i < 0) throw new Error('paragraf uji tidak ditemukan');
              t.focus();
              t.setSelectionRange(i, i);
              gambarFokus();
            }""")
        halaman.wait_for_timeout(250)
        u = self.ukur(halaman)
        self.assertGreater(u["gulirArea"]["atas"], 0, "naskah tidak bergulir")
        sepertiga = u["area"]["y"] + u["area"]["h"] / 3
        self.assertAlmostEqual(u["kursor"]["y"], sepertiga, delta=40,
                               msg="baris aktif tidak di sepertiga atas")
        self.assertEqual(u["gulirLapis"]["atas"], u["gulirArea"]["atas"],
                         "lapis tidak ikut bergulir")
        for sisi in ("x", "y", "w", "h"):
            self.assertAlmostEqual(u["lapis"][sisi], u["area"][sisi], delta=1,
                                   msg=f"lapis.{sisi} lepas dari textarea")

        sebelum = u["gulirArea"]["atas"]
        halaman.keyboard.press("Enter")
        halaman.keyboard.press("Enter")
        halaman.keyboard.type(
            "Paragraf baru yang cukup panjang untuk memastikan baris aktif "
            "tetap di tempatnya.")
        halaman.wait_for_timeout(350)
        sesudah = self.ukur(halaman)
        self.assertGreater(sesudah["gulirArea"]["atas"], sebelum,
                           "naskah tidak bergulir saat baris baru")
        sepertiga = sesudah["area"]["y"] + sesudah["area"]["h"] / 3
        self.assertAlmostEqual(sesudah["kursor"]["y"], sepertiga, delta=40,
                               msg="baris aktif bergeser dari sepertiga atas")
        self.assertEqual(sesudah["gulirLapis"]["atas"],
                         sesudah["gulirArea"]["atas"],
                         "lapis tidak ikut bergulir saat mengetik")
        self.assertEqual(galat, [])

    def test_desktop_gulir_mode_paragraf_sejajar(self):
        halaman, _ = self.buka({"width": 1280, "height": 800})
        self.pasang_fokus(halaman, "paragraf")
        halaman.evaluate("() => { document.querySelector('#tulis').scrollTop = 200; }")
        halaman.wait_for_timeout(250)
        u = self.ukur(halaman)
        self.assertGreater(u["gulirArea"]["atas"], 0, "textarea tidak bergulir")
        # Kotak lapis tetap menutup textarea; yang bergulir isinya. Kalau
        # lapis ikut digeser transform, separuh bawah textarea terbuka dan
        # naskah di sana tidak terlihat karena textarea transparan.
        for sisi in ("x", "y", "w", "h"):
            self.assertAlmostEqual(u["lapis"][sisi], u["area"][sisi], delta=1,
                                   msg=f"lapis.{sisi} lepas dari textarea saat digulir")
        self.assertEqual(u["gulirLapis"]["atas"], u["gulirArea"]["atas"],
                         "isi lapis tidak bergulir bersama naskah")
        self.assertEqual(u["gulirLapis"]["tinggi"], u["gulirArea"]["tinggi"],
                         "lapis memotong isi: baris terakhir hilang")

    def test_desktop_kalimat_gulir_sampai_bawah(self):
        halaman, galat = self.buka({"width": 1280, "height": 800})
        self.pasang_fokus(halaman, "kalimat")
        halaman.evaluate(
            "() => { const t = document.querySelector('#tulis');"
            " t.scrollTop = t.scrollHeight; }")
        halaman.wait_for_timeout(250)
        u = self.ukur(halaman)
        self.assertEqual(galat, [])
        self.assertAlmostEqual(u["lapis"]["bawah"], u["area"]["bawah"], delta=1,
                               msg="bawah lapis tidak menutup textarea")
        self.assertEqual(u["gulirLapis"]["atas"], u["gulirArea"]["atas"],
                         "isi lapis tidak mengikuti gulir ke dasar naskah")
        self.assertEqual(u["gulirLapis"]["tinggi"], u["gulirArea"]["tinggi"],
                         "isi lapis lebih pendek dari naskah")
        # Kursor semu tetap di dalam pandangan saat naskah ada di dasar.
        self.assertEqual(u["kursorTampil"], "block")
        self.assertGreaterEqual(u["kursor"]["y"], u["area"]["y"])
        self.assertLessEqual(u["kursor"]["bawah"], u["area"]["bawah"] + 1)

    # ------------------------------------------------------------ ponsel
    def test_ponsel_fokus_dari_tab_alat(self):
        halaman, galat = self.buka({"width": 390, "height": 844}, ponsel=True)
        # Tab "Alat" menyembunyikan editor; fokus harus memunculkannya lagi.
        halaman.evaluate(
            "() => document.querySelector('#layar-ponsel button[data-layar=panel]').click()")
        halaman.wait_for_timeout(150)
        self.pasang_fokus(halaman, "layar")
        u = self.ukur(halaman)
        self.gagal_dengan_gambar(halaman, "ponsel-fokus", "editor hilang di fokus",
                                 u["editor"]["w"] > 0)
        self.assertEqual(galat, [])
        self.assertEqual(u["header"]["h"], 0, "header masih tampil di fokus ponsel")
        self.assertLessEqual(u["lebarBody"], u["layar"]["w"],
                             "halaman meluber ke samping di ponsel")
        self.assertEqual(u["editor"]["w"], u["layar"]["w"])
        self.assertGreaterEqual(u["area"]["h"], 380, "naskah terlalu pendek di ponsel")
        self.assertEqual(u["area"]["bawah"], u["main"]["bawah"],
                         "naskah tidak sampai dasar kolom")

    def test_ponsel_turun_ke_layar_tanpa_kursor_semu(self):
        halaman, galat = self.buka({"width": 390, "height": 844}, ponsel=True)
        halaman.evaluate("() => setFokus('kalimat')")
        halaman.wait_for_timeout(250)
        u = self.ukur(halaman)
        self.assertEqual(galat, [])
        self.assertEqual(u["fokus"], "layar",
                         "mode kalimat tidak diturunkan ke layar di ponsel")
        self.assertNotEqual(u["caretTextarea"], "rgba(0, 0, 0, 0)",
                            "kursor asli harus tetap tampil di ponsel")
        self.assertEqual(u["kursorTampil"], "tidak ada",
                         "kursor semu tidak boleh dibuat di ponsel")
        halaman.tap("#tulis")
        halaman.keyboard.type("X")
        halaman.wait_for_timeout(200)
        self.assertTrue(halaman.evaluate(
            "() => document.querySelector('#tulis').value.includes('X')"))
        self.assertEqual(galat, [])

    def test_ponsel_pulih_setelah_keluar_fokus(self):
        halaman, _ = self.buka({"width": 390, "height": 844}, ponsel=True)
        self.pasang_fokus(halaman, "layar")
        halaman.evaluate("() => setFokus(null)")
        halaman.wait_for_timeout(250)
        u = self.ukur(halaman)
        self.assertIsNone(u["fokus"])
        self.assertEqual(u["header"]["h"], 103, "header ponsel tidak pulih")
        bar = halaman.evaluate(
            "() => getComputedStyle(document.querySelector('#layar-ponsel')).display")
        self.assertEqual(bar, "flex", "bar navigasi ponsel tidak pulih")
        self.assertLessEqual(u["lebarBody"], u["layar"]["w"])

    def test_ponsel_dialog_cadangan_muat_di_layar(self):
        halaman, galat = self.buka({"width": 390, "height": 844}, ponsel=True)
        halaman.evaluate(
            "() => { const t = document.querySelector('#tulis');"
            " t.value += '\\n\\nParagraf versi ponsel.'; }")
        halaman.evaluate("() => simpan()")
        halaman.wait_for_timeout(250)

        halaman.evaluate("() => bukaRiwayat()")
        halaman.wait_for_selector("#dialog-riwayat[open]")
        halaman.wait_for_selector("#daftar-riwayat li:not(.kosong)")
        kotak = halaman.evaluate(
            "() => { const r = document.querySelector('#dialog-riwayat')"
            ".getBoundingClientRect();"
            " return {kiri: r.left, kanan: r.right, bawah: r.bottom,"
            " lebar: innerWidth, tinggi: innerHeight}; }")
        self.assertGreaterEqual(kotak["kiri"], 0, "dialog keluar layar di kiri")
        self.assertLessEqual(kotak["kanan"], kotak["lebar"], "dialog keluar layar di kanan")
        self.assertLessEqual(kotak["bawah"], kotak["tinggi"], "dialog lebih tinggi dari layar")

        tinggi_tutup = halaman.evaluate(
            "() => document.querySelector('#btn-tutup-riwayat')"
            ".getBoundingClientRect().height")
        self.assertGreaterEqual(tinggi_tutup, 44, "tombol tutup kurang dari 44 px untuk jari")

        # Baris versi tetap bisa diketuk, dan Batal mengembalikan daftar.
        halaman.tap("#daftar-riwayat li button")
        halaman.wait_for_selector("#daftar-riwayat li.konfirmasi")
        halaman.tap("#daftar-riwayat li.konfirmasi .aksi button:last-child")
        halaman.wait_for_selector("#daftar-riwayat li:not(.konfirmasi):not(.kosong)")
        self.assertEqual(galat, [])

    # ------------------------------------------------------------ toolbar
    def test_toolbar_tebal_membungkus_seleksi_dan_undo(self):
        halaman, galat = self.buka({"width": 1280, "height": 800})
        awal = self.teks_editor(halaman)
        self.pilih(halaman, "Pagi itu hujan")
        halaman.click('[data-format="tebal"]')
        self.assertIn("**Pagi itu hujan**", self.teks_editor(halaman))
        halaman.keyboard.press("Control+z")
        halaman.wait_for_timeout(120)
        self.assertEqual(self.teks_editor(halaman), awal,
                         "undo tidak mengembalikan satu langkah")
        self.assertEqual(galat, [])

    def test_toolbar_miring_di_dalam_kata_dan_kosong(self):
        halaman, galat = self.buka({"width": 1280, "height": 800})
        self.pilih(halaman, "hujan")
        halaman.click('[data-format="miring"]')
        self.assertIn("*hujan*", self.teks_editor(halaman))

        # Seleksi kosong: tombol menyisipkan contoh dan memilihnya.
        halaman.evaluate(
            "() => { const t = document.querySelector('#tulis');"
            " t.focus(); t.setSelectionRange(0, 0); }")
        halaman.click('[data-format="miring"]')
        nilai = self.teks_editor(halaman)
        self.assertTrue(nilai.startswith("*teks miring*"), nilai[:40])
        self.assertEqual(halaman.evaluate(
            "() => { const t = document.querySelector('#tulis');"
            " return t.value.slice(t.selectionStart, t.selectionEnd); }"),
            "teks miring", "contoh tidak langsung terpilih")
        self.assertEqual(galat, [])

    def test_toolbar_kutip_dan_adegan(self):
        halaman, galat = self.buka({"width": 1280, "height": 800})
        self.pilih(halaman, "Pagi itu hujan turun tipis.")
        halaman.click('[data-format="kutip"]')
        self.assertIn("> Pagi itu hujan turun tipis.", self.teks_editor(halaman))

        halaman.evaluate(
            "() => { const t = document.querySelector('#tulis');"
            " t.focus(); t.setSelectionRange(0, 0); }")
        halaman.click('[data-format="adegan"]')
        self.assertTrue(self.teks_editor(halaman).startswith("⁂\n\n"),
                        "pemisah adegan tidak diberi jarak")
        self.assertEqual(galat, [])

    def test_toolbar_tautan_membungkus_seleksi(self):
        halaman, galat = self.buka({"width": 1280, "height": 800})
        self.pilih(halaman, "hujan")
        halaman.click('[data-format="tautan"]')
        self.assertIn("[hujan](https://)", self.teks_editor(halaman))
        self.assertEqual(halaman.evaluate(
            "() => { const t = document.querySelector('#tulis');"
            " return t.value.slice(t.selectionStart, t.selectionEnd); }"),
            "https://", "alamat tautan tidak terpilih untuk diganti")
        self.assertEqual(galat, [])

    def test_hitungan_kata_cocok_dengan_metrik_cli(self):
        halaman, galat = self.buka({"width": 1280, "height": 800})
        isi = (self.proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8")
        harapan = len(isi.split())
        self.assertEqual(halaman.evaluate(
            "() => hitungKata(document.querySelector('#tulis').value)"), harapan)
        status = halaman.locator("#status-kata").inner_text()
        self.assertIn(f"{harapan:,}".replace(",", ".") + " / 1.500 kata", status)
        # Setelah mengetik, angka bergerak tanpa memuat ulang berkas.
        # Kursor diletakkan eksplisit di ujung teks: klik di tengah textarea
        # mendarat di posisi yang bergantung tata letak piksel, kadang tepat
        # setelah spasi sehingga " Tambahan." menempel ke kata berikutnya dan
        # jumlah kata tidak bertambah. Uji ini mengukur penghitung hidup,
        # bukan geometri klik.
        halaman.evaluate(
            "() => { const t = document.querySelector('#tulis');"
            " t.focus();"
            " t.setSelectionRange(t.value.length, t.value.length); }")
        halaman.keyboard.type(" Tambahan.")
        halaman.wait_for_function(
            "() => document.querySelector('#status-kata').textContent"
            ".startsWith('" + f"{harapan + 1:,}".replace(",", ".") + "')",
            timeout=5000)
        self.assertEqual(galat, [])

    # ------------------------------------------------------------ ponsel 2.7
    def test_ponsel_toolbar_44_px_tanpa_gulir_horizontal(self):
        halaman, galat = self.buka({"width": 390, "height": 844}, ponsel=True)
        kotak = halaman.evaluate(
            """() => {
              const alat = document.querySelector('.baris-alat');
              return {
                tombol: [...document.querySelectorAll('[data-format]')].map((b) => {
                  const x = b.getBoundingClientRect();
                  return {w: Math.round(x.width), h: Math.round(x.height)};
                }),
                alat: {lebar: alat.clientWidth, isi: alat.scrollWidth},
                body: {lebar: document.scrollingElement.scrollWidth, layar: innerWidth},
                kata: getComputedStyle(document.querySelector('#status-kata-ponsel')).display,
                kataAtas: getComputedStyle(document.querySelector('#status-kata')).display,
              };
            }""")
        for tombol in kotak["tombol"]:
            self.assertGreaterEqual(tombol["h"], 44, f"tombol kurang tinggi: {tombol}")
            self.assertGreaterEqual(tombol["w"], 44, f"tombol kurang lebar: {tombol}")
        self.assertLessEqual(kotak["alat"]["isi"], kotak["alat"]["lebar"] + 1,
                             "toolbar terpotong di ponsel")
        self.assertLessEqual(kotak["body"]["lebar"], kotak["body"]["layar"],
                             "halaman meluber ke samping")
        self.assertNotEqual(kotak["kata"], "none", "hitungan kata bawah tidak tampil")
        self.assertEqual(kotak["kataAtas"], "none",
                         "hitungan kata ganda di toolbar ponsel")
        self.assertEqual(galat, [])

    def test_ponsel_menulis_dengan_toolbar_lalu_simpan(self):
        halaman, galat = self.buka({"width": 390, "height": 844}, ponsel=True)
        halaman.tap("#tulis")
        halaman.keyboard.type(" Baris baru dari ponsel.")
        self.pilih(halaman, "ponsel")
        halaman.tap('[data-format="tebal"]')
        self.assertIn("**ponsel**", self.teks_editor(halaman))
        self.assertEqual(halaman.evaluate("() => document.activeElement.id"), "tulis",
                         "fokus editor hilang setelah menekan toolbar")

        harapan = halaman.evaluate(
            "() => hitungKata(document.querySelector('#tulis').value)")
        halaman.wait_for_function(
            "() => document.querySelector('#status-kata-ponsel').textContent"
            ".startsWith('" + f"{harapan:,}".replace(",", ".") + "')",
            timeout=5000)
        halaman.tap("#btn-simpan")
        halaman.wait_for_function("() => state.dirty === false", timeout=15000)
        isi = (self.proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8")
        self.assertIn("**ponsel**", isi, "hasil toolbar tidak tersimpan")
        self.assertEqual(galat, [])

    # ------------------------------------------------------------ batas 2.5
    def test_peringatan_bab_panjang_muncul_dan_hilang(self):
        halaman, galat = self.buka({"width": 1280, "height": 800})
        halaman.evaluate("() => aturKata(60001)")
        halaman.wait_for_timeout(80)
        self.assertFalse(halaman.evaluate(
            "() => document.querySelector('#peringatan-panjang').hidden"))
        teks = halaman.locator("#peringatan-panjang").inner_text()
        self.assertIn("60.001", teks)
        self.assertIn("memecahnya", teks)

        halaman.evaluate("() => aturKata(60000)")
        halaman.wait_for_timeout(80)
        self.assertTrue(halaman.evaluate(
            "() => document.querySelector('#peringatan-panjang').hidden"),
            "peringatan harus hilang tepat di ambang")
        self.assertEqual(galat, [])

    # ------------------------------------------------------------ bagian 2.6
    def test_berkas_panjang_disunting_per_bagian(self):
        halaman, galat = self.buka({"width": 1280, "height": 800})
        asli = self.teks_editor(halaman)
        halaman.evaluate("() => { state.segmentWordThreshold = 100; state.partWordLimit = 60; }")
        halaman.evaluate("() => bukaBerkas('chapters/bab-01.md')")
        halaman.wait_for_function(
            "() => state.segments && state.segments.parts.length > 1",
            timeout=15000)
        jumlah = halaman.evaluate("() => state.segments.parts.length")
        self.assertGreater(jumlah, 1)
        self.assertFalse(halaman.evaluate(
            "() => document.querySelector('#bagian').hidden"))
        self.assertEqual(halaman.locator("#bagian-status").inner_text(),
                         f"Bagian 1 / {jumlah}")
        self.assertEqual(halaman.locator("#bagian-pilih option").count(), jumlah)
        # Bagian aktif lebih pendek dari berkas, tetapi simpan tetap utuh.
        self.assertNotEqual(self.teks_editor(halaman), asli)
        self.assertEqual(halaman.evaluate("() => fileContent()"), asli)
        self.assertEqual(halaman.evaluate("() => totalWords()"),
                         halaman.evaluate("(t) => hitungKata(t)", asli))

        halaman.select_option("#bagian-pilih", "1")
        halaman.wait_for_function("() => state.segments.active === 1", timeout=5000)
        self.assertEqual(halaman.locator("#bagian-status").inner_text(),
                         f"Bagian 2 / {jumlah}")
        self.assertEqual(halaman.evaluate("() => fileContent()"), asli,
                         "pindah bagian mengubah isi berkas")

        harapan = halaman.evaluate(
            """() => {
              const s = state.segments;
              const b = s.parts.slice();
              b[1] = 'Catatan bagian dua. ' + b[1];
              let hasil = b[0];
              for (let i = 0; i < s.separators.length; i++) hasil += s.separators[i] + b[i + 1];
              return hasil;
            }""")
        halaman.click("#tulis")
        halaman.keyboard.press("Control+Home")
        halaman.keyboard.type("Catatan bagian dua. ")
        self.assertTrue(halaman.evaluate("() => state.dirty"))
        halaman.evaluate("() => simpan()")
        halaman.wait_for_function("() => state.dirty === false", timeout=15000)
        isi = (self.proyek / "chapters" / "bab-01.md").read_text(encoding="utf-8")
        self.assertEqual(isi, harapan, "simpan tidak mengembalikan berkas utuh")
        self.assertEqual(halaman.evaluate("() => totalWords()"),
                         halaman.evaluate("(t) => hitungKata(t)", harapan))
        self.assertFalse(halaman.evaluate(
            "() => document.querySelector('#bagian').hidden"))
        self.assertEqual(galat, [])

    def test_ponsel_bagian_44_px_tanpa_gulir(self):
        halaman, galat = self.buka({"width": 390, "height": 844}, ponsel=True)
        halaman.evaluate(
            "() => { state.segmentWordThreshold = 100; state.partWordLimit = 60; }")
        halaman.evaluate("() => bukaBerkas('chapters/bab-01.md')")
        halaman.wait_for_function(
            "() => state.segments && state.segments.parts.length > 1",
            timeout=15000)
        halaman.evaluate("() => setLayar('tulis')")
        halaman.wait_for_function(
            "() => !document.querySelector('#bagian').hidden", timeout=5000)
        kotak = halaman.evaluate(
            """() => {
              const ukur = (sel) => {
                const b = document.querySelector(sel).getBoundingClientRect();
                return {w: Math.round(b.width), h: Math.round(b.height)};
              };
              return {
                sebelum: ukur('#btn-bagian-sebelum'),
                sesudah: ukur('#btn-bagian-sesudah'),
                pilih: ukur('#bagian-pilih'),
                body: {lebar: document.scrollingElement.scrollWidth,
                       layar: innerWidth},
              };
            }""")
        for nama in ("sebelum", "sesudah", "pilih"):
            self.assertGreaterEqual(kotak[nama]["h"], 44,
                                    f"{nama} kurang tinggi: {kotak[nama]}")
        self.assertLessEqual(kotak["body"]["lebar"], kotak["body"]["layar"],
                             "halaman meluber ke samping")
        self.assertEqual(galat, [])

    # ------------------------------------------------------------ bibel 2.3
    def test_panel_bibel_membuka_kartu_tanpa_ganti_berkas(self):
        halaman, galat = self.buka({"width": 1280, "height": 800})
        asal = halaman.evaluate("() => state.path")
        isi_awal = self.teks_editor(halaman)
        halaman.locator("#tab-bibel").click()
        halaman.wait_for_selector(".kartu-bibel")
        grup = halaman.locator(".grup-bibel").all_text_contents()
        self.assertEqual(grup, ["Tokoh", "Tempat", "Istilah"])

        kartu = halaman.locator(".kartu-bibel").filter(has_text="Arum").first
        kartu.click()
        halaman.wait_for_function(
            "() => document.querySelector('#bibel-isi').textContent"
            ".includes('penjual ayam')", timeout=10000)
        self.assertEqual(halaman.evaluate("() => state.path"), asal,
                         "membuka kartu bibel memindahkan berkas")
        self.assertEqual(self.teks_editor(halaman), isi_awal,
                         "isi editor berubah setelah membuka kartu bibel")
        self.assertTrue(kartu.evaluate("(b) => b.classList.contains('aktif')"))
        self.assertFalse(halaman.evaluate(
            "() => document.querySelector('#bibel-kartu').hidden"))

        # Saringan menyusutkan daftar tanpa memuat ulang server.
        halaman.fill("#bibel-saring", "pasar")
        halaman.wait_for_timeout(120)
        self.assertEqual(halaman.locator(".kartu-bibel").count(), 1)
        self.assertIn("Pasar Sari",
                      halaman.locator(".kartu-bibel").first.inner_text())
        halaman.fill("#bibel-saring", "")

        # "Buka berkas" tetap jalan, tetapi hanya lewat tombol eksplisit.
        halaman.locator("#btn-bibel-buka").click()
        halaman.wait_for_function(
            "() => state.path === 'bible/characters/arum.md'", timeout=15000)
        self.assertIn("penjual ayam", self.teks_editor(halaman))
        self.assertEqual(galat, [])

    def test_ponsel_panel_bibel_44_px_tanpa_gulir(self):
        halaman, galat = self.buka({"width": 390, "height": 844}, ponsel=True)
        halaman.evaluate("() => setLayar('panel')")
        halaman.locator("#tab-bibel").tap()
        halaman.wait_for_selector(".kartu-bibel")
        halaman.locator(".kartu-bibel").first.tap()
        halaman.wait_for_function(
            "() => document.querySelector('#bibel-isi').textContent"
            ".length > 0", timeout=10000)
        kotak = halaman.evaluate(
            """() => {
              const ukur = (sel) => [...document.querySelectorAll(sel)]
                .map((b) => b.getBoundingClientRect())
                .filter((x) => x.width > 0 && x.height > 0)
                .map((x) => ({w: Math.round(x.width), h: Math.round(x.height)}));
              return {
                kartu: ukur('.kartu-bibel'),
                kecil: ukur('.bibel .kecil'),
                saring: ukur('#bibel-saring'),
                body: {lebar: document.scrollingElement.scrollWidth, layar: innerWidth},
              };
            }""")
        for nama in ("kartu", "kecil", "saring"):
            self.assertTrue(kotak[nama], f"tidak ada {nama} yang terukur")
            for b in kotak[nama]:
                self.assertGreaterEqual(b["h"], 44, f"{nama} kurang tinggi: {b}")
        self.assertLessEqual(kotak["body"]["lebar"], kotak["body"]["layar"],
                             "halaman meluber ke samping")
        self.assertEqual(galat, [])

    # ------------------------------------------------------------ pratinjau
    def buka_pratinjau(self, viewport, ponsel=False):
        """Buka bab bermarkdown lengkap, lalu masuk mode pratinjau."""
        halaman, galat = self.buka(viewport, ponsel=ponsel)
        halaman.evaluate("() => bukaBerkas('chapters/bab-02.md')")
        halaman.wait_for_function(
            "() => state.path === 'chapters/bab-02.md'", timeout=15000)
        halaman.evaluate("() => muatPratinjau()")
        halaman.wait_for_function(
            "() => !document.querySelector('#pratinjau').hidden", timeout=15000)
        halaman.wait_for_timeout(150)
        return halaman, galat

    def ukur_pratinjau(self, halaman):
        return halaman.evaluate(UKUR_PRATINJAU)

    @unittest.skipUnless(shutil.which("pandoc"), "pandoc belum terpasang")
    def test_pratinjau_judul_ikut_ukuran_naskah(self):
        """Judul pratinjau tidak boleh dipaku: h2 21 px lebih kecil daripada
        naskah 24 px, padahal pengguna boleh menyetel sampai 26 px."""
        halaman, galat = self.buka_pratinjau({"width": 1280, "height": 800})
        for ukuran in (15, 18, 24, 26):
            halaman.evaluate("(n) => terapkanUkuran(n)", ukuran)
            halaman.wait_for_timeout(120)
            u = self.ukur_pratinjau(halaman)
            self.assertAlmostEqual(u["badan"], ukuran, delta=0.6,
                                   msg=f"badan tidak ikut ukuran {ukuran}")
            self.assertGreater(u["h2"], u["badan"],
                               f"subbab tidak lebih besar dari naskah {ukuran} px")
            self.assertGreater(u["h1"], u["h2"], "judul tidak lebih besar dari subbab")
            self.assertGreaterEqual(u["h3"], u["badan"],
                                    "subbab ketiga lebih kecil dari naskah")
        self.assertEqual(galat, [])

    @unittest.skipUnless(shutil.which("pandoc"), "pandoc belum terpasang")
    def test_pratinjau_tidak_meluber_di_ponsel(self):
        """Tabel dan blok kode lebar harus menggulir sendiri, bukan melebarkan
        halaman. Batasnya kertas, bukan layar."""
        for viewport, ponsel, nama in (
                ({"width": 1280, "height": 800}, False, "desktop"),
                ({"width": 390, "height": 844}, True, "ponsel")):
            halaman, galat = self.buka_pratinjau(viewport, ponsel=ponsel)
            for ukuran in (18, 26):
                halaman.evaluate("(n) => terapkanUkuran(n)", ukuran)
                halaman.wait_for_timeout(150)
                u = self.ukur_pratinjau(halaman)
                pesan = f"{nama} {ukuran} px"
                self.assertLessEqual(u["gulir"], u["lebar"] + 1,
                                     f"isi pratinjau meluber: {pesan}")
                lebar, lebar_layar = halaman.evaluate(
                    "() => [document.scrollingElement.scrollWidth, innerWidth]")
                self.assertLessEqual(lebar, lebar_layar,
                                     f"halaman melebar ke samping: {pesan}")
            self.assertEqual(galat, [])

    @unittest.skipUnless(shutil.which("pandoc"), "pandoc belum terpasang")
    def test_pratinjau_tautan_tidak_meninggalkan_editor(self):
        """Tautan hasil pandoc tidak boleh membuang editor tanpa peringatan."""
        halaman, galat = self.buka_pratinjau({"width": 1280, "height": 800})
        halaman.context.route(
            "https://contoh.id/**",
            lambda rute: rute.fulfill(status=200, content_type="text/html",
                                      body="<p>luar</p>"))
        alamat = halaman.url
        with halaman.expect_popup() as informasi:
            halaman.locator("#pratinjau a[href^='https://contoh.id']").first.click()
        tab = informasi.value
        tab.wait_for_load_state()
        self.assertIn("contoh.id", tab.url, "tautan tidak terbuka di tab baru")
        self.assertEqual(halaman.url, alamat, "halaman editor ikut berpindah")
        self.assertTrue(halaman.evaluate(
            "() => !document.querySelector('#pratinjau').hidden"),
            "pratinjau hilang setelah tautan diklik")
        self.assertEqual(galat, [])

    def test_cadangkan_versi_dialog_dan_tema_di_palet(self):
        """Riwayat pindah ke menu ⋯: lima tab, dialog versi, tema di palet."""
        halaman, galat = self.buka({"width": 1280, "height": 800})
        self.assertEqual(halaman.locator(".tab button").count(), 5,
                         "panel harus tinggal lima tab")
        self.assertEqual(halaman.locator("#tab-riwayat").count(), 0)
        teks_menu = halaman.locator("#menu-lain .lain-isi button").all_text_contents()
        self.assertIn("Cadangkan versi", " ".join(teks_menu))
        self.assertEqual([t for t in teks_menu if "Tema" in t], [],
                         "tema tidak boleh ada di menu header")

        # Satu simpanan menyisakan versi lama di .novel-history.
        halaman.evaluate(
            "() => { const t = document.querySelector('#tulis');"
            " t.value += '\\n\\nBaris baru untuk versi.'; }")
        halaman.evaluate("() => simpan()")
        halaman.wait_for_timeout(250)

        halaman.locator("#menu-lain summary").click()
        halaman.locator("#btn-cadangan").click()
        halaman.wait_for_selector("#dialog-riwayat[open]")
        halaman.wait_for_selector("#daftar-riwayat li:not(.kosong)")
        self.assertIn("bab-01.md", halaman.locator("#riwayat-status").inner_text())
        self.assertGreaterEqual(halaman.locator("#daftar-riwayat li").count(), 1)

        # Dialog ikut tema: warna latar dan tinta berubah bersamaan.
        halaman.evaluate("() => terapkanTema('gelap')")
        halaman.wait_for_timeout(120)
        warna = halaman.evaluate(
            "() => { const s = getComputedStyle(document.querySelector('#dialog-riwayat'));"
            " return [s.backgroundColor, s.color]; }")
        self.assertEqual(warna[0], "rgb(35, 33, 32)", "dialog tidak ikut tema gelap")
        self.assertNotEqual(warna[1], warna[0], "tinta dialog menyatu dengan latar")
        halaman.evaluate("() => terapkanTema('auto')")
        halaman.wait_for_timeout(120)

        # Konfirmasi pulihkan inline di baris, bukan modal bertumpuk.
        halaman.locator("#daftar-riwayat li button").first.click()
        halaman.wait_for_selector("#daftar-riwayat li.konfirmasi")
        self.assertIn("dicadangkan",
                      halaman.locator("#daftar-riwayat li.konfirmasi").inner_text())

        # "Pulihkan" benar-benar mengembalikan isi berkas.
        halaman.locator("#daftar-riwayat li.konfirmasi button").first.click()
        halaman.wait_for_function(
            "() => document.querySelector('#toast').textContent"
            ".startsWith('dipulihkan')", timeout=20000)
        halaman.wait_for_function(
            "() => !document.querySelector('#tulis').value"
            ".includes('Baris baru untuk versi')", timeout=10000)

        halaman.locator("#btn-tutup-riwayat").click()
        halaman.wait_for_timeout(150)
        self.assertFalse(halaman.evaluate(
            "() => document.querySelector('#dialog-riwayat').open"))

        # "Cadangkan sekarang" menjalankan snapshot proyek.
        halaman.locator("#menu-lain summary").click()
        halaman.locator("#btn-cadangan").click()
        halaman.wait_for_selector("#dialog-riwayat[open]")
        halaman.locator("#btn-cadang-sekarang").click()
        halaman.wait_for_function(
            "() => /cadangan|gagal/.test(document.querySelector('#toast').textContent)",
            timeout=30000)
        self.assertNotIn("gagal", halaman.locator("#toast").inner_text())
        halaman.keyboard.press("Escape")
        halaman.wait_for_timeout(150)

        halaman.keyboard.press("Control+k")
        halaman.fill("#palette-input", "Tema")
        label = halaman.locator("#palette-daftar li").all_text_contents()
        self.assertEqual(len([t for t in label if "Tema" in t]), 3,
                         "tema harus tetap bisa dipilih dari palet")
        self.assertEqual(galat, [])


if __name__ == "__main__":
    unittest.main()
