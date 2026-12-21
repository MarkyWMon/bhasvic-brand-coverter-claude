# How the converter works

## The six steps

| Step | Module | Output in the job folder |
| --- | --- | --- |
| 1 Ingest | `converter/pipeline.py` | `01_source.*`. Rejects other file types, files over 25 MB, password-protected files and scanned PDFs (no text layer). |
| 2 Extract | `converter/extract_docx.py` (python-docx), `converter/extract_pdf.py` (PyMuPDF) | `02_extract.json`, `images/` |
| 3 Normalise | `converter/rules.py` | `03_model.json`: one block per paragraph, list item, table or image, each with a role |
| 4 Render | `converter/render.py` | The branded `.docx`. Only template style names are applied; fonts are embedded. |
| 5 PDF | `converter/pdf.py` | Tagged PDF (PDF/UA options on) with title and `en-GB` language, via headless LibreOffice |
| 6 Check | `converter/checks.py`, `pipeline.thumbs` | `06_report.json` and `preview/` before/after thumbnails |

## Extraction

**Word files** are read directly with python-docx: real style names, list numbering, bold/italic/underline,
hyperlinks, tables (with merged cells) and embedded images. Text in the source headers and footers is ignored.

**PDFs** are read with PyMuPDF, which gives the font size and weight of every line, so headings can be ranked.
The PDF reader also:

- joins lines back into paragraphs, including paragraphs split across a page break;
- detects tables (dropping empty ruling columns, and ignoring boxes drawn round ordinary text);
- drops text repeated at the top or bottom of most pages (old headers and footers), page numbers, rotated
  watermark text and the old "BHASVIC" wordmark;
- drops page-background images and header-zone logos, keeps other images at their original resolution;
- keeps diagrams drawn from coloured shapes (flowcharts) as a picture of that region, and flags them;
- turns Symbol/Wingdings private-use codes back into real characters (ticks, arrows, boxes);
- flags multi-column layouts, posters and documents over 50 pages for manual redesign;
- switches the output to landscape when most source pages are landscape.

## The rules engine (`converter/rules.py`)

Each block gets one role: `title`, `subtitle`, `h1`–`h3`, `body`, `bullet`, `number`, `clause`, `quote`,
`caption`, `table` or `image`.

1. Word heading, title, list and caption styles map directly.
2. Otherwise font sizes larger than the body text are ranked: largest is `h1`, then `h2`, then `h3`.
3. Short bold lines at body size become headings, except:
   - "Label: value" lines (`Closing date: 15 April`) stay as bold body text;
   - runs of three or more bold lines in a row are facts, not headings;
   - a numbered bold heading under an un-numbered one sits a level lower.
4. `1. POLICY STATEMENT` style lines (number plus capitals) become headings.
5. Clause numbers such as `2.1`, `a)` and `(iii)` are kept as typed, with a hanging indent and a second
   indent level for sub-clauses. They are never renumbered.
6. Lines starting with `•`, `-`, `▪` and similar become bullets.
7. A PDF cover page (page 1 with very little text) becomes the title and subtitle lines.
8. The first `h1` on page 1 becomes the title if there isn't one; if a document has no `h1`, all headings
   move up a level.
9. Anything the rules can't decide confidently is marked `uncertain` and counted in the report.

`classify_uncertain(blocks)` is a clearly separated hook where a small local model could later re-check
uncertain blocks. It currently returns the rules' answer unchanged. No external AI service is ever called.

## Quality checks

| Check | Rule | Blocking |
| --- | --- | --- |
| No text lost | At least 99.5% of the source words (ignoring dropped headers, footers, page numbers) appear in the output | Yes |
| Brand styles only | Every paragraph uses a template style; runs carry only bold, italic, underline or a template character style | Yes |
| Fonts present | Only Work Sans and Karla, plus approved backup fonts for missing characters, all embedded in Word and PDF | Yes |
| Colour pairs | No white on mint, no small red text on stone, no direct shading | Yes |
| Heading order | No skipped heading levels | No |
| Uncertain blocks | Number of blocks the rules weren't sure about | No |
| PDF accessibility | Tagged, has a title, language `en-GB` | Yes |

## Missing characters and backup fonts

Karla and Work Sans cover Western European letters only. When a character isn't in the brand font, the
renderer wraps just that character in one of three template character styles:

| Style | Font | Covers |
| --- | --- | --- |
| `Fallback Text` | Noto Sans | Cyrillic, Greek, Vietnamese and other letters |
| `Fallback Symbols` | Noto Sans Symbols 2 | Shapes, ticks, boxes, dingbats |
| `Fallback Math` | Noto Sans Math | Arrows and maths signs |

Backup fonts are embedded only in documents that use them. Characters that no font covers (such as emoji) are
kept and listed in the report. The app refuses to convert if the brand fonts aren't installed, and `/healthz`
reports font status.

## Web app (`app/`)

FastAPI serves a small JSON API and one HTML page with no external scripts or CDNs.

- `auth.py`: trusts the signed-in email passed by an identity proxy (oauth2-proxy, Azure Easy Auth) and only
  allows the configured domain. `AUTH_MODE=dev` skips sign-in for local testing.
- `storage.py`: job folders on a Docker volume, deleted after `RETENTION_HOURS`.
- `jobs.py`: a small worker pool (`JOB_WORKERS`), with a per-user limit on documents in progress.

These three files are the only parts that would change to host the app somewhere else (for example cloud
storage or a hosted queue); the converter itself stays the same.
