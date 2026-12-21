# language: en
"""Usage ledger: one line per LLM call — model, tokens, cost, outcome.

Records live in ``.ncw/usage.jsonl`` (local, not synced). A record never holds
the prompt, the manuscript text, or a credential: only counts, the model name,
the kind of call, and whether it succeeded. Cost is ``None`` with
``cost_source: "unknown"`` when the model price is not in the table.
"""

import json
import time
from pathlib import Path

import project_paths
import tokens as token_mod

SCHEMA = "novel-co-writer/usage@1"
FILE = "usage.jsonl"


def path_of(akar):
    return Path(akar) / ".ncw" / FILE


def entries(akar):
    p = path_of(akar)
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("schema") == SCHEMA:
            out.append(data)
    return out


def _redact(text, secret):
    text = str(text or "")[:300]
    if secret and len(secret) >= 4:
        text = text.replace(secret, "***")
    return text


def _cost(model, usage, estimated):
    """``(usd_or_None, source)`` — price known from the model table or unknown."""
    import writer  # lazy: writer imports this module
    harga = writer.harga_model(model)
    if not harga:
        return None, "unknown"
    if usage and usage.get("prompt_tokens") is not None:
        masuk = usage.get("prompt_tokens") or 0
        keluar = usage.get("completion_tokens") or 0
    elif estimated:
        masuk = estimated.get("input") or 0
        keluar = estimated.get("output") or 0
    else:
        return None, "unknown"
    return writer.perkiraan_biaya(masuk, keluar, harga), "estimated"


def record(akar, kind, model, usage=None, estimated=None, ok=True,
           error="", chapter="", secret=""):
    """Append one call record; returns the record (never raises on write)."""
    harga, sumber = _cost(model, usage, estimated)
    row = {
        "schema": SCHEMA,
        "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "kind": str(kind or ""),
        "model": str(model or ""),
        "provider": token_mod.provider_of(model),
        "chapter": str(chapter or ""),
        "ok": bool(ok),
        "error": _redact(error, secret),
        "usage": usage if isinstance(usage, dict) and usage else None,
        "estimated": estimated if isinstance(estimated, dict) and estimated else None,
        "cost_usd": harga,
        "cost_source": sumber,
    }
    try:
        p = path_of(akar)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return row


def summary(akar):
    """User-visible totals: calls, tokens (actual where known), cost, unknowns."""
    rows = entries(akar)
    total_in = total_out = 0
    actual_calls = 0
    unknown_cost = 0
    errors = 0
    by_model = {}
    for r in rows:
        u = r.get("usage") or {}
        if u.get("prompt_tokens") is not None:
            total_in += u.get("prompt_tokens") or 0
            total_out += u.get("completion_tokens") or 0
            actual_calls += 1
        else:
            e = r.get("estimated") or {}
            total_in += e.get("input") or 0
            total_out += e.get("output") or 0
        if r.get("cost_usd") is None:
            unknown_cost += 1
        if not r.get("ok"):
            errors += 1
        m = by_model.setdefault(r.get("model") or "-",
                                {"calls": 0, "cost_usd": 0.0, "unknown_cost": 0})
        m["calls"] += 1
        if r.get("cost_usd") is None:
            m["unknown_cost"] += 1
        else:
            m["cost_usd"] = round(m["cost_usd"] + r["cost_usd"], 6)
    total_cost = sum(r.get("cost_usd") or 0 for r in rows)
    return {"schema": SCHEMA, "calls": len(rows), "actual_usage_calls": actual_calls,
            "tokens": {"input": total_in, "output": total_out},
            "cost_usd": round(total_cost, 6), "unknown_cost_calls": unknown_cost,
            "errors": errors, "by_model": by_model,
            "path": str(path_of(akar))}
