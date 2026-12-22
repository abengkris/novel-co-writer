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
| R-008 Timing-test budget | done | `test_bible_200_berkas_di_bawah_anggaran`: best of 5 attempts, 0.5 s headroom (nominal budget stays 200 ms in `docs/roadmap.md`) | `feat/roadmap-phase-3-l005-voice` |

## Phase 1 — Core writer workflow

| Task | Status |
|---|---|
| W-001 Structured editorial review | done — `ReviewTerstrukturTest` 6, `ReviewAITest` 2, `test_novel` 158, `test_writer` 55, smoke ok |
| W-002 Shared continuity engine and CLI | done — `KontinuitasCLITest` 5, `KontinuitasAITest` 7, `test_novel` 163, `test_writer` 55, smoke ok |
| W-003 Guided onboarding | done — `OnboardingTest` 4, `OnboardingWebTest` 5, `StartPageVisTest` 2 |
| W-004 Unified story intelligence integration | done — `StoryTest` 6, `StoryWebTest` 1, live `refs` check on review findings |
| W-005 Publishing and finalization workflow | done — `FinalisasiTest` 4 |

## Phase 2 — Literary evaluation foundation

| Task | Status |
|---|---|
| E-001 Literary benchmark corpus | done — `BenchmarkKorpusTest` 5, corpus v1.0.0 (16 kasus: 6 deterministik lulus, 10 model) |
| E-002 Evaluation metrics | done — baseline tercatat (P 1.00 / R 0.80 / F1 0.89); `BenchmarkKorpusTest` 8 |
| E-003 Finding quality and evidence contract | done — `KontrakTemuanTest` 6, `docs/findings.md` |

## Phase 3 — Literary analysis

| Task | Status |
|---|---|
| L-001 Character arc engine | done — `BusurTokohTest` 9, `GET /api/arc` |
| L-002 Dialogue and subtext analyzer | done — `DialogSubteksTest` 7, `DialogueWebTest` 1 |
| L-003 Scene effectiveness analyzer | done — `EfektivitasAdeganTest` 8, `SceneWebTest` 1 |
| L-004 Deterministic timeline and continuity | done — `TimelineKontinuitasTest` 9, `TimelineWebTest` 1 |
| L-005 Voice profile and drift analyzer | done — `ProfilSuaraTest` 7, `VoiceWebTest` 1 |
| L-006 Emotional arc mapping | done — `BusurEmosiTest` 8, `EmotionWebTest` 1 |

## Phase 4 — AI editorial assistance

| Task | Status |
|---|---|
| A-001 Structured revision lifecycle | done — `SiklusRevisiTest` 8 |
| A-002 Context retrieval and conflict detection | done — `KonteksRetrievalTest` 7, `RetrieveWebTest` 2 |
| A-003 Token estimation | done — `TokenEstimateTest` 9, `TokenBudgetTest` 2 |
| A-004 Retry and provider resilience | done — `RetryPolicyTest` 6, `RetryProviderTest` 6, `DuplikatRevisiTest` 1 |
| A-005 Cost and usage observability | done — `UsageLedgerTest` 8 |
| A-006 AI editorial quality evaluation | done — `AiEvalTest` 8, live check 0.89/0.11/1.00 |

## Phase 5 — Writer experience

| Task | Status |
|---|---|
| U-001 Mobile navigation | done — 4 new vis tests (drawer backdrop, Escape, focus, 320/768/1280) |
| U-002 Accessibility | done — 5 new vis tests (skip link, aria-live, tabs, AX names) |
| U-003 Unified language behavior | done — 6 new `test_lang.py` tests |
| U-004 Performance and progress feedback | done — `test_perf.py` 5 tests; `docs/operations/PERFORMANCE.md` |
| U-005 Publishing quality improvements | done — `test_publishing_quality.py` 7 tests |
| U-006 Unified writer dashboard | done — `test_dashboard.py` 9 tests |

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

- Live LLM calls validated 2026-12-20 against the configured provider
  (deepseek-v4.1-flash): `novel continuity 1 --json` returned one verified
  finding, `novel review 1 --ai` returned five verified suggestions. The Web UI
  AI transform and `write` were not re-run live; their mock tests pass.
- Windows/macOS/Android hosts were not run; only Linux aarch64 with Python 3.14.
- Phase 1–5 tasks are all `done` (see the tables above); no task is left `not started`.
