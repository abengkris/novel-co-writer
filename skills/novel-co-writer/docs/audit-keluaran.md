# Audit: product readiness (serial packages, EPUB, print)

> A findings document for Phase 3 and Phase 4 (`docs/roadmap.md`). Every finding
> points at `file:line` in 2.30.0 so it can be re-checked. What can be measured is
> measured; what cannot is stated as a test condition in the roadmap.

The function names below are the ones those lines had in 2.30.0, kept next to the
frozen line numbers. The current names are: `publishing.cmd_serial` (unchanged),
`susun_isi` → `assemble_parts` / `assemble_body`, `tambah_metadata_epub` →
`add_epub_metadata`, `ukuran_gambar` → `image_size`, `berkas_bab` → `chapter_files`.

## For serial writers (Wattpad, Karyakarsa, WebNovel, RoyalRoad)

### 1. `serial` exists, but its output is not usable yet

`publishing.cmd_serial` (`publishing.py:475-532`) writes one file
`output/serial/bab-NN.html` or `.pdf`. That is all.

- No per-platform package, no `index` file naming the title, word count, or estimated
  reading time.
- `--profil` only changes two keys, `dengan_judul` and `pemisah`
  (`publishing.py:444`). No image size, character limit, or paste instructions.
- The generated HTML is a full document with a `<head>`
  (`publishing.py:522-527`). Pasting it into the platform editor produces raw markup,
  not formatted text. The "ready to paste" claim in `docs/commands.md` did not match
  reality.
- Every run overwrites the old file (`publishing.py:529`). Edits that were cleaned up on
  the platform can vanish from the package with no backup.

**Condition (F3):** plain text that can be pasted, an HTML fragment, `index.json`, and a
`_lama/` folder before overwriting. Platform profiles as data, not code.

### 2. The paste guide does not exist yet

No document explains, per platform, the order the writer tested: title, description,
tags, image, then content. Without that guide, a serial package only moves the pasting
work onto the writer.

**Condition (F3.6):** `docs/serial.md` with steps tested on the real platform.

## For publishers and book writers (EPUB, DOCX, PDF)

### 3. EPUB: one file for the whole book

`susun_isi` (`publishing.py:306-320`) joins the front matter, synopsis, every chapter,
and the back matter with the separator `\n\n\n`. `cmd_build`
(`novel.py:298-341`) hands pandoc that single file only, without `--split-level`.
The result is an EPUB holding one XHTML document. Each chapter is only an `<h1>`
inside the same document, and the table of contents points at anchors in the single
file.

The EPUB guidelines (EPUB 3) technically allow this, but readers and editors treat it as
one giant chapter. There is no per-chapter page split the reading engine trusts.

**Condition (F4.1):** one file per chapter, `--split-level=1`, per-file navigation,
tested with `epubcheck`.

### 4. Publisher metadata often disappears without a message

`tambah_metadata_epub` (`publishing.py:418-439`) inserts the ISBN, publisher, and BISAC
only when the OPF contains the string `"  </metadata>"` exactly like that. When the
pandoc version uses different indentation or spacing, the insertion is **skipped
without an error** and `build` still prints "epub". Nothing re-checks after the file is
written.

**Condition (F4.2):** an OPF (XML) parser instead of string matching, and a hard error
when the insertion fails.

### 5. No validation gate

`epubcheck` only runs when the writer runs `novel validate`
(`publishing.py:672`). `build` does not flag an EPUB that failed.

**Condition (F4.3):** `build` runs `validate` when it is available and does not say
"done" for an EPUB that failed.

### 6. Cover and images are not checked

`--epub-cover-image` is passed through as is (`novel.py:336`). WEBP, HEIC, or CMYK TIFF
slip into the EPUB and then fail in reading tools. Images inside a chapter are never
checked for existence. `ukuran_gambar` (`publishing.py:369-393`) only recognises PNG and
JPEG.

**Condition (F4.4):** reject the wrong format with a clear message, check the minimum
size, validate the images inside chapters.

### 7. The print PDF does not meet print-file requirements yet

`bleed_mm` only enlarges the page (`publishing.py:689-690`). A comment in the file itself
says there are no crop marks, gutter, or CMYK. `openright` only when
`pdf_chapter_start` is set, so a new chapter starts on any page. No widow/orphan control,
no running head.

**Condition (F4.6):** pick the target. For "reading PDF", say so in the documentation. For
"print file", add crop marks, gutter, `openright`, and a font check.

### 8. A PDF failure cannot be diagnosed

`cmd_serial --format pdf` throws away the LaTeX log on failure (`publishing.py:509-511`),
so the writer cannot tell which glyph or command was wrong.

**Condition (F3.5):** keep the log in `output/serial/bab-NN.latex.log` and name its
location.

## A quiet risk in chapter order

`berkas_bab` uses `sorted(glob("bab-*.md"))` (`novel.py:119-121`,
`publishing.py:284-287`). That sort is alphabetical, so `bab-1.md` comes before
`bab-02.md`. `_nomor_bab` (`novel.py:1013-1015`) takes the first run of digits, so
`bab-02-revisi.md` reads as chapter 2 and overwrites the `bab-02.md` card. There is no
gap detection (a missing `bab-03` while `bab-04` exists).

**Condition (F1.6):** one chapter-number function, gap detection, and duplicate
detection.

## Priority summary

| Finding | Impact | Phase |
|---|---|---|
| No serial package | The main market is unserved | F3 |
| EPUB as one file | Rejected by editors | F4 |
| Metadata lost silently | ISBN does not appear | F4 |
| No validation gate | A broken EPUB gets shipped | F4 |
| PDF without crop marks/gutter | Not a print file | F4 |
| Fragile chapter order | Chapters swapped without a message | F1 |