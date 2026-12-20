# Implementation Status

Snapshot of the autonomous evolution program (see
`docs/roadmap/AUTONOMOUS_EVOLUTION_ROADMAP.md`). Updated after every batch that
changes a status. "Evidence" names a command or test that was actually run.

Baseline: `main` at `9109162` (version 2.42.0), 2026-12-20.

## Phase 0 — Reliability and trust

| Task | Status | Evidence | Branch / commit |
|---|---|---|---|
| R-001 Baseline and regression inventory | done | baseline numbers in the roadmap; `docs/roadmap/*` created | `feat/roadmap-phase-0-reliability` |
| R-002 Flaky visual test | done | probe: `elementFromPoint` returns the control; `HeaderShellTest` 4 tests OK; full `test_vis_webui.py` OK | `feat/roadmap-phase-0-reliability` |
| R-003 CI test coverage | done | 14 suites (13 + `test_docs`) green locally, ≈85 s; CI step added to `test.yml` | `feat/roadmap-phase-0-reliability` |
| R-004 Response headers | done | `HeaderKeamananTest` 3 tests OK; Chromium probe: boot OK, no console errors | `feat/roadmap-phase-0-reliability` |
| R-005 Snapshot restore | done | `SnapshotIntegrityTest` 10 tests OK (success, rollback, journal) | `feat/roadmap-phase-0-reliability` |
| R-006 Timeline dedupe | done | `TimelineUpToTest` 2 tests OK; `novel context` uses `writer.timeline_up_to` | `feat/roadmap-phase-0-reliability` |
| R-007 Docs and roadmap | done | `test_docs.py` 3 tests OK; `test_roadmap.py`, `test_help_bahasa.py` OK | `feat/roadmap-phase-0-reliability` |

## Phase 1 — Author workflow

| Task | Status |
|---|---|
| W-001 Structured editorial review | not started |
| W-002 Continuity engine and CLI | not started |
| W-003 Guided onboarding | not started |
| W-004 Unified story intelligence | not started |
| W-005 Publishing workflow | not started |

## Phase 2 — Evaluation

| Task | Status |
|---|---|
| E-001 Benchmark corpus | not started |
| E-002 Metrics | not started |
| E-003 Finding quality contract | not started |

## Phase 3 — Literary intelligence

| Task | Status |
|---|---|
| L-001 Character arc tracking | not started |
| L-002 Theme and motif analysis | not started |
| L-003 Pacing and tension curves | not started |
| L-004 Dialogue attribution and voice | not started |
| L-005 Scene goal/conflict/outcome audit | not started |
| L-006 Revision impact analysis | not started |

## Phase 4 — AI assistance

| Task | Status |
|---|---|
| A-001 Provider abstraction and budgets | not started |
| A-002 Grounded suggestions | not started |
| A-003 Author-controlled revision loop | not started |
| A-004 Prompt/context transparency | not started |
| A-005 AI safety and refusal tests | not started |
| A-006 Evaluation of AI output | not started |

## Phase 5 — Experience

| Task | Status |
|---|---|
| U-001 Web UI editorial workflow | not started |
| U-002 Accessibility audit | not started |
| U-003 Unified language behavior | not started |
| U-004 Performance for long manuscripts | not started |
| U-005 Import/export interoperability | not started |
| U-006 Offline and sync honesty | not started |

## Test inventory (baseline + additions)

| Suite | Tests | Run by CI before | Run by CI now |
|---|---:|---|---|
| `test_webui.py` | 221 (+3) | smoke | smoke |
| `test_novel.py` | 152 (+3) | smoke | smoke |
| `test_writer.py` | 53 (+2) | smoke | smoke |
| `test_help_bahasa.py` | 3 | smoke | smoke |
| `test_vis_webui.py` | 38 (+1) | visual | visual |
| `test_assets.py` | 9 | no | smoke |
| `test_bahasa.py` | 7 | no | smoke |
| `test_conflict_drill.py` | 3 | no | smoke |
| `test_device_recovery.py` | 27 | no | smoke |
| `test_docs.py` | 3 (new) | — | smoke |
| `test_key_wrap.py` | 7 | no | smoke |
| `test_kontras_webui.py` | 3 | no | smoke |
| `test_ncw.py` | 19 | no | smoke |
| `test_publish.py` | 6 | no | smoke |
| `test_roadmap.py` | 7 | no | smoke |
| `test_sync_client.py` | 17 | no | smoke |
| `test_sync_lang.py` | 3 | no | smoke |
| `test_sync_merge.py` | 14 | no | smoke |
| `test_tui.py` | 5 | no | smoke |

The smoke job now installs `cryptography` (the `sync` extra) so the sync and
device-recovery suites run instead of skipping.

## Pending / not verified

- Live LLM calls (write, AI transform, continuity check) are not exercised:
  no API key is configured here. Deterministic and mock-based paths are tested.
- Windows/macOS/Android hosts were not run; only Linux aarch64 with Python 3.14.
- Phase 1–5 tasks are not started.
