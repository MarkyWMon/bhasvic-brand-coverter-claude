"""Embed the brand TrueType fonts in a .docx (ECMA-376 obfuscated fonts).

Word and LibreOffice then show the document in Karla / Work Sans even on PCs
that don't have the fonts installed.
"""
import shutil
import tempfile
import uuid
import zipfile
from pathlib import Path

from lxml import etree

from .tokens import BRAND, tokens

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
FONT_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/font"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
ODTTF = "application/vnd.openxmlformats-officedocument.obfuscatedFont"

EMBED_TAG = {"regular": "embedRegular", "bold": "embedBold", "italic": "embedItalic", "boldItalic": "embedBoldItalic"}
ORDER = ["embedRegular", "embedBold", "embedItalic", "embedBoldItalic"]


def _obfuscate(data: bytes, guid: str) -> bytes:
    key = bytes.fromhex(guid.replace("-", ""))[::-1]
    head = bytes(b ^ key[i % 16] for i, b in enumerate(data[:32]))
    return head + data[32:]


def font_sets(extra_families=()):
    fams = dict(tokens()["font_files"])
    for f in tokens()["fallback_fonts"]:
        if f["family"] in extra_families:
            fams[f["family"]] = f["files"]
    return fams


def embed_fonts(docx_path: Path, extra_families=()) -> None:
    docx_path = Path(docx_path)
    with zipfile.ZipFile(docx_path) as z:
        files = {n: z.read(n) for n in z.namelist()}

    ft = etree.fromstring(files["word/fontTable.xml"])
    rels_name = "word/_rels/fontTable.xml.rels"
    rels = etree.fromstring(files[rels_name]) if rels_name in files else etree.Element(f"{{{PKG_REL}}}Relationships", nsmap={None: PKG_REL})
    ct = etree.fromstring(files["[Content_Types].xml"])
    if not any(e.get("Extension") == "odttf" for e in ct):
        d = etree.SubElement(ct, f"{{{CT}}}Default"); d.set("Extension", "odttf"); d.set("ContentType", ODTTF)

    n = 0
    for family, faces in font_sets(extra_families).items():
        fe = next((f for f in ft.findall(f"{{{W}}}font") if f.get(f"{{{W}}}name") == family), None)
        if fe is None:
            fe = etree.SubElement(ft, f"{{{W}}}font"); fe.set(f"{{{W}}}name", family)
        for child in list(fe):
            if etree.QName(child).localname.startswith("embed"):
                fe.remove(child)
        for face in sorted(faces, key=lambda f: ORDER.index(EMBED_TAG[f])):
            n += 1
            guid = str(uuid.uuid4()).upper()
            part = f"fonts/font{n}.odttf"
            files["word/" + part] = _obfuscate((BRAND / "fonts" / faces[face]).read_bytes(), guid)
            rid = f"rIdF{n}"
            rel = etree.SubElement(rels, f"{{{PKG_REL}}}Relationship")
            rel.set("Id", rid); rel.set("Type", FONT_REL); rel.set("Target", part)
            em = etree.SubElement(fe, f"{{{W}}}{EMBED_TAG[face]}")
            em.set(f"{{{R}}}id", rid); em.set(f"{{{W}}}fontKey", "{" + guid + "}")

    st = etree.fromstring(files["word/settings.xml"])
    if st.find(f"{{{W}}}embedTrueTypeFonts") is None:
        e = etree.Element(f"{{{W}}}embedTrueTypeFonts")
        st.insert(1 if st.find(f"{{{W}}}writeProtection") is not None else 0, e)

    files["word/fontTable.xml"] = etree.tostring(ft, xml_declaration=True, encoding="UTF-8", standalone=True)
    files[rels_name] = etree.tostring(rels, xml_declaration=True, encoding="UTF-8", standalone=True)
    files["[Content_Types].xml"] = etree.tostring(ct, xml_declaration=True, encoding="UTF-8", standalone=True)
    files["word/settings.xml"] = etree.tostring(st, xml_declaration=True, encoding="UTF-8", standalone=True)

    tmp = Path(tempfile.mkstemp(suffix=".docx", dir=docx_path.parent)[1])
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", files.pop("[Content_Types].xml"))
        for name, data in files.items():
            z.writestr(name, data)
    shutil.move(tmp, docx_path)
