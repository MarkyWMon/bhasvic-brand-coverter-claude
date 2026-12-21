"""Builds the locked BHASVIC Word template purely from brand/tokens.json.

Outputs brand/bhasvic-brand-template.docx (used by the renderer) and
brand/bhasvic-brand.dotx (the master template staff can use in Word).
"""
import copy
import shutil
import zipfile
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Mm, Pt

from .fonts_embed import embed_fonts
from .tokens import BRAND, colour, template_docx_path, template_path, tokens

LIST_INDENT_MM = 6.35  # TODO(brand) confirm list indents
BULLET_NUM_ID = 1
NUMBER_NUM_ID = 2
CLAUSE_STYLE = "Numbered Clause"
ALLOWED_STYLES = {
    "Title", "Subtitle", "Heading 1", "Heading 2", "Heading 3", "Normal",
    "List Bullet", "List Bullet 2", "List Bullet 3", "List Number", "List Number 2", "List Number 3",
    CLAUSE_STYLE, CLAUSE_STYLE + " 2", "Quote", "Caption", "Header", "Footer", "Table Text", "Table Header", "Figure",
}


def _family(key: str) -> str:
    return tokens()["fonts"][key]


def _set_run_props(rpr, spec: dict):
    for el in list(rpr):  # start clean: drop theme fonts, letter-spacing, kerning etc. from the base template
        rpr.remove(el)
    fam = _family(spec["font"])
    rpr.append(parse_xml(f'<w:rFonts {nsdecls("w")} w:ascii="{fam}" w:hAnsi="{fam}" w:cs="{fam}" w:eastAsia="{fam}"/>'))
    if spec.get("bold"):
        rpr.append(parse_xml(f'<w:b {nsdecls("w")}/>'))
        rpr.append(parse_xml(f'<w:bCs {nsdecls("w")}/>'))
    else:
        rpr.append(parse_xml(f'<w:b {nsdecls("w")} w:val="0"/>'))
    rpr.append(parse_xml(f'<w:color {nsdecls("w")} w:val="{colour(spec["colour"])}"/>'))
    half = int(round(spec["size"] * 2))
    rpr.append(parse_xml(f'<w:sz {nsdecls("w")} w:val="{half}"/>'))
    rpr.append(parse_xml(f'<w:szCs {nsdecls("w")} w:val="{half}"/>'))
    _sort_rpr(rpr)


RPR_ORDER = ["rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike", "dstrike", "outline", "shadow",
             "emboss", "imprint", "noProof", "snapToGrid", "vanish", "webHidden", "color", "spacing", "w", "kern",
             "position", "sz", "szCs", "highlight", "u", "effect", "bdr", "shd", "fitText", "vertAlign", "rtl", "cs",
             "em", "lang", "eastAsianLayout", "specVanish", "oMath"]
PPR_ORDER = ["pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl", "numPr",
             "suppressLineNumbers", "pBdr", "shd", "tabs", "suppressAutoHyphens", "kinsoku", "wordWrap",
             "overflowPunct", "topLinePunct", "autoSpaceDE", "autoSpaceDN", "bidi", "adjustRightInd", "snapToGrid",
             "spacing", "ind", "contextualSpacing", "mirrorIndents", "suppressOverlap", "jc", "textDirection",
             "textAlignment", "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr", "sectPr", "pPrChange"]


def _sort(el, order):
    kids = list(el)
    kids.sort(key=lambda k: order.index(etree_local(k)) if etree_local(k) in order else 999)
    for k in kids:
        el.remove(k)
    for k in kids:
        el.append(k)


def etree_local(el):
    return el.tag.split("}")[-1]


def _sort_rpr(rpr):
    _sort(rpr, RPR_ORDER)


def _set_para_props(ppr, spec: dict, keep_next=False):
    for tag in ("w:spacing", "w:keepNext", "w:contextualSpacing", "w:shd", "w:pBdr", "w:ind", "w:tabs"):
        for el in ppr.findall(qn(tag)):
            ppr.remove(el)
    if "line" in spec:
        line = int(round(spec["line"] * 240))
        ppr.append(parse_xml(f'<w:spacing {nsdecls("w")} w:before="{int(spec["before"]*20)}" w:after="{int(spec["after"]*20)}" w:line="{line}" w:lineRule="auto"/>'))
    if keep_next:
        ppr.append(parse_xml(f'<w:keepNext {nsdecls("w")}/>'))
    if spec.get("shade"):
        fill = colour(spec["shade"])
        ppr.append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{fill}"/>'))
        ppr.append(parse_xml(
            f'<w:pBdr {nsdecls("w")}>' + "".join(
                f'<w:{s} w:val="single" w:sz="4" w:space="6" w:color="{fill}"/>' for s in ("top", "left", "bottom", "right")) + "</w:pBdr>"))
        ppr.append(parse_xml(f'<w:ind {nsdecls("w")} w:left="170" w:right="170"/>'))
    _sort(ppr, PPR_ORDER)


def _style(doc, name, base="Normal", kind=WD_STYLE_TYPE.PARAGRAPH):
    try:
        return doc.styles[name]
    except KeyError:
        s = doc.styles.add_style(name, kind)
        if base:
            s.base_style = doc.styles[base]
        return s


def _apply(doc, name, spec_name=None, keep_next=False, base="Normal"):
    spec = tokens()["styles"][spec_name or name]
    s = _style(doc, name, base)
    s.hidden = False
    s.quick_style = True
    el = s.element
    rpr = el.get_or_add_rPr()
    _set_run_props(rpr, spec)
    ppr = el.get_or_add_pPr()
    _set_para_props(ppr, spec, keep_next)
    return s


def _numbering(doc):
    numbering = doc.part.numbering_part.element
    for child in list(numbering):
        numbering.remove(child)
    red = colour("red")
    glyph = _family("bullet_glyph")
    head = _family("heading")
    ind = int(Mm(LIST_INDENT_MM).twips) if hasattr(Mm(1), "twips") else int(LIST_INDENT_MM * 56.7)
    lvls_b, lvls_n = [], []
    fmts = ["decimal", "lowerLetter", "lowerRoman"]
    for i in range(3):
        left = ind * (i + 1)
        lvls_b.append(
            f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="{glyph}"/>'
            f'<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="{left}" w:hanging="{ind}"/></w:pPr>'
            f'<w:rPr><w:rFonts w:ascii="{head}" w:hAnsi="{head}" w:cs="{head}"/><w:color w:val="{red}"/></w:rPr></w:lvl>')
        lvls_n.append(
            f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{fmts[i]}"/><w:lvlText w:val="%{i+1}."/>'
            f'<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="{left}" w:hanging="{ind}"/></w:pPr></w:lvl>')
    numbering.append(parse_xml(f'<w:abstractNum {nsdecls("w")} w:abstractNumId="0"><w:multiLevelType w:val="hybridMultilevel"/>{"".join(lvls_b)}</w:abstractNum>'))
    numbering.append(parse_xml(f'<w:abstractNum {nsdecls("w")} w:abstractNumId="1"><w:multiLevelType w:val="hybridMultilevel"/>{"".join(lvls_n)}</w:abstractNum>'))
    numbering.append(parse_xml(f'<w:num {nsdecls("w")} w:numId="{BULLET_NUM_ID}"><w:abstractNumId w:val="0"/></w:num>'))
    numbering.append(parse_xml(f'<w:num {nsdecls("w")} w:numId="{NUMBER_NUM_ID}"><w:abstractNumId w:val="1"/></w:num>'))


def _list_styles(doc):
    for kind, num_id in (("List Bullet", BULLET_NUM_ID), ("List Number", NUMBER_NUM_ID)):
        for lvl in range(3):
            name = kind if lvl == 0 else f"{kind} {lvl + 1}"
            s = _apply(doc, name, "List")
            ppr = s.element.get_or_add_pPr()
            for el in ppr.findall(qn("w:numPr")):
                ppr.remove(el)
            ppr.append(parse_xml(f'<w:numPr {nsdecls("w")}><w:ilvl w:val="{lvl}"/><w:numId w:val="{num_id}"/></w:numPr>'))
            _sort(ppr, PPR_ORDER)
    # Clause numbering such as "2.1.3" is kept as literal text (never renumbered), with a hanging indent.
    for name, left in ((CLAUSE_STYLE, 851), (CLAUSE_STYLE + " 2", 851 + 709)):
        s = _apply(doc, name, "Normal")
        ppr = s.element.get_or_add_pPr()
        ppr.append(parse_xml(f'<w:ind {nsdecls("w")} w:left="{left}" w:hanging="{709 if left > 851 else 851}"/>'))
        ppr.append(parse_xml(f'<w:tabs {nsdecls("w")}><w:tab w:val="left" w:pos="{left}"/></w:tabs>'))
        _sort(ppr, PPR_ORDER)


def _table_style(doc):
    t = tokens()
    tb = t["table"]
    border = colour(tb["border"]); sz = int(tb["border_pt"] * 8)
    hdr = t["styles"]["Table Header"]; body = t["styles"]["Table Text"]
    hf = _family(hdr["font"]); bf = _family(body["font"])
    borders = "".join(f'<w:{s} w:val="single" w:sz="{sz}" w:space="0" w:color="{border}"/>'
                      for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
    xml = (
        f'<w:style {nsdecls("w")} w:type="table" w:customStyle="1" w:styleId="BHASVICTable">'
        f'<w:name w:val="BHASVIC Table"/><w:basedOn w:val="TableNormal"/><w:uiPriority w:val="40"/><w:qFormat/>'
        f'<w:pPr><w:spacing w:before="{body["before"]*20}" w:after="{body["after"]*20}" w:line="{int(body["line"]*240)}" w:lineRule="auto"/></w:pPr>'
        f'<w:rPr><w:rFonts w:ascii="{bf}" w:hAnsi="{bf}" w:cs="{bf}"/><w:color w:val="{colour(body["colour"])}"/><w:sz w:val="{body["size"]*2}"/><w:szCs w:val="{body["size"]*2}"/></w:rPr>'
        f'<w:tblPr><w:tblStyleRowBandSize w:val="1"/><w:tblBorders>{borders}</w:tblBorders>'
        f'<w:tblCellMar><w:top w:w="57" w:type="dxa"/><w:left w:w="108" w:type="dxa"/><w:bottom w:w="57" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr>'
        f'<w:tblStylePr w:type="firstRow"><w:rPr><w:rFonts w:ascii="{hf}" w:hAnsi="{hf}" w:cs="{hf}"/><w:color w:val="{colour(hdr["colour"])}"/></w:rPr>'
        f'<w:tblPr/><w:trPr><w:tblHeader/></w:trPr><w:tcPr><w:shd w:val="clear" w:color="auto" w:fill="{colour(tb["header_fill"])}"/></w:tcPr></w:tblStylePr>'
        # TODO(brand) which rows are banded: currently every second body row
        f'<w:tblStylePr w:type="band2Horz"><w:tblPr/><w:tcPr><w:shd w:val="clear" w:color="auto" w:fill="{colour(tb["band_fill"])}"/></w:tcPr></w:tblStylePr>'
        f'</w:style>'
    )
    doc.styles.element.append(parse_xml(xml))


def _page(doc):
    p = tokens()["page"]
    s = doc.sections[0]
    s.page_width, s.page_height = Mm(210), Mm(297)
    m = p["margin_mm"]
    s.left_margin, s.right_margin, s.top_margin, s.bottom_margin = Mm(m["left"]), Mm(m["right"]), Mm(m["top"]), Mm(m["bottom"])
    s.header_distance, s.footer_distance = Mm(p["header_mm"]), Mm(p["footer_mm"])
    s.different_first_page_header_footer = True


def _header_footer(doc):
    t = tokens()
    s = doc.sections[0]
    logo = BRAND / "logos" / t["logo"]["file"]
    for hdr, width in ((s.first_page_header, t["logo"]["first_page_mm"]), (s.header, t["logo"]["other_pages_mm"])):
        hdr.is_linked_to_previous = False
        p = hdr.paragraphs[0]
        p.style = doc.styles["Header"]
        p.add_run().add_picture(str(logo), width=Mm(width))
    # first-page header is taller; push body down so it doesn't overlap
    usable = 210 - t["page"]["margin_mm"]["left"] - t["page"]["margin_mm"]["right"]
    rule = colour(t["footer"]["rule_colour"]); rsz = int(t["footer"]["rule_pt"] * 8)
    for ftr in (s.first_page_footer, s.footer):
        ftr.is_linked_to_previous = False
        p = ftr.paragraphs[0]
        p.style = doc.styles["Footer"]
        ppr = p._p.get_or_add_pPr()
        ppr.append(parse_xml(f'<w:pBdr {nsdecls("w")}><w:top w:val="single" w:sz="{rsz}" w:space="4" w:color="{rule}"/></w:pBdr>'))
        p.paragraph_format.tab_stops.add_tab_stop(Mm(usable), WD_TAB_ALIGNMENT.RIGHT)
        _sort(ppr, PPR_ORDER)
        p.add_run("{{TITLE}}")
        p.add_run("\tPage ")
        p._p.append(parse_xml(f'<w:fldSimple {nsdecls("w")} w:instr=" PAGE "><w:r><w:t>1</w:t></w:r></w:fldSimple>'))
        p._p.append(parse_xml(f'<w:r {nsdecls("w")}><w:t xml:space="preserve"> of </w:t></w:r>'))
        p._p.append(parse_xml(f'<w:fldSimple {nsdecls("w")} w:instr=" NUMPAGES "><w:r><w:t>1</w:t></w:r></w:fldSimple>'))


def _defaults(doc):
    t = tokens()
    styles = doc.styles.element
    dd = styles.find(qn("w:docDefaults"))
    rpr = dd.find(qn("w:rPrDefault")).find(qn("w:rPr"))
    for el in list(rpr):
        rpr.remove(el)
    fam = _family("body"); lang = t["language"]
    rpr.append(parse_xml(f'<w:rFonts {nsdecls("w")} w:ascii="{fam}" w:hAnsi="{fam}" w:cs="{fam}" w:eastAsia="{fam}"/>'))
    rpr.append(parse_xml(f'<w:color {nsdecls("w")} w:val="{colour("charcoal")}"/>'))
    rpr.append(parse_xml(f'<w:lang {nsdecls("w")} w:val="{lang}" w:eastAsia="{lang}" w:bidi="ar-SA"/>'))
    # Make sure the hyperlink character style is brand-safe. TODO(brand) hyperlink colour
    try:
        hl = doc.styles["Hyperlink"]
    except KeyError:
        hl = doc.styles.add_style("Hyperlink", WD_STYLE_TYPE.CHARACTER)
    hr = hl.element.get_or_add_rPr()
    for el in list(hr):
        hr.remove(el)
    hr.append(parse_xml(f'<w:color {nsdecls("w")} w:val="{colour("teal")}"/>'))
    hr.append(parse_xml(f'<w:u {nsdecls("w")} w:val="single"/>'))


FALLBACK_STYLES = {f["style"] for f in tokens()["fallback_fonts"]}
KEEP_STYLES = ALLOWED_STYLES | FALLBACK_STYLES | {"Default Paragraph Font", "Normal Table", "No List", "Hyperlink", "BHASVIC Table"}


def _fallback_styles(doc):
    """Character styles that switch to a backup font, for characters the brand fonts lack."""
    for f in tokens()["fallback_fonts"]:
        try:
            st = doc.styles[f["style"]]
        except KeyError:
            st = doc.styles.add_style(f["style"], WD_STYLE_TYPE.CHARACTER)
        st.hidden = False
        rpr = st.element.get_or_add_rPr()
        for el in list(rpr):
            rpr.remove(el)
        fam = f["family"]
        rpr.append(parse_xml(f'<w:rFonts {nsdecls("w")} w:ascii="{fam}" w:hAnsi="{fam}" w:cs="{fam}" w:eastAsia="{fam}"/>'))


def _prune_styles(doc):
    """Remove the base template's unused styles (some use Courier, Calibri etc.)."""
    root = doc.styles.element
    for s in list(root.findall(qn("w:style"))):
        name = s.find(qn("w:name")).get(qn("w:val"))
        if name not in KEEP_STYLES and name.lower() not in {k.lower() for k in KEEP_STYLES}:
            root.remove(s)
    lat = root.find(qn("w:latentStyles"))
    if lat is not None:
        root.remove(lat)


def build_template() -> Path:
    doc = Document()
    _defaults(doc)
    _apply(doc, "Normal")
    _apply(doc, "Title", keep_next=True)
    _apply(doc, "Subtitle", keep_next=True)
    for i in (1, 2, 3):
        s = _apply(doc, f"Heading {i}", keep_next=True)
        ppr = s.element.get_or_add_pPr()
        for el in ppr.findall(qn("w:outlineLvl")):
            ppr.remove(el)
        ppr.append(parse_xml(f'<w:outlineLvl {nsdecls("w")} w:val="{i-1}"/>'))
        _sort(ppr, PPR_ORDER)
    _apply(doc, "Quote")
    _apply(doc, "Caption")
    _apply(doc, "Header")
    _apply(doc, "Footer")
    _apply(doc, "Table Text")
    _apply(doc, "Table Header")
    fig = _apply(doc, "Figure", "Caption")
    fig.element.get_or_add_pPr().append(parse_xml(f'<w:keepNext {nsdecls("w")}/>'))
    _list_styles(doc)
    _numbering(doc)
    _table_style(doc)
    _fallback_styles(doc)
    _prune_styles(doc)
    _page(doc)
    _header_footer(doc)
    # Remove the default empty paragraph's content
    body = doc.element.body
    for p in body.findall(qn("w:p")):
        body.remove(p)
    doc.core_properties.title = ""
    doc.core_properties.language = tokens()["language"]
    out = template_docx_path()
    doc.save(out)
    embed_fonts(out)
    _to_dotx(out, template_path())
    return out


def _to_dotx(src: Path, dst: Path):
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                data = data.replace(
                    b"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
                    b"application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml")
            zout.writestr(item, data)
