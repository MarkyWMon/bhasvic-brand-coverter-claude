"""Rules engine: give every raw block a role (title, h1-h3, body, bullet, ...).

The rules follow the brief. Anything the rules can't decide confidently is
marked "uncertain" so it can be highlighted in the preview.
"""
import re
from collections import Counter, defaultdict

CLAUSE = re.compile(r"^(\(?\d+[.)]|\d+(\.\d+)+\.?|\(?[a-z][.)]|\([ivx]+\)|[ivx]+\.)\s+\S")
KEY_VALUE = re.compile(r"^[^:]{2,40}:\s*\S")
CAPTION = re.compile(r"^(figure|fig\.|table|chart|diagram|image|graph)\s*\d+[.:]?\s", re.I)
TYPED_BULLET = re.compile(r"^[•●▪■◦○\-–\*\uf0b7\uf0a7]\s+")


def classify_uncertain(blocks):
    """Hook for an optional small local model to re-check uncertain blocks.

    The proof of concept returns the rules' answer unchanged. Never call an
    external service from here.
    """
    return blocks


def _heading_candidate(b, body):
    t = b["text"].strip()
    if b.get("list") or len(t) > 120 or len(t) < 2:
        return False
    if t.endswith((".", ",", ";")) and len(t) > 60:
        return False
    if not re.search(r"[A-Za-z]", t):
        return False
    return b["size"] >= body + 0.75 or b["bold"]


def _clean_heading_runs(runs):
    return [dict(r, bold=False) for r in runs]


def _style_role(style):
    if not style:
        return None
    s = style.lower()
    m = re.match(r"heading\s*(\d)", s)
    if m:
        return f"h{min(3, int(m.group(1)))}"
    if s == "title":
        return "title"
    if s == "subtitle":
        return "subtitle"
    if s.startswith("caption"):
        return "caption"
    if "quote" in s:
        return "quote"
    if s.startswith("list bullet"):
        return "bullet"
    if s.startswith("list number"):
        return "number"
    return None


def normalise(extracted: dict) -> dict:
    raw = extracted["raw"]
    body = extracted["body_size"]
    paras = [b for b in raw if b["kind"] == "para"]

    # ---- size ranking for headings -------------------------------------------
    cand = [b for b in paras if not _style_role(b.get("style")) and _heading_candidate(b, body)]
    big = sorted({b["size"] for b in cand if b["size"] >= body + 0.75}, reverse=True)
    pages_by_size = defaultdict(set)
    for b in cand:
        pages_by_size[b["size"]].add(b.get("page", 1))
    title_sizes = []
    # cover/title sizes: biggest sizes that only ever appear on page 1
    for s in big:
        if pages_by_size[s] == {1} and len(title_sizes) < 2 and sum(1 for b in cand if b["size"] == s) <= 2:
            title_sizes.append(s)
        else:
            break
    rank_sizes = [s for s in big if s not in title_sizes]
    page1_words = sum(len(b["text"].split()) for b in paras if b.get("page", 1) == 1)
    n_pages = max((b.get("page", 1) for b in paras), default=1)
    cover = extracted.get("source") == "pdf" and n_pages > 2 and page1_words < 60
    cover_title_size = max((b["size"] for b in paras if b.get("page", 1) == 1), default=0) if cover else None
    # sizes used for only one or two short lines in a long doc are usually decoration
    level_of = {}
    for i, s in enumerate(rank_sizes[:3]):
        level_of[s] = i + 1
    for s in rank_sizes[3:]:
        level_of[s] = 3
    bold_level = min(3, (max(level_of.values()) + 1) if level_of else 1)
    # if the doc has real heading styles, bold-only lines sit under the lowest used style level
    styled_levels = [int(_style_role(b.get("style"))[1]) for b in paras if (_style_role(b.get("style")) or "").startswith("h")]
    if styled_levels:
        bold_level = min(3, max(styled_levels) + 1) if not level_of else bold_level

    blocks = []
    have_title = False
    list_run = None
    for b in raw:
        if b["kind"] == "image":
            blocks.append({"role": "image", "src": b["src"], "width_mm": b.get("width_mm"),
                           "figure": bool(b.get("figure")), "uncertain": bool(b.get("figure"))})
            continue
        if b["kind"] == "table":
            rows = b["rows"]
            # a one-cell "table" is really a boxed paragraph: keep as table so its text stays boxed
            blocks.append({"role": "table", "header": bool(b.get("header")), "rows": rows})
            continue
        t = b["text"].strip()
        runs = b["runs"]
        role = _style_role(b.get("style"))
        uncertain = False
        bold_heading = False
        bold_fact = False
        level = 1
        if role in ("bullet", "number"):
            level = b.get("level", 0) + 1
        elif role is None and b.get("list"):
            if b.get("num_fmt") in (None, "bullet"):
                role = "bullet"
            else:
                role = "number"
            level = min(3, b.get("level", 0) + 1)
        elif role is None and TYPED_BULLET.match(t):
            role = "bullet"
            runs = _strip_typed_bullet(runs)
        elif role is None:
            if cover and b.get("page", 1) == 1:
                role = "title" if b["size"] == cover_title_size else "subtitle"
            elif b["size"] in title_sizes and b.get("page", 1) == 1:
                role = "title" if b["size"] == title_sizes[0] else "subtitle"
            elif _heading_candidate(b, body):
                if b["size"] >= body + 0.75:
                    role = f"h{level_of.get(b['size'], 3)}"
                elif KEY_VALUE.match(t) and not t.endswith(":"):
                    role = "body"  # "Closing date: Wednesday 15 April" is a fact, not a heading
                    bold_fact = b["bold"]
                elif (b["bold"] and len(t) <= 100 and not t.endswith((".", ","))) or (b["bold"] and t.isupper() and len(t) <= 100):
                    role = f"h{bold_level}"
                    bold_heading = True
                    if t.endswith(":") or len(t) > 80:
                        uncertain = True
                else:
                    role = "body"
            elif CAPTION.match(t) and len(t) < 160:
                role = "caption"
            elif b["size"] >= body + 0.3 and len(t) < 120:
                role = "body"
                uncertain = True
            else:
                role = "body"
            if role == "body" and CLAUSE.match(t):
                rest = re.sub(r"^\S+\s+", "", t)
                letters = re.sub(r"[^A-Za-z]", "", rest)
                if len(rest) <= 80 and letters and letters.isupper() and len(letters) > 3:
                    role = f"h{bold_level}"  # "1. POLICY STATEMENT"
                    bold_heading = True
                else:
                    role = "clause"
        if role == "title":
            if have_title:
                # Second title-sized line: merge into a multi-line title if adjacent
                if blocks and blocks[-1]["role"] == "title":
                    blocks[-1]["runs"].append({"text": " ", "bold": False, "italic": False})
                    blocks[-1]["runs"].extend(_clean_heading_runs(runs))
                    continue
                role = "h1"
            have_title = True
        out = {"role": role, "runs": runs if role in ("body", "bullet", "number", "clause", "quote", "caption") else _clean_heading_runs(runs),
               "uncertain": uncertain}
        if role in ("bullet", "number"):
            out["level"] = max(1, min(3, level))
        if role == "clause":
            out["x0"] = b.get("x0")
        out["_page"] = b.get("page", 1)
        if bold_fact:
            out["_bold_fact"] = True
        if bold_heading:
            out["_bold_heading"] = True
            out["_numbered"] = bool(CLAUSE.match(t))
            out["_size"] = b["size"]
        blocks.append(out)

    _bold_runs_to_body(blocks)
    _nest_numbered_bold_headings(blocks)
    _clause_levels(blocks)
    _promote_headings(blocks)
    _first_h1_as_title(blocks, extracted)
    for b in blocks:
        for k in [k for k in b if k.startswith("_")]:
            del b[k]
    blocks = classify_uncertain(blocks)
    title = next(("".join(r["text"] for r in b["runs"]).strip() for b in blocks if b["role"] == "title"), "")
    if not title:
        title = extracted.get("core_title") or ""
    return {"title": title, "doc_type": _doc_type(blocks), "blocks": blocks,
            "layout_flags": extracted.get("layout_flags", []), "dropped": extracted.get("dropped", []),
            "landscape": bool(extracted.get("landscape"))}


def _strip_typed_bullet(runs):
    runs = [dict(r) for r in runs]
    runs[0]["text"] = TYPED_BULLET.sub("", runs[0]["text"].lstrip(), count=1)
    return [r for r in runs if r["text"]]


def _bold_runs_to_body(blocks):
    """Three or more bold lines in a row (or bold lines next to 'Label: value' facts) are facts, not headings."""
    i = 0
    while i < len(blocks):
        j = i
        while j < len(blocks) and (blocks[j].get("_bold_heading") and not blocks[j].get("_numbered") or blocks[j].get("_bold_fact")):
            j += 1
        if j - i >= 3 or (j - i >= 2 and any(b.get("_bold_fact") for b in blocks[i:j])):
            for b in blocks[i:j]:
                b["role"] = "body"
                b["runs"] = [dict(r, bold=True) for r in b["runs"]]
        i = max(j, i + 1)


def _nest_numbered_bold_headings(blocks):
    """'Key Responsibilities' then '1. Outreach' (both bold): the numbered one sits one level down."""
    parent = None
    for b in blocks:
        if not b.get("_bold_heading") or not re.fullmatch(r"h\d", b["role"]):
            if re.fullmatch(r"h\d", b["role"]):
                parent = None
            continue
        if b.get("_numbered") and parent is not None and parent["role"] == b["role"]:
            b["role"] = f"h{min(3, int(b['role'][1]) + 1)}"
        elif not b.get("_numbered"):
            parent = b


def _clause_levels(blocks):
    xs = [b["x0"] for b in blocks if b["role"] == "clause" and b.get("x0") is not None]
    if not xs:
        return
    counts = Counter(round(x / 5) * 5 for x in xs)
    common = [x for x, n in counts.items() if n >= 3] or list(counts)
    base = min(common)
    for b in blocks:
        if b["role"] == "clause" and b.get("x0") is not None and b["x0"] > base + 15:
            b["level"] = 2


def _promote_headings(blocks):
    levels = sorted({int(b["role"][1]) for b in blocks if re.fullmatch(r"h\d", b["role"])})
    if levels and levels[0] > 1:
        shift = levels[0] - 1
        for b in blocks:
            if re.fullmatch(r"h\d", b["role"]):
                b["role"] = f"h{int(b['role'][1]) - shift}"


def _first_h1_as_title(blocks, extracted):
    if any(b["role"] == "title" for b in blocks):
        return
    for i, b in enumerate(blocks[:12]):
        if b["role"] == "h1" and b.get("_page", 1) == 1:
            b["role"] = "title"
            return


def _doc_type(blocks):
    text = " ".join("".join(r["text"] for r in b.get("runs", [])) for b in blocks[:40]).lower()
    for key, kind in (("policy", "policy"), ("job description", "job description"), ("guidelines", "guide"),
                      ("dear ", "letter"), ("report", "report"), ("plan", "plan")):
        if key in text:
            return kind
    return "document"
