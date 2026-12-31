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
    uv run video_index/prep_build.py --grade "Grade 2" --redo 13   (ask Claude again for week 13 only)
"""
import argparse
import base64
import hashlib
import io
import json
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import ai  # noqa: E402
import crypto  # noqa: E402
import handbook as hb  # noqa: E402
import schedule  # noqa: E402
import textbook as tbk  # noqa: E402
from build import (DATA_DIR, HANDBOOK_DIR, PORTAL_CACHE, ROOT, class_dates,  # noqa: E402
                   grade_order, short_name)

SITE_SRC = ROOT / "prep_site"
OUT = ROOT / "docs"
TEXTBOOK_DIR = DATA_DIR / "textbook"     # {book-id}.json: {"base", "title", "pages", "index": [...]}, {book-id}/n.jpg
CLAUDE_CACHE = DATA_DIR / "claude_cache.json"
# {grade: [{"en", "ta"}]}: the sample conversation topics at the back of a handbook, in its order.
# Handbook text, so it stays out of git (data/) and reaches the site only encrypted.
TOPICS_FILE = DATA_DIR / "conversation_topics.json"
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


PAPERS_DIR = DATA_DIR / "papers"   # model question papers, as downloaded by fetch.py
PROJECT_RE = re.compile(r"(?i)\bproject\s*-?\s*(\d)\b")


def paper_info(pdf: Path) -> dict:
    """Marks and, for a project, its title, from the paper's first page."""
    import re
    from pypdf import PdfReader

    t = PdfReader(pdf).pages[0].extract_text() or ""
    info = {"project": None, "title": "", "written": None, "oral": None, "total": None}
    if m := re.search(r"PROJECT\s*-?\s*(\d)|Project\s*-?\s*(\d)", t):
        info["project"] = int(m.group(1) or m.group(2))
        q = re.search(r"[“\"]([^”\"]{2,60})[”\"]", t)
        info["title"] = q.group(1).strip(" “”\"'") if q else ""
    if m := re.search(r"Total\s*:?\s*(\d+)\s*Marks", t, re.I):
        info["total"] = int(m.group(1))
    if m := re.search(r"எழுத்துத்\s*ததர்வு\s*:\s*(\d+)", t):
        info["written"] = int(m.group(1))
    if m := re.search(r"வாய்பமாழித்\s*ததர்வு\s*:\s*(\d+)", t):
        info["oral"] = int(m.group(1))
    return info


def publish_paper(pdf: Path, width: int = 1100) -> dict:
    """Copy a model paper to docs/papers/ and render its pages as WebP (not encrypted: they are samples)."""
    import pypdfium2 as pdfium

    out = OUT / "papers"
    pages_dir = out / pdf.stem
    pages_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pdf, out / pdf.name)
    doc = pdfium.PdfDocument(str(pdf))
    for i in range(len(doc)):
        f = pages_dir / f"p{i + 1}.webp"
        if not f.exists():
            img = doc[i].render(scale=width / doc[i].get_width()).to_pil().convert("RGB")
            img.save(f, "WEBP", quality=70, method=5)
    return {"pdf": f"papers/{pdf.name}", "pages": [f"papers/{pdf.stem}/p{i + 1}.webp" for i in range(len(doc))]}


def test_schedule(name: str, texts: dict[int, str], dates: dict, papers: list[str]) -> list[dict]:
    """Each monthly test: its number, week, kind and model paper. Test N is on the calendar's test day
    at or after the handbook's last mention of it (week 4N on the 2026-27 calendar)."""
    monthly = schedule.monthly_tests(texts, dates)
    mentions = {n: t["mentions"] for n, t in monthly.items()}
    by_n = {int(m.group(1)): f for f in papers if (m := re.search(r"Test\s*-?\s*(\d+)", f, re.I))}
    test_days = sorted(w for w, d in dates.items() if d.get("test"))
    projects: dict[int, set[int]] = {}
    for week, text in texts.items():
        for m in PROJECT_RE.finditer(text):
            projects.setdefault(int(m.group(1)), set()).add(week)
    out = []
    for n in sorted(set(mentions) | set(by_n)):
        week = monthly[n]["week"] if n in monthly else 4 * n
        t = {"n": n, "week": week, "project": None, "title": "", "written": None, "oral": None,
             "total": None, "paper": None}
        if n in by_n and (PAPERS_DIR / by_n[n]).exists():
            pdf = PAPERS_DIR / by_n[n]
            t.update(paper_info(pdf)); t["paper"] = publish_paper(pdf)
        # shown from two weeks before; a project from when the handbook first brings it up
        near = {w for w in mentions.get(n, set()) | projects.get(t["project"], set()) if week - 6 <= w <= week}
        t["from"] = min([week - 2, *near])
        out.append(t)
    fe = schedule.final_exam(texts, dates)
    if fe:
        t = {"n": len(out) + 1, "final": True, "week": fe["week"], "from": min(fe["mentions"]), "project": None,
             "title": "", "written": None, "oral": None, "total": None, "paper": None}
        fpaper = next((f for f in papers if re.search(r"final", f, re.I) and (PAPERS_DIR / f).exists()), None)
        if fpaper:
            t.update(paper_info(PAPERS_DIR / fpaper)); t["project"] = None
            t["paper"] = publish_paper(PAPERS_DIR / fpaper)
        out.append(t)
    weeks = [t["week"] for t in out]
    extra = [w for w in test_days if w not in weeks]
    sched = ", ".join(f"{'final' if t.get('final') else t['n']}:{t['week']}" for t in out) or "none"
    print(f"  {name}: tests (number:week) {sched}; "
          f"{sum(1 for t in out if t['paper'])} model papers"
          + (f"; calendar also marks weeks {', '.join(map(str, extra))} as test days" if out and extra else ""))
    return out


def week_pdf(pdf: Path, pages: list[int]) -> bytes:
    from pypdf import PdfReader, PdfWriter

    reader, writer = PdfReader(pdf), PdfWriter()
    for i in pages:
        writer.add_page(reader.pages[i])
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def exam_words(x):
    """The school calls the last test the final exam."""
    if isinstance(x, str):
        return re.sub(r"(?i)\bfinal (test|examination)\b", lambda m: "Final exam" if m.group(0)[0] == "F" else "final exam", x)
    if isinstance(x, list):
        return [exam_words(v) for v in x]
    if isinstance(x, dict):
        return {k: exam_words(v) for k, v in x.items()}
    return x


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


def build_grade(name: str, portal: dict, dates: dict, ai_weeks: set[int], key: bytes,
                redo: set[int] = frozenset()) -> dict | None:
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
                               key=f"{pdf_hash}|{pages['section']}", books=books_desc,
                               refresh=week in redo)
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
                      "tb": tb, "ai": res and exam_words({k: res[k] for k in ("summary", "classwork", "homework")})})
        print(f"  {name} week {week:>2}: {'lists' if res else 'no lists'}, {len(tb)} textbook pages, "
              f"{len(vids)} videos   [{ai.usage_line()}]")

    tests = test_schedule(name, texts, dates, g.get("papers", []))
    final = next((t for t in tests if t.get("final")), None)
    if final and dates:   # a handbook week after the last class that only holds the final exam has no class
        dropped = [w for w in weeks if w["week"] > max(dates) and w["week"] > final["week"]]
        weeks = [w for w in weeks if w not in dropped]
        exam = next((w for w in weeks if w["week"] == final["week"]), None)
        if exam:   # the exam day (the last class): the handbook's exam page joins it, and nothing new to teach
            exam["hbExtras"] = sorted(set(exam["hbExtras"]) | {p for w in dropped for p in w["hb"] + w["hbExtras"]})
            exam["ai"] = {"summary": "Final exam today. This is the last class of the year.",
                          "classwork": [{"title": "Final exam", "details": "Students take the final exam in class.",
                                         "tamil": "இறுதித் தேர்வு"}],
                          "homework": []}
        dropped = [w["week"] for w in dropped]
        if dropped:
            print(f"  {name}: final exam on week {final['week']} (the last class); "
                  f"left out handbook week {', '.join(map(str, dropped))}, which has no class")
    for w in weeks:   # the calendar's test flag is for the school; a grade's own tests come from its handbook
        w["test"] = next(({"n": t["n"], "project": t["project"], "final": t.get("final", False)}
                          for t in tests if t["week"] == w["week"]), None)
    print(f"{name}: {len(weeks)} weeks, rendering {len(needed)} handbook pages...")
    render_pages(pdf, needed, key, OUT / "data" / gid)
    topics = json.loads(TOPICS_FILE.read_text(encoding="utf-8")).get(name, []) if TOPICS_FILE.exists() else []
    if gid == "g3" and not topics:
        print(f"  {name}: no conversation topics ({TOPICS_FILE.name} is missing), so no topic picker", file=sys.stderr)
    data = {"id": gid, "name": name, "short": short_name(name), "weeks": weeks, "tests": tests, "topics": topics,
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
    ap.add_argument("--redo", default="", help='Weeks whose saved Claude answer is replaced by a new one, '
                    'e.g. "13" or "12-14" (the other weeks keep their saved answers)')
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
        # Browsers keep app.js/app.css for a while: a version in the link makes them load a new build at once.
        index = OUT / "index.html"
        html = index.read_text(encoding="utf-8")
        for name in ("app.js", "app.css"):
            v = hashlib.sha256((SITE_SRC / name).read_bytes()).hexdigest()[:10]
            html = html.replace(f'"{name}"', f'"{name}?v={v}"')
        index.write_text(html, encoding="utf-8")

    wanted = args.grade or ALL_GRADES
    redo = parse_range(args.redo)
    # With --redo, every other week still gets its saved answer, so its lists stay on the site.
    ai_weeks = set(range(1, 40)) if args.ai_weeks == "all" or (redo and not args.ai_weeks) \
        else parse_range(args.ai_weeks)
    ai_weeks |= redo
    grades = {g["id"]: g for g in old.get("grades", []) if g.get("ready")}
    for name in sorted(wanted, key=grade_order):
        info = build_grade(name, portal, dates, ai_weeks, key, redo)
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
