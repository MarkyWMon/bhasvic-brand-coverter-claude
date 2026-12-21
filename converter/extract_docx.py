"""Read a .docx into raw blocks (text runs + hints). Roles are decided later by rules.py."""
import re
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.hyperlink import Hyperlink
from docx.text.paragraph import Paragraph

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R_EMBED = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"


def _style_chain_size(style):
    while style is not None:
        if style.font is not None and style.font.size:
            return style.font.size.pt
        style = style.base_style
    return None


def _style_chain_bold(style):
    while style is not None:
        if style.font is not None and style.font.bold is not None:
            return style.font.bold
        style = style.base_style
    return False


def _run_dict(run, para_bold, link=None):
    t = run.text
    if not t:
        return None
    b = run.bold if run.bold is not None else (para_bold or (run.style is not None and bool(run.style.font.bold)))
    return {"text": t, "bold": bool(b), "italic": bool(run.italic), "underline": bool(run.underline) and not link,
            "link": link, "size": run.font.size.pt if run.font.size else None}


def _paragraph_runs(p: Paragraph):
    pbold = _style_chain_bold(p.style)
    runs = []
    for item in p.iter_inner_content():
        if isinstance(item, Hyperlink):
            url = item.address or None
            if item.fragment and not url:
                url = None
            for r in item.runs:
                d = _run_dict(r, pbold, url)
                if d:
                    runs.append(d)
        else:
            d = _run_dict(item, pbold)
            if d:
                runs.append(d)
    return runs


def _numbering_info(p: Paragraph, doc):
    """Return (is_list, level, num_fmt) using direct or style numbering."""
    ppr = p._p.pPr
    numpr = ppr.numPr if ppr is not None else None
    style = p.style
    while numpr is None and style is not None:
        sp = style.element.pPr
        numpr = sp.numPr if sp is not None else None
        style = style.base_style
    if numpr is None or numpr.numId is None or numpr.numId.val == 0:
        return False, 0, None
    lvl = numpr.ilvl.val if numpr.ilvl is not None else 0
    fmt = None
    try:
        numbering = doc.part.numbering_part.element
        num = numbering.num_having_numId(numpr.numId.val)
        absid = num.abstractNumId.val
        for an in numbering.findall(qn("w:abstractNum")):
            if int(an.get(qn("w:abstractNumId"))) == absid:
                for l in an.findall(qn("w:lvl")):
                    if int(l.get(qn("w:ilvl"))) == lvl:
                        nf = l.find(qn("w:numFmt"))
                        fmt = nf.get(qn("w:val")) if nf is not None else None
    except Exception:
        pass
    return True, lvl, fmt


def _images(p: Paragraph, doc, img_dir: Path, counter):
    out = []
    for blip in p._p.iter(f"{{{A}}}blip"):
        rid = blip.get(R_EMBED)
        if not rid:
            continue
        try:
            part = doc.part.related_parts[rid]
        except KeyError:
            continue
        ext = Path(part.partname).suffix.lower() or ".png"
        if ext in (".emf", ".wmf"):
            ext = ext  # LibreOffice can still place these
        counter[0] += 1
        name = f"img_{counter[0]:03d}{ext}"
        (img_dir / name).write_bytes(part.blob)
        extent = None
        for e in p._p.iter("{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent"):
            extent = (int(e.get("cx")) / 36000, int(e.get("cy")) / 36000)  # mm
            break
        out.append({"src": name, "width_mm": extent[0] if extent else None})
    return out


def _cell_text_paras(cell, doc):
    paras = []
    for p in cell.paragraphs:
        runs = _paragraph_runs(p)
        if runs:
            is_list, lvl, fmt = _numbering_info(p, doc)
            paras.append({"runs": runs, "list": is_list and fmt == "bullet"})
    for t in cell.tables:  # nested tables are flattened into text
        for row in t.rows:
            for c in row.cells:
                paras.extend(_cell_text_paras(c, doc))
    return paras


def _table(t: Table, doc):
    rows = []
    for tr in t._tbl.tr_lst:
        row = []
        for tc in tr.tc_lst:
            span = tc.grid_span
            vmerge = tc.vMerge
            from docx.table import _Cell
            cell = _Cell(tc, t)
            row.append({"paras": _cell_text_paras(cell, doc), "span": span,
                        "vmerge": vmerge})
        rows.append(row)
    # header row if source marks it, or first row is all bold
    first = t._tbl.tr_lst[0] if t._tbl.tr_lst else None
    hdr = False
    if first is not None and first.trPr is not None and first.trPr.find(qn("w:tblHeader")) is not None:
        hdr = True
    elif rows and rows[0]:
        cells = [c for c in rows[0] if c["paras"]]
        hdr = bool(cells) and all(all(r["bold"] for p in c["paras"] for r in p["runs"] if r["text"].strip()) for c in cells)
    return {"kind": "table", "rows": rows, "header": hdr}


def extract_docx(path: Path, work: Path) -> dict:
    doc = Document(str(path))
    img_dir = work / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    counter = [0]
    raw = []
    normal_size = _style_chain_size(doc.styles["Normal"]) or 11
    for item in doc.iter_inner_content():
        if isinstance(item, Table):
            raw.append(_table(item, doc))
            continue
        p = item
        imgs = _images(p, doc, img_dir, counter)
        runs = _paragraph_runs(p)
        text = "".join(r["text"] for r in runs)
        is_list, lvl, fmt = _numbering_info(p, doc)
        sizes = [r["size"] for r in runs if r["size"] and r["text"].strip()]
        size = max(sizes) if sizes else (_style_chain_size(p.style) or normal_size)
        for im in imgs:
            raw.append({"kind": "image", **im})
        if not text.strip():
            continue
        raw.append({
            "kind": "para", "runs": runs, "text": text, "style": p.style.name if p.style is not None else "Normal",
            "size": size, "bold": all(r["bold"] for r in runs if r["text"].strip()),
            "list": is_list, "level": lvl, "num_fmt": fmt, "page": 1 if not raw or len(raw) < 15 else 2,
        })
    return {"source": "docx", "body_size": normal_size, "raw": raw,
            "core_title": doc.core_properties.title or "", "layout_flags": []}
