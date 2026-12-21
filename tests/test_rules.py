from converter.rules import normalise


def para(text, size=11, bold=False, page=2, **kw):
    return {"kind": "para", "text": text, "runs": [{"text": text, "bold": bold}], "size": size, "bold": bold,
            "page": page, "list": kw.get("list", False), "num_fmt": kw.get("num_fmt"), "level": kw.get("level", 0),
            "style": kw.get("style"), "x0": kw.get("x0", 70)}


def roles(raw, **kw):
    return [b["role"] for b in normalise({"raw": raw, "body_size": 11, "source": kw.get("source", "pdf")})["blocks"]]


def test_word_heading_styles_map_directly():
    assert roles([para("Intro", style="Heading 1"), para("Text", style="Normal"), para("Sub", style="Heading 2")],
                 source="docx") == ["h1", "body", "h2"]


def test_font_size_ranking_and_title():
    raw = [para("Big title", 24, True, page=1), para("Body " * 30), para("Section", 16, True),
           para("Body " * 30), para("Sub", 13, True), para("Body " * 30), para("Section 2", 16, True, page=3),
           para("Sub 2", 13, True, page=3)]
    assert roles(raw) == ["title", "body", "h1", "body", "h2", "body", "h1", "h2"]


def test_typed_bullets_and_clauses():
    r = normalise({"raw": [para("• Students"), para("2.1. The college will"), para("19 September 2025 is the date")],
                   "body_size": 11, "source": "pdf"})["blocks"]
    assert [b["role"] for b in r] == ["bullet", "clause", "body"]
    assert r[0]["runs"][0]["text"] == "Students"


def test_key_value_lines_are_not_headings():
    raw = [para("Closing date: Wednesday 15 April", bold=True), para("Interview date: Tuesday", bold=True),
           para("Permanent and Full time", bold=True), para("Body text " * 20)]
    assert roles(raw) == ["body", "body", "body", "body"]


def test_numbered_bold_heading_nests_under_plain_one():
    raw = [para("Key Responsibilities", bold=True), para("Text " * 30), para("1. Outreach Delivery", bold=True),
           para("Text " * 30)]
    assert roles(raw) == ["h1", "body", "h2", "body"]


def test_all_caps_numbered_heading():
    assert roles([para("1. POLICY STATEMENT"), para("1.1. Brighton Hove & Sussex Sixth Form College is")])[:2] == ["h1", "clause"]


def test_cover_page():
    raw = [para("ADMISSIONS POLICY", 28, True, page=1), para("For entry in 2027", 16, True, page=1),
           para("Last updated: October", 12, True, page=1)] + [para("Body " * 40, page=p) for p in (2, 3, 4)]
    assert roles(raw)[:3] == ["title", "subtitle", "subtitle"]
