# DESIGN.md — Novel Co-Writer Web UI

## 1. Architecture & Stack Constraints (STRICT)
This UI runs inside a zero-dependency Python 3.9+ standard library application (`webui.py` powered by `http.server.ThreadingHTTPServer`).
- **Single-File Delivery:** The entire frontend MUST reside in a single self-contained file: `webui_assets/index.html` (with inline `<style>` and `<script>`).
- **Zero External Frontend Dependencies:** Do NOT use Node.js, npm, bundlers, React, Vue, Tailwind CDN, TipTap, or external font/icon CDNs that break offline usage. Use system/local font stacks (discovered via `fc-list` or standard OS fallbacks) and inline SVG icons.
- **Lossless Markdown Persistence:** Chapters are stored as plain Markdown files (`chapters/bab-NN.md`). The editor MUST never inject raw HTML tags into saved chapter files.
- **Bilingual Support:** All static UI labels must resolve through dynamic translation keys loaded from `data/messages/{id,en}.json` via `messages.py` (English values below represent the `en` catalog defaults).

### Project Data Layout (`.ncw/`)
New projects keep their configuration, portable UI state, and snapshot history
inside a `.ncw/` directory at the novel root, mirroring the `.obsidian/` pattern.
Everything the book needs travels with the folder in one move or one Git clone.

```
buku/
  chapters/  bible/  scenes/  output/ ...   ← manuscript, tracked
  .ncw/
    project.json     ← metadata (title, author, language, voice, crutch words)
    codex.json       ← Codex entries
    publishing.json  ← export/print settings
    workspace.json   ← portable UI state (theme, font, prose, binder, ignores)
    history/         ← UI snapshots and refactor backups
    secrets.env      ← per-project LLM / Pangram keys
    .gitignore       ← ignores workspace.json, history/, secrets.env
```

- **Git-tracked:** `.ncw/project.json`, `.ncw/codex.json`,
  `.ncw/publishing.json`, and `.ncw/.gitignore`.
- **Git-ignored:** `.ncw/workspace.json`, `.ncw/history/`, and
  `.ncw/secrets.env`. Per-machine state and secrets stay out of the diff, so
  scroll/leading churn never pollutes history and keys never leak.
- **Backward compatibility (hard rule):** a project without a `.ncw/` directory
  is read and written in its legacy layout (`novel.json` in the root,
  `publishing.json` in the root, `.novel_history/`), with zero changes and no
  forced migration. `project_paths.py` is the single owner of this decision:
  if `<root>/.ncw/` exists the project is in `.ncw` mode, otherwise it is in
  legacy mode. `novel migrate-ncw` performs the one-way move explicitly and
  verifies every write before deleting the root originals.
- **Portable UI state (`PUT /api/workspace`):** the browser hydrates from
  `bootstrap.workspace` and mirrors theme, font, prose size/leading/measure,
  typewriter, diction check, binder fold, active chapter/scene, and ignored
  continuity findings to `.ncw/workspace.json`. A legacy project with no
  `.ncw/` answers `200` as a no-op so opening the Web UI never flips a project
  into the new layout. `localStorage` remains the offline fallback.

## 2. UX Principles & Anti-Patterns (Updated)
- **Writer Sovereignty:** AI never auto-completes while typing. AI triggers only when the writer explicitly selects text or invokes a targeted scene action.
- **Flow Preservation:** Sidebars and status bars collapse cleanly into Zen Mode (`Ctrl+\`).
- **Strict Anti-Patterns (DO NOT IMPLEMENT):**
  - Do NOT use `contentEditable` with raw HTML mutations that corrupt `chapters/bab-NN.md`.
  - Do NOT use generic purple/blue SaaS gradients or permanent floating chat bubbles covering the manuscript.
  - Do NOT exceed `72ch` maximum line width on the writing canvas (allowed presets: `64ch`, `68ch`, `72ch`).
  - Do NOT expose full-chapter auto-generation (`novel write`) inside the Web UI; generative drafting must flow through selection-scoped `Expand` + Inline Diff Review.
  - Do NOT overwrite text in `chapters/bab-NN.md` with AI output without explicit confirmation in the Inline Diff Review Card and creating a backup snapshot first.

## 3. Design Tokens (CSS Custom Properties)
Switch themes via `data-theme="sepia" | "dark" | "light"` on the `<html>` root element. Default theme is `sepia`.

```css
:root,
[data-theme="sepia"] {
  --bg-canvas: #F6F1E7;
  --bg-sidebar: #EFE8D8;
  --bg-elevated: #FBF8F1;
  --bg-hover: #E5DEC9;
  --text-primary: #2B2620;
  --text-secondary: #6E655A;
  --text-muted: #9A8F80;
  --border-subtle: #DFD6C3;
  --accent-primary: #B45309;
  --accent-primary-hover: #92400E;
  --accent-soft: rgba(180, 83, 9, 0.12);
  --accent-on-soft: #92400E;   /* 5.68:1 on accent-soft (AA for 11px) */
  --codex-character: #B45309;
  --codex-location: #0F766E;
  --codex-lore: #6D28D9;
  --diff-remove-bg: rgba(220, 38, 38, 0.12);
  --diff-remove-text: #991B1B;
  --diff-add-bg: rgba(22, 163, 74, 0.14);
  --diff-add-text: #166534;
  --shadow-popover: 0 8px 24px rgba(43, 38, 32, 0.12);
}

[data-theme="dark"] {
  --bg-canvas: #161618;
  --bg-sidebar: #111113;
  --bg-elevated: #1F1F23;
  --bg-hover: #27272C;
  --text-primary: #E4E4E7;
  --text-secondary: #A1A1AA;
  --text-muted: #71717A;
  --border-subtle: #27272A;
  --accent-primary: #D97706;
  --accent-primary-hover: #F59E0B;
  --accent-soft: rgba(217, 119, 6, 0.16);
  --accent-on-soft: #F59E0B;   /* 6.14:1 on accent-soft */
  --codex-character: #F59E0B;
  --codex-location: #2DD4BF;
  --codex-lore: #A78BFA;
  --diff-remove-bg: rgba(239, 68, 68, 0.18);
  --diff-remove-text: #FCA5A5;
  --diff-add-bg: rgba(34, 197, 94, 0.18);
  --diff-add-text: #86EFAC;
  --shadow-popover: 0 8px 24px rgba(0, 0, 0, 0.45);
}

[data-theme="light"] {
  --bg-canvas: #FFFFFF;
  --bg-sidebar: #F8FAFC;
  --bg-elevated: #FFFFFF;
  --bg-hover: #F1F5F9;
  --text-primary: #1E293B;
  --text-secondary: #64748B;
  --text-muted: #94A3B8;
  --border-subtle: #E2E8F0;
  --accent-primary: #B45309;
  --accent-primary-hover: #92400E;
  --accent-soft: rgba(180, 83, 9, 0.10);
  --accent-on-soft: #92400E;   /* 6.20:1 on accent-soft */
  --codex-character: #B45309;
  --codex-location: #0D9488;
  --codex-lore: #7C3AED;
  --diff-remove-bg: #FEE2E2;
  --diff-remove-text: #991B1B;
  --diff-add-bg: #DCFCE7;
  --diff-add-text: #166534;
  --shadow-popover: 0 8px 24px rgba(15, 23, 42, 0.10);
}
```

## 4. Typography & Editorial Measure (Updated)
Switch fonts dynamically via `data-font="serif" | "sans" | "mono"` on `#workspace`:
- **Serif (Default):** `'Lora', 'Liberation Serif', 'Noto Serif', Georgia, serif`
- **Sans:** `'Inter', 'Liberation Sans', 'Noto Sans', system-ui, sans-serif`
- **Mono:** `'JetBrains Mono', 'Liberation Mono', 'DejaVu Sans Mono', monospace`

**Customizable Prose Controls (persisted in `.ncw/workspace.json`, `localStorage` fallback):**
- Font family (`data-font`): `serif` (default) | `sans` | `mono`
- Font size (`--prose-size`): `16px` to `22px` via `A-` / `A+` controls (default `18px`)
- Line height (`--prose-leading`): `1.6` | `1.85` (default) | `2.0`
- Column measure (`--prose-measure`): `64ch` | `68ch` (default) | `72ch`

These three values are written as inline custom properties on `#workspace`
(`style="--prose-size: 18px; --prose-leading: 1.85; --prose-measure: 68ch"`).
They persist in `.ncw/workspace.json` (via the debounced `PUT /api/workspace`)
so they travel with the book, with the `localStorage` keys `ncw.prose_size`,
`ncw.prose_leading`, and `ncw.prose_measure` kept as an offline fallback.
`#editor-column`, `#editor-backdrop`, and `#editor-textarea`
all read the same properties, so the Codex underline layer never desyncs from the
textarea. The measure is applied as `max-width: var(--prose-measure)` on the centered
column inside `#editor-scroll-container`; `72ch` is a hard ceiling. Zen Mode MUST
respect the user's chosen `--prose-size`, `--prose-leading`, and `--prose-measure`.

## 5. Application Shell Layout (`100vh`) (Updated Additions)
- **Top Header (`height: 48px`, `border-bottom: 1px solid var(--border-subtle)`):**
  - **Left:** Toggle Left Binder button (`[data-testid="toggle-left"]`), Novel Title (loaded from `.ncw/project.json`, or `novel.json` in a legacy project), active `bab-NN.md` filename badge.
  - **Center:** A single typography popover (`[data-testid="typography-button"]`) that owns every writing-display control: size (`A-`/`A+`), line-height, measure, Font (`Serif | Sans | Mono`), Theme (`Sepia | Dark | Light`), Language (`ID | EN`), and Typewriter. Putting them in one popover keeps them reachable on phones, where the old inline bars had to be hidden.
  - **Right:** `Export` button (opens `publishing.py` modal), Zen Mode toggle (`Ctrl+\`, `[data-testid="toggle-zen"]`), Toggle Right Inspector (`[data-testid="toggle-right"]`).
  - **Flex rules:** the identity block is `flex: 0 0 auto` sized to its contents, and the typography block uses `margin-left: auto` so the `Aa` button sits against the right group. The right group is `flex: 0 0 auto`. The title truncates with an ellipsis instead of pushing controls off the header. Below `560px` the active-chapter badge is dropped and the title keeps at least `56px`. No control may overflow the header at any width (`tests/test_vis_webui.py::HeaderShellTest`).
  - **Popover placement:** anchored to the right edge of the `Aa` button (`right: 0`, `max-width: calc(100vw - 24px)`). Below `1000px` it switches to `position: fixed`, `top: 52px`, `right: 12px` so it cannot be clipped by the header. Every Font, Theme, and Language button must stay visible and clickable on a phone (`test_ponsel_semua_kontrol_tampil_di_popover`).
- **3-Column Main Workspace (`height: calc(100vh - 80px)`):**
  - **Left Binder (`width: 256px`, collapsible) — 3-tier navigation tree (Updated for Group C):**
    - **Tier 1 — Novel:** a single root row showing the project title from `project.json` (or `novel.json` in legacy mode), always expanded.
    - **Tier 2 — Bab:** every `chapters/bab-NN.md` sorted numerically, with chapter title (leading `# Heading` or project metadata), filename badge, and live word count. Each chapter row carries a collapse toggle (`[data-testid="binder-toggle"]`, `aria-expanded`) that hides or shows its scenes **without opening another chapter**.
    - **Tier 3 — Adegan:** scene rows parsed from `scenes/bab-NN.md` (`## Adegan N` headings). Clicking one loads that chapter and opens its **Scene Beat Card**; clicking the chapter row loads the chapter without opening a scene.
    - `+ New Chapter` button creates the next sequential `chapters/bab-NN.md` file.
    - Tree state (`binder_collapsed`) and the selected scene (`active_scene`) persist in `.ncw/workspace.json`, so a reload returns to the same beat even when `localStorage` is cleared; the `ncw.binder.collapsed`/`ncw.binder.scene` keys remain the offline fallback.
  - **Center Editor Canvas (`flex: 1`):**
    - **Scene Beat Card (`[data-testid="scene-beat-card"]`, `Updated for Group C`):** a read-only strip above the manuscript column, rendered only while a binder scene is selected. Shows the scene heading, POV, goal, conflict, outcome, and target words from `scenes/bab-NN.md`, with a fold control (`[data-testid="beat-fold"]`). It is presentation only: selecting a scene never injects text into `chapters/bab-NN.md`, and the editor textarea stays byte-identical.
    - Centered column (`max-width: var(--prose-measure)`, default `68ch`) housing a synchronized **Transparent Backdrop + Textarea Stack**:
      - `#editor-backdrop`: `pointer-events: none`, `color: transparent`, mirrors exact whitespace/wrapping and renders `<mark class="codex-underline" data-type="character|location|lore">` (`border-bottom: 1.5px dotted`) beneath matched Codex terms.
      - `#editor-textarea`: `background: transparent`, `color: var(--text-primary)`, `caret-color: var(--accent-primary)`, `resize: none`, auto-expanding height inside the outer scroll container so both layers never desync on scroll.
  - **Right Inspector (`width: 340px`, collapsible):**
    - Two segmented tabs at top:
      1. **`Codex`:** Category filter (`All`, `Characters`, `Locations`, `Lore`), search input, `+ New Entry` form, and entity cards persisted to `.ncw/codex.json` (legacy: `novel.json`).
      2. **`Assistant & Check`:** split into two labelled groups so the busy panel stays calm:
         - **`Kerja` (always visible, expanded):** the daily revision tools.
           1. **AI Continuity Checker (`#continuity-block`, a `<details open>` `[data-testid="continuity-block"]`):** chapter scope picker, optional cheaper audit model, a compact one-line token/cost estimate (`#continuity-estimate`), and a read-only findings list with `Jump to Quote` and `Ignore`. The `<summary>` carries a live badge with the finding count.
           2. **Revision Notes (`#notes-block`):** inline HTML comments grouped by chapter, with a badge showing the note count.
           3. **Diction Check (`#diction-block`):** echo/crutch-word highlight toggle plus the crutch-word chip editor on one row; badge shows the crutch-word count.
         - **`Pengaturan` (collapsed `<details>` by default):** occasional setup and one-off tools. Each `<summary>` shows a status badge so the state reads even while folded.
           - *Voice & Style Guide* (`#voice-block`).
           - *Safe Name Refactor* (`#refactor-block`): old/new fields, scope checkboxes on one wrapping row, Preview/Apply, and a result badge.
           - *Character Presence* (`#presence-block`): presence grid, badge with the character total.
           - **LLM Settings (BYOK)** (`#llm-block`, collapsed): bound to `/api/settings/llm`, with a badge showing whether the server holds a key.
           - *AI Detection (Pangram)* (`#detect-block`): trigger `POST /api/detect`; badge shows the AI percentage after a run.
           - *Snapshot History* (`#snapshots-block`): list with one-click rollback from `.ncw/history/` (legacy: `.novel_history/`); badge shows the snapshot count.
         - Sections use the native `<details>`/`<summary>` markup (no scripted accordion): the chevron rotates, the row is the whole tap target, and every `id`/`data-testid` from the flat layout is preserved so the Playwright hooks keep working.
- **Bottom Status Bar (`height: 32px`):**
  - **Left:** Auto-save status (`Saved` / `Saving...` / `Save failed`) synced with `PUT /api/chapters/<id>`.
  - **Right:** Live word count, character count, estimated reading time (`words / 200` min), and daily word goal progress bar.

## 6. Interactive Components Specification (Updated Additions)

### A. Codex Quick-Peek Popover (`[data-testid="codex-quick-peek"]`)
- **Trigger:** Clicking inside `#editor-textarea` when `selectionStart` falls within a matched Codex entity's character span.
- **Positioning:** Computed via an offscreen mirror `<div>` matching textarea typography; positioned `8px` below the clicked word and clamped within viewport boundaries.
- **Content:** Entity name, category badge, short summary, and `Edit in Codex` button (opens Right Inspector and focuses that entity). Dismissed on `Escape` or outside click.

### B. Floating AI Selection Toolbar (`[data-testid="ai-floating-toolbar"]`)
- **Trigger:** Appears `8px` above the selection bounding box whenever `selectionEnd - selectionStart >= 10` in `#editor-textarea`.
- **Actions:**
  1. `✨ Sensory Details` (`mode: "sensory"`)
  2. `🎭 Show, Don't Tell` (`mode: "show"`)
  3. `🔄 3 Rhythm Variants` (`mode: "variants"`)
  4. `✏️ Custom Prompt` (toggles an inline `<input>` for ad-hoc instructions)
  5. `📝 Expand Beat` (`mode: "expand"`), which reads matching scene cards from `scenes/bab-NN.md` + active Codex entries to draft prose from outline beats inside the Inline Diff Review Card.

### C. Inline Diff Review Card (`[data-testid="ai-diff-card"]`) (Updated for Group B)
- **Behavior:** Opens directly below the active paragraph or anchored at the bottom of the reading column (`max-width: var(--prose-measure)`) when an AI micro-action runs. Streams SSE tokens from `POST /api/ai/transform` (`writer.py` via `urllib.request`).
- **Context Transparency Pill:** Displays a subtle header badge listing active Codex entries injected into the prompt and their match reason (`Direct` vs. `Nearby`), fed by the leading `codex_context` SSE event.
- **Display:**
  - Original selected excerpt styled with `--diff-remove-bg`.
  - Streamed AI proposal styled with `--diff-add-bg`.
- **Multi-Variant Tabs:** `show`, `sensory`, and `variants` modes render 3 switchable tabs (`Variant 1`, `Variant 2`, `Variant 3`) populated progressively as SSE `===VARIASI_N===` markers stream in.
- **Editable Proposal Surface:** The active variant renders inside an editable `<textarea>` styled with `--diff-add-bg` so the writer can refine wording inline before committing.
- **Controls:**
  - `Replace Text` (saves a pre-AI snapshot via `POST /api/snapshots`, replaces exact `[selectionStart, selectionEnd]` slice in `#editor-textarea`, and triggers debounced auto-save).
  - `Insert Below` (keeps original text and inserts AI proposal below separated by `\n\n`).
  - **Granular Phrase Insertion:** Highlighting a substring inside the editable proposal enables `Insert Selected Phrase` (inserting only the highlighted words into the manuscript after creating a pre-AI snapshot).
  - `Retry` (re-streams the request).
  - `Cancel` (`Esc` — dismisses card without modifying the manuscript).

### D. Export / Publishing Modal (`publishing.py` Integration)
- **Trigger:** `Export` button in the Top Header.
- **Controls:** Output format selector (`DOCX`, `EPUB`, `Print PDF`, `A5 Mini PDF`, `HTML`, `Markdown (.md)`), system font selector populated from `fc-list`, optional `epubcheck` validation toggle, and `Generate File` button invoking `POST /api/publish`.
- **Markdown (`.md`) export:** supports both **Single Active Chapter** (`bab-NN.md`) and **Merged Full Manuscript** (via the existing `build` pipeline).

### E. Zen Mode (Focus Mode)
- **Trigger:** `Ctrl+\` (`Cmd+\` on macOS) or the Top Header Zen button.
- **Behavior:** Sets `data-zen="true"` on `#app-shell`, hiding Left Binder, Right Inspector, and Bottom Status Bar (`transition: 180ms ease`). Top Header fades to `opacity: 0` and reveals on pointer hover within `24px` of the top viewport edge, displaying an `Exit Zen Mode (Esc)` pill.

### F. AI Continuity Checker (`[data-testid="continuity-block"]`) (New in Group C)

The Inspector's **Assistant & Check** tab audits one chapter against the rest of the story. It reads; it never writes to `chapters/` or project metadata.

- **Audit context (`writer.kumpulkan_konteks_audit`):** the full `chapters/bab-NN.md` text, the relevant Codex profiles resolved from that text, `bible/timeline.md` up to and including this chapter, the `bible/plot-threads.md` table, and the opening/closing sentences of earlier chapters. Plot-thread rows are split by status: open rows and *mixed* rows such as `Tertutup — dialihkan` are kept, because a transferred thread is still a live reference even though its own column says closed.

- **Estimate before spending (`POST /api/continuity/estimate`):** takes `chapter` and an optional `model`. Returns characters, input tokens, an output-token estimate, and USD cost from a per-million-token price table matched by longest substring on the model name. It makes **no network call**, so it is safe to recompute while the writer types. When the model is not in the table the response carries `price: null` and the card shows `harga tidak diketahui`, never a fake zero. The card debounces roughly 400 ms and cancels any in-flight estimate.

- **Run the audit (`POST /api/continuity/check`):** sends the assembled context with `temperature: 0.2` through `urllib.request` using the active model unless the writer picked a lighter audit model. Returns `{findings: [{category, severity, quote, issue, reference}]}`. A `quote` that is not an exact substring of the chapter is kept but flagged `found: false`, because a paraphrased quote cannot be jumped to.

- **Finding card (read-only):** severity badge, quoted line in `--diff-add-bg`-adjacent styling, the issue, and the reference to canon. Two actions:
  - **`Lompat ke Kutipan` (`[data-testid="finding-jump"]`):** finds the quote in `#editor-textarea`, scrolls the manuscript to it, selects `[start, end]`, and focuses the textarea. It does **not** mark the document dirty and does **not** trigger a save; the file hash is unchanged. Disabled when `found` is false.
  - **`Abaikan`:** hides the finding locally. Ignored findings are stored in `.ncw/workspace.json` under `ignored_findings` (a map keyed by `<project>::<chapter>`), so they survive a full reload even when `localStorage` is cleared; `localStorage` under `ncw.continuity.ignored` remains the offline fallback. No new field is added to `project.json`.

### G. Typewriter Scroll (`ncw.editor.typewriter`)
- **Toggle:** Button in the editor typography bar (`[data-testid="toggle-typewriter"]`), persisted as `typewriter` in `.ncw/workspace.json`; `localStorage` stays the offline fallback.
- **Behavior:** Adds `50vh` bottom padding to `#editor-scroll-container` and smoothly centers the active cursor line vertically (`50%` viewport height) on input/navigation using the existing offscreen mirror `<div>`. Keep `#editor-textarea` text color opaque (`var(--text-primary)`) to avoid backdrop ghosting.

### H. Inline Revision Notes Board (`<!-- ... -->`)
- **Source:** `GET /api/notes` scans `chapters/bab-*.md` for HTML comments (`<!-- note -->`), which `pandoc` naturally strips during DOCX/EPUB/PDF export.
- **UI (`Assistant & Check` Tab):** Lists all inline notes grouped by chapter. Clicking an item switches to that chapter and invokes `jumpToQuote` on the raw comment without mutating the file.

### I. Offline Word Echoes & Crutch Words Detector
- **Zero-API Execution:** Runs purely client-side in `webui_assets/index.html` when `[data-testid="toggle-diction-check"]` is enabled.
- **Highlights:** Renders subtle dashed underlines in `#editor-backdrop` for repeated non-stopwords within a `100`-word sliding window and user-editable crutch phrases stored in `.ncw/project.json` (`crutch_words`; legacy: `novel.json`).

### J. Safe Cross-Chapter Entity Refactor
- **Two-Step Workflow:**
  1. `POST /api/refactor/preview` accepts `{old_name, new_name, case_sensitive, include_scenes, include_codex}`, matches with word boundaries (`\b` semantics), and returns `{total, files: [{path, kind, count, lines: [{line, text}]}]}` without writing anything. Chapters are always in scope; scene cards and `codex.json` are optional.
  2. `POST /api/refactor/apply` recomputes the same plan, writes a backup of every affected file to `.ncw/history/refactor/<stamp>/<relative path>` **before** writing any change, then replaces atomically. `codex.json` is edited structurally (string values only) so JSON keys and syntax cannot be corrupted.
- **Validation:** empty names, names longer than 120 characters, or `old_name == new_name` return `400`; a plan with no matches returns `400 refactor_kosong` and creates no backup directory.

### K. Character Presence Grid
- **Endpoint:** `GET /api/analytics/presence` counts each Codex `character` (and its aliases) per chapter, case-insensitively and on word boundaries. It returns `{chapters: [{id, number, title}], characters: [{id, name, aliases, counts, total, max_gap}]}`.
- **`max_gap`:** the longest run of consecutive chapters with zero mentions, including leading and trailing runs; a character that never appears gets the chapter count.
- **UI:** a compact `Character x Chapter` table in the Inspector. A subtle `!` marks rows whose `max_gap` is greater than 3. Clicking any cell loads that chapter.

## 7. Keyboard Shortcuts
- `Ctrl/Cmd + \` : Toggle Zen Mode
- `Ctrl/Cmd + K` : Open Floating AI Selection Toolbar on active selection (or current paragraph if no text is selected)
- `Ctrl/Cmd + Shift + C` : Quick-add selected text as a new Codex entry
- `Escape` : Dismiss Inline Diff Review Card, Codex Quick-Peek Popover, Export Modal, or exit Zen Mode

## 8. Testing & Verification Hooks
- Attach deterministic `data-testid` attributes to core interactive controls (`toggle-left`, `toggle-right`, `toggle-zen`, `editor-textarea`, `codex-quick-peek`, `ai-floating-toolbar`, `ai-diff-card`, `typography-button`, `typography-popover`, `prose-size-minus`, `prose-size-plus`, `prose-size-label`, `export-modal`, `binder-toggle`, `scene-item`, `scene-beat-card`, `beat-fold`, `continuity-block`, `continuity-estimate`, `continuity-run`, `finding-card`, `finding-jump`) so Playwright browser tests in `tests/` remain locale-independent across `id` and `en`.
- Ensure `webui_assets/index.html` is bundled cleanly via `MANIFEST.in` and verified with Python's `unittest` suite and `scripts/sync_skill.py`.
- **(Group D additions)** Attach deterministic `data-testid` attributes for Playwright verification: `toggle-typewriter`, `notes-list`, `toggle-diction-check`, `refactor-preview-btn`, `refactor-apply-btn`, and `presence-grid`. The notes board also marks each row `note-item`, and the crutch-word control uses `crutch-input` / `crutch-add`. The refactor preview container uses `refactor-preview`, and every presence cell uses `presence-cell` plus `data-chapter`.
