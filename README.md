# BHASVIC brand converter

Rebrand college documents automatically. Upload an existing Word (`.docx`) or PDF document and get back the
same content as an **on-brand BHASVIC Word file plus a matching, accessible PDF**, in seconds.

Each document is **rebuilt, not restyled**. The converter pulls out the text and structure (headings, paragraphs,
lists, tables, images), then pours them into one locked brand template. Every font, size and colour comes from
a single brand file, the wording is never changed, and nothing is sent to any outside service: it runs entirely
on your own Docker host or PC.

![Before and after: the 2027 admissions policy converted to the new brand](docs/images/before-after-admissions-policy.png)

## Features

- **Word and PDF in, Word and PDF out.** Text-based PDFs and `.docx` files up to 25 MB (about 50 pages).
- **Understands messy documents.** Picks up headings from Word styles or from font sizes, typed bullets,
  "Label: value" facts, `1.1 / a)` clause numbering (kept exactly as typed), cover pages, landscape layouts,
  tables and images. Old headers, footers, page numbers and logos are dropped; the template supplies new ones.
- **Seven automatic quality checks** on every file: no text lost, brand styles only, brand fonts only and
  embedded, colour pairs, heading order, uncertain blocks, and PDF accessibility (tagged, titled, `en-GB`).
- **Missing characters handled.** Letters and symbols the brand fonts don't have (Cyrillic, Greek, arrows,
  ticks) use approved open-licence backup fonts for just those characters, so nothing turns into boxes.
- **Knows its limits.** Posters, multi-column layouts and very long designed reports are flagged for manual
  redesign; flowcharts are kept as pictures and flagged.
- **Web app for staff.** Drag in files or a whole folder, watch progress, see the checks and a before/after
  preview, download Word/PDF or everything as a zip that keeps the folder structure. Microsoft sign-in, limited
  to `@bhasvic.ac.uk` accounts. Files are deleted after 24 hours.
- **Command line for bulk jobs.** Convert a whole OneDrive or SharePoint library synced to a PC in one go.

![The web app showing checks and a before/after preview](docs/images/web-app.png)

## Quick start

### Docker (recommended)

```bash
git clone https://github.com/MarkyWMon/bhasvic-brand-coverter-claude.git
cd bhasvic-brand-coverter-claude
cp .env.example .env          # fill in your Microsoft Entra ID app details
docker compose up -d --build  # then open https://<your host>/
```

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for setting up Microsoft sign-in, HTTPS and server sizing.

### Try it locally without sign-in

Needs Python 3.12+ and LibreOffice.

```bash
pip install -r requirements.txt
sudo cp brand/fonts/*.ttf /usr/local/share/fonts/ && fc-cache -f   # macOS: copy them to ~/Library/Fonts
AUTH_MODE=dev DATA_DIR=./data uvicorn app.main:app --port 8080     # open http://localhost:8080
```

### Command line

```bash
# one file
python -m converter convert "Safeguarding Policy.docx" --out work

# a whole folder (e.g. a synced SharePoint library), copying finished files into a mirror of its folders
python -m converter convert "~/OneDrive - BHASVIC/Policies" --out work --export "~/Branded/Policies"
```

Each run writes `work/SUMMARY.md`, a table of every document and its check results.

## How it works

```
upload ─► 1 Ingest ─► 2 Extract ─► 3 Normalise ─► 4 Render ─► 5 PDF ─► 6 Check & preview
          checks type,  python-docx   rules engine    brand        headless    7 quality checks,
          size, scans   / PyMuPDF     assigns roles   template     LibreOffice before/after thumbnails
```

Every step writes its output to the job folder, so a problem can be inspected and re-run from that step.
Full detail, including the rules engine, is in [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

## Repository layout

| Path | What it is |
| --- | --- |
| `brand/tokens.json` | The single source of brand values: colours, fonts, sizes, spacing, logo, backup fonts |
| `brand/bhasvic-brand.dotx` | The generated master Word template (also usable directly in Word) |
| `brand/fonts/`, `brand/logos/` | Work Sans, Karla and backup fonts (all SIL Open Font Licence); the college symbol |
| `converter/` | The conversion pipeline and command line |
| `app/` | FastAPI web app and the single-page front end |
| `tests/` | Automated tests for the rules engine, pipeline, backup fonts and web app |
| `BRIEF.md` | The original project brief |
| `docs/` | How it works, deployment, and open brand decisions |

Changing a brand value? Edit `brand/tokens.json`, then run `python -m converter build-template`.

## Results on real college documents

Tested on 11 real documents (policies, job packs, a letter, guides, plans and reports). All converted; 10 of 11
pass every blocking check with 99.7–100% of words kept. The one that fails is a 108-page designed
self-assessment report, which is correctly flagged for manual redesign. A typical 20-page document converts in
about 5 seconds.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest tests
```

The tests also run on every push via GitHub Actions.

## Status and open decisions

This is a working proof of concept. Brand decisions still to confirm (print type sizes, hyperlink colour,
table banding, backup fonts, logo sizes, how red/amber/green status labels should look, letter layout) are
listed in [docs/BRAND_DECISIONS.md](docs/BRAND_DECISIONS.md) and marked `TODO(brand)` in the code.

## Licences

The fonts in `brand/fonts` are under the SIL Open Font Licence. The BHASVIC logo is the college's and is not
covered by any licence in this repository. PDF reading uses PyMuPDF, which is AGPL-licensed: fine for the
college's own use and for this public repository, but anyone building a closed product on this code would need
to replace it or buy a commercial PyMuPDF licence.
