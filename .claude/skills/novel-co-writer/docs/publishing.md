# Publishing Guide

All publishing data lives in `.ncw/publishing.json` (legacy projects: `publishing.json`
in the root; a new project has only the `.ncw/` copy). The file is optional: without it, `build` still produces a book, just
without the copyright page, cover, and back matter.

## Fields

| Field | Type | Default | Function |
|---|---|---|---|
| `isbn` | string | `""` | Print or electronic ISBN |
| `publisher` | string | `""` | Publisher name |
| `imprint` | string | `""` | Imprint or line |
| `copyright_year` | string | the year from `date` | Copyright year |
| `copyright_holder` | string | the author name | Copyright holder |
| `edition` | string | `""` | Edition note |
| `bisac` | list | `[]` | BISAC category codes |
| `keywords` | list | `[]` | Store keywords |
| `price` | object | `{}` | Prepared for a catalog, not used yet |
| `trim` | object | 13 x 19 cm | Trim size for the PDF |
| `bleed_mm` | number | `0` | Bleed per side for the PDF |
| `pdf_chapter_start` | string | `"any"` | `"any"` starts on the next page; `"right"` forces an odd page |
| `cover` | string | `assets/cover.jpg` | Cover file |
| `cover_credit` | string | `""` | Illustration credit |
| `dedication` | string | `""` | Dedication page |
| `acknowledgments` | string | `""` | Acknowledgments |
| `author_bio` | string | `""` | About the author |
| `also_by` | list | `[]` | Other works |
| `website` | string | `""` | Site or contact |

Example:

```json
{
  "isbn": "978-602-0000-00-0",
  "publisher": "Penerbit Contoh",
  "imprint": "Lini Fiksi",
  "copyright_year": "2026",
  "copyright_holder": "Nama Penulis",
  "edition": "Cetakan pertama, 2026",
  "bisac": ["FIC000000", "FIC027000"],
  "keywords": ["novel", "slice of life", "laundry"],
  "trim": {"width_cm": 13.0, "height_cm": 19.0},
  "bleed_mm": 3,
  "cover": "assets/cover.jpg",
  "cover_credit": "Ilustrasi oleh ...",
  "dedication": "Untuk ...",
  "acknowledgments": "Terima kasih kepada ...",
  "author_bio": "Nama Penulis menulis ...",
  "also_by": ["Judul Lain (2025)"],
  "website": "https://contoh.id"
}
```

`pdf` also reads two keys that are not in the table above: `crop_marks` (bool, also
implied by a nonzero `bleed_mm`) and `gutter_mm` (number, default `0`).

## Cover

- Format: JPEG or PNG.
- Ideal: 1600 x 2560 px.
- Warned minimum: 1200 x 1800 px.
- EPUB uses the cover as a page of its own.
- DOCX puts the cover on the first page, 12 cm wide.
- The print PDF does not use the cover; a designer usually makes it separately.

`doctor` reads the file dimensions and warns when they are too small.

## Front and back matter

`package` produces:

- **Copyright:** holder, publisher, imprint, ISBN, edition, BISAC, keywords, cover
  credit, site.
- **Dedication:** only when `dedication` is filled.
- **Acknowledgments:** only when filled.
- **About the author:** only when `author_bio` is filled.
- **Other works:** only when `also_by` has entries.

Every section uses Heading 1, so it appears in the EPUB and DOCX table of contents.

## EPUB metadata

| Field | Metadata |
|---|---|
| `title` | `dc:title` |
| `author` | `dc:creator` |
| `language` | `dc:language` |
| `date` | `dc:date` |
| `uuid` | primary `dc:identifier` |
| `isbn` | extra `dc:identifier`, `urn:isbn:...` |
| `publisher` | `dc:publisher` |
| `bisac` | `dc:subject` per code |
| blurb | `dc:description` |

## Print

`novel.py pdf` uses:

- `trim.width_cm` and `trim.height_cm`.
- `bleed_mm` on each side.
- Margins 2 cm top/bottom, 2 cm inner, 1.5 cm outer.
- DejaVu Serif when available.

What this tool still does not do:

- Colour conversion to CMYK.
- Overprint and total ink coverage checks.
- Front/back cover placement.

Crop marks and a binding gutter are drawn only when `crop_marks` is set or `bleed_mm` is
nonzero and `gutter_mm` is set; they land on an A4 sheet around the trim block. For
production, hand the PDF and the cover to a printer or a layout designer.

## ISBN and BISAC

- In Indonesia, ISBNs are issued by Perpusnas. For an ebook the ISBN is optional in some
  stores, but it helps cataloguing.
- BISAC is a store category code. One example for general fiction: `FIC000000`. Check
  the official list before filling it in.
- Do not invent an ISBN. Leave it empty when there is none yet.