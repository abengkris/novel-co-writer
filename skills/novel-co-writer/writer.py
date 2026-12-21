# language: en
#!/usr/bin/env python3
"""Draft-chapter writer over an OpenAI-compatible LLM — one call per chapter.

This module is optional. Without an API key, every other feature keeps working.
Drafts are always written to ``drafts/bab-NN.md``, never straight into
``chapters/``; promotion is a human decision (CLI: copy by hand, Web UI: the
Promote button).

Configuration (priority order, first wins):
1. environment variables ``LLM_API_KEY``, ``LLM_BASE_URL``, ``LLM_MODEL``
2. ``~/.config/novel-co-writer/env`` (user configuration)
3. project ``.ncw/secrets.env``, then ``.env`` at the project root
   (CLI only / ``include_project=True``)
4. application defaults

An empty value counts as "unset" and falls through to the next source.
The Web UI calls ``konfigurasi(..., include_project=False)`` so only server
credentials are used (process env + user + defaults), never the project env
files (``.env`` or ``.ncw/secrets.env``).

Example:
    novel write 13
    novel write 13 --maks-kata 900 --model gpt-4.1-mini
    novel write 13 --dry-run          # only count the prompt, no API call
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
import messages
import tokens as token_mod
import retry as retry_mod
import usage as usage_mod
import story
import findings as contract

BASE_BAWAAN = "https://api.openai.com/v1"
MODEL_BAWAAN = "gpt-4.1-mini"
MAX_WORDS_DEFAULT = 1200
TIMEOUT_BAWAAN = 180


# -------------------------------------------------------------- configuration

def config_dir():
    """Server configuration directory; override with NOVEL_CONFIG_DIR (tests)."""
    env = os.environ.get("NOVEL_CONFIG_DIR")
    return Path(env) if env else Path.home() / ".config" / "novel-co-writer"


def _from_file(path):
    """Read KEY=VALUE pairs from a .env-style file."""
    return project_paths.read_env_file(path)


def _timeout_valid(mentah, bawaan):
    """LLM_TIMEOUT must be a positive integer; otherwise use the default."""
    try:
        value = int(str(mentah).strip())
    except (TypeError, ValueError):
        return bawaan
    return value if value > 0 else bawaan


def _project_files(akar):
    """Project-level env files, ordered high -> low priority.

    ``.ncw/secrets.env`` overrides ``.env`` at the project root so one project
    can use different keys without changing the global user configuration.
    """
    result = []
    rahasia = project_paths.project_secrets_file(akar)
    if rahasia.is_file():
        result.append(rahasia)
    result.append(Path(akar) / ".env")
    return result


def konfigurasi(akar=None, *, include_project=True):
    """Merge configuration sources, first priority wins.

    Order: process env > user configuration > project ``.ncw/secrets.env`` >
    ``<akar>/.env`` > defaults. ``secrets.env`` is deliberately Git-ignored so
    per-project keys never get committed and never disturb the ``NOVEL_CONFIG_DIR``
    isolation in tests.
    ``include_project=False`` (used by the Web UI) skips the project files so
    only server credentials are used. ``./.env`` (working directory) is
    deliberately NOT read. An empty value counts as unset and falls through to
    the next source. Keys are never printed.
    """
    sumber = []  # each item: {name: value} — ordered high -> low priority
    sumber.append(_from_file(config_dir() / "env"))          # user (higher)
    if akar and include_project:
        for berkas in _project_files(akar):
            sumber.append(_from_file(berkas))                # project (lower)

    def get(name, bawaan=""):
        dari_env = os.environ.get(name)
        if dari_env not in (None, ""):
            return dari_env
        for berkas in sumber:
            value = berkas.get(name)
            if value not in (None, ""):
                return value
        return bawaan

    return {
        "key": get("LLM_API_KEY"),
        "base": get("LLM_BASE_URL", BASE_BAWAAN).rstrip("/"),
        "model": get("LLM_MODEL", MODEL_BAWAAN),
        "timeout": _timeout_valid(get("LLM_TIMEOUT", ""), TIMEOUT_BAWAAN),
    }


def _wajib_key(konf):
    if not konf["key"]:
        sys.exit(messages.t("writer.key_missing"))


def _sensor(teks, konf):
    """Replace occurrences of the real API key in text (e.g. a provider error body)."""
    key = (konf or {}).get("key") or ""
    if key and len(key) >= 4:
        teks = str(teks).replace(key, "***")
    return teks


# ---------------------------------------------------------------- HTTP

UA = "novel-co-writer (+https://github.com/abengkris/novel-co-writer)"

SARAN_HTTP = {
    400: "writer.advice.400",
    401: "writer.advice.401",
    403: "writer.advice.403",
    404: "writer.advice.404",
    429: "writer.advice.429",
    502: "writer.advice.502",
    503: "writer.advice.503",
    504: "writer.advice.504",
}


def _permintaan(url, konf, data=None):
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else None)
    req.add_header("Authorization", f"Bearer {konf['key']}")
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", UA)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    return req


def _http_error_message(e, url, saran=True, konf=None):
    """HTTP error message: status, response body, and check steps.

    When ``konf`` is given, the API key is redacted from all text (a provider
    body can echo the key). Non-sensitive diagnostics (status/reason/advice)
    are kept.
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
    message = messages.t("writer.http_error", code=e.code, reason=e.reason, url=url)
    if potongan:
        message = messages.t("writer.http_body", pesan=message, potongan=potongan)
    petunjuk = messages.t(SARAN_HTTP[e.code]) if saran and e.code in SARAN_HTTP else None
    result = message + (f" | {petunjuk}" if petunjuk else "")
    return _sensor(result, konf) if konf is not None else result


def _url_error_message(e, url, konf=None):
    """Connection error message (URLError); redacts the key when ``konf`` is given."""
    message = messages.t("writer.url_error", url=url, reason=e.reason)
    return _sensor(message, konf) if konf is not None else message


def _uji_chat(konf):
    """Minimal chat call to confirm the key and base URL are correct."""
    url = konf["base"] + "/chat/completions"
    badan = json.dumps({"model": konf["model"], "max_tokens": 1,
                        "messages": [{"role": "user", "content": "ping"}]}).encode("utf-8")
    try:
        with urllib.request.urlopen(_permintaan(url, konf, badan), timeout=30) as r:
            r.read(2048)
    except urllib.error.HTTPError as e:
        raise RuntimeError(_http_error_message(e, url, saran=False, konf=konf)) from e
    except urllib.error.URLError as e:
        raise RuntimeError(_url_error_message(e, url, konf=konf)) from e
    return True


def _angka(n):
    """Format a token count compactly: 3300 -> '3300', 12000 -> '12000'."""
    return f"{n:,}".replace(",", ".") if isinstance(n, int) else str(n or "")


def _empty_reply_message(data, message, konf):
    """Actionable error when the provider sends an empty `content`.

    Reasoning models (e.g. deepseek-v4.1-flash) spend the whole `max_tokens`
    budget on `reasoning_content`; the reply arrives with
    `finish_reason: "length"` and `content: null`. Without this handling,
    None flows into `_bersihkan()` and the user only sees an AttributeError.
    """
    try:
        pilihan = data["choices"][0]
        alasan = pilihan.get("finish_reason") or messages.t("writer.reason_unspecified")
    except (KeyError, IndexError, TypeError):
        alasan = messages.t("writer.reason_unspecified")
    pakai = data.get("usage") or {}
    detail = pakai.get("completion_tokens_details") or {}
    pikir = detail.get("reasoning_tokens", pakai.get("reasoning_tokens"))
    penalaran = message.get("reasoning_content") if isinstance(message, dict) else None

    lines = [messages.t("writer.no_draft", alasan=alasan)]
    if penalaran:
        rinci = (
            messages.t(
                "writer.reasoning_tokens",
                pikir=_angka(pikir),
                total=_angka(pakai.get("completion_tokens")),
            )
            if pikir
            else ""
        )
        lines.append(
            messages.t("writer.reasoning_only", model=konf["model"], karakter=len(penalaran), detail=rinci)
        )
        lines.append(
            messages.t("writer.content_null_length")
            if alasan == "length"
            else messages.t("writer.content_null_stopped")
        )
        lines.append(messages.t("writer.advice_raise_budget"))
    else:
        lines.append(messages.t("writer.advice_empty_reply"))
    return "\n".join(lines)


class TanpaNaskah(RuntimeError):
    """The provider replied without manuscript content: `content` null or empty."""


def _post_json(url, konf, badan, timeout):
    """One POST to /chat/completions returning parsed JSON (no retry here)."""
    with urllib.request.urlopen(_permintaan(url, konf, badan), timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def complete(chat, konf, timeout=None):
    """POST /chat/completions and return the assistant message content.

    Transient provider failures (429, 5xx, timeout, connection error, malformed
    JSON) are retried by :mod:`retry` with bounded exponential backoff; 400/401/
    403/404 fail on the first attempt.
    """
    url = konf["base"] + "/chat/completions"
    badan = json.dumps(chat).encode("utf-8")
    try:
        data = retry_mod.call(lambda: _post_json(url, konf, badan,
                                                 timeout or konf["timeout"]))
    except urllib.error.HTTPError as e:
        sys.exit(messages.t("writer.reply_rejected", detail=_http_error_message(e, url, konf=konf)))
    except urllib.error.URLError as e:
        sys.exit(_url_error_message(e, konf["base"], konf=konf))
    try:
        message = data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        sys.exit(messages.t("writer.reply_no_content"))
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str) and content.strip():
        return content
    raise TanpaNaskah(_empty_reply_message(data, message, konf))


def list_models(konf):
    """Model list from /models; if that endpoint is rejected, probe via chat.

    Some OpenAI-compatible providers do not offer /models or reject it for
    non-browser clients. In that case the key is still tested with one small
    chat request, and an empty list is returned when it succeeds.
    """
    url = konf["base"] + "/models"
    try:
        with urllib.request.urlopen(_permintaan(url, konf), timeout=30) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        models_message = _http_error_message(e, url, konf=konf)
        if e.code not in (400, 403, 404, 405):
            raise RuntimeError(models_message) from e
        try:
            _uji_chat(konf)
        except RuntimeError as e2:
            raise RuntimeError(messages.t("writer.chat_probe_failed", pesan=models_message, galat=e2)) from e
        return []
    except urllib.error.URLError as e:
        raise RuntimeError(_url_error_message(e, url, konf=konf)) from e
    return [m.get("id", "") for m in data.get("data", []) if m.get("id")]


def stream_chat(chat, konf, timeout=None):
    """Yield assistant text deltas from an OpenAI-compatible streaming response.

    The Web UI forwards these deltas as Server-Sent Events. Errors are raised as
    RuntimeError with the API key redacted; the caller decides the HTTP status.
    """
    url = konf["base"] + "/chat/completions"
    badan = json.dumps(chat).encode("utf-8")
    try:
        resp = retry_mod.call(lambda: urllib.request.urlopen(
            _permintaan(url, konf, badan), timeout=timeout or konf["timeout"]))
    except urllib.error.HTTPError as e:
        raise RuntimeError(_http_error_message(e, url, konf=konf)) from e
    except urllib.error.URLError as e:
        raise RuntimeError(_url_error_message(e, konf["base"], konf=konf)) from e
    with resp:
        for mentah in resp:
            lines = mentah.decode("utf-8", "replace").strip()
            if not lines or not lines.startswith("data:"):
                continue
            data = lines[5:].strip()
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
            content = delta.get("content")
            if isinstance(content, str) and content:
                yield content

# ---------------------------------------------------------------- prompt

SISTEM = (
    "Kamu co-writer novel berbahasa Indonesia. Kamu menulis satu bab dari paket "
    "konteks yang diberikan. Patuhi kanon (ejaan nama, istilah, angka), timeline, "
    "dan larangan voice. Jangan mengarang fakta yang tidak ada di paket konteks. "
    "Keluarkan HANYA naskah bab dalam markdown, tanpa penjelasan, tanpa pagar kode."
)

# ------------------------------------------------------- two-layer Codex context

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
    lines = [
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
    return "\n".join(x for x in lines if x)


def pisah_variasi(teks):
    """Split a model reply into up to three variants, new and legacy markers."""
    teks = str(teks or "").replace("\r\n", "\n")
    pola = re.compile(r"^\s*===VARIASI_[123]===\s*$", re.M)
    if pola.search(teks):
        parts = pola.split(teks)
    else:
        previous = re.compile(r"^\s*---VARIANT---\s*$", re.M)
        parts = previous.split(teks) if previous.search(teks) else [teks]
    return [b.strip() for b in parts if b.strip()][:3]


def _codex_terms(entri):
    result = []
    for kandidat in [entri.get("name")] + list(entri.get("aliases") or []):
        teks = str(kandidat or "").strip()
        if len(teks) >= 2 and teks.lower() not in [x.lower() for x in result]:
            result.append(teks)
    return result


def _term_pattern(terms):
    return r"(?<!\w)" + re.escape(terms) + r"(?!\w)"


def _cocok(terms, teks):
    return any(re.search(_term_pattern(x), teks, re.I) for x in terms)


def _jarak_ke_pilihan(terms, teks, start, end):
    """Nearest distance (chars) from an entity mention to the selection.

    Mentions inside the selection count as 0; mentions after it are measured
    from their start, mentions before it from the start of the selection.
    """
    terbaik = None
    for name in terms:
        for m in re.finditer(_term_pattern(name), teks, re.I):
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
        terms = _codex_terms(entri)
        if not terms:
            continue
        if _cocok(terms, selected):
            kandidat.append((0, _jarak_ke_pilihan(terms, text, start, end), entri,
                             "direct"))
        elif _cocok(terms, sekitar):
            kandidat.append((1, _jarak_ke_pilihan(terms, text, start, end), entri,
                             "nearby"))
    kandidat.sort(key=lambda x: (x[0], x[1]))

    result = []
    dipakai = 0
    for _, _, entri, alasan in kandidat:
        if len(result) >= max_entries:
            break
        ringkas = str(entri.get("summary") or "").strip()
        name = str(entri.get("name") or "").strip()
        jenis = str(entri.get("type") or "lore").strip()
        biaya = len(name) + len(jenis) + len(ringkas) + 8
        if dipakai + biaya > max_chars:
            sisa = max_chars - dipakai - (biaya - len(ringkas))
            if sisa < 40:
                if result:
                    break
                sisa = max(0, max_chars - dipakai - (biaya - len(ringkas)))
            ringkas = ringkas[:sisa]
            biaya = len(name) + len(jenis) + len(ringkas) + 8
        dipakai += biaya
        result.append({"id": entri.get("id") or name, "name": name, "type": jenis,
                      "summary": ringkas, "reason": alasan})
    return result


def format_codex_context(entries):
    """Prompt block that labels why each Codex entry was injected."""
    if not entries:
        return ""
    langsung = [e for e in entries if e.get("reason") == "direct"]
    sekitar = [e for e in entries if e.get("reason") == "nearby"]
    lines = ["KONTEKS CODEX (jaga konsistensi fakta):"]
    if langsung:
        lines.append("[LANGSUNG DISEBUT DI SELEKSI]")
        lines += ["- %s (%s): %s" % (e["name"], e["type"], e["summary"])
                  for e in langsung]
    if sekitar:
        lines.append("[SEDANG DIBAHAS DI ADEGAN SEKITAR]")
        lines += ["- %s (%s): %s" % (e["name"], e["type"], e["summary"])
                  for e in sekitar]
    return "\n".join(lines)


# --------------------------------------------- Codex profile for `write`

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
    result = []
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
            title = re.split(r"\s+[—–-]\s+", h1.group(1))[0].strip() if h1 else ""
            if title and title.lower() not in _BIBLE_GENERIK:
                result.append({"name": title, "type": jenis,
                              "summary": " ".join(teks.split())[:600],
                              "body": teks, "aliases": []})
                continue
            pola = re.compile(r"^##\s+(.+?)\s*$", re.M)
            posisi = list(pola.finditer(teks))
            for i, m in enumerate(posisi):
                name = re.split(r"\s+[—–-]\s+", m.group(1))[0].strip()
                akhir = posisi[i + 1].start() if i + 1 < len(posisi) else len(teks)
                badan = teks[m.end():akhir]
                if name and name.lower() not in _BIBLE_GENERIK:
                    result.append({"name": name, "type": jenis,
                                  "summary": " ".join(badan.split())[:600],
                                  "body": badan, "aliases": []})
    return result


def _entri_profil(akar, cfg):
    codex = cfg.get("codex") if isinstance(cfg, dict) else None
    if isinstance(codex, list) and codex:
        bersih = []
        for item in codex:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            aliases = item.get("aliases") or []
            if isinstance(aliases, str):
                aliases = aliases.split(",")
            bersih.append({"name": name,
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
    """Role/appearance/speech/relationships, falling back to the summary."""
    body = str(entri.get("body") or "")
    if body:
        lines = []
        for line in body.splitlines():
            s = line.strip()
            if not s.startswith("-") or ":" not in s:
                continue
            label = s.lstrip("-").split(":", 1)[0].strip().lower()
            if label in _FIELD_PROFIL and s.split(":", 1)[1].strip():
                lines.append(s.lstrip("- ").strip())
        if lines:
            return "; ".join(lines)
    return " ".join(str(entri.get("summary") or "").split())


def profil_codex_relevan(akar, cfg, teks, maks=PROFIL_CODEX_MAKS):
    """Compact profiles of Codex entities named in title/blurb/scene/previous."""
    teks = str(teks or "")
    if not teks.strip():
        return ""
    skor = []
    for entri in _entri_profil(akar, cfg):
        terms = _codex_terms(entri)
        jumlah = 0
        for name in terms:
            jumlah += len(re.findall(_term_pattern(name), teks, re.I))
        if jumlah:
            skor.append((jumlah, entri))
    skor.sort(key=lambda x: (-x[0], x[1]["name"]))
    lines = []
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
        lines.append(kalimat)
        dipakai += len(kalimat) + 1
        if dipakai >= maks:
            break
    return "\n".join(lines)


def _previous_chapter_summary(p):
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
        words = s.split()
        return " ".join(words[:n]) + ("…" if len(words) > n else "")

    if len(kal) == 1:
        return pendek(kal[0])
    return pendek(kal[0]) + " … " + pendek(kal[-1])


def chapter_profile_text(akar, cfg, bab):
    """All text used to detect relevant Codex entities for one chapter."""
    akar = Path(akar)
    parts = []
    rencana = akar / cfg.get("scenes", "scenes") / ("bab-%02d.md" % bab)
    chapter_file = akar / cfg.get("chapters", "chapters") / ("bab-%02d.md" % bab)
    if rencana.is_file():
        parts.append(_baca_aman(rencana))
    elif chapter_file.is_file():
        parts.append(_baca_aman(chapter_file))
    blurb_p = akar / cfg.get("blurb", "bible/blurb.md")
    if blurb_p.is_file():
        parts.append(_baca_aman(blurb_p))
    try:
        semua = publishing.chapter_files(cfg)
    except (KeyError, TypeError):
        semua = []
    for p in semua:
        if publishing.chapter_number(p) < bab:
            parts.append(_previous_chapter_summary(p))
    return "\n\n".join(x for x in parts if str(x).strip())


def codex_profile_for_chapter(akar, cfg, bab, maks=PROFIL_CODEX_MAKS):
    """Prompt block with the full-ish profiles of Codex entities in this chapter."""
    blok = profil_codex_relevan(akar, cfg, chapter_profile_text(akar, cfg, bab), maks)
    if not blok:
        return ""
    return ("## Profil Codex yang relevan\n\n"
            "Ringkasan peran, penampilan, cara bicara, dan relasi. Pakai untuk "
            "konsistensi; jangan menambah fakta di luar ini.\n\n" + blok)



def _instruksi(bab, max_words):
    return (
        f"Tulis Bab {bab} sekarang.\n"
        f"- Target {max_words} kata (boleh ±10%).\n"
        f"- Awali dengan heading '# Bab {bab} — <judul>' memakai judul dari rencana.\n"
        "- Satu adegan per bagian, dialog memakai tanda kutip lurus, narasi orang ketiga.\n"
        "- Jangan menulis ringkasan atau catatan di luar naskah."
    )


def _bersihkan(jawaban, bab, title):
    if not isinstance(jawaban, str) or not jawaban.strip():
        sys.exit(messages.t("writer.empty_draft"))
    teks = jawaban.strip()
    teks = re.sub(r"^```(?:markdown|md)?\s*", "", teks)
    teks = re.sub(r"\s*```$", "", teks).strip()
    if not re.match(rf"^#\s+Bab\s+{bab}\b", teks, re.M):
        teks = f"# Bab {bab} — {title}\n\n" + teks
    return teks.rstrip() + "\n"


def _title_from_context(konteks, bab):
    m = re.search(r"^- Judul bab:\s*(.+)$", konteks, re.M)
    title = m.group(1).strip() if m else ""
    return title if title and title != "belum ada" else f"Bab {bab}"


# ------------------------------------------------------------------ commands

def cmd_write(args):
    # Lazy import: novel.py imports writer to register the subcommand.
    import novel

    cfg = publishing.load_config(args.dir)
    akar = cfg["_akar"]
    bab = int(args.bab)
    if bab < 1:
        sys.exit(messages.t("writer.bab_invalid"))

    konf = konfigurasi(akar)
    if args.model:
        konf["model"] = args.model
    _wajib_key(konf)

    kode, konteks, galat = novel.run(
        ["--dir", str(akar), "context", str(bab), "--cetak",
         "--maks-kata", str(args.max_words)]
    )
    if kode != 0:
        sys.exit((galat or konteks or messages.t("writer.context_failed")).strip())

    title = _title_from_context(konteks, bab)
    message = [{"role": "system", "content": SISTEM}]
    if args.dengan_skill:
        skill = Path(__file__).resolve().parent / "SKILL.md"
        if skill.exists():
            message.append({"role": "system", "content": skill.read_text(encoding="utf-8")[:12000]})
    profil = codex_profile_for_chapter(akar, cfg, bab)
    if profil:
        konteks = konteks.rstrip() + "\n\n" + profil + "\n"
    message.append({"role": "user", "content": konteks + "\n\n" + _instruksi(bab, args.target)})

    perkiraan = sum(len(m["content"].split()) for m in message) * 1.4
    maks_token = args.maks_token if args.maks_token else max(600, int(args.target * 2.2))
    if args.dry_run:
        print(messages.t("writer.dryrun_model", model=konf["model"]))
        print(messages.t("writer.dryrun_base", base=konf["base"]))
        print(messages.t("writer.dryrun_prompt", kata=len(konteks.split()), token=int(perkiraan)))
        print(messages.t("writer.dryrun_answer", maks_token=maks_token, target=args.target))
        print(messages.t("writer.dryrun_notice"))
        return 0

    print(messages.t("writer.requesting", bab=bab, model=konf["model"]))
    percobaan = max(1, args.coba)
    jawaban = ""
    for i in range(1, percobaan + 1):
        try:
            jawaban, usage = chat_with_usage(
                {"model": konf["model"], "messages": message, "temperature": 0.7,
                 "max_tokens": maks_token},
                konf,
            )
            usage_mod.record(akar, "write", konf["model"], usage=usage,
                             estimated={"input": int(perkiraan),
                                        "output": maks_token},
                             chapter="bab-%02d" % bab,
                             secret=konf.get("key") or "")
            break
        except TanpaNaskah as e:
            if i == percobaan:
                sys.exit(str(e))
            print(messages.t("writer.retry_empty", i=i, n=percobaan))
        except SystemExit as e:
            usage_mod.record(akar, "write", konf["model"], ok=False, error=str(e),
                             chapter="bab-%02d" % bab,
                             secret=konf.get("key") or "")
            raise
    teks = _bersihkan(jawaban, bab, title)
    out = akar / "drafts" / f"bab-{bab:02d}.md"
    publishing.write_atomic(out, teks)
    print(messages.t("writer.draft_saved", jalur=out, kata=len(teks.split())))
    print(messages.t("writer.draft_not_promoted"))
    return 0


# ------------------------------------------------------ continuity audit

ESTIMASI_KARAKTER_PER_TOKEN = 4
AUDIT_MAKS_TOKEN = 1600
AUDIT_MAKS_KUTIPAN = 300
AUDIT_MAX_ISSUE = 400
AUDIT_MAKS_RUJUKAN = 200
AUDIT_MAKS_TEMUAN = 60

# USD per 1 million tokens, (input, output). Matched by longest name substring,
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


def harga_model(name):
    """``(input, output)`` USD per 1M tokens, or None when unknown."""
    name = str(name or "").strip().lower()
    if not name:
        return None
    terbaik = None
    for key, harga in HARGA_MODEL:
        if key in name and (terbaik is None or len(key) > len(terbaik[0])):
            terbaik = (key, harga)
    return terbaik[1] if terbaik else None


def perkiraan_biaya(tokens_in, tokens_out, harga):
    """USD cost for the given token counts, or None when the price is unknown."""
    if not harga:
        return None
    masuk, keluar = harga
    return tokens_in * masuk / 1_000_000 + tokens_out * keluar / 1_000_000


def _table_row(teks):
    """Markdown table rows as lists of cells; separator rows are skipped."""
    result = []
    for lines in str(teks or "").splitlines():
        b = lines.strip()
        if not b.startswith("|"):
            continue
        sel = [x.strip() for x in b.strip("|").split("|")]
        if not sel or all(set(x) <= set("-: ") for x in sel):
            continue
        result.append(sel)
    return result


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
    total = _table_row(teks)
    if not total:
        return {"open": [], "closed": [], "mixed": [], "header": []}
    kepala, content = total[0], total[1:]
    result = {"open": [], "closed": [], "mixed": [], "header": kepala}
    for sel in content:
        if bab is not None:
            # Only the "opened in" column decides whether the thread exists yet;
            # its "must close by" column legitimately points forward.
            m = re.search(r"\bBab\s+(\d+)\b", sel[1] if len(sel) > 1 else "")
            if m and int(m.group(1)) > int(bab):
                continue
        result[_status_benang(sel[-1])].append(sel)
    return result


def _format_tabel(kepala, lines):
    if not lines:
        return ""
    keluar = ["| " + " | ".join(kepala) + " |",
              "|" + "|".join(["---"] * len(kepala)) + "|"]
    for sel in lines:
        keluar.append("| " + " | ".join(sel) + " |")
    return "\n".join(keluar)


def timeline_up_to(text, bab):
    """Timeline lines for chapters <= bab, keeping the 'Sebelum Bab 1' section."""
    bab = int(bab)
    result = []
    for line in str(text or "").splitlines():
        m = re.search(r"\bBab\s+(\d+)\b", line)
        if m and int(m.group(1)) > bab:
            continue
        result.append(line)
    return "\n".join(result).strip()


def kumpulkan_konteks_audit(akar, cfg, bab, codex):
    """Everything the continuity audit needs, plus per-section sizes.

    Returns ``(teks, details)``; ``teks`` is the exact prompt context so the
    estimate endpoint and the audit call can never disagree about the numbers.
    """
    akar = Path(akar)
    bab = int(bab)
    cfg = cfg if isinstance(cfg, dict) else {}
    parts = []

    chapter_file = akar / cfg.get("chapters", "chapters") / ("bab-%02d.md" % bab)
    naskah = _baca_aman(chapter_file)
    parts.append(("naskah", "NASKAH BAB %d:\n%s" % (bab, naskah or "(kosong)")))

    ctx = extract_codex_context(codex, naskah, 0, len(naskah)) if naskah else []
    blok = format_codex_context(ctx)
    parts.append(("codex", blok or "KONTEKS CODEX: (tidak ada entitas yang disebut)"))

    tim = _baca_aman(akar / "bible" / "timeline.md")
    parts.append(("timeline", "TIMELINE SAMPAI BAB %d:\n%s"
                   % (bab, timeline_up_to(tim, bab) or "(tidak ada catatan)")))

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
    parts.append(("threads", "BENANG PLOT:\n" + ("\n\n".join(blok_thread)
                                                  or "(tidak ada tabel)")))

    lalu = []
    folder = akar / cfg.get("chapters", "chapters")
    for p in sorted(folder.glob("bab-*.md")):
        m = re.search(r"bab-(\d+)", p.stem)
        if not m or int(m.group(1)) >= bab:
            continue
        ringkas = _previous_chapter_summary(p)
        if ringkas:
            lalu.append("- Bab %d: %s" % (int(m.group(1)), ringkas))
    parts.append(("summary", "RINGKASAN BAB SEBELUMNYA:\n" + ("\n".join(lalu)
                                                               or "(bab pertama)")))

    teks = "\n\n".join(x[1] for x in parts)
    return teks, {name: len(content) for name, content in parts}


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
        start = teks.find("{")
        akhir = teks.rfind("}")
        if start < 0 or akhir <= start:
            return None
        try:
            data = json.loads(teks[start:akhir + 1])
        except ValueError:
            return None
    return data


def parse_temuan(jawaban, naskah):
    """Structured findings from a model reply, with quote verification."""
    data = _ekstrak_json(jawaban)
    if data is None:
        return []
    if isinstance(data, dict):
        entries = data.get("findings")
        if entries is None:
            entries = data.get("temuan")
        if entries is None and any(k in data for k in ("quote", "issue", "kategori")):
            entries = [data]
    else:
        entries = data
    if not isinstance(entries, list):
        return []
    naskah = str(naskah or "")
    result = []
    for item in entries:
        if len(result) >= AUDIT_MAKS_TEMUAN:
            break
        if not isinstance(item, dict):
            continue
        kutip = _potong(item.get("quote") or item.get("kutipan") or "", AUDIT_MAKS_KUTIPAN)
        isu = _potong(item.get("issue") or item.get("masalah") or "", AUDIT_MAX_ISSUE)
        if not isu:
            continue
        sev = str(item.get("severity") or item.get("tingkat") or "").strip().lower()
        found = bool(kutip) and kutip in naskah
        result.append({
            "category": _potong(item.get("category") or item.get("kategori") or "", 60),
            "severity": _SEVERITY.get(sev, "medium"),
            "quote": kutip,
            "issue": isu,
            "reference": _potong(item.get("action") or item.get("reference")
                                 or item.get("rujukan") or "", AUDIT_MAKS_RUJUKAN),
            "found": found,
            "line": naskah.count("\n", 0, naskah.find(kutip)) + 1 if found else None,
            "evidence": kutip if found else "",
        })
    return result


def chat_with_usage(chat, konf, timeout=None):
    """Like :func:`complete_safe`, but returns ``(content, usage_or_None)``.

    ``usage`` is the provider's own token accounting (``tokens.actual``) when
    the provider sent one — kept apart from our estimate.
    """
    url = konf["base"] + "/chat/completions"
    badan = json.dumps(chat).encode("utf-8")
    try:
        data = retry_mod.call(lambda: _post_json(url, konf, badan,
                                                 timeout or konf["timeout"]))
    except urllib.error.HTTPError as e:
        raise RuntimeError(_http_error_message(e, url, konf=konf)) from e
    except urllib.error.URLError as e:
        raise RuntimeError(_url_error_message(e, url, konf=konf)) from e
    except (OSError, ValueError) as e:
        raise RuntimeError(_sensor(messages.t("writer.reply_unreadable", galat=e), konf)) from e
    try:
        message = data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError(messages.t("writer.reply_no_content"))
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str) and content.strip():
        return content, token_mod.actual(data.get("usage"))
    raise TanpaNaskah(_sensor(_empty_reply_message(data, message, konf), konf))


def complete_safe(chat, konf, timeout=None):
    """Like :func:`complete` but raises RuntimeError instead of exiting.

    ``sys.exit`` inside a request handler would tear down the server thread,
    so the Web UI needs an exception it can turn into an HTTP error.
    """
    return chat_with_usage(chat, konf, timeout)[0]


class ContinuityError(RuntimeError):
    """Refusal from the continuity engine; ``code`` names the catalog entry."""

    def __init__(self, code, status=400, message=None, detail=None):
        super().__init__(message or code)
        self.code = code
        self.status = status
        self.message = message
        self.detail = detail


def continuity_chapter_id(raw):
    """Normalise a chapter number or id to ``bab-NN``; refuse anything else."""
    teks = str(raw or "").strip()
    if teks.isdigit():
        nomor = int(teks)
    else:
        m = re.match(r"^bab-(\d{1,3})$", teks, re.I)
        nomor = int(m.group(1)) if m else 0
    if not (1 <= nomor <= 999):
        raise ContinuityError("bab_tidak_valid", 400)
    return "bab-%02d" % nomor


def chapter_title(text, path):
    """First Markdown H1 of the chapter, or the file stem as a title."""
    for line in str(text or "").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return Path(path).stem.replace("-", " ").title()


def continuity_context(akar, chapter, cfg=None, codex=None):
    """Resolve one chapter and its audit context — shared by CLI and Web UI.

    ``chapter`` is a chapter id (``bab-01``) or a number. ``codex`` defaults to
    the stored codex (``cfg["codex"]``); the Web UI passes the codex it derives
    from the Bible when the project has none. Raises ``ContinuityError`` with
    code ``bab_tidak_valid`` (400), ``bab_tidak_ada`` (404), or
    ``path_di_luar_proyek`` (400).
    """
    akar = Path(akar).resolve()
    if cfg is None:
        cfg = publishing.load_config(akar)
    cid = continuity_chapter_id(chapter)
    folder = akar / cfg.get("chapters", "chapters")
    p = (folder / (cid + ".md")).resolve()
    if not p.is_relative_to(akar):
        raise ContinuityError("path_di_luar_proyek", 400)
    if not p.is_file():
        raise ContinuityError("bab_tidak_ada", 404, detail=cid)
    number = publishing.chapter_number(p) or int(cid.split("-")[1])
    if codex is None:
        codex = cfg.get("codex") or []
    context, sections = kumpulkan_konteks_audit(akar, cfg, number, codex)
    text = p.read_text(encoding="utf-8")
    return {"chapter": cid, "number": number, "path": p, "cfg": cfg,
            "context": context, "sections": sections, "text": text,
            "title": chapter_title(text, p)}


def continuity_estimate(akar, chapter, model="", cfg=None, codex=None, konf=None):
    """Character/token/cost estimate for the audit. Never calls the LLM."""
    bahan = continuity_context(akar, chapter, cfg=cfg, codex=codex)
    if not bahan["text"].strip():
        raise ContinuityError("audit_kosong", 400, detail=bahan["chapter"])
    konf = konf or konfigurasi(akar, include_project=False)
    model = str(model or "").strip() or konf["model"]
    masuk = perkiraan_token(bahan["context"])
    keluar = perkiraan_token(instruksi_audit(bahan["number"])) + AUDIT_MAKS_TOKEN // 4
    rinci = token_mod.detail(bahan["context"], model)
    harga = harga_model(model)
    biaya = perkiraan_biaya(masuk, keluar, harga)
    return {
        "chapter": bahan["chapter"],
        "title": bahan["title"],
        "model": model,
        "price_known": harga is not None,
        "chars": len(bahan["context"]),
        "input_tokens": masuk,
        "output_tokens": keluar,
        "token_label": "estimated",
        "input_tokens_low": rinci["low"],
        "input_tokens_high": rinci["high"],
        "token_method": rinci["method"],
        "sections": bahan["sections"],
        "price": None if biaya is None else {
            "input_usd": masuk * harga[0] / 1_000_000,
            "output_usd": keluar * harga[1] / 1_000_000,
            "total_usd": biaya,
            "currency": "USD",
        },
    }


def continuity_check(akar, chapter, model="", cfg=None, codex=None, konf=None,
                     max_tokens=None):
    """One-shot continuity audit returning verified findings.

    ``konf`` defaults to the server configuration (no project files), which is
    what the Web UI has always used; the CLI passes ``konfigurasi(akar)`` so a
    project ``.env`` key works there. Raises ``ContinuityError`` with code
    ``audit_kosong`` (400), ``kunci_llm`` (400), or ``audit_gagal`` (502).
    """
    bahan = continuity_context(akar, chapter, cfg=cfg, codex=codex)
    if not bahan["text"].strip():
        raise ContinuityError("audit_kosong", 400, detail=bahan["chapter"])
    konf = dict(konf or konfigurasi(akar, include_project=False))
    if not konf.get("key"):
        raise ContinuityError("kunci_llm", 400)
    model = str(model or "").strip()
    if model:
        konf["model"] = model
    prompt = bahan["context"] + "\n\n" + instruksi_audit(bahan["number"])
    chat = {"model": konf["model"], "temperature": 0.2,
            "max_tokens": int(max_tokens or AUDIT_MAKS_TOKEN),
            "messages": [{"role": "system", "content": SISTEM_AUDIT},
                         {"role": "user", "content": prompt}]}
    try:
        jawaban, usage = chat_with_usage(chat, konf)
    except RuntimeError as e:
        usage_mod.record(akar, "continuity", konf["model"], ok=False,
                         error=str(e), chapter=bahan["chapter"],
                         secret=konf.get("key") or "")
        raise ContinuityError("audit_gagal", 502, message=str(e)) from e
    usage_mod.record(akar, "continuity", konf["model"], usage=usage,
                     chapter=bahan["chapter"], secret=konf.get("key") or "")
    findings = [contract.normalise(item, bahan["text"], bahan["chapter"],
                                   source="continuity")
                for item in parse_temuan(jawaban, bahan["text"])]
    story.link_findings(findings, story.story_index(akar, bahan["cfg"]))
    return {"chapter": bahan["chapter"], "title": bahan["title"],
            "model": konf["model"], "findings": findings,
            "usage": usage, "token_label": "estimated"}


def register(sub):
    p = sub.add_parser(
        "write",
        help=messages.t("help.write.help"),
        description=(
            messages.t("help.write.description")
        ),
        epilog=(
            messages.t("help.write.epilog")
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", type=int, help=messages.t("help.write.bab"))
    p.add_argument("--maks-kata", dest="max_words", type=int, default=MAX_WORDS_DEFAULT,
                   help=messages.t("help.write.maks-kata", default=MAX_WORDS_DEFAULT))
    p.add_argument("--target", type=int, default=1500, help=messages.t("help.write.target"))
    p.add_argument("--maks-token", type=int, default=0, dest="maks_token",
                   help=(messages.t("help.write.maks-token")))
    p.add_argument("--coba", type=int, default=3,
                   help=(messages.t("help.write.coba")))
    p.add_argument("--model", default="", help=messages.t("help.write.model"))
    p.add_argument("--dengan-skill", action="store_true",
                   help=messages.t("help.write.dengan-skill"))
    p.add_argument("--dry-run", action="store_true",
                   help=messages.t("help.write.dry-run"))
    p.set_defaults(func=cmd_write)
