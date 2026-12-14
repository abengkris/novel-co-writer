# Installation and Usage

Novel Co-Writer is a skill built on `SKILL.md` plus a Python CLI. An agent that can read files and run a shell gets the full feature set. An agent that can only read text can still use the guidance, but cannot run `build`, `validate`, or `pdf`.

## Requirements

| Tool | Required | For |
|---|---|---|
| Python 3.9+ | Yes | CLI |
| pandoc | Yes | md/docx/epub build |
| epubcheck + Java | No | validate |
| xelatex, lualatex, or tectonic | No | pdf |
| Pangram API key | No | detect |

## One-line install

```bash
curl -fsSL https://novelcowriter.com/get.sh | sh
```

The URL 308-redirects to `get.sh` in the `novel-co-writer` repository, so the script
stays versioned in git and nothing is copied to the server per release.

The script picks pipx if present and otherwise builds a venv under `~/.local`,
links `novel` and `novel-web` into `~/.local/bin`, and prints the `PATH` line if
that directory is not on it. `--dry-run` shows the plan without doing it.
Read the script first if you prefer:
`curl -fsSL https://raw.githubusercontent.com/abengkris/novel-co-writer/main/get.sh`.

## pipx (recommended)

```bash
pipx install novel-co-writer
pipx install "novel-co-writer[sync]"   # plus the E2EE sync extra
novel --version
novel init ./buku --title "Judul" --author "Nama"
novel-web --dir ./buku --port 8080
```

pipx keeps the CLI in its own virtual environment and links `novel` and
`novel-web` onto PATH. No system Python is modified, so this is the shortest
path on Debian, Ubuntu, and any Python 3.12+ install.

## pip install

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install novel-co-writer       # from PyPI
pip install .                     # from a local clone, normal use
pip install -e .                  # from a local clone, development
novel --version
```

A bare `pip install novel-co-writer` against the system Python fails with
`error: externally-managed-environment`. That is PEP 668: Debian/Ubuntu (and
Python 3.12+) refuse to modify the OS Python. Use pipx or a venv.
`--break-system-packages` is not needed for anything here and can damage the
system Python. If `python3 -m venv` says "ensurepip is not available", install
`apt-get install python3-venv` first.

Do not use `--no-build-isolation` in a freshly created venv: the venv does not
have `setuptools` yet, so the build fails with `BackendUnavailable`. Let the
default build isolation run; `setuptools` is downloaded automatically.

If you do not want to wait for a PyPI release, install straight from the repo at a
specific tag:

```bash
pipx install "git+https://github.com/abengkris/novel-co-writer.git@v2.39.0"
```

The package installs two commands: `novel` and `novel-web`. Because the modules
are top-level (not a package), `templates/`, `data/`, and `webui_assets/` are
shipped as data-files to `share/novel-co-writer/` in the Python prefix. Both are
found by `project_paths.data_share_dirs()`: first next to the module (repo), then
in Python's "data" scheme. That scheme differs across distros — on Debian/Ubuntu
`pip` puts data-files in `/usr/local/share`, not `/usr/share`.

If `novel init` complains that the template is not found on a non-editable
install, the data-files did not come along — reinstall without `--no-data` and
make sure `pip show -f novel-co-writer` lists `share/novel-co-writer/templates`.

## MCP Market

MCP Market imports a single skill folder, not the whole repo. The skill package is at:

```text
https://github.com/abengkris/novel-co-writer/tree/main/skills/novel-co-writer
```

Paste that URL into **Skills → Add skill → Import from GitHub**. That folder has `SKILL.md` at its root, plus `data/`, `templates/`, `references/`, `docs/`, `examples/`, and `tests/`.

The same copy is in `.claude/skills/novel-co-writer/` for Claude Code. Both are generated from the repo root.

The repo root is not a skill folder for MCP Market. The repo root is the source of the project, CI, and the sync script.

## Repo, skill, and novel project

Three different things:

| Location | Contents |
|---|---|
| Repo root | Main source, README, CI, `scripts/sync_skill.py` |
| `skills/novel-co-writer/` | Neutral skill package for MCP Market and other agents |
| `.claude/skills/novel-co-writer/` | Copy of the package for Claude Code |
| Novel project | `chapters/`, `bible/`, `assets/`, `output/`, `scenes/` created by `novel init` |

`chapters/` and `bible/` are not part of the skill package. What is in the skill package is `templates/chapters/` and `templates/bible/` for creating a new project.

After changing a skill file in the repo root, run:

```bash
python3 scripts/sync_skill.py
```

CI checks whether the two copy folders are still in sync.

## Install per agent

| Agent | Target | Command |
|---|---|---|
| OpenCode | `~/.config/opencode/skills/novel-co-writer` | `./install.sh ~/.config/opencode/skills` |
| Claude Code | `~/.claude/skills/novel-co-writer` | `./install.sh ~/.claude/skills` |
| Hermes | `~/.hermes/skills/creative/novel-co-writer` | `./install.sh ~/.hermes/skills/creative` |
| Other agents | each agent's skill folder | copy `skills/novel-co-writer/` |

The `SKILL.md` content is the same for every agent. Only the install location differs.

## Universal method

```bash
git clone https://github.com/abengkris/novel-co-writer.git
cd novel-co-writer
./install.sh ~/.config/opencode/skills
```

Change the target to suit the agent. The destination folder must have `SKILL.md` at its root, not a nested folder.

## OpenCode

Global:

```bash
git clone https://github.com/abengkris/novel-co-writer.git \
  ~/.config/opencode/skills/novel-co-writer
```

Or:

```bash
git clone https://github.com/abengkris/novel-co-writer.git /tmp/ncw
/tmp/ncw/install.sh ~/.config/opencode/skills
```

Start a new session, then invoke `@novel-co-writer` or ask the agent to use that skill. OpenCode can run the whole CLI.

## Claude Code

```bash
mkdir -p ~/.claude/skills
git clone https://github.com/abengkris/novel-co-writer.git \
  ~/.claude/skills/novel-co-writer
```

For a single project only, install at `.claude/skills/novel-co-writer` inside the project repo.

Claude Code has a shell, so `check`, `build`, `validate`, and `pdf` can run.

## Claude.ai

Claude.ai accepts a skill via upload, not a direct clone.

1. From inside the repo folder:

```bash
zip -r novel-co-writer.zip .
```

2. Open Settings, then Capabilities, then Skills.
3. Upload `novel-co-writer.zip`.
4. Make sure `SKILL.md` is at the zip root, not inside an extra subfolder.

Claude.ai does not run shell commands on your computer. That means this skill is useful for writing guidance, but `build`, `validate`, `pdf`, and `detect` cannot run there. For the full pipeline, use Claude Code, OpenCode, or Hermes.

## Hermes

The fastest way, via Skills Hub:

```bash
hermes skills install abengkris/novel-co-writer/skills/novel-co-writer
```

The three-part identifier (`owner/repo/skill-folder`) downloads the entire skill folder, including `novel.py`, `data/`, `templates/`, and `docs/`. Do not use a raw `SKILL.md` URL: a URL path downloads only `SKILL.md` plus the supporting files linked inside it, so the `novel.py` CLI is left out and the skill becomes unusable.

Or clone manually:

```bash
mkdir -p ~/.hermes/skills
git clone https://github.com/abengkris/novel-co-writer.git \
  ~/.hermes/skills/novel-co-writer
```

Or put it under a category:

```bash
git clone https://github.com/abengkris/novel-co-writer.git \
  ~/.hermes/skills/creative/novel-co-writer
```

Restart the Hermes session. Hermes has a shell, so the whole CLI is usable.

## Other agents

- **Cursor, Codex, Gemini CLI, Windsurf, and other agents:** find the agent's skill or rules directory, then copy this folder into it. Make sure `SKILL.md` is read.
- **Without skill support:** run the CLI from a terminal. An agent with shell access can also call `python3 novel.py`.
- **MCP:** Novel Co-Writer is not an MCP server. What has MCP is Pangram, at `https://www.pangram.com/mcp`.

## Building the package (wheel & sdist)

To build distribution artifacts (without publishing), you need the `build` module (`pip install build`) alongside `setuptools>=77`. Run from the repo root:

```bash
python3 -m build            # produces dist/novel_co_writer-<version>.tar.gz (sdist) and *.whl
```

Before publishing anything, **check the artifact contents** — the data-files must be included so `novel init` finds `templates/` and `data/` on a non-editable install:

```bash
# wheel contents: make sure share/novel-co-writer/ is present
python3 -m zipfile -l dist/novel_co_writer-*.whl | grep -E "share/novel-co-writer/(templates|data|webui_assets)"

# sdist contents: make sure templates/ and data/ are included
tar tzf dist/novel_co_writer-*.tar.gz | grep -E "/(templates|data)/"
```

If the assets do not appear, check `pip show -f novel-co-writer` on the test install and make sure `[tool.setuptools.data-files]` in `pyproject.toml` covers those folders. This procedure does **not** upload or publish anything; publishing (e.g. `twine upload`) is outside the scope of this document.

## Verification

```bash
python3 ~/.config/opencode/skills/novel-co-writer/novel.py --help
```

Create a trial project:

```bash
python3 ~/.config/opencode/skills/novel-co-writer/novel.py \
  init /tmp/demo-novel --title "Demo" --author "Nama"
python3 ~/.config/opencode/skills/novel-co-writer/novel.py \
  --dir /tmp/demo-novel doctor
```

`init` does not copy code into the project. The project uses `novel` from the
installation, so there is one copy of the code and one upgrade path. If the
project must stand alone, use `init --vendored`; that option copies the code and
`data/`.

## Usage flow

```bash
# new project
novel init ./buku --title "Judul" --author "Nama" --lang id
cd buku

# fill in the bible, then write chapters in chapters/

novel check
novel build
novel validate
novel pdf
novel report
novel package
novel kit 6
novel riset 6
novel detect --chapter 1
```

| Command | Function |
|---|---|
| `check` | Voice, facts, KBBI/EYD |
| `build` | md, docx, epub |
| `validate` | epubcheck |
| `pdf` | Print PDF |
| `report` | Manuscript report |
| `pitch` | Logline, blurb, synopsis, query |
| `package` | Front and back matter |
| `kit` | Rewrite scaffold |
| `snapshot` | Backup and restore |
| `cold-read` | File for a new reader |
| `cards` | Scene cards and plan |
| `outline` | Chapter and whole-book outline |
| `pacing` | Whole-book pacing blueprint |
| `review` | Chapter review checklist |
| `riset` | Research ledger |
| `detect` | Pangram AI detection |

## Open as an Obsidian vault

The project root is the vault root. Point Obsidian at the book folder (Open folder
as vault): `chapters/`, `bible/`, and `output/` then show up directly as Markdown
notes, so chapters can be written in Obsidian without another tool.

Configuration lives in `.ncw/`, following the `.obsidian/` pattern: one hidden
folder at the root that `novel` reads and that does not disturb the vault. It holds
`project.json` (metadata and `uuid`), `publishing.json`, `codex.json`,
`workspace.json` (UI state), `history/` (snapshots), and `secrets.env`.

`.ncw/.gitignore` already covers `workspace.json`, `history/`, and `secrets.env`;
there is no need to add them to Git manually. What stays committed is
`project.json`, `publishing.json`, and `codex.json`, so the book configuration
travels with the machine.

File names in `chapters/` are a contract: `bab-01.md`, `bab-02.md`, and so on.
Renaming or moving them into a subfolder makes `check`, `promote`, `pancingan`,
and `build` fail to find them.

A legacy project without `.ncw/` still works: its configuration is read from
`novel.json` and `publishing.json` in the root folder.

## Updating

```bash
cd ~/.config/opencode/skills/novel-co-writer
git pull
```

A new project does not store code, so just update the skill folder or package.
An old project created before 2.31 still uses its own copy; update every file it
needs, or recreate it with `init --vendored`:

```bash
cp ~/.config/opencode/skills/novel-co-writer/{novel.py,publishing.py,detect.py,writer.py,messages.py} .
cp -r ~/.config/opencode/skills/novel-co-writer/data .
```

## Pangram API key

```bash
export PANGRAM_API_KEY=...
```

Or store it in the project `.env`, `~/.config/novel-co-writer/env`, or use `--key-file`. There is no free API tier; see `docs/detect.md`.

## Troubleshooting

- `pandoc: command not found`: install pandoc.
- `epubcheck` missing: install `epubcheck` and Java.
- PDF fails on fonts: install `texlive-luatex` and `lmodern`.
- Project file not found (`.ncw/project.json`, or `novel.json` in a legacy project): run from the project root, or use `--dir`.
- Windows: use WSL or Git Bash.
