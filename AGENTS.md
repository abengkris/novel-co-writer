# AGENTS.md

Novel Co-Writer is a Python 3.9+ stdlib-only CLI (`novel.py`) and local Web UI
(`webui.py`, one inline HTML file) for writing novels: split story bible, voice/fact
checks, rewrite kits, export to Markdown/DOCX/EPUB, optional E2EE sync. No pip
dependencies except the `sync` extra (`cryptography`). No linter/formatter is
configured; `tests/test_bahasa.py` and `tests/test_help_bahasa.py` are the style gates.

## Layout

- Root modules are the package (`py-modules` in `pyproject.toml`, 26 modules):
  `novel.py` (CLI), `publishing.py`, `detect.py`, `writer.py`, `webui.py`, `tui.py`,
  `messages.py`, `project_paths.py`, `sync_client.py`, `sync_merge.py`, `onboarding.py`,
  `story.py`, `findings.py`, `arc.py`, `dialogue.py`, `scene.py`, `timeline.py`,
  `voice.py`, `emotion.py`, `revision.py`, `context.py`, `tokens.py`, `retry.py`,
  `usage.py`, `dashboard.py`, `ai_eval.py`.
- `data/messages/{id,en}.json` message catalogs; `templates/`, `references/`, `docs/`
  (English), `webui_assets/index.html` (the whole UI), `tests/` (plain `unittest`).
- `skills/novel-co-writer/` and `.claude/skills/novel-co-writer/` are GENERATED mirrors.
- `examples/demo-novel/` is a fixture project; `docs/commands.md` documents every command.

## Run

```bash
python3 novel.py init ./buku --title "Title" --author "Name" --lang en
python3 webui.py --dir ./buku --port 8080      # --port 0 picks a free port
NOVEL_WEB_TOKEN=<16+ chars> python3 webui.py --dir ./buku --host 0.0.0.0 --port 8080
```

`pandoc` is required for `build`/`smoke.sh`; `epubcheck`+Java and LaTeX are optional
(their steps skip themselves).

## Build & test (run from repo root)

```bash
python3 -m py_compile *.py
python3 scripts/sync_skill.py --check     # after edits: python3 scripts/sync_skill.py
python3 tests/test_novel.py               # also test_help_bahasa.py test_webui.py test_writer.py
python3 tests/test_bahasa.py              # code-language gate; test_assets.py, test_kontras_webui.py
bash tests/smoke.sh                       # plus detect_smoke.sh planning_smoke.sh install_smoke.sh get_smoke.sh
```

`tests/test_vis_webui.py` measures real layout in Chromium and skips itself when
Playwright is absent; install it in a venv OUTSIDE the repo and run that venv's python.
CI matrix is Python 3.9–3.14, so stay 3.9-compatible (no `tomllib`, no `X | Y` types).

## Release (tag = PyPI publish)

Bump the version in `novel.py` (`VERSION`), `pyproject.toml`, and `SKILL.md` (a test
enforces all three agree), run `python3 scripts/sync_skill.py`, turn `## Unreleased` in
`CHANGELOG.md` into `## X.Y.Z — YYYY-MM-DD`, commit, then
`git tag -a vX.Y.Z -m "Novel Co-Writer X.Y.Z"` and push `main` + the tag. The tag runs
`test.yml` and `publish.yml` (PyPI Trusted Publishing); a version number cannot be
reused, so a wrong upload means bumping again. See `docs/publish.md`.

## Conventions

- Terminal messages and UI labels go through `messages.t("key")` with the key in BOTH
  `data/messages/id.json` and `en.json` (`KatalogBahasaTest` fails otherwise). Default
  language is `id`; `--lang`/`NOVEL_LANG` select it. Never hardcode terminal/UI text.
- Files marked `# language: en` must use English public identifiers; `test_bahasa.py`
  rejects Indonesian names there. Contract names are frozen: CLI commands/flags, JSON
  keys, `/api/` paths, CSS classes, DOM ids, `localStorage` keys, `bab-NN.md`, `.ncw/`.
- Docs, `CHANGELOG.md`, and commit messages are English. Commit style: short imperative,
  prefixes like `fix(scope):`, `feat:`, `docs:`, `ci:`, `test:`, `release:`.
- CLI subcommands: handler returns an int exit code, registered in `main()` or
  `publishing.register()`, documented in `docs/commands.md`.
- Web UI is strictly one self-contained `webui_assets/index.html` (inline style/script),
  no external script or CDN (`test_tanpa_kerangka_luar`). Add `data-testid` hooks for
  new controls; tests read the HTML as text and assert on ids/markers.
- Project data lives in `.ncw/` (`project.json`, `codex.json`, `publishing.json`,
  `workspace.json`, `history/`, `secrets.env`); `project_paths.py` alone decides `.ncw/`
  vs legacy root `novel.json`. Legacy projects must keep working unchanged.
- Tests are plain `unittest` run as scripts (`python3 tests/x.py`), no pytest, no deps;
  `tests/_fixtures.py` handles `.ncw/` vs legacy paths.

## Announcements

Nostr is a low-volume feed (policy v2): announce a `vX.Y.Z` release, a finished
roadmap milestone, a security note, or one headline user-visible feature (at
most one per week, at merge only). Never announce a PR opened, a routine PR
merge, or a commit — see `docs/operations/NOSTR_ANNOUNCEMENTS.md` `## Rules`.
Post with `nostr-post "<English text>"` (local signer; the text is the only
argument, so flags like `--help` get published literally) and log the event id
in the ledger before considering it done.

## Pitfalls

- Never hand-edit `skills/novel-co-writer/` or `.claude/skills/novel-co-writer/`; they are
  overwritten by `scripts/sync_skill.py`. `webui.py`, `tests/test_webui.py`, and
  `webui_assets/` are deliberately NOT mirrored into the skill bundle.
- `python -m <module>` from the repo root puts cwd first on `sys.path` and shadows the
  installed package; verify a built wheel/sdist from outside the repo (`docs/publish.md`).
- Slow suites: `test_webui.py` ~3.5 min, `test_vis_webui.py` ~3 min, `test_novel.py` ~1 min.
  CI's smoke job runs only `test_novel`, `test_help_bahasa`, `test_webui`, `test_writer`,
  and the 5 smoke scripts; run `test_bahasa`, `test_assets`, `test_sync_*`, `test_tui`,
  `test_kontras_webui` yourself when touching those areas.
- `--lang` placed before the subcommand sets terminal language; `--lang` on `init`/`adopsi`
  sets the book language and does not change messages.
- Runtime resources (`data/`, `templates/`, `webui_assets/`) are shipped via
  `[tool.setuptools.data-files]` in `pyproject.toml` and `MANIFEST.in`; a new file
  pattern must be added there or the wheel omits it.
