"""Read a text-based PDF into raw blocks using PyMuPDF.

Keeps font size / bold per line so rules.py can rank headings. Repeated
headers, footers, page numbers and old logos are dropped and listed in
`dropped` so the text check can ignore them.
"""
import re
from collections import Counter
from pathlib import Path

import pymupdf

BULLET_CHARS = "•●▪■◦○·–\u2013\u2014-\uf0b7\uf0a7\uf076\uf0d8\uf0fc\uf0a8\uf0e0\u27a2\u25ba\u2022\u2023\u2043\u25cf\u25aa\u25a0\u2219\u2713\u2714\u27a4\u25b6\u2610\u25e6"
BULLET_FONTS = ("symbol", "wingding", "courier")
PAGE_NO = re.compile(r"^\s*(page\s*)?\d+(\s*(of|/)\s*\d+)?\s*(\|?\s*p\s*a\s*g\s*e)?\s*$", re.I)
OLD_WORDMARK = re.compile(r"^\s*BHASVIC\s*$")


def _is_bold(span):
    f = span["font"].lower()
    return bool(span["flags"] & 16) or any(k in f for k in ("bold", "black", "heavy", "semibold"))


def _is_italic(span):
    f = span["font"].lower()
    return bool(span["flags"] & 2) or "italic" in f or "oblique" in f


def _inside(b, r, pad=1.5):
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return r[0] - pad <= cx <= r[2] + pad and r[1] - pad <= cy <= r[3] + pad


def _key(text):
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", text.strip().lower()))


def _lines(page, table_rects, links):
    d = page.get_text("dict", sort=True, flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)
    out = []
    for bi, block in enumerate(d["blocks"]):
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            spans = [s for s in line["spans"] if s["text"]]
            if not spans or not "".join(s["text"] for s in spans).strip():
                continue
            if line["dir"][0] < 0.9:  # rotated text (watermarks, side labels)
                rot = True
            else:
                rot = False
            bbox = line["bbox"]
            in_table = any(_inside(bbox, r) for r in table_rects)
            runs = []
            for s in spans:
                url = None
                for lk in links:
                    if _inside(s["bbox"], lk["from"], 0.5):
                        url = lk.get("uri")
                        break
                runs.append({"text": s["text"], "bold": _is_bold(s), "italic": _is_italic(s), "underline": False,
                             "link": url, "size": round(s["size"] * 2) / 2, "font": s["font"]})
            chars = Counter()
            for r in runs:
                chars[r["size"]] += len(r["text"].strip())
            size = chars.most_common(1)[0][0]
            nonspace = [r for r in runs if r["text"].strip()]
            bold_chars = sum(len(r["text"].strip()) for r in nonspace if r["bold"])
            all_chars = sum(len(r["text"].strip()) for r in nonspace) or 1
            out.append({"bbox": bbox, "block": bi, "runs": runs, "text": "".join(r["text"] for r in runs),
                        "size": size, "bold": bold_chars / all_chars > 0.8, "in_table": in_table, "rotated": rot})
    return out


def _bullet_start(line):
    t = line["text"].lstrip()
    if not t:
        return False
    first = line["runs"][0] if line["runs"][0]["text"].strip() else (line["runs"][1] if len(line["runs"]) > 1 else line["runs"][0])
    c = t[0]
    if c in "\uf0b7\uf0a7\uf076\uf0d8\uf0fc\uf0a8\uf0e0•●▪■◦○➢►✓✔➤▶":
        return True
    if c == "o" and (len(t) == 1 or t[1] in " \t") and any(k in first["font"].lower() for k in BULLET_FONTS):
        return True
    if c in "-–·" and len(t) > 1 and t[1] in " \t":
        return True
    return False


def _strip_bullet(runs):
    runs = [dict(r) for r in runs]
    while runs:
        t = runs[0]["text"].lstrip()
        if not t:
            runs.pop(0); continue
        runs[0]["text"] = t[1:].lstrip()
        if not runs[0]["text"]:
            runs.pop(0)
        break
    while runs and not runs[0]["text"].strip():
        runs.pop(0)
    if runs:
        runs[0]["text"] = runs[0]["text"].lstrip()
    return runs


def _cell_paras(text, cell_bold):
    paras = []
    for ln in (text or "").split("\n"):
        s = ln.strip()
        if not s:
            continue
        is_b = s[0] in "\uf0b7\uf0a7•●▪■◦➢►✓✔" or (s[0] in "-–o" and len(s) > 1 and s[1] == " ")
        if is_b:
            paras.append({"runs": [{"text": s[1:].strip(), "bold": cell_bold, "italic": False, "underline": False, "link": None}], "list": True})
        elif paras and not paras[-1]["list"] and not re.match(r"^(\d+(\.\d+)*[.)]|[a-z][.)])\s", s):
            paras[-1]["runs"][0]["text"] += " " + s
        elif paras and paras[-1]["list"] and s[0].islower():
            paras[-1]["runs"][0]["text"] += " " + s
        else:
            paras.append({"runs": [{"text": s, "bold": cell_bold, "italic": False, "underline": False, "link": None}], "list": False})
    return paras


def _cell_bold(page, bbox):
    if bbox is None:
        return False
    d = page.get_text("dict", clip=pymupdf.Rect(bbox))
    spans = [sp for b in d["blocks"] if b.get("type") == 0 for l in b["lines"] for sp in l["spans"] if sp["text"].strip()]
    chars = sum(len(sp["text"].strip()) for sp in spans)
    return bool(spans) and sum(len(sp["text"].strip()) for sp in spans if _is_bold(sp)) / chars > 0.7


def _tables(page):
    found = []
    try:
        tabs = page.find_tables()
    except Exception:
        return found
    for t in tabs.tables:
        data = t.extract()
        if not data or t.col_count < 2:
            continue
        nonempty = sum(1 for r in data for c in r if c and c.strip())
        if nonempty < 2:
            continue
        # drop columns that are empty in every row (ruling artefacts)
        keep = [ci for ci in range(t.col_count) if any(r[ci] and r[ci].strip() for r in data if ci < len(r))]
        if len(keep) < 2:
            continue  # a box drawn round text, not a table: let the text flow normally
        filled = sum(1 for r in data for ci in keep if ci < len(r) and r[ci] and r[ci].strip())
        if filled / (len(data) * len(keep)) < 0.55:
            continue
        bold = []
        for ri, row in enumerate(t.rows):
            bold.append([_cell_bold(page, c) for c in row.cells])
        first_row_bold = all(bold[0][ci] for ci in keep if data[0][ci] and data[0][ci].strip())
        first_col_bold = sum(1 for ri in range(1, len(data)) if bold[ri][keep[0]]) >= 0.7 * max(1, len(data) - 1)
        hdr = len(data) > 1 and first_row_bold and not first_col_bold
        rows = []
        for ri, r in enumerate(data):
            row = []
            for ci in range(t.col_count):
                c = r[ci] if ci < len(r) else None
                if ci not in keep:
                    if c is not None and c.strip() == "":
                        continue
                    if c is None:
                        continue
                if c is None:
                    if row:
                        row[-1]["span"] += 1
                    continue
                row.append({"paras": _cell_paras(c, bold[ri][ci] and not (hdr and ri == 0)), "span": 1})
            if any(cell["paras"] for cell in row):
                rows.append(row)
        if rows:
            found.append({"kind": "table", "rows": rows, "header": hdr, "bbox": tuple(t.bbox)})
    return found


def _figures(page, table_rects, img_dir, counter):
    """Diagrams drawn with shapes (flowcharts etc.) are kept as a picture of that region."""
    W, H = page.rect.width, page.rect.height
    shapes = []
    for d in page.get_drawings():
        fill = d.get("fill")
        r = d["rect"]
        if fill is None or r.width * r.height < 300 or r.width * r.height > 0.5 * W * H:
            continue
        if min(fill) > 0.93:  # white / near-white
            continue
        if any(_inside(tuple(r), tr, 2) for tr in table_rects):
            continue
        shapes.append((pymupdf.Rect(r), tuple(round(c, 2) for c in fill)))
    clusters = []
    for r, fill in shapes:
        grown = r + (-25, -25, 25, 25)
        hit = [c for c in clusters if c["rect"].intersects(grown)]
        merged = {"rect": pymupdf.Rect(r), "n": 1, "fills": {fill}}
        for c in hit:
            merged["rect"] |= c["rect"]; merged["n"] += c["n"]; merged["fills"] |= c["fills"]; clusters.remove(c)
        clusters.append(merged)
    figs = []
    for c in clusters:
        rr = c["rect"]
        # a diagram has several shapes in at least two colours (a single shaded box is just a panel)
        saturated = any(max(f) - min(f) > 0.25 for f in c["fills"])
        biggest = max((r.width * r.height for r, _ in shapes if r in rr), default=0)
        if (c["n"] >= 5 and len(c["fills"]) >= 2 and saturated and biggest < 0.35 * rr.width * rr.height
                and rr.width * rr.height > 0.08 * W * H):
            rr = (rr + (-6, -6, 6, 6)) & page.rect
            counter[0] += 1
            name = f"img_{counter[0]:03d}.png"
            page.get_pixmap(clip=rr, dpi=200).save(img_dir / name)
            figs.append({"kind": "image", "src": name, "width_mm": rr.width / 72 * 25.4, "bbox": tuple(rr),
                         "figure": True})
    return figs


def _images(page, pno, img_dir, counter, H, W):
    out = []
    for info in page.get_image_info(xrefs=True):
        x0, y0, x1, y1 = info["bbox"]
        w, h = x1 - x0, y1 - y0
        if w < 40 or h < 25:
            continue
        if w * h > 0.55 * W * H:  # page background / cover art
            out.append({"dropped": "background"})
            continue
        if y1 < 0.22 * H and h < 0.12 * H:  # header-zone logo / old wordmark
            out.append({"dropped": "old logo"})
            continue
        xref = info.get("xref") or 0
        counter[0] += 1
        name = f"img_{counter[0]:03d}.png"
        try:
            if not xref:
                raise ValueError
            pix = pymupdf.Pixmap(page.parent, xref)
            if pix.n - pix.alpha >= 4 or pix.colorspace is None or pix.colorspace.n not in (1, 3):
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            smask = page.parent.extract_image(xref).get("smask")
            if smask:
                pix = pymupdf.Pixmap(pix, pymupdf.Pixmap(page.parent, smask))
            if pix.width < 2 or pix.height < 2:
                raise ValueError
            pix.save(img_dir / name)
        except Exception:
            try:
                page.get_pixmap(clip=pymupdf.Rect(x0, y0, x1, y1), dpi=200).save(img_dir / name)
            except Exception:
                continue
        out.append({"kind": "image", "src": name, "width_mm": w / 72 * 25.4, "bbox": (x0, y0, x1, y1), "xref": xref})
    return out


def extract_pdf(path: Path, work: Path) -> dict:
    doc = pymupdf.open(str(path))
    if doc.needs_pass:
        raise ValueError("This PDF is password-protected. Remove the password and try again.")
    img_dir = work / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    counter = [0]
    pages = []
    for pno, page in enumerate(doc):
        W, H = page.rect.width, page.rect.height
        tables = _tables(page)
        links = [l for l in page.get_links() if l.get("kind") == pymupdf.LINK_URI]
        figs = _figures(page, [t["bbox"] for t in tables], img_dir, counter)
        lines = _lines(page, [t["bbox"] for t in tables], links)
        for ln in lines:
            ln["in_figure"] = any(_inside(ln["bbox"], f["bbox"]) for f in figs)
        imgs = _images(page, pno, img_dir, counter, H, W)
        imgs = [im for im in imgs if not (im.get("bbox") and any(_inside(im["bbox"], f["bbox"]) for f in figs))] + figs
        draw_count = len(page.get_drawings())
        pages.append({"W": W, "H": H, "tables": tables, "lines": lines, "images": imgs, "drawings": draw_count})

    # --- repeated headers / footers / page numbers -------------------------------
    n = len(pages)
    zone_keys = Counter()
    for p in pages:
        seen = set()
        for ln in p["lines"]:
            if ln["bbox"][1] < 0.1 * p["H"] or ln["bbox"][3] > 0.92 * p["H"]:
                k = _key(ln["text"])
                if k not in seen:
                    zone_keys[k] += 1; seen.add(k)
    dropped = []
    body_sizes = Counter()
    for p in pages:
        for ln in p["lines"]:
            top = ln["bbox"][1] < 0.1 * p["H"]
            bottom = ln["bbox"][3] > 0.92 * p["H"]
            why = None
            if (top or bottom) and n > 1 and zone_keys[_key(ln["text"])] >= max(2, 0.4 * n):
                why = "repeated header/footer"
            elif (top or bottom) and PAGE_NO.match(ln["text"]):
                why = "page number"
            elif OLD_WORDMARK.match(ln["text"]):
                why = "old wordmark"
            elif ln["rotated"]:
                why = "rotated text"
            elif ln.get("in_figure"):
                why = "inside a diagram kept as a picture"
            ln["drop"] = why
            if why:
                dropped.append({"text": ln["text"], "why": why})
            elif not ln["in_table"]:
                body_sizes[ln["size"]] += len(ln["text"])
    body_size = body_sizes.most_common(1)[0][0] if body_sizes else 11

    # --- layout flags ------------------------------------------------------------
    flags = []
    if n > 50:
        flags.append(f"{n} pages: over the 50-page limit for the proof of concept")
    multi = 0
    for p in pages:
        ls = [l for l in p["lines"] if not l["in_table"] and not l["drop"] and len(l["text"].strip()) > 3]
        right = [l for l in ls if l["bbox"][0] > 0.45 * p["W"]]
        overl = 0
        for r in right:
            if any(l["bbox"][2] < r["bbox"][0] - 5 and l["bbox"][0] < 0.4 * p["W"] and not (l["bbox"][3] < r["bbox"][1] or l["bbox"][1] > r["bbox"][3]) for l in ls):
                overl += 1
        if ls and overl > 8 and overl / len(ls) > 0.25:
            multi += 1
    if multi and multi >= max(2, 0.25 * n):
        flags.append(f"multi-column layout on {multi} of {n} pages")
    words = sum(len(l["text"].split()) for p in pages for l in p["lines"])
    if n and words / n < 60 and n <= 2 and sum(len(p["images"]) for p in pages) >= 1:
        flags.append("very little text per page: looks like a poster or flyer")

    # --- build raw blocks in reading order --------------------------------------
    raw = []
    for pno, p in enumerate(pages):
        items = []
        for t in p["tables"]:
            items.append((t["bbox"][1], t["bbox"][0], t))
        for im in p["images"]:
            if im.get("kind") == "image":
                items.append((im["bbox"][1], im["bbox"][0], im))
        # group lines into paragraphs
        paras = []
        cur = None
        for ln in p["lines"]:
            if ln["drop"] or ln["in_table"]:
                continue
            t = ln["text"].strip()
            is_bullet = _bullet_start(ln)
            only_bullet = is_bullet and len(t) <= 1
            if cur is not None:
                prev = cur["last"]
                gap = ln["bbox"][1] - prev["bbox"][3]
                same_block = ln["block"] == prev["block"]
                # same visual line (bullet glyph + text split into two spans/blocks)
                ov = min(ln["bbox"][3], prev["bbox"][3]) - max(ln["bbox"][1], prev["bbox"][1])
                same_row = ov > 0.5 * min(ln["bbox"][3] - ln["bbox"][1], prev["bbox"][3] - prev["bbox"][1]) and ln["bbox"][0] >= prev["bbox"][2] - 1
                width = cur["right"] - cur["left"]
                reached_right = prev["bbox"][2] > cur["right"] - 0.18 * width
                open_end = prev["text"].rstrip()[-1:] not in ".:;!?"
                lower = t[:1].islower()
                dsize = abs(ln["size"] - prev["size"])
                aligned = same_block or abs(ln["bbox"][0] - prev["bbox"][0]) < 4 or (ln["bbox"][0] > cur["left"] + 2 and ln["bbox"][0] < cur["left"] + 60)
                near = -ln["size"] < gap < 0.8 * max(ln["size"], prev["size"])
                cont = not is_bullet and not _label(t) and (
                    same_row or (near and aligned and (
                        (same_block and dsize < 0.6 and (reached_right or lower)) or
                        (lower and dsize < 1.6) or
                        (reached_right and open_end and dsize < 1.6))))
                if cur.get("pending_bullet") and not is_bullet:
                    cont = True
                if cont:
                    sep = "" if cur["runs"] and (cur["runs"][-1]["text"].endswith(("-", "/")) and t[:1].islower()) or same_row and cur.get("pending_bullet") else " "
                    if same_row and ln["bbox"][0] - prev["bbox"][2] > 18:
                        sep = "\t"
                    if cur.get("pending_bullet"):
                        sep = ""
                        cur["pending_bullet"] = False
                    if cur["runs"] and sep and not cur["runs"][-1]["text"].endswith(" "):
                        cur["runs"][-1] = dict(cur["runs"][-1], text=cur["runs"][-1]["text"] + sep)
                    cur["runs"].extend(ln["runs"])
                    cur["last"] = ln
                    cur["right"] = max(cur["right"], ln["bbox"][2])
                    cur["y1"] = ln["bbox"][3]
                    continue
            cur = {"runs": [dict(r) for r in ln["runs"]], "size": ln["size"], "bold": ln["bold"], "last": ln,
                   "left": ln["bbox"][0], "right": max(ln["bbox"][2], ln["bbox"][0] + 0.6 * (p["W"] - 2 * ln["bbox"][0])),
                   "y0": ln["bbox"][1], "y1": ln["bbox"][3], "bullet": is_bullet, "pending_bullet": only_bullet}
            paras.append(cur)
        for para in paras:
            runs = para["runs"]
            if para["bullet"]:
                runs = _strip_bullet(runs)
            runs = _merge_runs(runs)
            text = "".join(r["text"] for r in runs).strip()
            if not text:
                continue
            # an ordered-list / clause label at the start
            raw_item = {"kind": "para", "runs": runs, "text": text, "style": None, "size": para["size"],
                        "bold": para["bold"], "list": para["bullet"], "num_fmt": "bullet" if para["bullet"] else None,
                        "level": _indent_level(para["left"], p["W"]), "page": pno + 1,
                        "x0": para["left"], "y0": para["y0"]}
            items.append((para["y0"], para["left"], raw_item))
        items.sort(key=lambda it: (round(it[0] / 3), it[1]))
        raw.extend(it[2] for it in items)

    _join_across_pages(raw)
    meta = doc.metadata or {}
    return {"source": "pdf", "body_size": body_size, "raw": raw, "dropped": dropped,
            "core_title": meta.get("title") or "", "layout_flags": flags, "pages": n,
            "landscape": sum(1 for p in pages if p["W"] > p["H"]) > n / 2}


def _label(t):
    return bool(re.match(r"^(\(?\d+[.)]|\d+(\.\d+)+\.?|\(?[a-z][.)]|\(?[ivx]+[.)])\s", t))


def _indent_level(x0, W):
    margin = 0.09 * W
    return 0 if x0 < margin + 30 else (1 if x0 < margin + 60 else 2)


def _merge_runs(runs):
    out = []
    for r in runs:
        if out and all(out[-1].get(k) == r.get(k) for k in ("bold", "italic", "link")):
            out[-1] = dict(out[-1], text=out[-1]["text"] + r["text"])
        else:
            out.append(dict(r))
    return out


def _join_across_pages(raw):
    """Rejoin a paragraph split over a page break."""
    i = 1
    while i < len(raw):
        a, b = raw[i - 1], raw[i]
        if (a.get("kind") == b.get("kind") == "para" and b["page"] == a["page"] + 1 and not b["list"]
                and a["text"][-1:] not in ".:;!?" and b["text"][:1].islower() and abs(a["size"] - b["size"]) < 0.6
                and a["bold"] == b["bold"]):
            a["runs"] = _merge_runs(a["runs"] + [{**b["runs"][0], "text": " " + b["runs"][0]["text"]}] + b["runs"][1:])
            a["text"] = a["text"] + " " + b["text"]
            raw.pop(i)
            continue
        i += 1
