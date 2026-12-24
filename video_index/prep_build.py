#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["pypdf", "pypdfium2", "pillow", "pdfplumber", "requests", "cryptography", "anthropic"]
# ///
"""
prep_build.py - Build the teachers' class-prep site (docs/, the main page).

For each grade and week it gathers the handbook pages, the textbook pages they refer to, the
conversation videos and the class date, and asks Claude for clean classwork and homework lists.
Everything that comes from the handbook is encrypted with the teachers' passcode.

    set STA_PASSCODE=...                       (the passcode teachers type once per device)
    uv run video_index/prep_build.py --grade "Grade 2" --ai-weeks 11-15
"""
import argparse
import base64
import hashlib
import io
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import ai  # noqa: E402
import crypto  # noqa: E402
import handbook as hb  # noqa: E402
import textbook as tbk  # noqa: E402
from build import (DATA_DIR, HANDBOOK_DIR, PORTAL_CACHE, ROOT, class_dates,  # noqa: E402
                   grade_order, short_name)

SITE_SRC = ROOT / "prep_site"
OUT = ROOT / "docs"
TEXTBOOK_DIR = DATA_DIR / "textbook"     # {book-id}.json: {"base", "title", "pages", "index": [...]}, {book-id}/n.jpg
CLAUDE_CACHE = DATA_DIR / "claude_cache.json"
BOOKS_FILE = Path(__file__).parent / "textbooks.json"
ALL_GRADES = ["Kindergarten", "Grade 2", "Grade 3"]


def grade_id(name: str) -> str:
    return "kg" if name.lower().startswith("kinder") else "g" + "".join(c for c in name if c.isdigit())


def parse_range(s: str | None) -> set[int]:
    out = set()
    for part in (s or "").split(","):
        if "-" in part:
            a, b = part.split("-")
            out.update(range(int(a), int(b) + 1))
        elif part.strip():
            out.add(int(part))
    return out


def render_pages(pdf: Path, pages: set[int], key: bytes, out_dir: Path, width: int = 1100) -> None:
    """Each handbook page (0-based) as an encrypted WebP: out_dir/p{n+1}.bin."""
    import pypdfium2 as pdfium

    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(str(pdf))
    for i in sorted(pages):
        page = doc[i]
        img = page.render(scale=width / page.get_width()).to_pil().convert("RGB")
        buf = io.BytesIO()
        img.save(buf, "WEBP", quality=62, method=5)
        (out_dir / f"p{i + 1}.bin").write_bytes(crypto.encrypt(key, buf.getvalue()))


def week_pdf(pdf: Path, pages: list[int]) -> bytes:
    from pypdf import PdfReader, PdfWriter

    reader, writer = PdfReader(pdf), PdfWriter()
    for i in pages:
        writer.add_page(reader.pages[i])
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def load_books(gid: str) -> list[dict]:
    """The grade's textbooks with their page index, indexing a book with Claude the first time."""
    import requests

    books = json.loads(BOOKS_FILE.read_text(encoding="utf-8")).get(gid, [])
    out = []
    for b in books:
        f = TEXTBOOK_DIR / f"{b['id']}.json"
        idx = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        if idx.get("base") != b["base"] or len(idx.get("index", [])) < b["pages"] - 2:
            folder = TEXTBOOK_DIR / b["id"]
            folder.mkdir(parents=True, exist_ok=True)
            images = []
            with requests.Session() as s:
                for n in range(1, b["pages"] + 1):
                    path = folder / f"{n}.jpg"
                    if not path.exists():
                        r = s.get(tbk.page_image(b["base"], n), timeout=60)
                        r.raise_for_status()
                        path.write_bytes(r.content)
                    images.append(path)
            print(f"  Indexing '{b['title']}' ({b['pages']} pages) with Claude...")
            pages = ai.index_textbook(CLAUDE_CACHE, b["title"], images)
            if isinstance(pages, dict):
                print(f"    {pages['error']}: textbook pages are left out", file=sys.stderr)
                continue
            idx = {"base": b["base"], "title": b["title"], "pages": b["pages"], "index": pages}
            f.write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")
        for p in idx["index"]:
            p.setdefault("exercises", [])
        out.append({**b, "index": idx["index"]})
    return out


def match_book_pages(books: list[dict], lessons: list[int], printed: list[int],
                     exercises: list[int], part: int) -> list[dict]:
    """[{"b": book number, "p": file page}] for the lessons, exercises and printed pages.
    With several books and no part named, a printed page only counts in a book where a lesson or
    exercise also matched (page numbers repeat across parts)."""
    cand = [i for i in range(len(books)) if not part or len(books) == 1 or i == part - 1] or list(range(len(books)))
    hits, by_topic = [], set()
    for i in cand:
        for p in books[i]["index"]:
            if set(p["lessons"]) & set(lessons) or set(p["exercises"]) & set(exercises):
                hits.append({"b": i, "p": p["page"]}); by_topic.add(i)
    printed_in = cand if len(cand) == 1 or not by_topic else sorted(by_topic)
    for i in printed_in:
        for p in books[i]["index"]:
            if p["printed_page"] and p["printed_page"] in printed:
                hits.append({"b": i, "p": p["page"]})
    seen, out = set(), []
    for h in sorted(hits, key=lambda h: (h["b"], h["p"])):
        if (h["b"], h["p"]) not in seen:
            seen.add((h["b"], h["p"])); out.append(h)
    return out


def build_grade(name: str, portal: dict, dates: dict, ai_weeks: set[int], key: bytes) -> dict | None:
    g = portal["grades"].get(name) or {}
    if not g.get("handbook"):
        print(f"{name}: no handbook yet, skipped")
        return None
    pdf = HANDBOOK_DIR / g["handbook"]
    gid = grade_id(name)
    pdf_hash = hashlib.sha256(pdf.read_bytes()).hexdigest()[:16]
    videos = g.get("videos", [])
    books = load_books(gid)
    books_desc = (books[0]["title"].rsplit(" - Part", 1)[0] + f" (parts 1 to {len(books)})") if len(books) > 1 \
        else (books[0]["title"] if books else "none")

    texts = hb.week_texts(pdf)
    ranges = hb.all_week_pages(pdf)
    weeks, needed = [], set()
    for week in sorted(texts):
        text = texts[week]
        pages = ranges.get(week, {"section": [], "extras": []})
        needed.update(pages["section"] + pages["extras"])
        vids = []
        for r in hb.video_refs(text):
            v = hb.match_video(r, videos)
            vids.append({"ref": r["ref"], "title": v["title"] if v else None,
                         "url": hb.vimeo_link(v["url"]) if v else None})
        lessons, printed = tbk.textbook_refs(text)
        res = None
        if week in ai_weeks:
            res = ai.read_week(CLAUDE_CACHE, name, week, week_pdf(pdf, pages["section"]),
                               key=f"{pdf_hash}|{pages['section']}", books=books_desc)
            if "error" in res:
                print(f"  {name} week {week}: {res['error']}", file=sys.stderr)
                res = None
        t = (res or {}).get("textbook") or {"lessons": [], "pages": [], "exercises": [], "part": 0}
        lessons = sorted(set(lessons) | set(t["lessons"]))
        printed = sorted(set(printed) | set(t["pages"]))
        exercises = sorted(set(t["exercises"]))
        tb = match_book_pages(books, lessons, printed, exercises, t["part"]) if books else []
        weeks.append({"week": week, **dates.get(week, {}),
                      "hb": [p + 1 for p in pages["section"]], "hbExtras": [p + 1 for p in pages["extras"]],
                      "videos": vids, "lessons": lessons, "printed": printed, "exercises": exercises,
                      "tb": tb, "ai": res and {k: res[k] for k in ("summary", "classwork", "homework")}})
        print(f"  {name} week {week:>2}: {'lists' if res else 'no lists'}, {len(tb)} textbook pages, "
              f"{len(vids)} videos   [{ai.usage_line()}]")

    print(f"{name}: {len(weeks)} weeks, rendering {len(needed)} handbook pages...")
    render_pages(pdf, needed, key, OUT / "data" / gid)
    data = {"id": gid, "name": name, "short": short_name(name), "weeks": weeks,
            "books": [{"title": b["title"], "short": b["short"], "base": b["base"], "pages": b["pages"],
                       "toc": [{"page": p["page"], "printed": p["printed_page"], "lessons": p["lessons"],
                                "exercises": p["exercises"], "title": p["title"]} for p in b["index"]]}
                      for b in books]}
    (OUT / "data" / f"{gid}.bin").write_bytes(
        crypto.encrypt(key, json.dumps(data, ensure_ascii=False).encode("utf-8")))
    n_ai = sum(1 for w in weeks if w["ai"])
    print(f"{name}: done ({n_ai} of {len(weeks)} weeks with Claude's lists, {len(books)} textbook(s))")
    return {"id": gid, "name": name, "short": short_name(name)}


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Build the class-prep site.")
    ap.add_argument("--grade", action="append", help="Only these grades (default: all)")
    ap.add_argument("--ai-weeks", default="", help='Weeks to ask Claude about, e.g. "11-15" or "all"')
    args = ap.parse_args()

    passcode = os.environ.get("STA_PASSCODE")
    if not passcode:
        sys.exit("Set STA_PASSCODE to the teachers' passcode first.")
    portal = json.loads(PORTAL_CACHE.read_text(encoding="utf-8"))
    dates = class_dates()

    # Keep the salt between builds so a passcode remembered on a device keeps working.
    meta_file = OUT / "data" / "meta.json"
    old = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
    salt = base64.b64decode(old["salt"]) if old.get("salt") else os.urandom(16)
    key = crypto.derive_key(passcode, salt)

    if SITE_SRC.exists():
        for f in SITE_SRC.iterdir():
            if f.is_file():
                (OUT / f.name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, OUT / f.name)

    wanted = args.grade or ALL_GRADES
    ai_weeks = set(range(1, 40)) if args.ai_weeks == "all" else parse_range(args.ai_weeks)
    grades = {g["id"]: g for g in old.get("grades", []) if g.get("ready")}
    for name in sorted(wanted, key=grade_order):
        info = build_grade(name, portal, dates, ai_weeks, key)
        if info:
            grades[info["id"]] = {**info, "ready": True}
    listed = []
    for name in sorted(ALL_GRADES, key=grade_order):
        gid = grade_id(name)
        listed.append(grades.get(gid) or {"id": gid, "name": name, "short": short_name(name), "ready": False})

    meta = {"salt": base64.b64encode(salt).decode(), "iterations": crypto.ITERATIONS,
            "check": base64.b64encode(crypto.encrypt(key, b"sta-prep-ok")).decode(),
            "updated": datetime.now().strftime("%d %b %Y"), "grades": listed}
    meta_file.parent.mkdir(parents=True, exist_ok=True)
    meta_file.write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(ai.usage_line())
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
