"""The brief's seven quality checks, run against the actual output files."""
import re
import zipfile
from collections import Counter
from pathlib import Path

import pymupdf
from lxml import etree

from .template import ALLOWED_STYLES
from .tokens import brand_font_families, colour, tokens

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
NS = {"w": W}
PUA = re.compile(r"[\uf000-\uf0ff]")
ALLOWED_RPR = {"rStyle", "b", "bCs", "i", "iCs", "u", "lang", "noProof", "webHidden"}


def tokens_of(text: str) -> list[str]:
    return re.findall(r"\w+", PUA.sub(" ", text).lower())


def _body_text(docx: Path) -> str:
    with zipfile.ZipFile(docx) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    parts = []
    for p in root.iter(f"{{{W}}}p"):
        if any(etree.QName(a).localname == "Fallback" and a.nsmap.get(a.prefix) == MC for a in p.iterancestors()):
            continue
        parts.append("".join(t.text or "" for t in p.iter(f"{{{W}}}t")))
    return "\n".join(parts)


def source_tokens(src: Path, extracted: dict) -> Counter:
    if src.suffix.lower() == ".pdf":
        doc = pymupdf.open(str(src))
        c = Counter()
        for page in doc:
            c.update(tokens_of(page.get_text()))
        for d in extracted.get("dropped", []):
            c.subtract(tokens_of(d["text"]))
        return +c
    return Counter(tokens_of(_body_text(src)))


def check_text(src, extracted, out_docx):
    a = source_tokens(src, extracted)
    b = Counter(tokens_of(_body_text(out_docx)))
    total = sum(a.values()) or 1
    kept = sum(min(n, b[w]) for w, n in a.items())
    missing = Counter({w: n - b[w] for w, n in a.items() if n > b[w]})
    pct = 100 * kept / total
    return {"name": "No text lost", "blocking": True, "pass": pct >= 99.5,
            "detail": f"{pct:.2f}% of {total} words kept" + (f"; most missing: {', '.join(w for w, _ in missing.most_common(8))}" if missing else "")}


def _style_names(z):
    root = etree.fromstring(z.read("word/styles.xml"))
    m = {}
    for s in root.findall("w:style", NS):
        n = s.find("w:name", NS)
        m[s.get(f"{{{W}}}styleId")] = n.get(f"{{{W}}}val") if n is not None else s.get(f"{{{W}}}styleId")
    return m, root


def check_styles(out_docx):
    with zipfile.ZipFile(out_docx) as z:
        names, _ = _style_names(z)
        root = etree.fromstring(z.read("word/document.xml"))
    bad_styles, direct = Counter(), 0
    allowed = {n.lower() for n in ALLOWED_STYLES}
    for p in root.iter(f"{{{W}}}p"):
        ps = p.find("w:pPr/w:pStyle", NS)
        name = names.get(ps.get(f"{{{W}}}val"), "?") if ps is not None else "Normal"
        if name.lower() not in allowed:
            bad_styles[name] += 1
        for rpr in p.iter(f"{{{W}}}rPr"):
            if rpr.getparent().tag == f"{{{W}}}pPr":
                continue
            for child in rpr:
                if etree.QName(child).localname not in ALLOWED_RPR:
                    direct += 1
    ok = not bad_styles and direct == 0
    detail = "every paragraph uses a template style" if ok else \
        f"non-template styles: {dict(bad_styles)}; direct formatting on {direct} runs"
    return {"name": "Brand styles only", "blocking": True, "pass": ok, "detail": detail}


def check_fonts(out_docx, out_pdf, model=None):
    """Only brand fonts, plus approved backup fonts for characters the brand fonts lack."""
    brand = brand_font_families()
    fallback = {f["style"]: f["family"] for f in tokens()["fallback_fonts"]}
    approved = brand | set(fallback.values())
    with zipfile.ZipFile(out_docx) as z:
        names, _ = _style_names(z)
        used = set()
        for part in ("word/styles.xml", "word/document.xml", "word/numbering.xml"):
            if part in z.namelist():
                root = etree.fromstring(z.read(part))
                for rf in root.iter(f"{{{W}}}rFonts"):
                    for k in ("ascii", "hAnsi", "cs", "eastAsia"):
                        v = rf.get(f"{{{W}}}{k}")
                        if v:
                            used.add(v)
        doc = etree.fromstring(z.read("word/document.xml"))
        used_fallback = {fallback[names.get(rs.get(f"{{{W}}}val"), "")] for rs in doc.iter(f"{{{W}}}rStyle")
                         if names.get(rs.get(f"{{{W}}}val"), "") in fallback}
        ft = etree.fromstring(z.read("word/fontTable.xml"))
        embedded = {f.get(f"{{{W}}}name") for f in ft.findall("w:font", NS)
                    if any(etree.QName(c).localname.startswith("embed") for c in f)}
    off_brand = used - approved
    not_embedded = ((used & brand) | used_fallback) - embedded
    uncovered = set((model or {}).get("uncovered", ""))
    approved_pdf = ("karla", "worksans", "work sans", "notosans", "noto sans")
    pdf_bad, stray = set(), Counter()
    for page in pymupdf.open(str(out_pdf)):
        for b in page.get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                for sp in l["spans"]:
                    fam = sp["font"].split("+")[-1].lower()
                    if not fam.startswith(approved_pdf):
                        chars = [ch for ch in sp["text"] if not ch.isspace()]
                        if any(ch not in uncovered for ch in chars):
                            pdf_bad.add(sp["font"].split("+")[-1])
                        stray.update(chars)
        for f in page.get_fonts():
            base = f[3].split("+")[-1]
            if base.lower().startswith(approved_pdf) and f[1] == "n/a":
                pdf_bad.add(base + " (not embedded)")
    ok = not off_brand and not not_embedded and not pdf_bad
    if ok:
        detail = "only Work Sans and Karla, embedded in Word and PDF"
        if used_fallback:
            detail += f"; approved backup fonts used for missing characters: {', '.join(sorted(used_fallback))}"
        if uncovered:
            detail += f"; {len(uncovered)} character(s) no font covers: " + " ".join(sorted(uncovered)[:8])
    else:
        detail = "; ".join(filter(None, [
            f"Word uses {sorted(off_brand)}" if off_brand else "",
            f"not embedded in Word: {sorted(not_embedded)}" if not_embedded else "",
            f"PDF uses unapproved fonts {sorted(pdf_bad)} for: " + " ".join(f"'{c}'" for c, _ in stray.most_common(8))
            if pdf_bad else ""]))
    return {"name": "Fonts present", "blocking": True, "pass": ok, "detail": detail}


def check_colours(out_docx):
    """Check text/background pairs used by the template styles and the document."""
    c = {k: v.upper() for k, v in tokens()["colours"].items()}
    problems = []
    with zipfile.ZipFile(out_docx) as z:
        _, styles = _style_names(z)
        doc = etree.fromstring(z.read("word/document.xml"))

    def pair(text, fill, where, size_pt=11):
        text, fill = (text or "").upper(), (fill or "").upper()
        if text == c["white"] and fill == c["mint"]:
            problems.append(f"white text on mint ({where})")
        if text == c["red"] and fill in (c["stone"], c["stone_light"]) and size_pt < 18:
            problems.append(f"red text on stone ({where})")
        if text and fill and text == fill:
            problems.append(f"text same colour as background ({where})")

    for s in styles.findall("w:style", NS):
        name = s.find("w:name", NS).get(f"{{{W}}}val")
        col = s.find("w:rPr/w:color", NS)
        sz = s.find("w:rPr/w:sz", NS)
        shd = s.find("w:pPr/w:shd", NS)
        if col is not None and shd is not None:
            pair(col.get(f"{{{W}}}val"), shd.get(f"{{{W}}}fill"), name, int(sz.get(f"{{{W}}}val")) / 2 if sz is not None else 11)
        base_col = col.get(f"{{{W}}}val") if col is not None else c["charcoal"]
        for tsp in s.findall("w:tblStylePr", NS):
            tc = tsp.find("w:rPr/w:color", NS)
            fill = tsp.find("w:tcPr/w:shd", NS)
            if fill is not None:
                pair(tc.get(f"{{{W}}}val") if tc is not None else base_col, fill.get(f"{{{W}}}fill"), f"{name} {tsp.get(f'{{{W}}}type')}")
    direct_shd = len(doc.findall(".//w:p/w:pPr/w:shd", NS)) + len(doc.findall(".//w:tc/w:tcPr/w:shd", NS))
    if direct_shd:
        problems.append(f"{direct_shd} direct shading fills in the document")
    secondary = {k for k in ("teal", "navy", "mint") if c[k] in etree.tostring(styles).decode().upper()}
    if len(secondary) > 1:
        problems.append(f"more than one secondary colour: {sorted(secondary)}")
    ok = not problems
    return {"name": "Colour pairs", "blocking": True, "pass": ok, "detail": "all text/background pairs follow the brand rules" if ok else "; ".join(problems)}


def check_heading_order(model):
    last, skips = 0, []
    for b in model["blocks"]:
        r = b["role"]
        if r == "title":
            last = 0
        elif re.fullmatch(r"h[123]", r):
            lvl = int(r[1])
            if lvl > last + 1:
                skips.append(f"h{lvl} after {'h' + str(last) if last else 'title/start'}: \"{''.join(x['text'] for x in b['runs'])[:50]}\"")
            last = lvl
    return {"name": "Heading order", "blocking": False, "pass": not skips,
            "detail": "no skipped levels" if not skips else f"{len(skips)} skipped: " + "; ".join(skips[:3])}


def check_uncertain(model):
    n = sum(1 for b in model["blocks"] if b.get("uncertain"))
    return {"name": "Uncertain blocks", "blocking": False, "pass": n == 0, "detail": f"{n} block(s) to check"}


def check_pdf_access(out_pdf, title):
    d = pymupdf.open(str(out_pdf))
    cat = d.pdf_catalog()
    tagged = "true" in (d.xref_get_key(cat, "MarkInfo")[1] or "").lower() and d.xref_get_key(cat, "StructTreeRoot")[0] != "null"
    lang = d.xref_get_key(cat, "Lang")[1]
    t = (d.metadata or {}).get("title") or ""
    ok = tagged and bool(t.strip()) and lang.lower() == tokens()["language"].lower()
    return {"name": "PDF accessibility", "blocking": True, "pass": ok,
            "detail": f"tagged={tagged}, title={'set' if t.strip() else 'missing'}, language={lang}"}


def run_all(src, extracted, model, out_docx, out_pdf):
    results = [check_text(src, extracted, out_docx), check_styles(out_docx), check_fonts(out_docx, out_pdf, model),
               check_colours(out_docx), check_heading_order(model), check_uncertain(model),
               check_pdf_access(out_pdf, model.get("title"))]
    return {"checks": results, "passed": all(r["pass"] for r in results if r["blocking"])}
