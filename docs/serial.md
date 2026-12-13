# Serial package per platform

`serial` turns one chapter into a package ready to paste into a serial platform.
Every platform gets its own folder so Wattpad files are not mixed with
Karyakarsa files. `sinopsis` prepares the public blurb and a teaser per chapter,
and every package carries `saran-bab.md` with advice on which chapters are free
and which are paid.

A new project keeps its config in `.ncw/project.json` and its publishing profile
in `.ncw/publishing.json`. A legacy project keeps `novel.json` and
`publishing.json` at the project root; both layouts are read the same way.

## Commands

```bash
python3 novel.py serial 3
python3 novel.py serial 3 --profil wattpad
python3 novel.py serial 3 --profil royalroad --format pdf
python3 novel.py serial 3 --force

python3 novel.py sinopsis
python3 novel.py sinopsis --profil wattpad
python3 novel.py sinopsis --force
```

Built-in profiles: `wattpad`, `karyakarsa`, `webnovel`, `royalroad`. Other
profile names can be added through `serial/<nama>.json` in the project. A
project profile overrides the built-in value with the same name.

## Package contents

For chapter 3 and the `wattpad` profile, the result is in:

```
output/serial/wattpad/
  bab-03.md      # clean chapter in Markdown
  bab-03.html    # HTML fragment without <head> and <body>
  bab-03.txt     # plain text for paste-direct
  bab-03.pdf     # only with --format pdf
  index.json     # chapter list, words, and estimated reading time
  saran-bab.md   # free-or-paid advice per chapter
```

`bab-03.md`, `.html`, and `.txt` hold the same content with the scene breaks
already replaced. The internal `# Bab 3 ...` title is dropped because the
platform has its own title field. Scene breaks `***`, `---`, or `___` are
replaced with the symbol the profile specifies.

`index.json` stores words per chapter and `kata_bab` for the whole reading.
`kata` is counted from the pasted content, so it matches `metrik()` on
`bab-03.md`.

## Profiles

The file `templates/serial/<nama>.json` holds data, not code:

```json
{
  "nama": "Wattpad",
  "dengan_judul": false,
  "pemisah": "⁂",
  "format_judul": "{judul}",
  "batas_judul": 80,
  "panjang_ideal": [1500, 2500],
  "monetisasi": "undangan",
  "batas_sinopsis": 2000,
  "sinopsis_min": 80,
  "tanpa_tautan": true,
  "catatan": "Tempel judul di kolom judul, lalu isi bab di kolom cerita."
}
```

Keys you can use:

- `nama`: platform name for messages and `index.json`.
- `dengan_judul`: `true` when the title goes inside the body.
- `pemisah`: replacement text for a scene break.
- `format_judul`: title pattern for `index.json`, using `{nomor}` and `{judul}`.
- `batas_judul`: character limit for the title, `0` means the platform does not
  publish a limit and no warning is raised.
- `panjang_ideal`: the word range that is comfortable for the platform.
- `monetisasi`: `undangan`, `satuan-paket`, `premium`, or `donasi`. Used by
  `saran-bab.md`.
- `batas_sinopsis`: character limit for the platform description, `0` when it is
  not published. Used by `sinopsis`.
- `sinopsis_min`: minimum blurb length in characters, `0` when there is none.
- `tanpa_tautan`: `true` when the platform rejects links in the description.
- `catatan`: paste reminder for the writer.

## Checks

After a package is built, `serial` prints warnings when:

- the title goes over the platform's `batas_judul`;
- a chapter is over 5,000 words, or over `panjang_ideal`;
- a draft has no package yet;
- a package's draft no longer exists.

A warning does not fail the command. The package is still written so the writer
can inspect the result.

## Public blurb and teaser

```bash
python3 novel.py sinopsis
```

This command reads `bible/blurb.md` and `bible/logline.md`, then writes:

```
output/sinopsis/
  pancingan.md     # closing quote from each chapter
  wattpad.md
  karyakarsa.md
  webnovel.md
  royalroad.md
```

Each profile file holds the logline, the public blurb trimmed to the platform
limit, the word count, and a list of warnings. Links are stripped from the paste
version because Wattpad and RoyalRoad reject them in the description.

The spoiler warning is a lint, not a verdict. The command flags words that often
show up at the end of a story (`ternyata`, `meninggal`, `menikah`, and the like)
as well as `bible/plot-threads.md` threads that are already closed but still
mentioned in the blurb. The writer remains the final judge.

The word list follows the manuscript language (`language` in the project file):
Indonesian or English. For words specific to your manuscript — character names,
genre terms — add `spoiler_words` to the project file (`.ncw/project.json`; a
legacy project keeps it in `novel.json`):

```json
{ "spoiler_words": ["kebangkitan", "resurrection"] }
```

That list is merged with the built-in list and matched case-insensitively.
Values other than a list of strings are rejected with an error message, not
silently ignored.

If `bible/blurb.md` still holds placeholders, the result is an outline, not a
blurb. The command does not invent a synopsis. `pancingan.md` uses only the
closing sentence of that chapter itself, cut to at most 220 characters, so it
cannot leak the next chapter.

## Free and paid advice

Every package carries `output/serial/<profil>/saran-bab.md`:

| Chapter | Words | Tension | Decision | Reason |
|---|---|---|---|---|
| 1 | 1.500 | 3 | free | The first three chapters are the free sample. |
| 4 | 1.600 | 5 | paid | Sell per chapter or as an arc package after chapter 3. |

The advice is computed from data the writer already owns: tension scores in
`bible/tension.md`, chapter length, and the profile's monetisation model. It is
decision material, not a revenue promise.

Rules per profile:

- `wattpad` (`undangan`): everything free. Wattpad has no chapter-lock button;
  money goes through Paid Stories and the Creators Program, both by invitation.
- `royalroad` (`donasi`): everything free. Support goes through PayPal or
  Patreon links with no platform cut.
- `karyakarsa` (`satuan-paket`): chapters 1 through 3 free, the rest may be sold
  per chapter or as an arc package.
- `webnovel` (`premium`): everything free up to 30 chapters. After that, premium
  starts at the chapter with the highest tension, and the coin cost is computed
  per 200 words. The first premium chapter cannot be moved once set, so do not
  rush it.

Fill `bible/tension.md` so the reasoning is solid. Without tension scores, the
advice only uses chapter order and says so.

## What each platform needs

The numbers below come from the platforms' public documentation in December
2026. Nothing was uploaded to a real account; the interfaces can change. Sources
are at the end of this section.

### Wattpad

- Description at most 2,000 characters, no external links.
- At most 25 tags, each 2 to 128 characters, with no spaces, periods, or
  hyphens.
- At most 200 parts per story. Part titles and Series titles are at most 80
  characters.
- No chapter lock. Paid Stories and the Creators Program are invitation-only.

### Karyakarsa

- One Series holds many Works, one chapter per work.
- Each work is set to free, per chapter, package, or both at once. The creator
  sets the price.
- Banner recommended at a 1:1 ratio. Files at most 128 MB. There is a Mature
  Content flag.
- No published character limit for the synopsis.

### WebNovel

- Premium chapters are at least 1,000 words. Coin cost is computed per 200-word
  marker, so a 1,200-word chapter is about 7 coins. The editor guide recommends
  1,500 to 2,000 words per chapter.
- Chapters can be filtered by an editor from 4,000 published words. A contract
  application needs 12,000 published words.
- The first premium chapter is set once. There are Fast Pass and Privilege.
- No published character limit for the synopsis; the safe practice is 100 to 200
  words.

### RoyalRoad

- Chapter content at least 500 characters, recommended under 10,000 words, 2,000
  words is a comfortable stopping point.
- Synopsis at least 50 characters, no links. At most 4 genres, free-form tags.
- Manual review in 12 to 24 hours. An AI-Assisted or AI-Generated tag is required
  when relevant.
- No paid chapters; donations go through PayPal or Patreon with no cut.

Sources: support.wattpad.com (description, tag, part-limit articles, Series FAQ,
Paid Stories), help.karyakarsa.com (Menu Karya), inkstone.webnovel.com (contract
and premium guides), royalroad.com/support/knowledgebase/83 and 84.

## Overwriting an old package

Without `--force`, a package whose content differs is not overwritten. With
`--force`, the old files are moved to `output/serial/_lama/<cap>/<profil>/`
first, then the new files are written. The old content stays intact and can be
reopened. The same rule applies to `output/sinopsis/`.

## Pasting into a platform

The steps below are the general flow. Platform interfaces change over time, so
check the fields in your own account before pressing publish.

### Wattpad

1. Open the work, then pick the add-part button.
2. Paste the title from `index.json` into the title field. At most 80
   characters.
3. Open `output/serial/wattpad/bab-03.html` in a browser, select all the
   content, then copy.
4. Paste it into the story field. Check that the scene breaks still show up.
5. Save as a draft, reread, then publish.

### Karyakarsa

1. Open the work editor and pick a new chapter.
2. Paste the title from `index.json`.
3. Paste the content from `bab-03.html` or `bab-03.txt`.
4. If the scene breaks vanish, paste again using `bab-03.html`.
5. Set free or paid according to `saran-bab.md`.
6. Save the draft and check the preview in a mobile browser.

### WebNovel

1. Create a new chapter in the work dashboard.
2. Fill the title field from `index.json`.
3. Paste `bab-03.txt` into the content field.
4. Check blank lines and scene breaks in the platform editor.
5. Save the draft.

### RoyalRoad

1. Create a new chapter.
2. Fill the title from `index.json`.
3. Paste `bab-03.txt` or `bab-03.html` into the editor. The synopsis is at least
   50 characters and has no links.
4. Pick text editor mode if the HTML shows up as markup.
5. Save the draft and check the preview.

## Verification status

What has been checked on the development machine:

- Wattpad and Karyakarsa packages were opened in a browser and render without
  raw markup;
- `index.json` matches `metrik()` on the same Markdown file;
- overwriting a package produces a `_lama/` folder with the old content intact;
- A5 PDFs are built with an explicit font and language;
- `sinopsis` trims the blurb to the platform limit and strips links;
- `saran-bab.md` follows each profile's monetisation model.

The platform limits and rules above come from public documentation, not from
upload trials on real accounts. The paste steps have not been tested on Wattpad,
Karyakarsa, WebNovel, or RoyalRoad accounts. Treat this guide as a reasonable
starting point, not a guarantee. If a platform rejects the paste, check the
editor format first (text or rich) and the profile's title limit.

## When PDF fails

PDF needs `pandoc` and a LaTeX engine (`xelatex`, `lualatex`, or `tectonic`).
On failure, the command saves the log to
`output/serial/<profil>/bab-NN.latex.log`. The log holds the command that ran and
the LaTeX engine output. Send that log content when reporting a problem.

Exit codes: `0` success, `1` pandoc or LaTeX failed, `2` pandoc or the PDF engine
was not found.