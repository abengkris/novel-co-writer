# Contributing

Thanks for wanting to help. This project is small and deliberately has no external Python dependencies.

## Requirements

- Python 3.9 or newer.
- `pandoc` for build.
- `epubcheck` and Java for EPUB validation, optional.
- xelatex, lualatex, or tectonic for PDF, optional.

## Setup

```bash
git clone <url> novel-co-writer
cd novel-co-writer
bash tests/smoke.sh
```

The smoke test creates a temporary project and runs init, doctor, build, package, report, and validate when available.

## Running tests

Unit tests are plain `unittest`, no dependencies:

```bash
python3 tests/test_novel.py
python3 tests/test_webui.py
```

`tests/test_vis_webui.py` is the exception: it measures the real layout in
Chromium and skips itself when Playwright is missing. Install it outside the repo
so the project stays dependency-free:

```bash
python3 -m venv ~/.venvs/ncw-vis
~/.venvs/ncw-vis/bin/pip install playwright
~/.venvs/ncw-vis/bin/python -m playwright install chromium
~/.venvs/ncw-vis/bin/python tests/test_vis_webui.py
```

CI runs the same file in the `visual` job, so a layout regression fails the build
instead of hiding behind the skip.


All the following commands need only Python 3.9+ (and `pandoc` for build/smoke). Run them from the repo root:

```bash
# Unit test (stdlib unittest)
python3 tests/test_novel.py
python3 tests/test_webui.py
python3 tests/test_writer.py
python3 tests/test_roadmap.py

# Smoke test
bash tests/smoke.sh          # init, doctor, build, package, report, validate
bash tests/detect_smoke.sh
bash tests/planning_smoke.sh
bash tests/install_smoke.sh  # test install.sh in a temporary directory

# Check the skill mirror sync
python3 scripts/sync_skill.py --check
```

`tests/test_webui.py` runs the server on a random port; some of its tests are skipped
(`skip`) on non-POSIX platforms. `epubcheck`/Java (EPUB validation) and LaTeX (PDF) are
optional — without them, the related steps are skipped automatically.

## Code style

- Only the Python standard library.
- Code, comments, and docstrings in English. Terminal and UI text is bilingual (`id`/`en`) and **must go through `messages.t()`** — there is no hardcoded terminal text. Default `id` (the flip to `en` is planned for 3.0); `novel init` offers a language choice. See the owner decision 2026-12-12 in `docs/roadmap.md` (K-1).
- Function, class, and variable names in English. Contract names are frozen: CLI commands, JSON keys, `/api/` paths, CSS classes, DOM ids, `localStorage` keys, project file names.
- Do not put absolute paths.
- Do not add dependencies without a strong reason.
- Do not write novel prose or sentences into code.

## Adding a feature

1. Write a function that returns an integer exit code.
2. Register the subcommand in `main()` or `publishing.register()`.
3. Add a section in `docs/commands.md`.
4. Add a test in `tests/smoke.sh` if it does not slow it down.
5. Run `bash tests/smoke.sh`.

## Documentation

- English documents: `README.md`, `docs/**`, and `SKILL.md`. `README.en.md` was deleted after its contents were absorbed (owner decision 2026-12-12).
- The `description` in the `SKILL.md` frontmatter stays in English so agents can find it easily.
- Every new command must have an example and exit code in `docs/commands.md`.
- Behaviour changes must go into `CHANGELOG.md`.

## Commits

Short messages, imperative sentences, in English:

```
Add the report command
Fix the epubcheck JAR detection
```

One commit, one purpose. Do not mix a large refactor with a small fix.

## Pull request

Include:

- What changed and why.
- The commands used to test.
- The output of `tests/smoke.sh`.
- The accompanying documentation changes.

## Reporting a bug

Include:

- The command that was run.
- The full output, not an excerpt.
- The result of `python3 novel.py doctor`.
- Python version and operating system.

## License

By contributing, you agree that your contribution is licensed under MIT, like this project.

## Syncing the skill package

The repo root is the source of truth. The package imported by the MCP Market lives in `skills/novel-co-writer/`, with a Claude Code copy in `.claude/skills/novel-co-writer/`.

After changing `SKILL.md`, `novel.py`, `publishing.py`, `detect.py`, `data/`, `templates/`, `references/`, `docs/`, `examples/`, or `tests/`, run:

```bash
python3 scripts/sync_skill.py
```

Do not edit `skills/novel-co-writer/` or `.claude/skills/novel-co-writer/` directly; changes will be overwritten. CI runs `python3 scripts/sync_skill.py --check`.
