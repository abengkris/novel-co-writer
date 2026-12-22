# Running the Web UI

Phase 1 (read) and Phase 2 (write) are available: view the project structure,
read and edit files, preview markdown, assemble a context package, run `check`,
make snapshots, and browse file history with a restore button.

A new project keeps its metadata in `.ncw/project.json` and its UI state in
`.ncw/workspace.json`. A legacy project still keeps `novel.json` at the project
root; the server reads either layout.

## Run

```bash
# from a repo clone
python3 webui.py --dir ./buku --port 8080

# after pip install -e .
novel-web --dir ./buku --port 8080

# random port (chosen by the OS), useful for tests
python3 webui.py --dir ./buku --port 0
```

Open `http://127.0.0.1:8080/`. Without `--dir`, the server uses the current
directory and refuses to start when the folder is not a project (it has neither
`.ncw/` nor `novel.json`).

The server can also be built from Python: `webui.make_server(dir, host, port,
token)` returns the `ThreadingHTTPServer`, and `webui.make_handler(ctx, token,
host_diizinkan)` builds the request handler.

## Exposing it to the network (at your own risk)

The default is `127.0.0.1` only. For a VPS:

```bash
NOVEL_WEB_TOKEN=$(openssl rand -hex 24) \
  python3 webui.py --dir ./buku --host 0.0.0.0 --port 8080
```

Rules the server enforces:

- A non-localhost host without a token → the server refuses to start (code 2).
- A token under 16 characters → rejected.
- Every `/api/*` needs `Authorization: Bearer <token>`; static pages stay open.
- The `Host` header is validated (anti DNS-rebinding); a strange host gets 421.
- Every response carries `Content-Security-Policy`: script and style only from
  `'self'` plus the sha256 hash of the page's single inline `<script>` and
  `<style>` (no `unsafe-inline`, no `unsafe-eval`), `frame-ancestors 'self'`,
  `object-src 'none'`, `base-uri 'none'`. `X-Frame-Options: SAMEORIGIN` covers
  older browsers and `X-Content-Type-Options: nosniff` is always set. The cloud
  PWA frames its own copy of the editor, not this server, so no extra origin is
  allowlisted.
- The token belongs in `~/.config/novel-co-writer/env` with `chmod 600`, not in
  the project `.env`.
- Without TLS, the token travels in clear text. Put the server behind a reverse
  proxy (Caddy/nginx) or reach it through an SSH tunnel:

```bash
ssh -L 8080:127.0.0.1:8080 user@vps
```

## Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/` | the UI page |
| GET | `/api/project` | title, author, language, chapter count, root, `target_kata`, word threshold |
| GET | `/api/bootstrap` | one-call boot payload: project, chapters, bible, workspace, settings, snapshots, fonts, message catalogs |
| GET | `/api/chapters/{id}` | one chapter: `isi`, hash, mtime, words, scene markers |
| PUT | `/api/chapters/{id}` | `{isi, if_match}` → 200 or 409; snapshots the old text first |
| POST | `/api/chapters` | create the next chapter file (`bab-NN.md`) |
| GET | `/api/tree` | files per group + word count |
| GET | `/api/bible` | character, place, and term cards for the Bible panel |
| GET | `/api/file?path=` | file content + sha256 + mtime (read allowlist) |
| PUT | `/api/file` | `{path, isi, if_match}` → 200 or 409 |
| PUT | `/api/codex` | save the derived codex (novel metadata + codex) |
| POST | `/api/codex/import` | import a derived codex; `replace: true` when one exists |
| PUT | `/api/workspace` | save the portable UI state (theme, font, active chapter, AI disclosure) |
| GET | `/api/preview?path=` | HTML from pandoc (or text mode when pandoc is missing) |
| GET | `/api/unduh?path=&unduh=1` | send an `output/` file (pdf, epub, docx, html, json, md, txt, css) |
| GET | `/api/notes` | inline revision notes (HTML comments) per chapter |
| GET | `/api/retrieve?chapter=1` | relevance-first context pack with sources, conflicts, and budget cuts |
| GET | `/api/emotion` | emotional arc map from `bible/emotional-arc.md` |
| GET | `/api/voice?chapter=bab-01` | voice profile and per-chapter drift comparison |
| GET | `/api/timeline?chapter=bab-01` | deterministic timeline and continuity checks |
| GET | `/api/scene?chapter=bab-01` | scene plan cards and scene effectiveness candidates |
| GET | `/api/dialogue?chapter=bab-01` | dialogue and subtext candidates for one chapter |
| GET | `/api/arc` | character arcs: declared fields, chapters, turning points, findings |
| GET | `/api/story` | unified story index: entities with stable ids, timeline, plot threads, scenes |
| GET | `/api/dashboard` | writer dashboard: project, chapters, findings, story, revisions, readiness |
| GET | `/api/onboarding` | guided onboarding state: `eligible`, `step`, `done`, `skipped`, `answers` |
| POST | `/api/onboarding` | apply the answers for the current step, or `{skip: true}` to finish |
| GET | `/api/analytics/presence` | character presence per chapter from the codex |
| GET | `/api/check` | check output + `rinci.bab[].masalah[]` |
| GET | `/api/context?bab=&maks_kata=` | output of `novel context N --cetak` |
| GET | `/api/history?path=` | list of history versions |
| GET | `/api/history?path=&versi=` | the content of one version |
| POST | `/api/history/restore` | `{path, versi, if_match}`; snapshot first |
| POST | `/api/snapshots` | `{chapter, text}`: save one chapter snapshot |
| POST | `/api/snapshots/restore` | `{name, source, if_match}`: restore a chapter snapshot |
| POST | `/api/snapshot` | `{label}` |
| GET | `/api/settings` | LLM/Pangram key status (no values) |
| POST | `/api/settings/llm` | save base URL, model, API key to the server config |
| POST | `/api/settings/test` | connection test (`/models`) |
| GET | `/api/pdf/engine` | available PDF engine and its install command |
| GET | `/api/projects` | project folders under the allowed roots |
| POST | `/api/open` | switch the active project folder (must be inside the roots) |
| POST | `/api/promote` | `{bab, if_match}`: drafts/bab-NN.md → chapters/ |
| POST | `/api/publish` | `{format, scope, chapter, validate, font}` → export under `output/` |
| POST | `/api/detect` | AI detection via Pangram (experimental) |
| POST | `/api/ai/transform` | SSE stream of an AI rewrite (needs an LLM key and `ai_disclosure`) |
| POST | `/api/continuity/estimate` | token/cost estimate for the continuity audit (never calls the LLM) |
| POST | `/api/continuity/check` | continuity audit findings (needs an LLM key) |
| POST | `/api/refactor/preview` | preview a rename/replace across the project files |
| POST | `/api/refactor/apply` | apply the rename/replace |
| POST | `/api/run` | `{cmd, args[]}` → 202 `{id}` |
| GET | `/api/jobs` | the last 10 jobs |
| GET | `/api/jobs/{id}` | status + incremental log + `elapsed`; `progress: {done, total}` for `check` jobs |
| POST | `/api/jobs/{id}/cancel` | stop a running job |

Examples:

```bash
curl -s localhost:8080/api/project | head
curl -s "localhost:8080/api/context?bab=2&maks_kata=800"
curl -s -H "Authorization: Bearer <token>" localhost:8080/api/check
```

Every response is `application/json` except pages and assets. Errors look like:

```json
{"error": {"kode": "path_di_luar_proyek", "pesan": "Path berada di luar folder proyek."}}
```

(`path_di_luar_proyek` = "path outside the project"; the `pesan` text is the
Indonesian message the CLI prints.)

## AI: one chapter draft

The AI tab uses `novel write`, one call per chapter:

1. Fill in Base URL, model, and API key in the AI tab → Save. The values are
   stored in `~/.config/novel-co-writer/env` (mode 600) and are never sent back
   to the browser.
2. Pick a chapter (in the Publish tab), set the word target, click **Tulis draf bab**.
3. The server runs a `write` job; the draft lands in `drafts/bab-NN.md`.
4. For PDF output, the panel shows **Buka PDF** and **Unduh PDF**. Both fetch the
   file through `GET /api/unduh` (a blob, so they keep working once a token is in
   play), not by opening the file path directly.
5. **Promote ke chapters/** copies the draft into `chapters/`, makes a
   `sebelum-promote` snapshot, saves the old version to history, then runs `check`.

A draft never overwrites `chapters/` without the promote step. If `check` finds a
voice/fact problem, the check job exits with code 1 and the job panel shows the
findings.

VPS guide: `docs/webui/deploy.md`.

## Check tab

`GET /api/check` runs `check --ringkas` then splits its output. A finding that
names `baris N` (line N) is shown with that line quoted; clicking the finding
opens the chapter and highlights the line (on a phone it switches to the Write
screen). Statistical findings stay non-clickable.

## Bible tab

The Bible tab shows cards from `bible/characters/`, `bible/world/`, and
`bible/canon-glossary.md` without leaving the editor. Click a card to read the
file summary in the panel; the editor content and the active file do not change.
The **Buka berkas** button moves the editor to that bible file, explicitly.

`GET /api/bible` only sends the name, path, line number, and a one-line summary.
The full content is loaded through `/api/file` when a card is opened, so the list
stays light: 200 cards are processed in under 200 ms.

## Long files

`GET /api/project` also sends `batas_kata_bab` (60,000) and `batas_segmen`
(10,000). Above `batas_segmen`, the editor loads the file in parts: the `⁂` scene
break is used first, then a part that is still too big is split at paragraph
boundaries. `PUT /api/file` still accepts one whole file; the editor stitches all
parts before saving, so the on-disk format does not change. Above
`batas_kata_bab` the editor shows a soft warning suggesting the chapter be split.

## File sidebar

The sidebar uses an accordion per group and a tree for subfolders:

- **Bab** is flat and open by default; **Bible** is open with its subfolders
  (`characters/`, `world/`, `riset/`) closed; **Keluaran** is open when there are
  ≤12 files; **Akar** is closed.
- Subfolders use a caret and indentation lines; depth follows the real directory
  (`output/serial/`, `bible/characters/`).
- Open/closed state is stored in `.ncw/workspace.json` (`binder_collapsed`) so it
  moves with the book folder; the browser `localStorage` keeps a copy as a
  fallback. The file being opened automatically opens its ancestor
  groups/folders.
- The **Saring berkas…** box filters across groups; while a filter is active,
  every matching group is opened without changing the saved state.

`GET /api/tree` sends `rel` (the path inside the group, e.g. `serial/bab-01.pdf`)
alongside `path`, `nama`, `jenis`, `teks`, and `kata`.

## Output

The **Keluaran** group shows every file in `output/`, not only markdown:
`buku.md`, `buku.docx`, `buku.epub`, `serial/bab-01.pdf`, `serial/bab-01.html`,
`laporan.md`, `konteks/*.md`, and `deteksi/*.json`.

- Text files (`.md`, `.txt`, `.json`, `.html`, `.css`, `.csv`, `.svg`) open in the
  editor like any other file, but cannot be saved from the editor because
  `output/` is read-only.
- Binary files (`.pdf`, `.epub`, `.docx`) open a summary panel with **Buka** and
  **Unduh** buttons, using `GET /api/unduh`.
- Other types (e.g. `.png`) are not served: `415 tipe_tidak_didukung` ("type not
  supported").

## Several projects

The server serves one active project, but can switch among projects that live in
the parent folder of the initial project (or in the `--allow` folder):

```bash
novel-web --dir ~/novel/buku-1 --allow ~/arsip/novel
```

- `GET /api/projects` lists the projects (folders with `.ncw/` or `novel.json`)
  under the allowed root; the root itself is listed too.
- `POST /api/open {"path": "..."}` switches the active project. A path outside
  the list is rejected 403, an empty path 400.
- A running job keeps using the project it was sent with; the file list and the
  editor follow the new project immediately.

The allowed root is **not** widened through the API, only through `--allow` at
start, so the server cannot be used to read arbitrary folders.

## Command palette and appearance

- `Ctrl+K` (or `Cmd+K`) opens the palette: context, check, build, serial, snapshot,
  write an AI draft, switch tab, switch project, theme, manuscript size. Up/down
  arrows to select, Enter to run, Esc to close.
- Theme: light, dark, or follow the system. Manuscript size 15-26 px. Both are
  saved in the browser `localStorage`, not in the project.
- Accessibility: a "Lewati ke editor" (skip to editor) link, `aria-live` on save
  and run status, `role="dialog"` + `aria-modal` on the palette, focus returning
  to the project button when the palette closes, and `prefers-reduced-motion`
  respected.

## On a phone

On screens ≤700 px the layout becomes three screens with a fixed bottom bar:

| Screen | Contents |
|---|---|
| Berkas | full-width chapter/bible/output list |
| Tulis | the editor only, no side panel |
| Panel | Context/Check/Publish/Bible/AI; file versions through the `⋯` menu |

Picking a file switches to the Write screen automatically. The bottom bar uses
the labels Naskah / Tulis / Alat and 48 px touch height.

The phone header is two rows and holds only frequently used actions:

| Row | Contents |
|---|---|
| 1 | the **N** monogram, project title (serif, ellipsis when long), `penulis · N bab` meta, **Simpan** button |
| 2 | **Pratinjau**, **Periksa**, and the **⋯** menu |

The ⋯ menu holds **Ekspor naskah** (md/docx/epub), **Cadangkan versi**, and the
**Palet perintah**. The project path moves to the title button's tooltip instead
of being displayed. Buttons do not stretch (width follows the label, 40 px high)
so the row stays compact. The editor uses full width, and the body gets bottom
padding the height of the bar plus `env(safe-area-inset-bottom)` so the footer is
not covered.

## Jobs and limits

`POST /api/run` only accepts an allowlisted command (`build`, `check`, `context`,
`serial`, `snapshot`, `package`, `report`, `review`, `cards`, `outline`, `pacing`,
`validate`, `pdf`, `write`) with arguments at most 120 characters, no newlines,
and only known flags. `init` and `detect` are deliberately rejected: `init` writes
a new structure, `detect` spends a third-party API credit.

A job runs as a `novel.py` subprocess with its own process group, so it can be
stopped and does not touch the server's `sys.stdout`. One heavy job runs at a
time; the rest queue. Logs are kept in memory (max 20 jobs) and are lost when the
server stops.

### Job timeout and cancellation

- **`NOVEL_JOB_TIMEOUT`** — the absolute time limit for one job, in seconds (default **300**).
- **`NOVEL_JOB_GRACE`** — the grace period between SIGTERM and SIGKILL, in seconds (default **5**).
- An empty, non-numeric, or ≤ 0 value is ignored and falls back to the default.

The timeout is **absolute** and starts counting **when the job begins executing**,
not when it enters the queue. When the limit is reached (or when the job is
cancelled through `POST /api/jobs/{id}/cancel`), the server sends **SIGTERM** to
the whole job process group, waits `NOVEL_JOB_GRACE`, then sends **SIGKILL** if
the process has not stopped. The process is then reaped and the pipe/reader
threads are cleaned up in a limited way so they do not hang.

Job status: `antre` → `jalan` → `selesai` | `gagal` | `dibatalkan` (queued →
running → done | failed | cancelled). A job that exceeds the timeout ends `gagal`
with `timeout: true`; a requested cancellation ends `dibatalkan`. When the
process dies at the same moment as the cancel request, `dibatalkan` is the status
used.

Platform limit: the timeout/grace/process-group flow above is tested on **POSIX
(Linux)**. Process group and process termination behaviour on Windows (and on
Android/FUSE filesystems) has not been fully verified — do not rely on the same
guarantees there.

## Editor and write limits

Writes are only allowed to `chapters/`, `scenes/`, `bible/`, `drafts/`,
`rewrite-kit/`, plus the root files `publishing.json` and `allowlist.txt`.
Runtime files (`novel.py`, `publishing.py`, `detect.py`, `webui.py`, `data/`,
`templates/`, the project file) cannot be overwritten from the browser.

Every `PUT` must include `if_match` holding the sha256 of the version being
opened. If the file changed elsewhere, the server replies 409 with the latest
content, and the UI offers Muat ulang / Timpa / Simpan salinan (reload /
overwrite / save a copy). Before overwriting, the old content is copied to
`.ncw/history/editor/<path>/<stempel>.md` (at most 20 versions per file). A legacy
project keeps the same files under `.novel-history/` instead.

The preview uses `pandoc -f markdown -t html` on the server, then the browser
sanitises the result (elements `script`, `iframe`, `object`, `style`, and `on*`
attributes are dropped) before inserting it into the DOM. There is no
client-side markdown library.

`GET /api/preview` returns that raw pandoc HTML without sanitising it. The
bundled editor no longer calls it; any consumer must sanitise the markup or
render it only inside a sandboxed iframe (`sandbox` without
`allow-scripts`). The `{"mode": "teks"}` response is plain text and safe to
insert with `textContent`.

## Read allowlist

Readable through the API: the contents of `chapters/`, `bible/`, `scenes/`,
`drafts/`, `rewrite-kit/`, `output/`, `revisions/`, the three root files
`novel.json`, `publishing.json`, `allowlist.txt`, and the three config files
`.ncw/project.json`, `.ncw/codex.json`, `.ncw/publishing.json`.

Not readable: `novel.py`, `publishing.py`, `detect.py`, `webui.py`, `data/`,
`templates/`, `.ncw/workspace.json`, `.ncw/history/`, `.ncw/secrets.env`, and every
hidden path (`.git`, `.novel_history`, `.novel-history`). A traversal attempt
(`../`) is answered 400.

## Deliberate limits

- One project per server process; to switch projects use `POST /api/open` (the
  project must be in an allowed folder). Running two novels at once needs two
  processes/ports.
- Command execution is serialised inside the process because `sys.stdout` is
  global; heavy jobs run one at a time, the rest queue.
- There is no form for the project file yet; it deliberately cannot be written
  from the editor.
- `detect` (Pangram) deliberately cannot be run from the UI to avoid accidental
  credit use; run it from the CLI.

## Tests

```bash
python3 tests/test_webui.py
```

The test runs the server on a random port, creates a temporary project, then
checks the page, the read API, tokens, traversal, a strange host, and the
`check`/`context` commands.