"""Pour the normalised blocks into the brand template.

Only style names are applied. No fonts, sizes or colours are set on text here.
"""
import re
from pathlib import Path

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Mm
from PIL import Image

from . import glyphs
from .fonts_embed import embed_fonts
from .template import NUMBER_NUM_ID, CLAUSE_STYLE
from .tokens import template_docx_path, tokens

ROLE_STYLE = {"title": "Title", "subtitle": "Subtitle", "h1": "Heading 1", "h2": "Heading 2", "h3": "Heading 3",
              "body": "Normal", "caption": "Caption", "quote": "Quote", "clause": CLAUSE_STYLE}
BAD_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
PUA = re.compile(r"[\uf000-\uf0ff]")  # Symbol-font private-use glyphs from old PDFs


# Old PDFs made in Word store Symbol/Wingdings glyphs as private-use codes.
# Map the common ones to the real Unicode character so the meaning survives.
PUA_MAP = {"\uf0fc": "✓", "\uf0fb": "✗", "\uf0fe": "☑", "\uf0a8": "☐", "\uf06f": "☐", "\uf0e0": "→",
           "\uf0e8": "➔", "\uf0d8": "➢", "\uf0a7": "▪", "\uf0b7": "•", "\uf0ae": "→", "\uf0ac": "←",
           "\uf0ad": "↑", "\uf0af": "↓", "\uf0b0": "°", "\uf0b1": "±", "\uf0b4": "×", "\uf0b8": "÷",
           "\uf0a3": "≤", "\uf0b3": "≥", "\uf0b9": "≠", "\uf0e5": "∑", "\uf0d6": "√"}


def _clean(t):
    t = BAD_XML.sub("", t)
    if PUA.search(t):
        t = "".join(PUA_MAP.get(ch, ch) for ch in t)
        t = PUA.sub("", t)  # anything left is an unknown dingbat
    return t


class _Usage:
    def __init__(self):
        self.styles = {}      # style -> set of chars
        self.uncovered = set()


import threading
_local = threading.local()
HEADING_STYLES = {"Title", "Heading 1", "Heading 2", "Quote"}


def _add_runs(doc, p, runs):
    heading = p.style is not None and p.style.name in HEADING_STYLES
    for r in runs:
        text = _clean(r.get("text", ""))
        if not text:
            continue
        usage = getattr(_local, "usage", None)
        if usage is not None:
            usage.uncovered |= glyphs.uncovered(text, heading)
        if r.get("link") and r["link"].startswith(("http", "mailto")):
            rid = p.part.relate_to(r["link"], RT.HYPERLINK, is_external=True)
            h = OxmlElement("w:hyperlink")
            h.set(qn("r:id"), rid)
            run = OxmlElement("w:r")
            rpr = OxmlElement("w:rPr")
            rs = OxmlElement("w:rStyle"); rs.set(qn("w:val"), "Hyperlink"); rpr.append(rs)
            if r.get("bold"):
                rpr.append(OxmlElement("w:b"))
            if r.get("italic"):
                rpr.append(OxmlElement("w:i"))
            run.append(rpr)
            t = OxmlElement("w:t"); t.text = text; t.set(qn("xml:space"), "preserve")
            run.append(t)
            h.append(run)
            p._p.append(h)
        else:
            for seg, style in glyphs.split(text, heading):
                run = p.add_run(seg)
                if style:
                    run.style = doc.styles[style]
                    if usage is not None:
                        usage.styles.setdefault(style, set()).update(ch for ch in seg if not ch.isspace())
                if r.get("bold"):
                    run.bold = True
                if r.get("italic"):
                    run.italic = True
                if r.get("underline"):
                    run.underline = True


def _new_number_list(doc):
    numbering = doc.part.numbering_part.element
    ids = [int(n.get(qn("w:numId"))) for n in numbering.findall(qn("w:num"))]
    nid = max(ids) + 1
    numbering.append(parse_xml(
        f'<w:num {nsdecls("w")} w:numId="{nid}"><w:abstractNumId w:val="1"/>'
        + "".join(f'<w:lvlOverride w:ilvl="{i}"><w:startOverride w:val="1"/></w:lvlOverride>' for i in range(3))
        + "</w:num>"))
    return nid


def _set_num(p, nid, lvl):
    ppr = p._p.get_or_add_pPr()
    ppr.insert(1 if ppr.find(qn("w:pStyle")) is not None else 0,
               parse_xml(f'<w:numPr {nsdecls("w")}><w:ilvl w:val="{lvl}"/><w:numId w:val="{nid}"/></w:numPr>'))


def _image(doc, block, img_dir: Path, notes):
    src = img_dir / block["src"]
    sec = doc.sections[0]
    usable = sec.page_width.mm - sum(tokens()["page"]["margin_mm"][k] for k in ("left", "right"))
    width = min(block.get("width_mm") or usable, usable)
    try:
        if src.suffix.lower() in (".emf", ".wmf", ".tif", ".tiff", ".bmp", ".gif", ".webp"):
            png = src.with_suffix(".png")
            Image.open(src).save(png)
            src = png
        p = doc.add_paragraph(style="Figure")
        p.add_run().add_picture(str(src), width=Mm(width))
    except Exception as e:  # unreadable vector image etc.
        notes.append(f"Image {block['src']} could not be placed ({type(e).__name__}); check the original.")


def _table(doc, block):
    rows = [r for r in block["rows"] if r]
    if not rows:
        return
    ncols = max(sum(c.get("span", 1) for c in r) for r in rows)
    t = doc.add_table(rows=len(rows), cols=ncols)
    t.style = doc.styles["BHASVIC Table"]
    tblpr = t._tbl.tblPr
    for el in tblpr.findall(qn("w:tblW")):
        tblpr.remove(el)
    tblpr.append(parse_xml(f'<w:tblW {nsdecls("w")} w:w="5000" w:type="pct"/>'))
    look = tblpr.find(qn("w:tblLook"))
    if look is None:
        look = OxmlElement("w:tblLook"); tblpr.append(look)
    hdr = block.get("header")
    look.set(qn("w:val"), "04A0" if hdr else "0480")
    look.set(qn("w:firstRow"), "1" if hdr else "0")
    look.set(qn("w:lastRow"), "0"); look.set(qn("w:firstColumn"), "0"); look.set(qn("w:lastColumn"), "0")
    look.set(qn("w:noHBand"), "0"); look.set(qn("w:noVBand"), "1")
    if hdr:
        trpr = t.rows[0]._tr.get_or_add_trPr()
        trpr.append(parse_xml(f'<w:tblHeader {nsdecls("w")}/>'))
    for ri, row in enumerate(rows):
        ci = 0
        for cell in row:
            span = cell.get("span", 1)
            target = t.cell(ri, ci)
            if span > 1 and ci + span - 1 < ncols:
                target = target.merge(t.cell(ri, ci + span - 1))
            style = "Table Header" if hdr and ri == 0 else "Table Text"
            first = True
            for para in cell.get("paras", []):
                p = target.paragraphs[0] if first else target.add_paragraph()
                first = False
                p.style = doc.styles["List Bullet" if para.get("list") else style]
                runs = para["runs"]
                if hdr and ri == 0:
                    runs = [dict(r, bold=False) for r in runs]
                _add_runs(doc, p, runs)
            if first:
                target.paragraphs[0].style = doc.styles[style]
            ci += span
    doc.add_paragraph(style="Normal")  # breathing space after table, as in the template


def _landscape(doc):
    from docx.enum.section import WD_ORIENT
    from docx.enum.text import WD_TAB_ALIGNMENT
    sec = doc.sections[0]
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = Mm(297), Mm(210)
    m = tokens()["page"]["margin_mm"]
    usable = 297 - m["left"] - m["right"]
    for f in (sec.footer, sec.first_page_footer):
        for p in f.paragraphs:
            ppr = p._p.pPr
            for tabs in ppr.findall(qn("w:tabs")):
                ppr.remove(tabs)
            p.paragraph_format.tab_stops.add_tab_stop(Mm(usable), WD_TAB_ALIGNMENT.RIGHT)


def render(model: dict, img_dir: Path, out_path: Path) -> list[str]:
    _local.usage = USAGE = _Usage()
    notes = []
    doc = Document(str(template_docx_path()))
    title = model.get("title") or "Untitled document"
    doc.core_properties.title = title
    doc.core_properties.language = tokens()["language"]
    for sec in doc.sections:
        for f in (sec.footer, sec.first_page_footer):
            for p in f.paragraphs:
                for r in p.runs:
                    if "{{TITLE}}" in r.text:
                        # title may contain characters the brand font lacks: split into backup-font runs
                        anchor = r._r
                        for seg, style in reversed(glyphs.split(_clean(title), heading=False)):
                            nr = OxmlElement("w:r")
                            if style:
                                rpr = OxmlElement("w:rPr"); rs = OxmlElement("w:rStyle")
                                rs.set(qn("w:val"), doc.styles[style].style_id); rpr.append(rs); nr.append(rpr)
                            t = OxmlElement("w:t"); t.text = seg; t.set(qn("xml:space"), "preserve"); nr.append(t)
                            anchor.addnext(nr)
                        anchor.getparent().remove(anchor)
    if model.get("landscape"):
        _landscape(doc)
    num_id = None
    prev_role = None
    for b in model["blocks"]:
        role = b["role"]
        if role == "image":
            _image(doc, b, img_dir, notes)
        elif role == "table":
            _table(doc, b)
        elif role == "bullet":
            lvl = b.get("level", 1)
            p = doc.add_paragraph(style="List Bullet" if lvl == 1 else f"List Bullet {lvl}")
            _add_runs(doc, p, b["runs"])
        elif role == "number":
            lvl = b.get("level", 1)
            if prev_role != "number" and not (prev_role == "bullet" and num_id):
                num_id = _new_number_list(doc)
            p = doc.add_paragraph(style="List Number" if lvl == 1 else f"List Number {lvl}")
            _set_num(p, num_id, lvl - 1)
            _add_runs(doc, p, b["runs"])
        else:
            style = ROLE_STYLE.get(role, "Normal")
            if role == "clause" and b.get("level") == 2:
                style = CLAUSE_STYLE + " 2"
            p = doc.add_paragraph(style=style)
            runs = b["runs"]
            if role == "clause" and runs:
                runs = [dict(r) for r in runs]
                runs[0]["text"] = re.sub(r"^(\S+)\s+", r"\1\t", runs[0]["text"].lstrip(), count=1)
            _add_runs(doc, p, runs)
        if role != "number" and role != "bullet":
            num_id = None if role != "number" else num_id
        prev_role = role
    doc.save(str(out_path))
    fam_of = {f["style"]: f["family"] for f in tokens()["fallback_fonts"]}
    used = {fam_of[s] for s in USAGE.styles}
    embed_fonts(out_path, used)
    model["fallback"] = {fam_of[s]: "".join(sorted(chs)) for s, chs in USAGE.styles.items()}
    model["uncovered"] = "".join(sorted(USAGE.uncovered))
    if USAGE.styles:
        shown = "; ".join(f"{fam_of[s]}: {' '.join(sorted(chs))[:60]}" for s, chs in USAGE.styles.items())
        notes.append(f"Some characters aren't in the brand fonts, so they use an approved backup font ({shown}).")
    if USAGE.uncovered:
        notes.append("These characters aren't in the brand or backup fonts and may show as boxes: "
                     + " ".join(f"{c} (U+{ord(c):04X})" for c in sorted(USAGE.uncovered)[:12]))
    _local.usage = None
    return notes
