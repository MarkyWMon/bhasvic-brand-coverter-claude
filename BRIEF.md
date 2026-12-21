# Brand converter app: coding agent brief


## How to use this brief

Give the coding agent this brief **plus three kinds of files**: the exact brand values in writing, a fully styled reference document, and the real logo and font files. Each covers a gap the others leave.

| What to supply | Why the agent needs it |
| --- | --- |
| This brief, with the brand specification section filled in | Exact numbers (font, size, colour, spacing) that code can apply without guessing |
| A styled reference document (ideally the master `.dotx` itself) | Shows how the values combine on a real page; the agent can copy its styles directly instead of rebuilding them |
| Logo, wordmark and font files | Text descriptions of a logo can’t be turned into a file; the agent needs the real assets |
| 10–20 real “before” documents | Test material covering the messy cases the converter must handle |

Save this brief as `BRIEF.md` (or `CLAUDE.md`) at the root of the repository so the agent re-reads it every session. Put the assets in `/brand` and the test documents in `/samples/before`.

## Goal and proof-of-concept scope

Build a web app where BHASVIC staff upload an existing Word (`.docx`) or PDF document and download the same content as a fully on-brand `.docx` and a matching PDF. Each document is **rebuilt, not restyled**: the app extracts the content and structure, then pours it into one locked brand template. Brand values are never chosen by code at runtime or by any AI model; they come only from the template and the brand values file.

**In scope for the proof of concept**

- Single-file upload of `.docx` and text-based PDF, up to 50 pages
- Headings, paragraphs, bulleted and numbered lists, tables, images, captions, headers and footers
- Output: branded `.docx` plus PDF rendered from that same `.docx`
- Side-by-side preview (page thumbnails) before download
- Sign-in restricted to BHASVIC Microsoft accounts

**Out of scope for the proof of concept**

- Scanned PDFs needing OCR (phase 2)
- Batch conversion of whole folders (phase 2)
- Posters, flyers, fillable forms and magazine-style layouts: flag these as “needs manual redesign” rather than converting them
- Any call to an external AI or paid API
- Rewriting or editing the wording of documents

## Architecture

Build the converter as **one Docker image** that runs unchanged on Google Cloud Run for the proof of concept and on a college VM later. Only the services around it change, and the code reaches them through three small interfaces: `storage`, `auth` and `jobs`.

*Diagram: One Docker image runs the proof of concept and production (architecture · one container, two hosting setups)*

Everything inside the highlighted converter box is identical in both setups; the arrows are the plug-in points the agent must keep swappable.

**Proof-of-concept settings on Google Cloud**

- Use the London region (`europe-west2`) for Cloud Run, Cloud Storage and Firestore.
- Firebase Auth with the Microsoft provider, limited to the BHASVIC tenant.
- Cloud Run: 4 vCPU, 8 GB memory, one request per instance, maximum 2 instances, minimum 0, so costs stay capped and near zero when idle.
- Cloud Storage lifecycle rule deletes uploads and outputs after 24 hours.
- Set a Google Cloud budget alert before the first deployment.
- Front end: a simple single-page app (React or plain HTML) on Firebase Hosting that calls the Cloud Run API.

**Container contents:** Python 3.12, FastAPI, Docling (CPU build), python-docx, LibreOffice (headless), the brand fonts and the brand template. Keep Docling’s models inside the image so nothing downloads at run time.

## Conversion pipeline

Every document passes through the same six steps, and each step writes its output to disk so a failure can be inspected and re-run from that step.

1. **Ingest.** Accept `.docx` or `.pdf`. Reject anything else, password-protected files and files over 25 MB, with a clear message.
2. **Extract.** Use Docling for both formats. It produces a structured document (headings, paragraphs, lists, tables, images, reading order). For `.docx`, also read the original Word style names with `python-docx` as a hint.
3. **Normalise.** Convert the Docling output into the intermediate JSON model below. A rules engine decides each block’s role:
   - An existing Word heading style maps directly (Heading 1 → `h1`).
   - Otherwise rank font sizes in the document: the largest bold size used on short lines (under 120 characters) becomes `h1`, the next `h2`, the next `h3`.
   - Lines starting with `•`, `-`, `1.`, `a)` and similar become list items.
   - The first `h1` on page 1 becomes the document title.
   - Headers, footers, old logos and page numbers from the source are dropped; the template supplies new ones.
   - Any block the rules can’t classify confidently is marked `"uncertain": true` and shown to the user in the preview.
4. **Render.** Open the brand template with `python-docx`, clear its body, and write each block using the named template style for its role. Never set fonts, sizes or colours directly on text; only apply style names.
5. **PDF.** Convert the rendered `.docx` with headless LibreOffice (`soffice --headless --convert-to pdf`) with the brand fonts installed in the image. Export as tagged PDF.
6. **Check and preview.** Run the quality checks (see below) and render page thumbnails of the before and after files for the side-by-side preview.

**Intermediate model (one JSON file per document)**

```json
{
  "title": "Safeguarding Policy",
  "doc_type": "policy",
  "blocks": [
    {"role": "h1", "text": "1. Purpose"},
    {"role": "body", "runs": [{"text": "This policy ", "bold": false}, {"text": "applies to all staff", "bold": true}]},
    {"role": "bullet", "level": 1, "text": "Students"},
    {"role": "table", "header": true, "rows": [["Role", "Name"], ["DSL", "…"]]},
    {"role": "image", "src": "img_003.png", "caption": "Figure 1", "uncertain": false}
  ]
}
```

Bold, italic, underline and hyperlinks are kept as inline runs. Every other piece of source formatting (fonts, colours, sizes, spacing) is discarded.

**Optional small local model.** Leave a clearly separated hook (`classify_uncertain(blocks)`) where a small local model can later re-check blocks marked `uncertain`. In the proof of concept the hook returns the rules’ answer unchanged. Do not add any external API call.

## Brand specification

Fonts, colours, logo files and usage rules below come from the BHASVIC design system (Baxter & Bailey brand guidelines, Oct 2026). The design system’s type sizes are for the website, so the point sizes here are a **proposed print scale** for A4 documents; confirm them with the brand owner before the template is finalised.

**Typefaces**

- **Work Sans Bold (700)** for headings only. Never used for body text.
- **Karla** for everything else: Regular (400) for body, SemiBold (600) for lower headings and table headers, Medium (500) for labels.
- Both are open-source Google Fonts. The design system holds web `.woff2` files; Word and LibreOffice need the `.ttf` versions, installed in the Docker image and embedded in the `.docx`.

**Paragraph styles for the Word template**

| Template style | Font | Size / line spacing | Colour | Space before / after |
| --- | --- | --- | --- | --- |
| Title | Work Sans Bold | 28 pt / 1.05 | Red `#EC0C1C` | 0 / 12 pt |
| Subtitle | Karla SemiBold | 14 pt / 1.25 | Charcoal `#232323` | 0 / 18 pt |
| Heading 1 | Work Sans Bold | 20 pt / 1.1 | Red `#EC0C1C` | 24 / 8 pt |
| Heading 2 | Work Sans Bold | 15 pt / 1.15 | Charcoal `#232323` | 18 / 6 pt |
| Heading 3 | Karla SemiBold | 12 pt / 1.25 | Charcoal `#232323` | 12 / 4 pt |
| Body (Normal) | Karla Regular | 11 pt / 1.5 | Charcoal `#232323` | 0 / 8 pt |
| List Bullet / List Number | Karla Regular | 11 pt / 1.5 | Charcoal; red square bullets | 0 / 4 pt |
| Quote | Work Sans Bold | 14 pt / 1.3 | Charcoal on Stone light `#E8E8E2` panel | 12 / 12 pt |
| Caption | Karla Regular | 9 pt / 1.4 | Charcoal | 4 / 12 pt |
| Header / Footer | Karla Regular | 8 pt | Charcoal | – |

**Colours** (set as the custom Office theme)

| Name | Hex | Use in documents |
| --- | --- | --- |
| Red | `#EC0C1C` | Title, Heading 1, bullets, table header fill, accent rules. White text on red passes AA |
| Charcoal | `#232323` | All body text and lower headings (never pure black for text) |
| Stone light | `#E8E8E2` | Quote panels, table row banding |
| Stone | `#D3D3CB` | Table borders, dividers |
| Teal | `#00836B` | Secondary accent only; white text passes |
| Navy | `#003645` | Secondary dark panel only; white text passes |
| Mint | `#00D597` | Secondary accent; charcoal text only, never white |

Colour rules the checker must enforce: never white text on mint; never red body text on stone or stone light (red headings at 24 px and over only); use one secondary colour per document at most.

**Tables**

Header row filled red with white Karla SemiBold 10 pt text. Body rows Karla Regular 10 pt, alternate rows Stone light. 0.5 pt Stone borders. Square corners everywhere: the brand uses no rounded corners, shadows or gradients.

**Page, logo and wordmark**

- A4 portrait, margins 20 mm left and right, 25 mm top, 20 mm bottom.
- The logo is one lockup (red symbol plus black wordmark). Never redraw, recolour, stretch or set the wordmark in a font.
- **First page:** `bhasvic-logo.svg` top-left in the first-page header, 45 mm wide.
- **Following pages:** `bhasvic-logo.svg` top-left, 30 mm wide.
- **Footer:** document title left, “Page X of Y” right, Karla 8 pt, above a 0.5 pt red rule.
- Use `bhasvic-logo-reversed.svg` only on charcoal or navy grounds, and `bhasvic-symbol-white.svg` only on red. The plain-page template needs neither.
- Provide a PNG fallback (600 dpi) of each logo alongside the SVG, because some Word versions don’t display SVG.

## Brand assets and sample files

The agent can build the template from the specification, but it can’t invent the logo or guess what “good” looks like. Put these in the repository before the first session.

| Path in repo | File | Source |
| --- | --- | --- |
| `/brand/tokens.json` | Colours, fonts and type styles | Export from the BHASVIC design system in Claude |
| `/brand/logos/` | `bhasvic-logo.svg`, `bhasvic-logo-reversed.svg`, `bhasvic-symbol.svg`, `bhasvic-symbol-white.svg`, plus PNG fallbacks | Design system / Baxter & Bailey files |
| `/brand/fonts/` | Work Sans 600 and 700, Karla 300–700, as `.ttf` | Google Fonts (open licence) |
| `/brand/reference.docx` | One finished, correctly styled sample document using every style above | Built once by hand in Word, or by the agent in step 1 and then approved |
| `/brand/reference.pdf` | The same document as PDF | Exported from Word |
| `/samples/before/` | 10–20 real college documents: policies, letters, handbooks, guides, some with tables and images, some badly formatted, at least 3 PDFs | Picked from SharePoint, with no personal data |

**Why the reference document matters most.** The agent should treat `reference.docx` as the visual source of truth. If the written specification and the reference document disagree, the reference document wins and the agent must flag the difference. Once approved, `reference.docx` is saved as the master template `bhasvic-brand.dotx`.

## Quality checks and acceptance criteria

The app runs these checks automatically on every conversion and shows the results beside the preview. A document fails if any **blocking** check fails.

| Check | Rule | Blocking |
| --- | --- | --- |
| No text lost | Normalised word sequence of output matches input at 99.5% or above (ignoring old headers, footers and page numbers) | Yes |
| Brand styles only | Every paragraph in the output uses a style from the template; no direct font, size or colour formatting | Yes |
| Fonts present | Only Work Sans and Karla are used; fonts are embedded in the `.docx` and the PDF | Yes |
| Colour pairs | No text and background pair breaks the colour rules in the brand specification | Yes |
| Heading order | No skipped levels (an `h3` directly under an `h1` is flagged) | No |
| Uncertain blocks | Count of blocks marked `uncertain`, highlighted in the preview | No |
| PDF accessibility | PDF is tagged, has a title and document language set to English (UK) | Yes |

**The proof of concept is accepted when:**

- [ ] 15 of the 20 sample documents convert with no blocking failures
- [ ] A brand reviewer rates those 15 as “on-brand without edits”
- [ ] Word and PDF outputs look the same, page for page
- [ ] A 20-page document converts in under 60 seconds on 4 vCPU and 8 GB RAM
- [ ] The same Docker image runs on Cloud Run and on a college VM with only configuration changes
- [ ] No outbound network calls during conversion (checked by running the container with networking blocked)

## Build order and guardrails

Work in this order and stop for review at the end of each stage. Don’t start the web interface until stage 3 passes on the sample documents.

1. **Template.** Build `bhasvic-brand.dotx` from the brand specification and assets, then generate `reference.docx` showing every style. Stop for brand review.
2. **Word-only converter (command line).** `convert input.docx --out ./out` produces the branded `.docx`, the PDF and a JSON check report. Run it across `/samples/before`.
3. **PDF input and checks.** Add Docling extraction for PDFs and all the quality checks. Produce a summary table of results for the 20 samples.
4. **Web app on Firebase / Cloud Run.** Upload, progress, before-and-after preview, download, sign-in.
5. **Hardening.** Job queue, rate limits, logs, file clean-up, then a test deployment on a college VM.

**Guardrails for the agent**

- Never change, summarise or reword document text.
- Never call an external AI service or paid API; everything runs inside the container.
- Never hard-code a font, size or colour in conversion code: read them from the template or `tokens.json`.
- Keep cloud-specific code behind a small interface (`storage`, `auth`, `jobs`) so the Firebase pieces can be swapped for local equivalents without touching the converter.
- Use only test documents with no personal data during the proof of concept.
- Write tests for the rules engine using small fixture documents, and run them on every change.
- When unsure about a brand decision, leave a `TODO(brand)` note and list it in the stage summary rather than guessing.
