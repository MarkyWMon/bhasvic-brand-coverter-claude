"""Command line:  python -m converter convert <file-or-folder> --out work [--export folder]
                 python -m converter build-template"""
import argparse
import json
import shutil
import sys
from pathlib import Path

from .pipeline import IngestError, convert, safe_stem
from .template import build_template


def _summary(rows, out: Path):
    lines = ["| Document | Pages before → after | Words kept | Blocking checks | Manual redesign? | Uncertain | Time |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        if "error" in r:
            lines.append(f"| {r['source']} | – | – | ERROR: {r['error']} | – | – | – |")
            continue
        text = next(c for c in r["checks"] if c["name"] == "No text lost")["detail"].split(" of")[0]
        failed = [c["name"] for c in r["checks"] if c["blocking"] and not c["pass"]]
        lines.append(f"| {r['source']} | {r['pages_before']} → {r['pages_after']} | {text} | "
                     f"{'pass' if not failed else 'FAIL: ' + ', '.join(failed)} | "
                     f"{'; '.join(r['layout_flags']) or 'no'} | {len(r['uncertain'])} | {r['seconds']}s |")
    (out / "SUMMARY.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="converter")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("convert")
    c.add_argument("input", type=Path)
    c.add_argument("--out", type=Path, default=Path("work"))
    c.add_argument("--export", type=Path, help="copy finished files here, mirroring the input folder structure")
    sub.add_parser("build-template")
    a = ap.parse_args(argv)
    if a.cmd == "build-template":
        print(build_template()); return 0
    from .fontcheck import font_status
    fs = font_status()
    if not fs["ok"] or fs["backup_missing"]:
        print(f"WARNING fonts missing: {fs}", file=sys.stderr)
    files = [a.input] if a.input.is_file() else sorted(p for p in a.input.rglob("*") if p.suffix.lower() in (".docx", ".pdf") and not p.name.startswith("~$"))
    rows = []
    for f in files:
        job = a.out / safe_stem(f.name)
        try:
            r = convert(f, job)
            if a.export:
                rel = f.parent.relative_to(a.input) if a.input.is_dir() else Path()
                dst = a.export / rel
                dst.mkdir(parents=True, exist_ok=True)
                for n in (r["docx"], r["pdf"]):
                    shutil.copy2(job / n, dst / n)
        except IngestError as e:
            r = {"source": f.name, "error": str(e)}
        except Exception as e:
            r = {"source": f.name, "error": f"{type(e).__name__}: {e}"}
        rows.append(r)
        print(f"{f.name}: {'error' if 'error' in r else ('pass' if r['passed'] else 'fail')}", file=sys.stderr)
    _summary(rows, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
