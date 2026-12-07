#!/usr/bin/env python3
"""Penulis draf bab lewat LLM OpenAI-compatible — satu panggilan per bab.

Modul ini opsional. Tanpa API key, seluruh fitur lain tetap berjalan. Draf selalu
ditulis ke ``drafts/bab-NN.md``, tidak pernah langsung ke ``chapters/``; promosi
dilakukan manusia (CLI: salin manual, Web UI: tombol Promote).

Konfigurasi (urutan prioritas, pertama menang):
1. variabel lingkungan ``LLM_API_KEY``, ``LLM_BASE_URL``, ``LLM_MODEL``
2. ``~/.config/novel-co-writer/env`` (konfigurasi pengguna)
3. ``.ncw/secrets.env`` proyek, lalu ``.env`` di akar proyek
   (hanya CLI / ``sertakan_proyek=True``)
4. default aplikasi

Nilai kosong dianggap "tidak disetel" dan dilanjutkan ke sumber berikutnya.
Web UI memakai ``konfigurasi(..., sertakan_proyek=False)`` sehingga hanya
kredensial server (env proses + pengguna + default), tidak pernah berkas env
proyek (``.env`` maupun ``.ncw/secrets.env``).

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
import project_paths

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
    return project_paths.read_env_file(path)


def _timeout_valid(mentah, bawaan):
    """LLM_TIMEOUT harus bilangan bulat positif; selain itu pakai default."""
    try:
        nilai = int(str(mentah).strip())
    except (TypeError, ValueError):
        return bawaan
    return nilai if nilai > 0 else bawaan


def _berkas_proyek(akar):
    """Berkas env tingkat proyek, urut prioritas tinggi -> rendah.

    ``.ncw/secrets.env`` menimpa ``.env`` di akar proyek supaya satu proyek
    bisa memakai kunci berbeda tanpa mengubah konfigurasi pengguna global.
    """
    hasil = []
    rahasia = project_paths.project_secrets_file(akar)
    if rahasia.is_file():
        hasil.append(rahasia)
    hasil.append(Path(akar) / ".env")
    return hasil


def konfigurasi(akar=None, *, sertakan_proyek=True):
    """Gabungkan sumber konfigurasi, prioritas pertama menang.

    Urutan: env proses > konfigurasi pengguna > ``.ncw/secrets.env`` proyek >
    ``<akar>/.env`` > default. ``secrets.env`` sengaja Git-ignored sehingga
    kunci per proyek tidak ikut ter-commit dan tidak mengganggu isolasi
    ``NOVEL_CONFIG_DIR`` di tes.
    ``sertakan_proyek=False`` (dipakai Web UI) melewatkan berkas proyek
    sehingga hanya kredensial server yang dipakai. ``./.env`` (working
    directory) sengaja TIDAK dibaca. Nilai kosong dianggap tidak disetel dan
    dilanjutkan ke sumber berikutnya. Kunci tidak pernah dicetak.
    """
    sumber = []  # tiap item: {nama: nilai} — diurut prioritas tinggi -> rendah
    sumber.append(_dari_berkas(config_dir() / "env"))          # pengguna (lebih tinggi)
    if akar and sertakan_proyek:
        for berkas in _berkas_proyek(akar):
            sumber.append(_dari_berkas(berkas))                # proyek (lebih rendah)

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
            "  .ncw/secrets.env atau .env di folder proyek\n"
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

# ------------------------------------------------------- konteks codex dua lapis

CODEX_KONTEKS_MAKS_ENTRI = 12
CODEX_KONTEKS_MAKS_KARAKTER = 2400
CODEX_SEKITAR_JENDELA = 1200
MARKER_VARIASI = ("===VARIASI_1===", "===VARIASI_2===", "===VARIASI_3===")

FOKUS_VARIASI = {
    "show": ("gestur & bahasa tubuh", "subteks dialog & jeda",
             "interaksi objek & atmosfer"),
    "sensory": ("auditif & taktil", "olfaktori & suhu",
                "visual mikro & cahaya"),
    "variants": ("ritme tenang", "ritme menegang", "ritme terpotong"),
}

INSTRUKSI_DASAR = {
    "sensory": ("Tambahkan detail sensorik yang hidup pada pilihan ini tanpa mengubah "
                "peristiwa, nama, atau fakta. Pertahankan suara penulis."),
    "show": ("Ubah pilihan ini menjadi show, don't tell. Tunjukkan lewat aksi, dialog, "
             "dan detail konkret, bukan penjelasan emosi."),
    "variants": ("Tulis tiga variasi ritme dari pilihan ini. Pertahankan makna."),
    "expand": ("Kembangkan kerangka adegan pada pilihan ini menjadi draf prosa. "
               "Ikuti urutan beat, jangan menambah peristiwa di luar kartu adegan, "
               "dan pertahankan suara penulis."),
    "custom": "",
}


def instruksi_mode(mode):
    """Prompt instruction for a selection action, with 3-variant framing."""
    dasar = INSTRUKSI_DASAR.get(mode, "")
    fokus = FOKUS_VARIASI.get(mode)
    if not fokus:
        return dasar
    baris = [
        dasar,
        "",
        "Tulis tepat tiga variasi dengan sudut yang berbeda:",
        "- Variasi 1: " + fokus[0],
        "- Variasi 2: " + fokus[1],
        "- Variasi 3: " + fokus[2],
        "Awali setiap variasi dengan baris penanda %s, %s, %s (persis, tanpa teks "
        "lain di baris itu). Jangan menambah penjelasan atau judul lain."
        % MARKER_VARIASI,
    ]
    return "\n".join(x for x in baris if x)


def pisah_variasi(teks):
    """Split a model reply into up to three variants, new and legacy markers."""
    teks = str(teks or "").replace("\r\n", "\n")
    pola = re.compile(r"^\s*===VARIASI_[123]===\s*$", re.M)
    if pola.search(teks):
        bagian = pola.split(teks)
    else:
        lama = re.compile(r"^\s*---VARIANT---\s*$", re.M)
        bagian = lama.split(teks) if lama.search(teks) else [teks]
    return [b.strip() for b in bagian if b.strip()][:3]


def _istilah_codex(entri):
    hasil = []
    for kandidat in [entri.get("name")] + list(entri.get("aliases") or []):
        teks = str(kandidat or "").strip()
        if len(teks) >= 2 and teks.lower() not in [x.lower() for x in hasil]:
            hasil.append(teks)
    return hasil


def _pola_istilah(istilah):
    return r"(?<!\w)" + re.escape(istilah) + r"(?!\w)"


def _cocok(istilah, teks):
    return any(re.search(_pola_istilah(x), teks, re.I) for x in istilah)


def _jarak_ke_pilihan(istilah, teks, start, end):
    """Nearest distance (chars) from an entity mention to the selection.

    Mentions inside the selection count as 0; mentions after it are measured
    from their start, mentions before it from the start of the selection.
    """
    terbaik = None
    for nama in istilah:
        for m in re.finditer(_pola_istilah(nama), teks, re.I):
            if m.start() >= start and m.end() <= end:
                jarak = 0
            elif m.start() >= end:
                jarak = m.start() - end
            else:
                jarak = start - m.start()
            if terbaik is None or jarak < terbaik:
                terbaik = jarak
    return terbaik if terbaik is not None else 10 ** 9


def extract_codex_context(codex, text, start, end, *,
                          window=CODEX_SEKITAR_JENDELA,
                          max_entries=CODEX_KONTEKS_MAKS_ENTRI,
                          max_chars=CODEX_KONTEKS_MAKS_KARAKTER):
    """Two-layer Codex pick: direct mentions, then nearby scene mentions.

    Layer 1 (``direct``) entries are named inside the selection. Layer 2
    (``nearby``) entries are only named in the ±``window`` characters around it;
    they are ordered by distance to the selection so pronouns such as "ia" still
    pull the right character profile. The result is capped by entry count and by
    a character budget so the prompt stays auditable.
    """
    text = str(text or "")
    start = max(0, min(int(start), len(text)))
    end = max(start, min(int(end), len(text)))
    selected = text[start:end]
    sekitar = text[max(0, start - window):start] + "\n" + text[end:end + window]
    kandidat = []
    for entri in codex or []:
        istilah = _istilah_codex(entri)
        if not istilah:
            continue
        if _cocok(istilah, selected):
            kandidat.append((0, _jarak_ke_pilihan(istilah, text, start, end), entri,
                             "direct"))
        elif _cocok(istilah, sekitar):
            kandidat.append((1, _jarak_ke_pilihan(istilah, text, start, end), entri,
                             "nearby"))
    kandidat.sort(key=lambda x: (x[0], x[1]))

    hasil = []
    dipakai = 0
    for _, _, entri, alasan in kandidat:
        if len(hasil) >= max_entries:
            break
        ringkas = str(entri.get("summary") or "").strip()
        nama = str(entri.get("name") or "").strip()
        jenis = str(entri.get("type") or "lore").strip()
        biaya = len(nama) + len(jenis) + len(ringkas) + 8
        if dipakai + biaya > max_chars:
            sisa = max_chars - dipakai - (biaya - len(ringkas))
            if sisa < 40:
                if hasil:
                    break
                sisa = max(0, max_chars - dipakai - (biaya - len(ringkas)))
            ringkas = ringkas[:sisa]
            biaya = len(nama) + len(jenis) + len(ringkas) + 8
        dipakai += biaya
        hasil.append({"id": entri.get("id") or nama, "name": nama, "type": jenis,
                      "summary": ringkas, "reason": alasan})
    return hasil


def format_codex_context(entries):
    """Prompt block that labels why each Codex entry was injected."""
    if not entries:
        return ""
    langsung = [e for e in entries if e.get("reason") == "direct"]
    sekitar = [e for e in entries if e.get("reason") == "nearby"]
    baris = ["KONTEKS CODEX (jaga konsistensi fakta):"]
    if langsung:
        baris.append("[LANGSUNG DISEBUT DI SELEKSI]")
        baris += ["- %s (%s): %s" % (e["name"], e["type"], e["summary"])
                  for e in langsung]
    if sekitar:
        baris.append("[SEDANG DIBAHAS DI ADEGAN SEKITAR]")
        baris += ["- %s (%s): %s" % (e["name"], e["type"], e["summary"])
                  for e in sekitar]
    return "\n".join(baris)


# ------------------------------------------------- profil codex untuk `write`

PROFIL_CODEX_MAKS = 3000
_BIBLE_GENERIK = {"karakter", "karakter pendukung", "index", "tokoh",
                  "lokasi", "dunia", "world"}


def _baca_aman(p):
    try:
        return p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _profil_dari_bible(akar):
    """Character/location profiles straight from ``bible/`` for old projects."""
    bible = akar / "bible"
    if not bible.is_dir():
        return []
    hasil = []
    for folder, jenis in (("characters", "character"), ("world", "location")):
        dasar = bible / folder
        if not dasar.is_dir():
            continue
        for p in sorted(dasar.rglob("*.md")):
            if p.name.startswith("_") or p.name.lower() == "index.md":
                continue
            teks = _baca_aman(p)
            if not teks.strip():
                continue
            h1 = re.search(r"^#\s+(.+?)\s*$", teks, re.M)
            judul = re.split(r"\s+[—–-]\s+", h1.group(1))[0].strip() if h1 else ""
            if judul and judul.lower() not in _BIBLE_GENERIK:
                hasil.append({"name": judul, "type": jenis,
                              "summary": " ".join(teks.split())[:600],
                              "body": teks, "aliases": []})
                continue
            pola = re.compile(r"^##\s+(.+?)\s*$", re.M)
            posisi = list(pola.finditer(teks))
            for i, m in enumerate(posisi):
                nama = re.split(r"\s+[—–-]\s+", m.group(1))[0].strip()
                akhir = posisi[i + 1].start() if i + 1 < len(posisi) else len(teks)
                badan = teks[m.end():akhir]
                if nama and nama.lower() not in _BIBLE_GENERIK:
                    hasil.append({"name": nama, "type": jenis,
                                  "summary": " ".join(badan.split())[:600],
                                  "body": badan, "aliases": []})
    return hasil


def _entri_profil(akar, cfg):
    codex = cfg.get("codex") if isinstance(cfg, dict) else None
    if isinstance(codex, list) and codex:
        bersih = []
        for item in codex:
            if not isinstance(item, dict):
                continue
            nama = str(item.get("name") or "").strip()
            if not nama:
                continue
            aliases = item.get("aliases") or []
            if isinstance(aliases, str):
                aliases = aliases.split(",")
            bersih.append({"name": nama,
                           "type": str(item.get("type") or "character"),
                           "summary": str(item.get("summary") or "").strip(),
                           "aliases": [str(a).strip() for a in aliases if str(a).strip()]})
        if bersih:
            return bersih
    return _profil_dari_bible(akar)


_FIELD_PROFIL = ("peran", "usia", "penampilan", "ciri fisik", "ciri-ciri",
                 "cara bicara", "gaya bicara", "relasi", "hubungan",
                 "catatan relasi")


def _ringkas_profil(entri):
    """Peran/penampilan/cara bicara/relasi, falling back to the summary."""
    body = str(entri.get("body") or "")
    if body:
        baris = []
        for line in body.splitlines():
            s = line.strip()
            if not s.startswith("-") or ":" not in s:
                continue
            label = s.lstrip("-").split(":", 1)[0].strip().lower()
            if label in _FIELD_PROFIL and s.split(":", 1)[1].strip():
                baris.append(s.lstrip("- ").strip())
        if baris:
            return "; ".join(baris)
    return " ".join(str(entri.get("summary") or "").split())


def profil_codex_relevan(akar, cfg, teks, maks=PROFIL_CODEX_MAKS):
    """Compact profiles of Codex entities named in title/blurb/scene/previous."""
    teks = str(teks or "")
    if not teks.strip():
        return ""
    skor = []
    for entri in _entri_profil(akar, cfg):
        istilah = _istilah_codex(entri)
        jumlah = 0
        for nama in istilah:
            jumlah += len(re.findall(_pola_istilah(nama), teks, re.I))
        if jumlah:
            skor.append((jumlah, entri))
    skor.sort(key=lambda x: (-x[0], x[1]["name"]))
    baris = []
    dipakai = 0
    for _, entri in skor:
        ringkas = _ringkas_profil(entri)
        if not ringkas:
            continue
        kalimat = "- %s (%s): %s" % (entri["name"], entri["type"], ringkas)
        if dipakai + len(kalimat) + 1 > maks:
            sisa = maks - dipakai - 1
            if sisa < 60:
                break
            kalimat = kalimat[:sisa]
        baris.append(kalimat)
        dipakai += len(kalimat) + 1
        if dipakai >= maks:
            break
    return "\n".join(baris)


def _ringkas_bab_lalu(p):
    """Opening and closing sentence of a previous chapter, as a stand-in summary."""
    teks = _baca_aman(p)
    teks = re.sub(r"^#.*$", "", teks, flags=re.M)
    teks = " ".join(teks.split())
    if not teks:
        return ""
    kal = [k for k in re.split(r"(?<=[.!?])\s+", teks) if k.strip()]
    if not kal:
        return ""

    def pendek(s, n=24):
        kata = s.split()
        return " ".join(kata[:n]) + ("…" if len(kata) > n else "")

    if len(kal) == 1:
        return pendek(kal[0])
    return pendek(kal[0]) + " … " + pendek(kal[-1])


def teks_profil_bab(akar, cfg, bab):
    """All text used to detect relevant Codex entities for one chapter."""
    akar = Path(akar)
    bagian = []
    rencana = akar / cfg.get("scenes", "scenes") / ("bab-%02d.md" % bab)
    bab_p = akar / cfg.get("chapters", "chapters") / ("bab-%02d.md" % bab)
    if rencana.is_file():
        bagian.append(_baca_aman(rencana))
    elif bab_p.is_file():
        bagian.append(_baca_aman(bab_p))
    blurb_p = akar / cfg.get("blurb", "bible/blurb.md")
    if blurb_p.is_file():
        bagian.append(_baca_aman(blurb_p))
    try:
        semua = publishing.berkas_bab(cfg)
    except (KeyError, TypeError):
        semua = []
    for p in semua:
        if publishing.chapter_number(p) < bab:
            bagian.append(_ringkas_bab_lalu(p))
    return "\n\n".join(x for x in bagian if str(x).strip())


def profil_codex_untuk_bab(akar, cfg, bab, maks=PROFIL_CODEX_MAKS):
    """Prompt block with the full-ish profiles of Codex entities in this chapter."""
    blok = profil_codex_relevan(akar, cfg, teks_profil_bab(akar, cfg, bab), maks)
    if not blok:
        return ""
    return ("## Profil Codex yang relevan\n\n"
            "Ringkasan peran, penampilan, cara bicara, dan relasi. Pakai untuk "
            "konsistensi; jangan menambah fakta di luar ini.\n\n" + blok)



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
    profil = profil_codex_untuk_bab(akar, cfg, bab)
    if profil:
        konteks = konteks.rstrip() + "\n\n" + profil + "\n"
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


# ---------------------------------------------------- audit kontinuitas

ESTIMASI_KARAKTER_PER_TOKEN = 4
AUDIT_MAKS_TOKEN = 1600
AUDIT_MAKS_KUTIPAN = 300
AUDIT_MAKS_MASALAH = 400
AUDIT_MAKS_RUJUKAN = 200
AUDIT_MAKS_TEMUAN = 60

# USD per 1 juta token, (masukan, keluaran). Matched by longest name substring,
# so a dated snapshot such as "gpt-4.1-mini-2025-04-14" resolves to its family.
HARGA_MODEL = (
    ("gpt-4.1-nano", (0.10, 0.40)),
    ("gpt-4.1-mini", (0.40, 1.60)),
    ("gpt-4.1", (2.00, 8.00)),
    ("gpt-4o-mini", (0.15, 0.60)),
    ("gpt-4o", (2.50, 10.00)),
    ("o4-mini", (1.10, 4.40)),
    ("o3-mini", (1.10, 4.40)),
    ("claude-haiku", (0.80, 4.00)),
    ("claude-sonnet", (3.00, 15.00)),
    ("claude-opus", (15.00, 75.00)),
    ("gemini-flash", (0.10, 0.40)),
    ("gemini-pro", (1.25, 5.00)),
    ("deepseek", (0.27, 1.10)),
)

_SEVERITY = {
    "high": "high", "tinggi": "high", "kritis": "high", "critical": "high",
    "medium": "medium", "sedang": "medium", "menengah": "medium", "moderate": "medium",
    "low": "low", "rendah": "low", "minor": "low", "info": "low",
}


def perkiraan_token(teks):
    """Rough token count: one token per 4 characters, never below 1 for text."""
    jumlah = len(str(teks or ""))
    if jumlah <= 0:
        return 0
    return max(1, (jumlah + ESTIMASI_KARAKTER_PER_TOKEN - 1) // ESTIMASI_KARAKTER_PER_TOKEN)


def harga_model(nama):
    """``(masukan, keluaran)`` USD per 1M tokens, or None when unknown."""
    nama = str(nama or "").strip().lower()
    if not nama:
        return None
    terbaik = None
    for kunci, harga in HARGA_MODEL:
        if kunci in nama and (terbaik is None or len(kunci) > len(terbaik[0])):
            terbaik = (kunci, harga)
    return terbaik[1] if terbaik else None


def perkiraan_biaya(tokens_in, tokens_out, harga):
    """USD cost for the given token counts, or None when the price is unknown."""
    if not harga:
        return None
    masuk, keluar = harga
    return tokens_in * masuk / 1_000_000 + tokens_out * keluar / 1_000_000


def _baris_tabel(teks):
    """Markdown table rows as lists of cells; separator rows are skipped."""
    hasil = []
    for baris in str(teks or "").splitlines():
        b = baris.strip()
        if not b.startswith("|"):
            continue
        sel = [x.strip() for x in b.strip("|").split("|")]
        if not sel or all(set(x) <= set("-: ") for x in sel):
            continue
        hasil.append(sel)
    return hasil


_STATUS_CAMPURAN = ("dialihkan", "sebagian", "partial", "sebagian besar",
                    "alih", "delegasi")


def _status_benang(status):
    """Classify a plot-thread status: ``open``, ``closed``, or ``mixed``.

    "Tertutup — dialihkan" must not be dropped: the thread's own column is
    closed, but it still points at a live reference elsewhere.
    """
    s = str(status or "").strip().lower()
    if any(k in s for k in _STATUS_CAMPURAN):
        return "mixed"
    if any(k in s for k in ("tutup", "selesai", "closed", "done", "beres")):
        return "closed"
    return "open"


def klasifikasi_benang(teks, bab=None):
    """Split the plot-thread table into open/closed/mixed buckets.

    Rows whose "Bab N" reference is later than the audited chapter are skipped.
    """
    total = _baris_tabel(teks)
    if not total:
        return {"open": [], "closed": [], "mixed": [], "header": []}
    kepala, isi = total[0], total[1:]
    hasil = {"open": [], "closed": [], "mixed": [], "header": kepala}
    for sel in isi:
        if bab is not None:
            # Only the "opened in" column decides whether the thread exists yet;
            # its "must close by" column legitimately points forward.
            m = re.search(r"\bBab\s+(\d+)\b", sel[1] if len(sel) > 1 else "")
            if m and int(m.group(1)) > int(bab):
                continue
        hasil[_status_benang(sel[-1])].append(sel)
    return hasil


def _format_tabel(kepala, baris):
    if not baris:
        return ""
    keluar = ["| " + " | ".join(kepala) + " |",
              "|" + "|".join(["---"] * len(kepala)) + "|"]
    for sel in baris:
        keluar.append("| " + " | ".join(sel) + " |")
    return "\n".join(keluar)


def _timeline_sampai(teks, bab):
    """Timeline lines for chapters <= bab, keeping the 'Sebelum Bab 1' section."""
    hasil = []
    for baris in str(teks or "").splitlines():
        m = re.search(r"\bBab\s+(\d+)\b", baris)
        if m and int(m.group(1)) > int(bab):
            continue
        hasil.append(baris)
    return "\n".join(hasil).strip()


def kumpulkan_konteks_audit(akar, cfg, bab, codex):
    """Everything the continuity audit needs, plus per-section sizes.

    Returns ``(teks, rincian)``; ``teks`` is the exact prompt context so the
    estimate endpoint and the audit call can never disagree about the numbers.
    """
    akar = Path(akar)
    bab = int(bab)
    cfg = cfg if isinstance(cfg, dict) else {}
    bagian = []

    bab_p = akar / cfg.get("chapters", "chapters") / ("bab-%02d.md" % bab)
    naskah = _baca_aman(bab_p)
    bagian.append(("naskah", "NASKAH BAB %d:\n%s" % (bab, naskah or "(kosong)")))

    ctx = extract_codex_context(codex, naskah, 0, len(naskah)) if naskah else []
    blok = format_codex_context(ctx)
    bagian.append(("codex", blok or "KONTEKS CODEX: (tidak ada entitas yang disebut)"))

    tim = _baca_aman(akar / "bible" / "timeline.md")
    bagian.append(("timeline", "TIMELINE SAMPAI BAB %d:\n%s"
                   % (bab, _timeline_sampai(tim, bab) or "(tidak ada catatan)")))

    threads = _baca_aman(akar / "bible" / "plot-threads.md")
    kls = klasifikasi_benang(threads, bab)
    kepala = kls.get("header") or ["Benang", "Dibuka", "Harus ditutup", "Status"]
    blok_thread = []
    if kls["open"]:
        blok_thread.append("Masih terbuka:\n" + _format_tabel(kepala, kls["open"]))
    if kls["mixed"]:
        blok_thread.append("Status campuran (masih jadi rujukan):\n"
                           + _format_tabel(kepala, kls["mixed"]))
    if kls["closed"]:
        blok_thread.append("Sudah tertutup:\n" + _format_tabel(kepala, kls["closed"]))
    bagian.append(("threads", "BENANG PLOT:\n" + ("\n\n".join(blok_thread)
                                                  or "(tidak ada tabel)")))

    lalu = []
    folder = akar / cfg.get("chapters", "chapters")
    for p in sorted(folder.glob("bab-*.md")):
        m = re.search(r"bab-(\d+)", p.stem)
        if not m or int(m.group(1)) >= bab:
            continue
        ringkas = _ringkas_bab_lalu(p)
        if ringkas:
            lalu.append("- Bab %d: %s" % (int(m.group(1)), ringkas))
    bagian.append(("summary", "RINGKASAN BAB SEBELUMNYA:\n" + ("\n".join(lalu)
                                                               or "(bab pertama)")))

    teks = "\n\n".join(x[1] for x in bagian)
    return teks, {nama: len(isi) for nama, isi in bagian}


def instruksi_audit(bab):
    return (
        "Periksa kontinuitas Bab %d terhadap konteks di atas.\n"
        "- Bandingkan fakta naskah dengan Codex, timeline, dan benang plot.\n"
        "- Anggap benang berstatus campuran (mis. 'Tertutup — dialihkan') masih berlaku.\n"
        "- Setiap 'quote' harus salinan persis satu kalimat dari NASKAH BAB %d.\n"
        "- severity salah satu dari: high, medium, low.\n"
        "- category singkat, mis. codex, timeline, plot, detail, konsistensi.\n"
        '- Balas HANYA JSON: {"findings": [{"category": "...", "severity": "...", '
        '"quote": "...", "issue": "...", "reference": "..."}]}.\n'
        "- Bila tidak ada masalah, balas {\"findings\": []}."
    ) % (bab, bab)


SISTEM_AUDIT = (
    "Kamu editor kontinuitas novel berbahasa Indonesia. Tugasmu hanya menemukan "
    "pertentangan fakta antara naskah dan catatan kanon, bukan menilai gaya. "
    "Kembalikan HANYA JSON, tanpa penjelasan dan tanpa pagar kode."
)


def _potong(teks, maks):
    teks = " ".join(str(teks or "").split())
    return teks[:maks].rstrip() if len(teks) > maks else teks


def _ekstrak_json(jawaban):
    """First JSON object in the reply, tolerating code fences and prose."""
    teks = str(jawaban or "").strip()
    teks = re.sub(r"^```(?:json)?\s*", "", teks)
    teks = re.sub(r"\s*```$", "", teks).strip()
    try:
        data = json.loads(teks)
    except ValueError:
        mulai = teks.find("{")
        akhir = teks.rfind("}")
        if mulai < 0 or akhir <= mulai:
            return None
        try:
            data = json.loads(teks[mulai:akhir + 1])
        except ValueError:
            return None
    return data


def parse_temuan(jawaban, naskah):
    """Structured findings from a model reply, with quote verification."""
    data = _ekstrak_json(jawaban)
    if data is None:
        return []
    if isinstance(data, dict):
        daftar = data.get("findings")
        if daftar is None:
            daftar = data.get("temuan")
        if daftar is None and any(k in data for k in ("quote", "issue", "kategori")):
            daftar = [data]
    else:
        daftar = data
    if not isinstance(daftar, list):
        return []
    naskah = str(naskah or "")
    hasil = []
    for item in daftar:
        if len(hasil) >= AUDIT_MAKS_TEMUAN:
            break
        if not isinstance(item, dict):
            continue
        kutip = _potong(item.get("quote") or item.get("kutipan") or "", AUDIT_MAKS_KUTIPAN)
        isu = _potong(item.get("issue") or item.get("masalah") or "", AUDIT_MAKS_MASALAH)
        if not isu:
            continue
        sev = str(item.get("severity") or item.get("tingkat") or "").strip().lower()
        hasil.append({
            "category": _potong(item.get("category") or item.get("kategori") or "", 60),
            "severity": _SEVERITY.get(sev, "medium"),
            "quote": kutip,
            "issue": isu,
            "reference": _potong(item.get("reference") or item.get("rujukan") or "",
                                 AUDIT_MAKS_RUJUKAN),
            "found": bool(kutip) and kutip in naskah,
        })
    return hasil


def panggil_aman(chat, konf, timeout=None):
    """Like :func:`panggil` but raises RuntimeError instead of exiting.

    ``sys.exit`` inside a request handler would tear down the server thread,
    so the Web UI needs an exception it can turn into an HTTP error.
    """
    url = konf["base"] + "/chat/completions"
    badan = json.dumps(chat).encode("utf-8")
    try:
        with urllib.request.urlopen(_permintaan(url, konf, badan),
                                    timeout=timeout or konf["timeout"]) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(_pesan_http(e, url, konf=konf)) from e
    except urllib.error.URLError as e:
        raise RuntimeError(_pesan_url(e, url, konf=konf)) from e
    except (OSError, ValueError) as e:
        raise RuntimeError(_sensor("Balasan LLM tidak bisa dibaca: %s" % e, konf)) from e
    try:
        pesan = data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError("Balasan LLM tidak berisi choices[0].message.content.")
    isi = pesan.get("content") if isinstance(pesan, dict) else None
    if isinstance(isi, str) and isi.strip():
        return isi
    raise RuntimeError(_sensor(_pesan_tanpa_isi(data, pesan, konf), konf))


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
