# Troubleshooting

## `pandoc: command not found`

`build` needs pandoc.

```bash
sudo apt-get install pandoc
```

Check with `pandoc --version`.

## `novel.json tidak ditemukan` (project file not found)

Run the command from the project root, or point at the folder:

```bash
python3 novel.py --dir /path/ke/novel check
```

If the folder really contains an old manuscript but has no project file yet:

```bash
novel adopsi /path/ke/novel --author "Nama"
```

## `Mesin PDF tidak ditemukan` (PDF engine not found)

`serial --format pdf` and `pdf` need a LaTeX engine: `xelatex`, `lualatex`, or
`tectonic`. Check with `which xelatex tectonic`.

Package names differ between package managers — this is the most common cause of
the error:

| Environment | Command |
|---|---|
| Ubuntu/Debian/proot | `apt-get install texlive-xetex texlive-fonts-recommended` |
| Termux (pkg) | `pkg install texlive-xetex texlive-fonts-recommended` (names can differ; check `pkg search texlive`) |
| macOS | `brew install --cask mactex-no-gui` |
| Without TeX Live | download `tectonic` from the GitHub releases, put it on `PATH` |

Note: on apt the package is **`texlive-fonts-recommended`** (with hyphens).
`texlive-fontsrecommended` only exists in the Termux repo, so apt answers
`Unable to locate package`. In a proot that is already root, run it without
`sudo`.

After installing, click **Periksa ulang** on the Publish tab; the Web UI re-reads
`PATH` and shows the detected engine. The server never runs `apt`/`pkg` itself.

## AI connection test: `HTTP 403` or `HTTP 401`

The AI panel shows the status, the provider's reply body, and advice. The usual
meanings:

| Reply | Meaning |
|---|---|
| 401 | Wrong or expired key. Re-enter the API key. |
| 403 | The key is not allowed to use that model, the base URL sits behind a WAF that blocks non-browser clients, or the endpoint is wrong. |
| 404 | The base URL usually has to end in `/v1`. |
| 429 | Quota or rate limit; wait and try again. |

Since 2.23.0 the client sends `User-Agent: novel-co-writer/...` (many WAFs reject
`Python-urllib`), and when `/models` is rejected or unavailable, the connection is
tested with one small chat request. The status "OK · kunci diterima" means the key
and base URL are correct even if the provider has no model list.

## `flock tidak didukung` / `Errno 38` on `/sdcard`

Android shared storage rejects `fcntl.flock`. Since 2.21.0 the project lock
automatically uses a `.novel.lock.hold` file (`O_EXCL`) on such filesystems, so
`check`, `build`, and the Web UI keep working. Nothing needs to be configured.

## `init` rejects the folder

The target folder must be empty or not exist yet. Move its contents, or use
another name.

## `check` fails on mean or stdev

That is the rhythm check, not spelling. Read the numbers:

- Mean too low: sentences are too short and uniform. Merge a few.
- Mean too high: sentences are too long. Split them.
- Low stdev: too little variation. Insert short sentences and one long one.

The threshold lives in the `voice` object of `.ncw/project.json` (legacy:
`novel.json`). Change it if this novel really has a different rhythm.

## `check` says `data/kbbi-wordlist.json` is missing

The package did not find the KBBI list. The basic EYD check still runs, but the
KBBI word list is skipped.

The package and the skill folder already carry `data/`; run `novel` from that
installation, not from an incomplete project copy. If the project really is
self-contained, copy the data again from the installation:

```bash
cp -a ~/.config/opencode/skills/novel-co-writer/data .
```

## `check` flags a KBBI word in dialogue

That is a note, not a failure. Dialogue may use a non-standard form when it fits
the character.

If the word is intentional, add it to `allowlist.txt`:

```
kalo | suara Pak Darto | 2026-11-28
```

## `'saya' di narasi` (in narration) although it is in dialogue

The checker cuts straight quotes (`"..."`) and curly quotes (`“...”`). If the
quotes are not paired, the cut can fail. Check the number of quotes in that
chapter.

## `epubcheck` not found

Install:

```bash
sudo apt-get install epubcheck default-jre-headless
```

Or download it from <https://github.com/w3c/epubcheck>, then:

```bash
EPUBCHECK_JAR=/path/epubcheck.jar python3 novel.py validate
```

## `epubcheck: Exec format error`

On Debian/Ubuntu, `/usr/bin/epubcheck` is a symlink to the JAR, not a script. The
current `novel.py` detects this and runs `java -jar`. If it still fails, make sure
`java` is installed.

## `pdf` says the engine is not found

Install one of:

```bash
sudo apt-get install texlive-xetex texlive-luatex
```

or tectonic from <https://tectonic-typesetting.github.io/>.

## `pdf` fails with `metric data not found`

TeX Live is incomplete. Errors such as:

```
Font \TU/lmr/m/n/10.95=[lmroman10-regular] not loadable
```

mean `luaotfload` is missing. Install:

```bash
sudo apt-get install texlive-luatex lmodern
```

## PDF has no crop marks

That is indeed not done. The page size already includes bleed. Ask the printer to
add crop marks, or add them in the layout tool.

## `pip install` works but `init` fails

A non-editable pip install does not carry the `templates` folder. For full use,
use `install.sh` or clone directly into the skill directory.

An editable install from a clone is safe:

```bash
pip install -e /path/ke/novel-co-writer
```

## `ModuleNotFoundError: No module named 'messages'` after an upgrade

Symptom: `novel-web` fails to start even though `messages.py` is in the repo folder.

```text
File ".../publishing.py", line 28, in <module>
    import messages
ModuleNotFoundError: No module named 'messages'
```

Cause: an editable install (PEP 660) records the module list at install time.
Modules added later (`messages.py`) are not registered, and the repo folder is not
automatically on `sys.path`.

The best fix is to reinstall so the module list is refreshed:

```bash
pip install -e /path/ke/novel-co-writer --force-reinstall --no-deps
```

This version also adds a fallback in `publishing.py` and `webui.py`: the module's
own folder is *appended* to `sys.path`, so sibling modules are still found even
when the editable metadata is stale.

## EPUB rejected by a store

Run:

```bash
python3 novel.py validate
```

Common causes: empty metadata, invalid XHTML, a cover that is too small, or a
duplicate ISBN. Fix it, then rebuild.

## Word count differs from the editor's count

`build` includes front matter, blurb, and back matter in `buku.md`. To count only
the chapter content:

```bash
wc -w chapters/bab-*.md
```

## Messy files on Windows

This tool uses POSIX paths. Run it through WSL or Git Bash. Do not mix Windows and
Linux paths in one command.