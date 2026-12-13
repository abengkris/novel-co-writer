# Web UI — UI/UX Direction

The feeling principle: **a writer's desk, not a dashboard**. Calm, lots of room,
text is the main character. The tool shows file state honestly (saved / not yet),
and never surprises the writer with a destructive action.

Companion documents: `docs/webui/roadmap.md` (technical history of the Web UI) and
`docs/roadmap.md` (product direction).

> **Important:** Since this version the Web UI is rebuilt per `DESIGN.md` at the
> repo root. `DESIGN.md` is the binding spec (colour tokens, shell sizes,
> typography, components, shortcuts, and test hooks). The sections below this one
> describe the old three-column-with-tree direction; keep them as a historical
> record, not an active spec.
>
> Summary of the `DESIGN.md` that applies:
>
> - A single file `webui_assets/index.html` with no CDN, no framework, no Node.
> - A `100vh` shell: 48 px header, 256 px binder, 340 px inspector, 32 px status bar.
> - Manuscript 18 px (16-22 px through `A-`/`A+` in the `Aa` popover), `line-height` 1.6/1.85/2.0,
>   width 64/68/72ch (maximum 72ch). All three are saved in `localStorage`
>   (`ncw.prose_size`, `ncw.prose_leading`, `ncw.prose_measure`) and stay in force in Zen.
>   Theme through `data-theme="sepia|dark|light"`, font through `data-font="serif|sans|mono"`.
>   Font, Theme, and Language (`ID | EN`) live inside the same `Aa` popover, so all
>   three stay reachable on a phone without a separate bar. The popover is anchored to
>   the right edge of its button and, below 1000 px, becomes `position: fixed` at
>   `top: 52px; right: 12px` so the header does not clip it or push it off screen.
>   The active option uses `--accent-on-soft` (5.7–6.2:1 in all three themes) because
>   11 px text needs 4.5:1; raw `--accent-primary` is only 4.0–4.4:1.
> - Editor = a transparent `<textarea>` over a shadow layer of `<mark class="codex-underline">`.
>   No `contentEditable`; Markdown is stored as-is.
> - AI only runs when the writer selects text (`Ctrl+K` or clicking a selection), through
>   the floating toolbar, with an inline diff card and a snapshot before replacing text.
>   Selection actions: sensory, show-don't-tell, three rhythm variations, **Expand Scene**
>   (`expand`, reading `scenes/bab-NN.md`), and a custom prompt. There is no full
>   chapter generation from the UI (`novel write` stays in the CLI).
> - Two-layer Codex context (`direct` in the selection, `nearby` within ±1,200 characters), sent
>   as `event: codex_context` before the first token and shown as a `langsung`/`sekitar`
>   pill. The `show`, `sensory`, and `variants` modes produce three
>   variations (`===VARIASI_N===`) in tabs; the suggestion box is editable, and a
>   selection inside it reveals **Sisipkan Frasa Terpilih** (a snapshot is still taken first).
> - Codex (characters/locations/lore), voice guide, **LLM settings (BYOK)**, Pangram detection,
>   and snapshot history in the right inspector; export (DOCX/EPUB/PDF/A5/HTML/Markdown)
>   uses `POST /api/publish`. Markdown has a `chapter` scope (one chapter, no pandoc)
>   or a `book` scope (combined through `novel build`).
> - When the codex/voice guide is not stored yet, the inspector shows a note
>   "dibaca dari Bible" and a `data-testid="import-bible"` button to store it.
> - Shortcuts: `Ctrl+\` Zen, `Ctrl+K` AI toolbar, `Ctrl+Shift+C` codex entry, `Esc` close.
> - Three-level left binder (`Novel → Bab → Adegan`). Scenes are read from
>   `scenes/bab-NN.md`; clicking a scene loads its chapter then opens a read-only
>   **Kartu Adegan** over the manuscript (POV, want, conflict, outcome, word target). That card
>   is display only: the contents of `chapters/` are never touched. The collapse button per chapter works
>   without opening another chapter, and the tree state is saved in `localStorage`.
> - **The Assistant tab is split into two groups** so the 340px panel is not full. **Kerja** is always
>   open (Continuity Checker, Revision Notes, Diction Check); **Pengaturan** is collapsed
>   (Voice Guide, Rename Refactor, Character Presence, LLM, AI Detection, Snapshots). Each
>   section uses a native `<details>`/`<summary>` with a chevron and a compact badge
>   (finding/note/snapshot count, LLM key status, AI score) that stays readable
>   when collapsed. All old `id`/`data-testid` values are preserved.
> - The **AI Continuity Checker** in the Assistant tab picks a chapter and an optional audit model.
>   The character, token, and cost estimate appears automatically as a chip row (without
>   calling the API); a model absent from the price table shows `harga tidak diketahui` ("price unknown"). Once checked,
>   findings appear read-only with **Lompat ke Kutipan** (selects the sentence in the
>   editor without saving) and **Abaikan** (saved per project and chapter in
>   `localStorage`).
> - **Typewriter** in the typography bar adds `50vh` of scroll room and centres the
>   active line in the middle of the screen. The state is saved in `ncw.editor.typewriter`; the editor
>   text colour is not changed, so the shadow layer stays clean.
> - **Revision Notes** in the Assistant tab lists `<!-- ... -->` comments from every
>   chapter. Clicking a note loads its chapter then selects that comment in the editor without
>   saving. The **Diction Check** highlights word repetition and crutch words
>   (`crutch_words` in the project file) fully offline; the crutch word list can be
>   added to and deleted straight from the panel.
> - **Safe Rename Refactor** uses two steps: **Pratinjau** shows the count
>   and snippets per file without writing, then **Terapkan & Buat Snapshot**
>   copies the affected files to `.ncw/history/refactor/` before replacing them
>   atomically. Scope: chapters always, scene cards and Codex optionally.
> - **Character Presence** renders a `Karakter x Bab` table; empty cells are dimmed,
>   characters absent for more than 3 consecutive chapters are marked `!`, and
>   clicking a cell opens that chapter.
> - Endpoints: `GET /api/bootstrap`, `GET/PUT /api/chapters/<id>`, `POST /api/chapters`,
>   `PUT /api/codex`, `POST /api/codex/import`, `POST /api/snapshots[/restore]`,
>   `POST /api/ai/transform` (SSE), `POST /api/continuity/estimate`,
>   `POST /api/continuity/check`, `GET /api/notes`, `GET /api/analytics/presence`,
>   `POST /api/refactor/preview`, `POST /api/refactor/apply`,
>   `GET /api/settings`, `POST /api/settings/llm`,
>   `POST /api/settings/test`, `POST /api/publish`, `POST /api/detect`.


## 1. Screen shape: three columns

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Warung Tutup Pukul Sepuluh  ▾      [Context] [Check] [Build]      ● tersimpan │  top bar
├───────────┬──────────────────────────────────────────────────────────────┬───────────────────┤
│ PROYEK    │  Bab 2 — Uang Kembali                        │  KONTEKS    900 ⚙ │
│           │  ─────────────────────────────────────────── │  ───────────────  │
│ chapters  │  Hujan berhenti pukul delapan, dan Karim     │  Kanon            │
│  Bab 1 ✓  │  membuka lagi terpal warungnya. Angin        │  Karim "Pak Karim"│
│  Bab 2 ●  │  membawa bau tanah.                          │  Rp12.000         │
│  Bab 3    │                                              │                   │
│           │  "Bang, masih buka?" tanya Nur.              │  Timeline ≤ Bab 2 │
│ bible     │                                              │  Sabtu, 20.30     │
│  canon    │                                              │                   │
│  timeline │                                              │  Benang terbuka   │
│  voice    │                                              │  Uang kurang 2rb  │
│ scenes    │                                              │                   │
│ output    │                                              │  [Salin konteks]  │
├───────────┴──────────────────────────────────────────────┴───────────────────┤
│ 597 kata · 12 paragraf · check: 2 masalah · Bab 1 ✓ bersih      Ctrl+K       │  status bar
└──────────────────────────────────────────────────────────────────────────────┘
```

- Left column 240 px: the file tree, grouped per project structure. Chapters show
  check status (✓ clean, ● has issues, empty = not checked yet).
- Middle column: the editor. Line width capped at ~72 characters, serif font for
  the manuscript, monospace only for code blocks.
- Right column 320-380 px: a tab panel (Context / Check / Publish / Bible / AI). Collapsible.
- Top bar: novel name + project picker, main action buttons, save indicator.
- Status bar: active chapter metrics, check status, shortcuts.

## 2. Screens and flows

### 2.1 Project gate

```
┌──────────────────────────────────────────────┐
│  Novel Co-Writer                             │
│                                              │
│  Buka proyek    /home/abeng/buku   [Buka]    │
│  Proyek terakhir                             │
│   • Warung Tutup Pukul Sepuluh               │
│   • Latihan                                  │
│                                              │
│  ── atau ──                                  │
│  Buat proyek baru                            │
│   Judul  [____________]                      │
│   Penulis[____________]                      │
│   Bahasa [id ▾]                              │
│                              [Buat proyek]   │
└──────────────────────────────────────────────┘
```
Without an open project there are no other elements. Once one is created, the user
lands straight in `bible/index.md` with a bible checklist in the right panel: "Isi timeline", "Isi canon",
"Voice card" — because that is the CLI work order.

### 2.2 Chapter editor

The toolbar row above the editor holds five format buttons (bold, italic, quote,
scene break `⁂`, link), the save status, and the word count for this chapter against
`target_kata` in the project file. The buttons wrap the selection in Markdown and
keep the browser undo. On a phone the buttons become 44 px and the word count
moves to the bottom bar. The file tree shows each chapter's word count once when
loaded, rather than continuously watching the file.

In Focus Mode (sentence/paragraph) the active line is held in the top third
(typewriter scrolling), so the eye does not chase text that drops on every new
line. Scrolling only happens while typing or moving the cursor; when the writer
scrolls by hand, the focus layer does not fight back.

Files over 10,000 words load in parts. The `⁂` scene break is used first; a part that
is still too big is split at paragraph boundaries. The part bar shows a part picker
and previous/next buttons; a save always writes one whole file back, and the word
count stays the whole-file count. Above 60,000 words a soft warning appears above
the editor suggesting the chapter be split; that warning is hidden in Focus Mode.

The default right panel is **Context**. There is an "Susun konteks" button that runs
`context N` and a word budget slider (600/1200/2000). The result can be copied with one click
to paste into an external AI — this is the main flow right now, before writer.py exists.

The **Check** tab shows the `check --ringkas` result:

```
┌ Check ──────────────────────────────────┐
│ 2 masalah                               │
│  ▸ baris 14  rata-rata 5.0 (target     │
│              9.0-13.5)                  │
│  ▸ baris 31  kata dilarang: 'sangat'   │
│                                         │
│  tinjau: angka 12.000 tidak ada di     │
│  bible                                  │
│                        [Jalankan lagi]  │
└─────────────────────────────────────────┘
```
Clicking an item moves the cursor to that line and highlights the related word.

### 2.3 Plan board

One page with three parts: scene cards (`scenes/bab-NN.md`), outline, pacing.
Scene cards show as a table that can be filled in directly (POV, location, conflict, outcome,
word target), because the format is `- POV: ...` per scene. The "Buat rencana bab" button
calls `cards N --plan --adegan 4`.

### 2.4 Publish kit

```
┌ Publish Kit — Bab 2 ─────────── [KaryaKarsa ▾] ┐
│ 597 kata · 3 adegan · dialog 22%               │
│                                                │
│ [HTML bersih]  [PDF mini A5]                   │
│ ┌────────────────────────────────────────────┐ │
│ │ Hujan berhenti pukul delapan...            │ │
│ │                                            │ │
│ │ *italic* tetap utuh saat ditempel          │ │
│ └────────────────────────────────────────────┘ │
│ [Salin rich text]   [Unduh PDF]                │
└────────────────────────────────────────────────┘
```
No internal `# Bab` title and no working markers. The copy button uses the Clipboard API
when available (localhost/https); otherwise it falls back to "select all then Ctrl+C"
with the text already selected.

### 2.5 Job drawer

A drawer at the bottom, appearing while build/pdf/serial runs:

```
┌ Job #12  build ───────────────────── ✓ selesai 2,1 s ┐
│ pandoc: isi.md -> buku.docx                            │
│ pandoc: isi.md -> buku.epub                            │
│ epubcheck: no errors                                   │
│ [Salin log]  [Buka output/]                            │
└────────────────────────────────────────────────────────┘
```
Incremental log (polling/SSE), cancellable, and still there after it finishes.

### 2.6 Write limits and file history

| Path | Right | Notes |
|---|---|---|
| `chapters/*.md`, `scenes/*.md`, `bible/**/*.md` | write | full editor |
| `publishing.json`, `allowlist.txt` | write | text editor with JSON validation |
| project file (`.ncw/project.json`, or `novel.json`) | write through a form | title, author, language, voice threshold; raw JSON only under "advanced" |
| `drafts/**`, `rewrite-kit/**` | write | AI/kit output |
| `output/**`, `revisions/**` | read | regenerated by commands |
| `novel.py`, `publishing.py`, `detect.py`, `data/**` | read | runtime; cannot be overwritten from the browser |

Every save stores the previous version to `.ncw/history/editor/`, at most 20
versions per file. The `⋯` menu → "Cadangkan versi" opens a dialog listing times +
word counts, with a "Pulihkan" button per row (inline confirmation; the current
version is backed up first).

### 2.7 AI draft (single-shot)

```
┌ Draf AI — Bab 2 ────────────────────────────────┐
│ Model: gpt-5-mini · konteks 1.180 kata          │
│ [Tulis draf]                                    │
│ ─────────────────────────────────────────────── │
│ ✓ draf siap: drafts/bab-02.md (1.640 kata)      │
│   check: 3 masalah · 1 kata dilarang            │
│ [Lihat diff]  [Promote ke chapters/]  [Hapus]   │
└─────────────────────────────────────────────────┘
```
Promote needs confirmation and always runs `check` first; if problems remain, the
button shows "Promote meski ada 3 masalah" as an explicit choice. A draft never
overwrites `chapters/` without this step.

### 2.8 Credential settings

```
┌ Pengaturan ─────────────────────────────────────┐
│ LLM (OpenAI-compatible)                         │
│   Base URL  [http://127.0.0.1:11434/v1       ]  │
│   Model     [qwen2.5:14b                     ]  │
│   API key   [••••••••abcd]  [Ganti] [Hapus]     │
│   [Tes koneksi]   ✓ 12 model tersedia           │
│                                                 │
│ Pangram                                         │
│   Base URL  [https://text.external-api...    ]  │
│   API key   [belum diisi]  [Isi]                │
│                                                 │
│ Disimpan di ~/.config/novel-co-writer/env       │
└─────────────────────────────────────────────────┘
```
The key value is never sent back to the browser; the field only writes or deletes.

## 3. Interaction and states

| State | Behaviour |
|---|---|
| Typing | "belum disimpan" indicator, autosave 1.5 s after idle, Ctrl/Cmd+S immediate |
| 409 conflict | "Berkas berubah di tempat lain" dialog + a choice of Muat ulang / Timpa / Simpan sebagai salinan |
| Tab closed | `beforeunload` when there are unsaved changes |
| Destructive action | snapshot restore, build, serial → automatic snapshot + "cadangan dibuat" toast |
| Job running | the action button becomes "Batalkan", the editor stays usable |
| Error | the same message as the CLI (Indonesian, naming the file/line), no stack trace in the UI |
| Empty | "Belum ada bab. Buat bab 1" / "Bible belum diisi. Mulai dari timeline." |

Shortcuts: `Ctrl/Cmd+K` command palette, `Ctrl/Cmd+S` save, `Ctrl/Cmd+Enter` run
check, `Alt+←/→` previous/next chapter, `Ctrl/Cmd+B` collapse the left panel.

## 4. Visual language

The source of truth for tokens is [`DESIGN.md`](../../DESIGN.md) (DESIGN.md format, YAML tokens).
Do not rewrite colour/size values in this document; name the tokens only.

- Interaction colours: `{colors.primary}`, one accent only. Red `{colors.tertiary}` only for
  problems, never decoration. Dark mode uses the `{colors.dark.*}` group with the same names.
- Manuscript paper `{colors.surface.paper}`, panel `{colors.surface.panel}`, background
  `{colors.surface.page}`. Hierarchy through colour, no page shadows.
- Typography: `{typography.manuscript}` for the manuscript (default 18 px, `line-height` 1.8),
  `{typography.ui-body}` and `{typography.ui-small}` for the UI, `{typography.mono}` for logs.
- Motion: only `{motion.state-change}` and `{motion.surface-enter}`; no loop animations.
- Check status uses text + a shape marker, not colour alone (accessibility).

## 5. Accessibility

- Every button has a text label or `aria-label`; focus is clearly visible.
- `aria-live="polite"` for save status and job status.
- Minimum AA contrast; minimum click size 32 px (44 px on a phone).
- Full keyboard navigation for the flow: open project → pick chapter → context → check.
- `prefers-reduced-motion` is respected.

## 6. Responsive

- ≥ 1080 px: three columns (`{spacing.sidebar}` / flexible / `{spacing.inspector}`).
- 880–1080 px: columns shrink, the right panel stays visible.
- < 880 px: three screens (Naskah / Tulis / Alat) through a bottom bar; columns are not stacked.
- Phone: full editor, because laptop and phone are both official targets (K-3).
  The format toolbar sits in the top bar of the editor, the word count in the bottom bar, buttons at least
  44 px, no new horizontal scrolling. The Write screen is for typing; the
  Naskah and Alat screens stay one tap away. The part bar for long files
  shrinks too: the part picker and the move buttons stay 44 px.

## 7. Deliberately not built

- A dashboard full of charts that are unused while writing.
- Notifications, gamification, or streaks.
- Modals for things that can be inline.
- A WYSIWYG editor. Markdown is shown as it is; the preview is separate, because the source
  of truth must be the same text the CLI reads.
- A "Tulis bab otomatis" (write the chapter automatically) button before writer.py writes to `drafts/` with a diff.

## 8. UI build order

1. Three-column skeleton + file tree + read-only editor (data from the Phase 1 API).
2. Save with If-Match + save indicator + conflicts (Phase 2).
3. Context and check panels (Phase 2).
4. Plan board (Phase 2/3).
5. Publish kit + job drawer (Phase 3).
6. New project screen, settings, dark mode, shortcuts (Phase 5).

Every step must be usable without the next one. The UI must not wait for a complete
backend to start being useful.