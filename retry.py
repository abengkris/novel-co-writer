# language: en
"""Bounded retry with exponential backoff and jitter for provider failures.

Transient failures — HTTP 429 and 5xx, timeouts, connection errors, malformed
JSON — are retried a bounded number of times; permanent failures (400, 401,
403, 404) are raised on the first attempt. The delay doubles from ``BASE_DELAY``
up to ``MAX_DELAY`` and carries jitter so retries cannot synchronise.
"""

import json
import random
import socket
import time
import urllib.error

RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})
MAX_ATTEMPTS = 3
BASE_DELAY = 0.5
MAX_DELAY = 8.0


def retryable(exc):
    """True when the failure is transient and another attempt may help.

    No getattr on the exception: on Python 3.9 ``HTTPError.__getattr__``
    delegates to a closed temp file and raises KeyError for unknown names.
    """
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in RETRYABLE_STATUS
    if isinstance(exc, (urllib.error.URLError, socket.timeout, TimeoutError,
                        ConnectionError)):
        return True
    if isinstance(exc, json.JSONDecodeError):
        return True
    return False


def delay_for(attempt, base=BASE_DELAY, cap=MAX_DELAY, rng=None):
    """Exponential backoff with jitter for a 1-based attempt: 50-100% of the step."""
    rng = rng or random.random
    raw = min(cap, base * (2 ** (attempt - 1)))
    return raw * (0.5 + rng() / 2)


def call(fn, attempts=None, sleep=None, rng=None):
    """Run ``fn``; retry transient failures up to ``attempts`` total attempts.

    A ``KeyboardInterrupt`` (the author cancelling) is never retried. The last
    failure is re-raised as-is so the caller can turn it into an actionable
    message.
    """
    sleep = sleep or time.sleep
    attempts = max(1, int(attempts or MAX_ATTEMPTS))
    for i in range(1, attempts + 1):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - classification decides
            if i >= attempts or not retryable(e):
                raise
            try:
                e.close()  # release the HTTPError response before retrying
            except (AttributeError, OSError):
                pass
            sleep(delay_for(i, rng=rng))
    raise AssertionError("unreachable")
