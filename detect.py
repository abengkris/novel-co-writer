#!/usr/bin/env python3
# language: en
"""Optional AI detection through Pangram.

Uses the REST API directly, with no extra Python dependency.
Requires PANGRAM_API_KEY. Every call spends Pangram credit.
"""

import argparse
import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import messages
import publishing
import project_paths

BASE = os.environ.get("PANGRAM_BASE_URL", "https://text.external-api.pangram.com")
PRICE_PER_UNIT = 0.05
BULK_DISCOUNT = 0.20
BULK_UNIT_LIMIT = 1000

SUPPORTED_LANGUAGES = {
    "en", "ar", "zh", "cs", "nl", "fr", "de", "el", "hi", "hu", "it",
    "ja", "ko", "fa", "pl", "pt", "ro", "ru", "es", "sv", "tr", "uk",
    "ur", "vi",
}


def load_config(project):
    """Delegate to publishing so the project defaults always match."""
    return publishing.load_config(project)


_KEY_FILE = None
_PROJECT_DIR = None


def _from_file(path):
    return project_paths.read_env_file(path).get("PANGRAM_API_KEY") or None


_HTTP_CODES = (401, 402, 403, 404, 413, 422, 429, 503)


def api_key():
    value = os.environ.get("PANGRAM_API_KEY", "").strip()
    if value:
        return value
    candidates = []
    if _KEY_FILE:
        candidates.append(Path(_KEY_FILE))
    if _PROJECT_DIR:
        # `.ncw/secrets.env` overrides `.env` at the project root.
        candidates.append(project_paths.project_secrets_file(_PROJECT_DIR))
        candidates.append(Path(_PROJECT_DIR) / ".env")
    candidates += [Path(".env"), Path.home() / ".config" / "novel-co-writer" / "env"]
    for p in candidates:
        if p.exists():
            value = _from_file(p)
            if value:
                return value
    sys.exit(messages.t("detect.no_key"))


def request(method, path, payload=None, timeout=60):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("x-api-key", api_key())
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        message = messages.t(f"detect.http.{e.code}") if e.code in _HTTP_CODES \
            else messages.t("detect.http_other", kode=e.code)
        sys.exit(messages.t("detect.http_error", pesan=message, badan=body[:600]))
    except urllib.error.URLError as e:
        sys.exit(messages.t("detect.unreachable", galat=e.reason))


def collect_texts(args, cfg):
    if args.text:
        return [("teks", args.text)]
    if args.file:
        p = Path(args.file)
        if not p.exists():
            sys.exit(messages.t("cli.no_file", path=p))
        return [(p.stem, p.read_text(encoding="utf-8"))]
    if args.chapter:
        p = cfg["_akar"] / cfg["chapters"] / f"bab-{int(args.chapter):02d}.md"
        if not p.exists():
            sys.exit(messages.t("cli.no_file", path=p))
        return [(p.stem, p.read_text(encoding="utf-8"))]
    if args.all:
        files = publishing.chapter_files(cfg)
        if not files:
            sys.exit(messages.t("cli.no_chapters"))
        return [(p.stem, p.read_text(encoding="utf-8")) for p in files]
    sys.exit(messages.t("detect.no_source"))


def word_units(texts):
    return sum(max(1, math.ceil(len(t.split()) / 100)) for t in texts)


def estimate_cost(texts, bulk):
    units = word_units(texts)
    price = units * PRICE_PER_UNIT * ((1 - BULK_DISCOUNT) if bulk else 1)
    return units, price


def task(text, model, dashboard, timeout):
    r = request("POST", "/task", {
        "text": text,
        "model": model,
        "public_dashboard_link": dashboard,
    })
    tid = r["task_id"]
    started = time.time()
    while True:
        s = request("GET", f"/task/{tid}")
        if s.get("stage") in ("STAGE_SUCCESS", "STAGE_FAILED"):
            return s
        if time.time() - started > timeout:
            sys.exit(messages.t("detect.timeout_task", tid=tid))
        time.sleep(1)


def bulk(items, model, timeout):
    units = word_units([x["text"] for x in items])
    if units > BULK_UNIT_LIMIT:
        sys.exit(messages.t("detect.bulk_limit", unit=units, batas=BULK_UNIT_LIMIT))
    r = request("POST", "/bulk", {"items": items, "model": model})
    bid = r["bulk_id"]
    started = time.time()
    while True:
        s = request("GET", f"/bulk/{bid}")
        if s.get("status") in ("succeeded", "failed", "partial"):
            break
        if time.time() - started > timeout:
            sys.exit(messages.t("detect.timeout_bulk", bid=bid))
        time.sleep(2)
    return request("GET", f"/bulk/{bid}/results?offset=0&limit=1000")


def print_summary(label, results, max_windows=3):
    if not results or results.get("stage") != "STAGE_SUCCESS":
        print(messages.t("detect.result_failed", label=label))
        return
    print(messages.t(
        "detect.result_line",
        label=label,
        prediksi=results.get("prediction_short", "?"),
        ai=results.get("fraction_ai") or 0,
        dibantu=results.get("fraction_ai_assisted") or 0,
        manusia=results.get("fraction_human") or 0,
    ))
    shown = 0
    for w in results.get("windows", []):
        if w.get("label") == "Human Written":
            continue
        if w.get("confidence") != "High":
            continue
        excerpt = " ".join(w.get("text", "").split())[:120]
        print(messages.t("detect.result_window", label=w.get("label"),
                         skor=w.get("ai_assistance_score") or 0, potongan=excerpt))
        shown += 1
        if shown >= max_windows:
            break


def cmd_detect(args):
    global _KEY_FILE, _PROJECT_DIR
    _KEY_FILE = args.key_file
    cfg = load_config(args.dir)
    _PROJECT_DIR = cfg["_akar"]

    if args.estimate:
        texts = collect_texts(args, cfg)
        contents = [t for _, t in texts]
        use_bulk = len(texts) > 1 and not args.single
        units, price = estimate_cost(contents, use_bulk)
        mode = "bulk" if use_bulk else "single"
        print(messages.t("detect.estimate_texts", jumlah=len(texts),
                         kata=sum(len(t.split()) for t in contents)))
        print(messages.t("detect.estimate_cost", unit=units, harga=price, mode=mode))
        return 0

    if not (args.balance or args.models):
        _language_warning(cfg)
        if not getattr(args, "eksperimen", False) and not _confirm_spend():
            print(messages.t("detect.cancelled"))
            return 0

    if args.balance:
        r = request("GET", "/balance")
        print(messages.t("detect.balance_available", nilai=r.get("available_balance_usd", "?")))
        print(messages.t("detect.balance_purchased", nilai=r.get("purchased_balance_usd", "?")))
        print(messages.t("detect.balance_subscription",
                         nilai=r.get("subscription_included_balance_usd", "?")))
        return 0

    if args.models:
        r = request("GET", "/models")
        print("\n".join(r.get("models", [])))
        return 0

    texts = collect_texts(args, cfg)
    contents = [t for _, t in texts]
    use_bulk = len(texts) > 1 and not args.single
    units, price = estimate_cost(contents, use_bulk)

    model = args.model or cfg.get("pangram_model", "pangram-4")
    results = {}

    if use_bulk:
        items = [{"id": name, "text": content} for name, content in texts]
        r = bulk(items, model, args.timeout)
        for item in r.get("items", []):
            results[item.get("id", str(item.get("index")))] = item.get("result")
        for failed in r.get("failed_items", []):
            results[failed.get("id", str(failed.get("index")))] = {"stage": "STAGE_FAILED", "error": failed.get("error")}
    else:
        for name, content in texts:
            results[name] = task(content, model, args.dashboard_link, args.timeout)

    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        for name, result in results.items():
            print_summary(name, result, args.top)

    out = cfg["_akar"] / args.out
    out.mkdir(parents=True, exist_ok=True)
    path = out / (time.strftime("%Y%m%d-%H%M%S") + ".json")
    path.write_text(json.dumps({"model": model, "results": results}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(messages.t("detect.raw_results", path=path))
    return 0


def _language_warning(cfg):
    language = (cfg.get("language") or "").lower()
    if language in SUPPORTED_LANGUAGES:
        return
    name = language or messages.t("detect.language_unset")
    print(messages.t("detect.warn_unsupported", nama=name))
    print()


def _confirm_spend():
    """Ask before spending credit; a non-interactive caller needs --eksperimen."""
    print(messages.t("detect.confirm_intro"))
    if not sys.stdin.isatty():
        print(messages.t("detect.confirm_noninteractive"))
        return False
    try:
        answer = input(messages.t("detect.confirm_prompt")).strip().lower()
    except EOFError:
        return False
    return answer in ("y", "ya")


def register(sub):
    p = sub.add_parser(
        "detect",
        help=messages.t("help.detect.help"),
        description=(
            messages.t("help.detect.description")),

        epilog=(
            messages.t("help.detect.epilog")
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--text", help=messages.t("help.detect.text"))
    p.add_argument("--file", help=messages.t("help.detect.file"))
    p.add_argument("--chapter", type=int, help=messages.t("help.detect.chapter"))
    p.add_argument("--all", action="store_true", help=messages.t("help.detect.all"))
    p.add_argument("--model", help=messages.t("help.detect.model"))
    p.add_argument("--key-file", help=messages.t("help.detect.key-file"))
    p.add_argument("--models", action="store_true", help=messages.t("help.detect.models"))
    p.add_argument("--balance", action="store_true", help=messages.t("help.detect.balance"))
    p.add_argument("--estimate", action="store_true", help=messages.t("help.detect.estimate"))
    p.add_argument("--single", action="store_true", help=messages.t("help.detect.single"))
    p.add_argument("--dashboard-link", action="store_true", help=messages.t("help.detect.dashboard-link"))
    p.add_argument("--json", action="store_true", help=messages.t("help.detect.json"))
    p.add_argument("--top", type=int, default=3, help=messages.t("help.detect.top"))
    p.add_argument("--timeout", type=int, default=300, help=messages.t("help.detect.timeout"))
    p.add_argument("--out", default="output/deteksi", help=messages.t("help.detect.out"))
    p.add_argument("--eksperimen", action="store_true",
                   help=messages.t("help.detect.eksperimen"))
    p.set_defaults(func=cmd_detect)
