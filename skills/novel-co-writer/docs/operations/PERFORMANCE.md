# Performance baseline (U-004)

Measured with `python3 scripts/perf_probe.py --json` on a synthetic
60-chapter novel (200 sentences per chapter), this machine, 2026-12-22.

| Metric | Before | After |
|---|---:|---:|
| `GET /api/check` (`check` in-process) | 6.0 s | 4.0 s |
| `/api/bootstrap` payload | 178.5 KB | 49.4 KB |
| `translations` part of bootstrap | 167.0 KB | 37.9 KB |
| `/api/bootstrap` cold | 0.96 s | 0.87 s (0.27 s warm) |
| `build` (pandoc, 60 chapters) | 43.4 s | 43.4 s (unchanged) |

What changed:

- `check_style` compiled `\b<word>\b` and called `findall` + `search` twice
  per word; it now does one `finditer` per word, and the unique-opener check
  no longer runs two `findall`s per sentence.
- `/api/bootstrap` ships only the `ui.*` message keys — the page never calls
  `t()` with anything else (202 of 1156 keys; the rest are terminal text).
- `_system_fonts()` (an `fc-list` subprocess, ~0.4 s) is cached per process.
- A job now reports `elapsed` and, for `check` only, `progress: {done, total}`
  counted from the real `== bab-NN.md | ...` lines — never an estimate.

Not done: no async processing was introduced (no evidence it is needed; one
heavy job runs at a time and the rest queue). `build`/`pdf` time is dominated
by pandoc/xelatex and was not optimised.
