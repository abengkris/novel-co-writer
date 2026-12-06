#!/usr/bin/env python3
"""Penulis draf bab lewat LLM OpenAI-compatible — satu panggilan per bab.

Modul ini opsional. Tanpa API key, seluruh fitur lain tetap berjalan. Draf selalu
ditulis ke ``drafts/bab-NN.md``, tidak pernah langsung ke ``chapters/``; promosi
dilakukan manusia (CLI: salin manual, Web UI: tombol Promote).

Konfigurasi (urutan prioritas, pertama menang):
1. variabel lingkungan ``LLM_API_KEY``, ``LLM_BASE_URL``, ``LLM_MODEL``
2. ``~/.config/novel-co-writer/env`` (konfigurasi pengguna)
3. ``.env`` di folder proyek (hanya CLI / ``sertakan_proyek=True``)
4. default aplikasi

Nilai kosong dianggap "tidak disetel" dan dilanjutkan ke sumber berikutnya.
Web UI memakai ``konfigurasi(..., sertakan_proyek=False)`` sehingga hanya
kredensial server (env proses + pengguna + default), tidak pernah ``.env`` proyek.

Contoh:
    novel write 13
    novel write 13 --maks-kata 900 --model gpt-4.1-mini
    novel write 13 --dry-run          # hanya hitung prompt, tanpa memanggil API
"""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

import publishing

BASE_BAWAAN = "https://api.openai.com/v1"
MODEL_BAWAAN = "gpt-4.1-mini"
MAKS_KATA_BAWAAN = 1200
TIMEOUT_BAWAAN = 180


# ---------------------------------------------------------------- konfigurasi

def config_dir():
    """Folder konfigurasi server; bisa dialihkan lewat NOVEL_CONFIG_DIR (tes)."""
    env = os.environ.get("NOVEL_CONFIG_DIR")
    return Path(env) if env else Path.home() / ".config" / "novel-co-writer"


def _dari_berkas(path):
    """Ambil pasangan KEY=VALUE dari berkas gaya .env."""
    nilai = {}
    try:
        for baris in Path(path).read_text(encoding="utf-8").splitlines():
            baris = baris.strip()
            if baris.startswith("export "):
                baris = baris[7:].strip()
            if not baris or baris.startswith("#") or "=" not in baris:
                continue
            k, v = baris.split("=", 1)
            nilai[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        return {}
    return nilai


def _timeout_valid(mentah, bawaan):
    """LLM_TIMEOUT harus bilangan bulat positif; selain itu pakai default."""
    try:
        nilai = int(str(mentah).strip())
    except (TypeError, ValueError):
        return bawaan
    return nilai if nilai > 0 else bawaan


def konfigurasi(akar=None, *, sertakan_proyek=True):
    """Gabungkan sumber konfigurasi, prioritas pertama menang.

    Urutan: env proses > konfigurasi pengguna > konfigurasi proyek > default.
    ``sertakan_proyek=False`` (dipakai Web UI) melewatkan ``<akar>/.env`` sehingga
    hanya kredensial server yang dipakai. ``./.env`` (working directory) sengaja
    TIDAK dibaca. Nilai kosong dianggap tidak disetel dan dilanjutkan ke sumber
    berikutnya. Kunci tidak pernah dicetak.
    """
    sumber = []  # tiap item: {nama: nilai} — diurut prioritas tinggi -> rendah
    sumber.append(_dari_berkas(config_dir() / "env"))          # pengguna (lebih tinggi)
    if akar and sertakan_proyek:
        sumber.append(_dari_berkas(Path(akar) / ".env"))       # proyek (lebih rendah)

    def ambil(nama, bawaan=""):
        dari_env = os.environ.get(nama)
        if dari_env not in (None, ""):
            return dari_env
        for berkas in sumber:
            nilai = berkas.get(nama)
            if nilai not in (None, ""):
                return nilai
        return bawaan

    return {
        "key": ambil("LLM_API_KEY"),
        "base": ambil("LLM_BASE_URL", BASE_BAWAAN).rstrip("/"),
        "model": ambil("LLM_MODEL", MODEL_BAWAAN),
        "timeout": _timeout_valid(ambil("LLM_TIMEOUT", ""), TIMEOUT_BAWAAN),
    }


def _wajib_key(konf):
    if not konf["key"]:
        sys.exit(
            "LLM_API_KEY belum diisi.\n"
            "Isi salah satu (prioritas: env > pengguna > proyek):\n"
            "  variabel lingkungan LLM_API_KEY\n"
            "  ~/.config/novel-co-writer/env\n"
            "  .env di folder proyek\n"
            "Web UI punya panel Pengaturan untuk menyimpan kredensial server."
        )


def _sensor(teks, konf):
    """Ganti kemunculan API key asli di teks (mis. body galat provider)."""
    kunci = (konf or {}).get("key") or ""
    if kunci and len(kunci) >= 4:
        teks = str(teks).replace(kunci, "***")
    return teks


# ---------------------------------------------------------------- HTTP

UA = "novel-co-writer (+https://github.com/abengkris/novel-co-writer)"

SARAN_HTTP = {
    400: "permintaan ditolak; periksa nama model",
    401: "kunci tidak diterima; periksa API key",
    403: ("ditolak penyedia. Kemungkinan kunci tidak punya izin untuk model itu, "
          "base URL di balik WAF yang memblokir klien non-browser, atau endpoint salah"),
    404: "tidak ditemukan; base URL biasanya berakhir /v1",
    429: "kuota atau rate limit; tunggu lalu coba lagi",
    502: ("gerbang penyedia gagal meneruskan permintaan, biasanya karena jawaban "
          "terlalu panjang. Coba lagi, lalu turunkan --target / --maks-token"),
    503: "layanan penyedia sedang tidak tersedia; coba lagi nanti",
    504: ("penyedia kehabisan waktu menunggu jawaban. Turunkan --target / "
          "--maks-token, atau pakai model yang lebih cepat"),
}


def _permintaan(url, konf, data=None):
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else None)
    req.add_header("Authorization", f"Bearer {konf['key']}")
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", UA)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    return req


def _pesan_http(e, url, saran=True, konf=None):
    """Pesan galat HTTP: status, isi balasan, dan langkah periksa.

    Bila ``konf`` diberikan, API key diredaksi dari seluruh teks (body provider
    bisa menggemakan key). Info diagnostik non-sensitif (status/reason/saran)
    dipertahankan.
    """
    try:
        potongan = e.read().decode("utf-8", errors="replace").strip()[:300]
    except (OSError, ValueError):
        potongan = ""
    finally:
        try:
            e.close()
        except OSError:
            pass
    pesan = f"HTTP {e.code} {e.reason} dari {url}"
    if potongan:
        pesan += f" — {potongan}"
    petunjuk = SARAN_HTTP.get(e.code) if saran else None
    hasil = pesan + (f" | {petunjuk}" if petunjuk else "")
    return _sensor(hasil, konf) if konf is not None else hasil


def _pesan_url(e, url, konf=None):
    """Pesan galat koneksi (URLError); redaksi key bila ``konf`` diberikan."""
    pesan = f"Tidak bisa menghubungi {url}: {e.reason}"
    return _sensor(pesan, konf) if konf is not None else pesan


def _uji_chat(konf):
    """Panggilan chat minimal untuk memastikan kunci dan base URL benar."""
    url = konf["base"] + "/chat/completions"
    badan = json.dumps({"model": konf["model"], "max_tokens": 1,
                        "messages": [{"role": "user", "content": "ping"}]}).encode("utf-8")
    try:
        with urllib.request.urlopen(_permintaan(url, konf, badan), timeout=30) as r:
            r.read(2048)
    except urllib.error.HTTPError as e:
        raise RuntimeError(_pesan_http(e, url, saran=False, konf=konf)) from e
    except urllib.error.URLError as e:
        raise RuntimeError(_pesan_url(e, url, konf=konf)) from e
    return True


def _angka(n):
    """Format jumlah token secara ringkas: 3300 -> '3300', 12000 -> '12000'."""
    return f"{n:,}".replace(",", ".") if isinstance(n, int) else str(n or "")


def _pesan_tanpa_isi(data, pesan, konf):
    """Galat yang bisa ditindaklanjuti saat penyedia mengirim `content` kosong.

    Model penalaran (mis. deepseek-v4.1-flash) menghabiskan seluruh anggaran
    `max_tokens` untuk `reasoning_content`; jawaban datang dengan
    `finish_reason: "length"` dan `content: null`. Tanpa penanganan ini,
    None mengalir ke `_bersihkan()` dan pengguna hanya melihat AttributeError.
    """
    try:
        pilihan = data["choices"][0]
        alasan = pilihan.get("finish_reason") or "tidak disebutkan"
    except (KeyError, IndexError, TypeError):
        alasan = "tidak disebutkan"
    pakai = data.get("usage") or {}
    detail = pakai.get("completion_tokens_details") or {}
    pikir = detail.get("reasoning_tokens", pakai.get("reasoning_tokens"))
    penalaran = pesan.get("reasoning_content") if isinstance(pesan, dict) else None

    baris = [f"LLM tidak mengembalikan naskah (finish_reason: {alasan})."]
    if penalaran:
        baris.append(
            f"Model {konf['model']} menaruh jawabannya di penalaran: "
            f"reasoning_content {len(penalaran)} karakter"
            + (f", {_angka(pikir)} token penalaran dari "
               f"{_angka(pakai.get('completion_tokens'))} token yang dipakai."
               if pikir else ".")
        )
        baris.append(
            "Isi content null karena anggaran token habis saat model berpikir."
            if alasan == "length"
            else "Isi content null walau model sudah berhenti."
        )
        baris.append(
            "Langkah: naikkan anggaran (--maks-token, mis. 8000), turunkan --target, "
            "atau pakai model tanpa penalaran lewat --model. Beberapa penyedia "
            "menolak anggaran besar dengan galat 502."
        )
    else:
        baris.append(
            "Balasan kosong. Coba lagi; bila tetap kosong, ganti model dengan --model "
            "atau naikkan --maks-token."
        )
    return "\n".join(baris)


class TanpaNaskah(Exception):
    """Penyedia membalas tanpa isi naskah: `content` null atau kosong."""


def panggil(chat, konf, timeout=None):
    """POST /chat/completions dan kembalikan isi pesan asisten."""
    url = konf["base"] + "/chat/completions"
    badan = json.dumps(chat).encode("utf-8")
    try:
        with urllib.request.urlopen(_permintaan(url, konf, badan),
                                    timeout=timeout or konf["timeout"]) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        sys.exit(f"LLM menolak permintaan. {_pesan_http(e, url, konf=konf)}")
    except urllib.error.URLError as e:
        sys.exit(_pesan_url(e, konf["base"], konf=konf))
    try:
        pesan = data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        sys.exit("Balasan LLM tidak berisi choices[0].message.content.")
    isi = pesan.get("content") if isinstance(pesan, dict) else None
    if isinstance(isi, str) and isi.strip():
        return isi
    raise TanpaNaskah(_pesan_tanpa_isi(data, pesan, konf))


def daftar_model(konf):
    """Daftar model dari /models; bila endpoint itu ditolak, uji lewat chat.

    Sebagian penyedia OpenAI-compatible tidak menyediakan /models atau menolaknya
    untuk klien non-browser. Dalam kasus itu kunci tetap diuji dengan satu
    permintaan chat kecil, dan daftar kosong dikembalikan bila berhasil.
    """
    url = konf["base"] + "/models"
    try:
        with urllib.request.urlopen(_permintaan(url, konf), timeout=30) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        pesan_models = _pesan_http(e, url, konf=konf)
        if e.code not in (400, 403, 404, 405):
            raise RuntimeError(pesan_models) from e
        try:
            _uji_chat(konf)
        except RuntimeError as e2:
            raise RuntimeError(f"{pesan_models} | uji chat juga gagal: {e2}") from e
        return []
    except urllib.error.URLError as e:
        raise RuntimeError(_pesan_url(e, url, konf=konf)) from e
    return [m.get("id", "") for m in data.get("data", []) if m.get("id")]


def stream_chat(chat, konf, timeout=None):
    """Yield assistant text deltas from an OpenAI-compatible streaming response.

    The Web UI forwards these deltas as Server-Sent Events. Errors are raised as
    RuntimeError with the API key redacted; the caller decides the HTTP status.
    """
    url = konf["base"] + "/chat/completions"
    badan = json.dumps(chat).encode("utf-8")
    try:
        resp = urllib.request.urlopen(_permintaan(url, konf, badan),
                                      timeout=timeout or konf["timeout"])
    except urllib.error.HTTPError as e:
        raise RuntimeError(_pesan_http(e, url, konf=konf)) from e
    except urllib.error.URLError as e:
        raise RuntimeError(_pesan_url(e, konf["base"], konf=konf)) from e
    with resp:
        for mentah in resp:
            baris = mentah.decode("utf-8", "replace").strip()
            if not baris or not baris.startswith("data:"):
                continue
            data = baris[5:].strip()
            if data == "[DONE]":
                break
            try:
                obj = json.loads(data)
            except ValueError:
                continue
            pilihan = obj.get("choices") or []
            if not pilihan:
                continue
            delta = pilihan[0].get("delta") or {}
            isi = delta.get("content")
            if isinstance(isi, str) and isi:
                yield isi

# ---------------------------------------------------------------- prompt

SISTEM = (
    "Kamu co-writer novel berbahasa Indonesia. Kamu menulis satu bab dari paket "
    "konteks yang diberikan. Patuhi kanon (ejaan nama, istilah, angka), timeline, "
    "dan larangan voice. Jangan mengarang fakta yang tidak ada di paket konteks. "
    "Keluarkan HANYA naskah bab dalam markdown, tanpa penjelasan, tanpa pagar kode."
)


def _instruksi(bab, maks_kata):
    return (
        f"Tulis Bab {bab} sekarang.\n"
        f"- Target {maks_kata} kata (boleh ±10%).\n"
        f"- Awali dengan heading '# Bab {bab} — <judul>' memakai judul dari rencana.\n"
        "- Satu adegan per bagian, dialog memakai tanda kutip lurus, narasi orang ketiga.\n"
        "- Jangan menulis ringkasan atau catatan di luar naskah."
    )


def _bersihkan(jawaban, bab, judul):
    if not isinstance(jawaban, str) or not jawaban.strip():
        sys.exit("LLM mengembalikan naskah kosong; draf tidak ditulis.")
    teks = jawaban.strip()
    teks = re.sub(r"^```(?:markdown|md)?\s*", "", teks)
    teks = re.sub(r"\s*```$", "", teks).strip()
    if not re.match(rf"^#\s+Bab\s+{bab}\b", teks, re.M):
        teks = f"# Bab {bab} — {judul}\n\n" + teks
    return teks.rstrip() + "\n"


def _judul_dari_konteks(konteks, bab):
    m = re.search(r"^- Judul bab:\s*(.+)$", konteks, re.M)
    judul = m.group(1).strip() if m else ""
    return judul if judul and judul != "belum ada" else f"Bab {bab}"


# ---------------------------------------------------------------- perintah

def cmd_write(args):
    # Impor lambat: novel.py mengimpor writer untuk mendaftarkan subperintah.
    import novel

    cfg = publishing.muat_cfg(args.dir)
    akar = cfg["_akar"]
    bab = int(args.bab)
    if bab < 1:
        sys.exit("Nomor bab harus 1 atau lebih.")

    konf = konfigurasi(akar)
    if args.model:
        konf["model"] = args.model
    _wajib_key(konf)

    kode, konteks, galat = novel.run(
        ["--dir", str(akar), "context", str(bab), "--cetak",
         "--maks-kata", str(args.maks_kata)]
    )
    if kode != 0:
        sys.exit((galat or konteks or "context gagal").strip())

    judul = _judul_dari_konteks(konteks, bab)
    pesan = [{"role": "system", "content": SISTEM}]
    if args.dengan_skill:
        skill = Path(__file__).resolve().parent / "SKILL.md"
        if skill.exists():
            pesan.append({"role": "system", "content": skill.read_text(encoding="utf-8")[:12000]})
    pesan.append({"role": "user", "content": konteks + "\n\n" + _instruksi(bab, args.target)})

    perkiraan = sum(len(m["content"].split()) for m in pesan) * 1.4
    maks_token = args.maks_token if args.maks_token else max(600, int(args.target * 2.2))
    if args.dry_run:
        print(f"Model   : {konf['model']}")
        print(f"Base URL: {konf['base']}")
        print(f"Prompt  : {len(konteks.split())} kata konteks, ~{int(perkiraan)} token")
        print(f"Jawaban : max_tokens {maks_token}, target {args.target} kata")
        print("Mode kering: tidak ada panggilan API.")
        return 0

    print(f"Meminta draf Bab {bab} dari {konf['model']} …")
    percobaan = max(1, args.coba)
    jawaban = ""
    for i in range(1, percobaan + 1):
        try:
            jawaban = panggil(
                {"model": konf["model"], "messages": pesan, "temperature": 0.7,
                 "max_tokens": maks_token},
                konf,
            )
            break
        except TanpaNaskah as e:
            if i == percobaan:
                sys.exit(str(e))
            print(f"Balasan tanpa naskah (percobaan {i}/{percobaan}); mencoba lagi …")
    teks = _bersihkan(jawaban, bab, judul)
    out = akar / "drafts" / f"bab-{bab:02d}.md"
    publishing.tulis(out, teks)
    print(f"Draf: {out} ({len(teks.split())} kata)")
    print("Belum masuk chapters/. Bandingkan dulu, lalu promosikan.")
    return 0


def register(sub):
    p = sub.add_parser(
        "write",
        help="tulis draf bab lewat LLM (opsional)",
        description=(
            "Satu panggilan LLM OpenAI-compatible untuk menghasilkan draf satu bab "
            "di drafts/bab-NN.md. Tidak pernah menulis ke chapters/."
        ),
        epilog=(
            "Butuh LLM_API_KEY. Konfigurasi: env, ~/.config/novel-co-writer/env, .env proyek.\n"
            "Contoh: novel write 13\n"
            "        novel write 13 --dry-run\n"
            "        novel write 13 --model gpt-4.1-mini --maks-kata 900\n"
            "        novel write 13 --maks-token 8000   # model penalaran\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", type=int, help="nomor bab yang akan ditulis")
    p.add_argument("--maks-kata", type=int, default=MAKS_KATA_BAWAAN,
                   help=f"anggaran konteks (default: {MAKS_KATA_BAWAAN})")
    p.add_argument("--target", type=int, default=1500, help="target kata bab (default: 1500)")
    p.add_argument("--maks-token", type=int, default=0, dest="maks_token",
                   help=("anggaran max_tokens (default: otomatis ~2,2x target). "
                         "Naikkan untuk model penalaran yang menghabiskan token "
                         "sebelum menulis naskah"))
    p.add_argument("--coba", type=int, default=3,
                   help=("jumlah percobaan bila balasan kosong; model penalaran "
                         "kadang memakai seluruh anggaran untuk berpikir (default: 3)"))
    p.add_argument("--model", default="", help="override model dari konfigurasi")
    p.add_argument("--dengan-skill", action="store_true",
                   help="sertakan SKILL.md sebagai system prompt tambahan")
    p.add_argument("--dry-run", action="store_true",
                   help="hitung prompt tanpa memanggil API")
    p.set_defaults(func=cmd_write)
