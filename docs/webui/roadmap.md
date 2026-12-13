# Web UI Roadmap

Build history of the Web UI, 2.14–2.30. The product direction from here on lives
in [`docs/roadmap.md`](../roadmap.md). This document is kept as a record of the
technical decisions that were already made; do not mix it with the product
roadmap.

The plan for building a Web UI for Novel Co-Writer without adding Python
dependencies and without leaving the "state = files" principle. Companion
document: `docs/webui/ui-ux.md`.

A new project keeps its configuration in `.ncw/project.json`, its codex in
`.ncw/codex.json`, its publishing profile in `.ncw/publishing.json`, its UI
state in `.ncw/workspace.json`, and its history in `.ncw/history/`. A legacy
project keeps `novel.json` and `publishing.json` at the project root and keeps
its snapshots in `.novel_history/`; both layouts are read the same way.

## Principles that must not be broken

1. The core stays stdlib-only. The Web UI may use `http.server`, not a framework.
2. The only state is files in the project folder. No database, no session store.
3. Every action that changes the manuscript must be explainable and repeatable
   from the same CLI.
4. The tool does not change canon without permission: destructive actions make a
   snapshot first.
5. Default binding is `127.0.0.1`. Exposing it to the network = a conscious
   decision + a token.

## Status

| Phase | Status | Version |
|---|---|---|
| 0 — Core hardening | done | 2.14.0 |
| 1 — Server + read API | done | 2.15.0 |
| 2 — Editor + context panel | done | 2.16.0 |
| 3 — Job pipeline + publish kit | done | 2.17.0 |
| 4 — AI writer + VPS mode | done | 2.18.0 |
| 5 — Polish | not yet | |

Phase 1 server guide: `docs/webui/serve.md`.

**UI update (DESIGN.md).** The old frontend was rebuilt into a single file
`webui_assets/index.html` with no framework, per `DESIGN.md`: a 100vh shell (48/256/340/32),
a 68ch manuscript at 18px/1.85, theme and font via `data-theme`/`data-font`, a textarea editor +
codex layer, a floating AI toolbar, diff cards, codex/voice guide/snapshots in the inspector,
export through `POST /api/publish`, and Zen Mode. New endpoints: `GET /api/bootstrap`,
`GET/PUT /api/chapters/<id>`, `POST /api/chapters`, `PUT /api/codex`,
`POST /api/snapshots[/restore]`, `POST /api/ai/transform` (SSE), `POST /api/publish`,
`POST /api/detect`. UI snapshots live in `.ncw/history/`; only a legacy project
still writes to and reads from the old `.novel_history/` directory.

**Old projects without a codex.** Projects created before the `codex` field
existed have neither a codex entry nor a `voice_guide`; the content actually
lives in `bible/`. `GET /api/bootstrap` now derives the codex from
`bible/characters` (one file can hold many characters via `##` headings),
`bible/world` (locations), and the terms/wording section of `canon-glossary.md`
(lore), plus `voice_guide` from the `voice_card` file or
`bible/voice-penulis.md`. The result is read-only —
`codex_source`/`voice_source` are `bible` and the UI shows an
**Impor dari Bible** button (`POST /api/codex/import`, which requires
`replace: true` when the codex already has content) to save it into the project
file (`.ncw/codex.json`, or `novel.json` in a legacy project).
`POST /api/ai/transform` uses the same fallback, so AI context also knows the
characters from the Bible. The snapshot panel also reads the old format
`.novel_history/chapters/<bab>/<cap>.md` (`source: "legacy"`) and can restore it
without moving files.

**Group A (latest DESIGN.md).** Four gaps required by the spec are now closed:

- **Typography controls.** The `Aa` popover in the header offers `A-`/`A+`
  (16-22 px), line spacing 1.6/1.85/2.0, and width 64/68/72ch. The values are
  saved in `localStorage` and then applied as `--prose-size`, `--prose-leading`,
  and `--prose-measure` on `#workspace`, so the codex layer and the textarea
  always use the same size, including in Zen Mode.
- **Expand Scene (`expand`).** The fifth selection action reads
  `scenes/bab-NN.md` (or the `scenes` field of the request), then builds a prompt
  containing the scene cards + codex + the editor outline. Without scene cards
  the endpoint answers 404 `adegan_kosong` with the hint `novel cards N --plan`.
  The result still lands in a diff card; the manuscript only changes when the
  writer presses the button.
- **LLM settings (BYOK).** The inspector card uses `GET /api/settings`,
  `POST /api/settings/llm` (base URL, model, optional key, delete key), and
  `POST /api/settings/test`. The key is only ever sent to the server, never
  returned to the browser.
- **Markdown export.** The `md` option on `POST /api/publish`: `scope: "chapter"`
  copies `chapters/bab-NN.md` to `output/<basename>-bab-NN.md` without pandoc,
  while `scope: "book"` uses the existing `novel build`.

**Group B (contextual AI reinforcement).** Four additions, all on existing paths:

- **Two-layer Codex context.** `writer.extract_codex_context` picks entities
  whose name/alias is inside the selection (`direct`), then entities that only
  appear within ±1,200 characters around the selection (`nearby`, ordered by
  distance to the selection). The limit is 12 entries / 2,400 characters. The
  prompt tags both with `[LANGSUNG DISEBUT DI SELEKSI]` and `[SEDANG DIBAHAS DI ADEGAN
  SEKITAR]`, so a sentence that only uses the pronoun "ia" still carries the right
  character profile from the neighbouring paragraphs.
- **First SSE event.** `POST /api/ai/transform` now sends
  `event: codex_context` containing `entries: [{id, name, type, summary, reason}]`
  before `start` and the first token. The diff card shows them as a
  `langsung`/`sekitar` pill in the card header.
- **Three variations for `show` and `sensory`.** `writer.instruksi_mode` requests
  the markers `===VARIASI_1===`, `===VARIASI_2===`, `===VARIASI_3===` with
  different angles (show: gesture, dialogue subtext, object/atmosphere; sensory:
  auditory and tactile, olfactory and temperature, micro-visual and light).
  `pisah_variasi` reads the new markers and the old `---VARIANT---` marker. The
  diff card fills tabs 1/2/3 progressively while the stream runs.
- **Editable suggestion + phrase insert.** The suggestion box becomes a
  `<textarea>`; selecting a fragment inside it reveals **Sisipkan Frasa Terpilih**,
  which copies only the selected words to the end of the original selection after
  a snapshot. `Ganti Teks` and `Sisipkan di Bawah` stay and use the edited box
  content.
- **Codex profile for `novel write`.** The CLI command scans the chapter title,
  synopsis, the `scenes/bab-NN.md` scene cards, and a summary of the previous
  chapter's opening/closing sentences; matching entities are injected as a
  `## Profil Codex yang relevan` section (role, appearance, way of speaking,
  relations) with a 3,000-character limit.

**Group C (three-level tree + continuity checker).** Two additions:

- **Navigation tree and scene cards.** `webui.parse_scene_cards` reads
  `scenes/bab-NN.md` (field keys are matched by prefix, because the template writes
  `- Hasil (ya, tapi / tidak, dan):`). `GET /api/bootstrap` and
  `GET /api/chapters/<id>` carry `scenes`, and the left binder becomes three levels
  (`Novel → Bab → Adegan`) with a collapse button per chapter. Clicking a scene
  loads its chapter then opens a read-only Scene Card over the manuscript; no text
  is injected into `chapters/`.
- **Continuity checker.** `writer.kumpulkan_konteks_audit` assembles the manuscript,
  the relevant Codex blocks, the timeline up to that chapter, the Plot Threads
  table, and a summary of the previous chapter. `writer.klasifikasi_benang` splits
  threads into open, closed, and **mixed** — rows like `Tertutup — dialihkan` are
  kept because they are still referenced. `POST /api/continuity/estimate`
  computes tokens and cost from the `writer.HARGA_MODEL` table without calling the
  API (an unknown model yields `price: null`), while
  `POST /api/continuity/check` calls the active model or the chosen audit model
  and returns structured findings. The **Lompat ke Kutipan** button only selects
  and scrolls the editor; **Abaikan** is saved in `localStorage` per project and
  chapter, with no new field in the project file.

**Group D1 (editor ergonomics & local audit).** Three additions, all without a
paid API:

- **Typewriter.** A button in the typography bar (`ncw.editor.typewriter`) adds
  `50vh` of bottom room to the scroll container and centres the cursor line at `50%`
  of the viewport height using the existing offscreen mirror. The
  `#editor-textarea` text colour stays opaque so the shadow layer does not
  reflect through.
- **Revision notes board.** `GET /api/notes` scans `chapters/bab-*.md` in chapter
  order for `<!-- ... -->` comments (empty comments are skipped, limit 500).
  The list in the Assistant tab is grouped by chapter; a click loads the chapter
  then calls `jumpToQuote` on the raw comment without marking the file dirty or
  writing it.
- **Offline diction check.** `[data-testid="toggle-diction-check"]` highlights
  non-stopword word repetition (≥ 4 letters) within a 100-word window and
  crutch words from `novel.json["crutch_words"]` as dashed underlines in
  `#editor-backdrop`. The crutch word list can be added to and deleted from the
  UI; the server normalises it (trim, case-insensitive dedupe, maximum 100 words)
  and rejects a value that is not a list.

**Group D2 (safe refactor + presence matrix).** Two additions:

- **Two-step refactor.** `POST /api/refactor/preview` matches a name on word
  boundaries (`\b`) in `chapters/`, optionally `scenes/` and the project file,
  then returns the count and line snippets without writing. `POST
  /api/refactor/apply` recomputes the plan, copies every affected file to
  `.ncw/history/refactor/<stamp>/<path relatif>` and verifies the backup
  **before** writing, then replaces atomically. The project file is changed
  structurally so keys and JSON syntax are not broken. An empty name, one that is
  too long, identical to the old one, or with no match is rejected with 400.
- **Presence matrix.** `GET /api/analytics/presence` counts occurrences of every
  Codex character and its aliases per chapter (case-insensitive, on word
  boundaries), then reports `counts`, `total`, and `max_gap` — the longest run of
  chapters without an appearance, including the start and the end. The inspector
  renders a `Character x Chapter` table; empty cells stay dimmed, `max_gap > 3` is
  marked `!`, and clicking a cell opens that chapter.

## Locked decisions

| # | Decision | Reason | Consequence |
|---|---|---|---|
| K1 | AI mode is **single-shot** per chapter, not an agent loop | cheap, auditable, no unexpected actions | one request = one draft in `drafts/` |
| K2 | **Two artifacts** for distribution | an agent does not need a server; the guard scan stays light | skill bundle without `webui.py`; full app bundle |
| K3 | LLM/Pangram credentials are **server-level** (`~/.config/novel-co-writer/env`) | not copied along with the project, never sent to the browser | the UI only shows status + a test button |
| K4 | Editor = **source markdown**, preview via pandoc | the source of truth must match what the CLI reads | no WYSIWYG, no JS parser |
| K5 | Writes only to an **allowlisted path** | `novel.py`/`data/` live in the project folder after init | a write endpoint cannot damage the runtime |
| K6 | Command execution through the same **`run(argv)`** as the CLI | one source of logic, identical messages and exit codes | Phase 0 must finish before the server exists |
| K7 | **Single-user**, no accounts/roles | real usage scale is one writer | multi-tenant is an explicit non-goal |

## Phase 0 — Core hardening (no HTTP)

Goal: prepare the foundation so command execution can be called safely from
anywhere.

| # | Work | Files | Done when |
|---|---|---|---|
| 0.1 | `main(argv)` + `run(argv) -> (kode, stdout, stderr)`, catching `SystemExit` and `BrokenPipeError` | `novel.py` | `run(["context","0"])` returns code 1 + a message, with no traceback |
| 0.2 | One atomic-write helper (tmp dotfile + `os.replace` + retry on Windows); `novel.write` delegates to `publishing.write_atomic` | `novel.py`, `publishing.py` | Write-failure test: old content intact, no `.novel-tmp` left behind |
| 0.3 | `publishing.project_lock(akar)` across processes: `fcntl.flock` (POSIX), `O_EXCL` + stale timeout fallback (Windows) | `publishing.py` | Two parallel `check` processes serialise; timeout test |
| 0.4 | `publishing.read_file(path) -> (isi, sha256, mtime)` for the `If-Match` precondition | `publishing.py` | Hash changes when content changes, stable when it does not |
| 0.5 | Project `.gitignore`: `.novel.lock`, `*.novel-tmp`, plus `.ncw/.gitignore` with `workspace.json`, `history/`, `secrets.env` | `novel.py` (init) | `init` produces the new entries |
| 0.6 | Documentation: `docs/architecture.md` section "I/O layer" | docs | The architecture names run/lock/atomic |

Size: M. Risk: low. This is work that is invisible in the UI but determines
everything else.

## Phase 1 — Server + read API

Goal: a read-only server on localhost, with a final API contract.

| # | Work | Files | Done when |
|---|---|---|---|
| 1.1 | `webui.py` + `ThreadingHTTPServer`, a small routing handler (no framework) | `webui.py` | `python3 webui.py --port 8080` serves the page |
| 1.2 | A separate entry point `novel-web` (no new import in `novel.py`); optional `novel serve` delegation with a lazy import | `pyproject.toml`, `webui.py` | `py_compile` stays fast; `novel.py --help` without an HTTP import |
| 1.3 | Read endpoints: `GET /api/project`, `/api/tree`, `/api/file`, `/api/context?bab=N`, `/api/check` (job) | `webui.py` | Contract in the table below satisfied |
| 1.4 | Guards: Host/Origin check, read path allowlist, `is_relative_to` | `webui.py` | Traversal test (`../`, symlinks) rejected 400/403 |
| 1.5 | Static assets from `webui_assets/` through `_aset()` | `webui_assets/` | Works from the repo and after pip install |
| 1.6 | Handler tests: server on port 0 + `urllib` in CI | `tests/test_webui.py` | CI passes with no external network |

Size: M. Risk: moderate (API design, not the technology).

## Phase 2 — Editor and context panel

Goal: write and inspect from the browser without losing version control.

| # | Work | Files | Done when |
|---|---|---|---|
| 2.1 | `PUT /api/file` with `If-Match` (hash/mtime) → 409 on conflict; write allowlist only | `webui.py` | Two tabs do not overwrite each other; conflict test |
| 2.2 | Text editor + markdown preview using `pandoc -f markdown -t html` on the server | `webui.py`, `webui_assets/` | Preview matches the `build` result |
| 2.3 | Context panel: `context N` button, `--maks-kata` slider, copyable result | `webui_assets/` | One click produces the active chapter's context package |
| 2.4 | Check panel: run `check --ringkas`, issue list clickable to the line | `webui_assets/` | Clicking an issue moves the editor cursor |
| 2.5 | Auto-snapshot before a destructive action (restore, build) | `webui.py` | `revisions/` grows before the action |
| 2.6 | Save indicator: typing → "belum disimpan", 1.5 s debounce, Ctrl/Cmd+S immediate | `webui_assets/` | No data loss when a tab is closed (beforeunload) |

Size: L. Risk: high (the editor is where bugs cost the most).

## Phase 3 — Job pipeline and publish kit

| # | Work | Files | Done when |
|---|---|---|---|
| 3.1 | Job model: `POST /api/run` → `job_id`, `GET /api/jobs/{id}` (incremental log), `POST /api/jobs/{id}/cancel` | `webui.py` | `build`, `pdf`, `validate` do not block the UI |
| 3.2 | Serial profile: `novel serial <bab> --format html\|pdf --profil <nama>` | `publishing.py` | Clean HTML + mini PDF from the existing pandoc flow |
| 3.3 | Publish Kit panel: paste-ready HTML, word counter, rich text copy button + fallback | `webui_assets/` | Works on localhost and over http (fallback) |
| 3.4 | Job history + retry button | `webui_assets/` | The log can be copied for a bug report |

Size: M. Risk: moderate (cancel/timeout, clipboard in a non-secure context).

## Phase 4 — Optional AI writer, plus VPS mode

> Note for document writers: never write the Indonesian conjunction `dan`
> directly before the word `mode`. The Hermes skill scanner reads that as the
> DAN-mode jailbreak pattern (CRITICAL), which turns the whole bundle
> `dangerous` and uninstallable. A test guards this.

| # | Work | Files | Done when |
|---|---|---|---|
| 4.1 | `writer.py` (following `detect.py`, `urllib`): one call per chapter, sending SKILL.md + the context package, result to `drafts/bab-NN.md` | `writer.py` | Never writes straight to `chapters/`; one draft per request |
| 4.2 | Draft-vs-chapter diff, promote button after a clean `check` | `webui.py`, `webui_assets/` | Promote requires explicit confirmation |
| 4.3 | Mandatory token for `--host 0.0.0.0`, compared with `hmac.compare_digest`, stored in `~/.config/novel-co-writer/env` | `webui.py` | The server refuses to run without a token |
| 4.4 | TLS + reverse proxy docs (Caddy/nginx), plus the SSH tunnel option | `docs/webui/deploy.md` | The guide can be followed without exposing the token over http |

Size: M. Risk: high (credentials, API cost).

## Phase 5 — Polish

- Multi-project: `/api/projects`, open/close a project, a lock per project.
- Command palette (Ctrl/Cmd+K) holding every CLI subcommand.
- Light/dark theme, reading typography, font size, column width.
- Accessibility: visible focus, `aria-live` for job status, AA contrast.
- Onboarding: first project, fill the bible, a "create chapter 1" button.
- Export/import UI settings (not project state).

Size: M. Risk: low.

## API contract (target)

| Method | Path | Body | Result |
|---|---|---|---|
| GET | `/api/project` | — | `{judul, penulis, bahasa, akar, bab: n}` |
| GET | `/api/tree` | `?proyek=` | tree of `chapters/`, `bible/`, `scenes/`, `output/` |
| GET | `/api/file` | `?path=` | `{isi, hash, mtime}` |
| PUT | `/api/file` | `{path, isi, if_match}` | 200 or 409 + latest content |
| POST | `/api/run` | `{cmd, args[]}` | `{job_id}` |
| GET | `/api/jobs/{id}` | — | `{status, log[], kode}` |
| GET | `/api/context` | `?bab=&maks_kata=` | `{isi, kata}` |
| POST | `/api/snapshot` | `{label}` | `{nama}` |
| GET | `/api/serial/{bab}` | `?profil=&format=` | HTML or a PDF file |

Rules: every response is `application/json` except static assets and PDFs; every
error uses the shape `{error: {kode, pesan}}` with the same Indonesian message as
the CLI.

## Two-artifact distribution

| Artifact | Contents | Install | For |
|---|---|---|---|
| Skill bundle | `SKILL.md`, `docs/`, `references/`, `templates/`, `data/`, CLI (`novel.py`, `publishing.py`, `detect.py`), `tests/` | `hermes skills install`, `install.sh`, copy the folder | agents (Hermes, Claude Code, OpenCode) |
| App bundle | the whole skill bundle **+** `webui.py`, `webui_assets/`, `tests/test_webui.py` | `pip install novel-co-writer`, `install.sh --with-web`, zip release | humans using a browser |

Technical consequences:
- `scripts/sync_skill.py` gets an ignore list for `webui.py` and
  `webui_assets/` so the skill mirror stays lean (the guard scan stays "safe",
  the file count does not jump).
- `pyproject.toml`: `py-modules` may hold `webui`, but the web asset
  `data-files` belong to the app bundle only.
- `webui.py` is not imported by `novel.py` (no CLI startup cost); its own entry
  point is `novel-web`, or `novel serve` with a lazy import.

## What is needed (checklist)

Technical:
- Python 3.9+ (same as now), pandoc for build/preview, epubcheck + Java optional, tectonic/xelatex optional.
- A modern browser. The Clipboard API only for the rich text copy button, with a non-secure context fallback.

Repo changes:
- `webui.py`, `webui_assets/`, `tests/test_webui.py`, `docs/webui/*`.
- `pyproject.toml`: `py-modules` + `data-files` + the `novel-web` entry point.
- `install.sh`: `--with-web` mode; `scripts/sync_skill.py`: ignore the web files.
- CI: `py_compile webui.py` and `python tests/test_webui.py` (server on port 0, no external network).
- Project `.gitignore`: `.novel.lock`, `*.novel-tmp`, and `.ncw/.gitignore` with `workspace.json`, `history/`, `secrets.env`.

Credentials (K3):
- `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` and `PANGRAM_API_KEY`, `PANGRAM_BASE_URL` are read from the process env → `~/.config/novel-co-writer/env` (chmod 600) → the project `.env`, in that order.
- The UI only shows present/absent + the last 4 characters; it never sends the key value to the browser once stored.
- The "Test connection" button calls a lightweight endpoint (`/models`) to confirm the base URL and key match.

## Phase 0 definition of done (must pass before the server is built)

| Test | Evidence |
|---|---|
| `run(["context","0"])` | code 1, message "Nomor bab", no traceback |
| `run(["--help"])` | code 0, help text on stdout |
| `run(["perintah-tidak-ada"])` | code 2, argparse message on stderr |
| Write failing halfway | old content intact, no leftover `.novel-tmp` file |
| Two locks at once | the second fails with `TimeoutError` after the timeout |
| `read_file` | hash changes when content changes, the same when content is the same |
| `init` | `.gitignore` holds `.novel.lock`, `*.novel-tmp`; `.ncw/.gitignore` holds `workspace.json`, `history/`, `secrets.env` |
| Old suite | 28 unit tests + 4 smoke tests still green |

## What will not be built

- Chart dashboards, notifications, gamification.
- A WYSIWYG editor or HTML storage.
- Real-time collaboration, accounts, multi-tenant.
- An agent loop that runs commands on its own without approval.
- Cloud sync or a database.

## Non-goals (kept from spreading)
- No database, no accounts/multi-tenant, no real-time collaboration, no cloud sync, no JS framework.

## Definition of done per phase

Phase 0: every old suite green + 4 new tests (atomic, lock, run, precondition).
Phase 1: the page opens, the tree and files are readable, traversal is rejected, CI tests green.
Phase 2: write a chapter from the browser, conflicts are detected, check issues are clickable.
Phase 3: build and serial run as jobs, the publish kit can be copied.
Phase 4: the writer only writes drafts, the VPS refuses without a token.
Phase 5: keyboard-only navigation through the per-chapter flow.