# language: en
"""Token estimation with an honest label and a safe fallback.

There is no universal tokenizer: a provider tokenizer may be installed
(``tiktoken``) or not. When it is, ``count`` uses it; when it is not, the
heuristic below is used and the result says so. Every number carries a
``label`` — ``estimated`` or ``actual`` — and estimates are a range, not a
point: no false precision.
"""

import math
import re

SCHEMA = "novel-co-writer/tokens@1"

# Rough characters-per-token for the Latin script, per provider family.
CHARS_PER_TOKEN = {"openai": 4.0, "anthropic": 3.8, "google": 4.0,
                   "deepseek": 4.0, "default": 4.0}
_CJK = re.compile(r"[\u2e80-\u9fff\uac00-\ud7af\uff00-\uffef]")


def provider_of(model):
    """Provider family from a model name; ``default`` when unknown."""
    name = str(model or "").lower()
    for key in ("openai", "anthropic", "google", "deepseek"):
        if key in name:
            return key
    if name.startswith(("gpt", "o1", "o3", "o4")):
        return "openai"
    if "claude" in name:
        return "anthropic"
    if "gemini" in name:
        return "google"
    return "default"


def heuristic(text, model=""):
    """Character-based estimate: CJK one token per char, Latin by provider."""
    t = str(text or "")
    if not t:
        return 0
    cjk = len(_CJK.findall(t))
    rest = len(t) - cjk
    return max(1, math.ceil(cjk + rest / CHARS_PER_TOKEN[provider_of(model)]))


def _tokenizer(text, model):
    """Count with tiktoken when it is installed and knows the model; else None."""
    try:
        import tiktoken  # optional dependency
    except ImportError:
        return None
    try:
        return len(tiktoken.encoding_for_model(model or "gpt-4o").encode(str(text)))
    except Exception:  # noqa: BLE001 - unknown model or bad encoding
        return None


def count(text, model=""):
    """Estimated token count: tokenizer if available, else the heuristic."""
    t = str(text or "")
    if not t:
        return 0
    found = _tokenizer(t, model)
    if found is not None:
        return found
    return heuristic(t, model)


def detail(text, model=""):
    """A labelled estimate: tokens, a range, method, and provider."""
    t = str(text or "")
    found = _tokenizer(t, model)
    method = "tokenizer" if found is not None else "heuristic"
    n = found if found is not None else heuristic(t, model)
    if not t:
        return {"tokens": 0, "low": 0, "high": 0, "label": "estimated",
                "method": method, "provider": provider_of(model), "chars": 0}
    if method == "tokenizer":
        return {"tokens": n, "low": n, "high": n, "label": "estimated",
                "method": method, "provider": provider_of(model), "chars": len(t)}
    return {"tokens": n, "low": max(1, int(n * 0.8)), "high": int(n * 1.25) + 1,
            "label": "estimated", "method": method,
            "provider": provider_of(model), "chars": len(t)}


def actual(usage):
    """Label provider ``usage`` numbers as actual (or None when absent)."""
    if not isinstance(usage, dict) or not usage:
        return None
    return {"prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "total_tokens": usage.get("total_tokens"),
            "label": "actual", "source": "provider"}
