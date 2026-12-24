#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright", "pypdf", "pdfplumber", "requests"]
# ///
"""
build.py - Build the "Handbook week -> conversation video" page (docs/videos/index.html).

The student handbook names each week's video like "Video: Theme-Animals Session-3 Segment-1",
but the portal titles it "Grade2-Animals-Session 3-Vanakkam (Segment 1)". This matches every
reference to the right portal video and writes one searchable page, organised by grade.

    uv run video_index/build.py             # rebuild from the cached portal data
    uv run video_index/build.py --refresh   # read the portal again (new school year / videos)
"""
import argparse
import html
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import handbook as hb  # noqa: E402
import school_calendar  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"                      # gitignored: handbook PDFs and the raw portal data
HANDBOOK_DIR = DATA_DIR / "handbooks"
PORTAL_CACHE = DATA_DIR / "portal.json"
CALENDAR_DIR = DATA_DIR / "calendar"
TEMPLATE = Path(__file__).parent / "template.html"
DEFAULT_OUT = ROOT / "docs" / "videos" / "index.html"


def grade_order(name: str) -> tuple:
    n = name.lower()
    if n.startswith("pre"):
        return (0, 0)
    if n.startswith("kinder") or n in ("kg", "k"):
        return (1, 0)
    m = re.search(r"\d+", n)
    return (2, int(m.group()) if m else 99)


def short_name(name: str) -> str:
    return "KG" if name.lower().startswith("kinder") else name


def load_portal(args) -> dict:
    if args.refresh or not PORTAL_CACHE.exists():
        import fetch
        print("Reading the portal...")
        grades = fetch.fetch_portal(args.op_item, HANDBOOK_DIR, headed=args.headed, debug_dir=DATA_DIR)
        data = {"fetched": datetime.now().isoformat(timespec="seconds"), "grades": grades}
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        PORTAL_CACHE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return data
    return json.loads(PORTAL_CACHE.read_text(encoding="utf-8"))


def class_dates() -> dict[int, dict]:
    """week -> {"date": "Jan 3", "iso": "2027-01-03", "online": bool, "test": bool} from the school calendar."""
    try:
        classes = school_calendar.parse_calendar(school_calendar.fetch_calendar_pdf(CALENDAR_DIR))
    except Exception as e:  # the page still builds, just without dates
        print(f"Warning: no class dates ({e}).", file=sys.stderr)
        return {}
    print(f"Calendar: {len(classes)} classes, {classes[0]['date']:%b %d %Y} to {classes[-1]['date']:%b %d %Y}")
    print(f"  online: {', '.join(str(c['week']) for c in classes if c['kind'] == 'online') or 'none'}; "
          f"test days: {', '.join(str(c['week']) for c in classes if c['test']) or 'none'}")
    return {c["week"]: {"date": f"{c['date']:%b} {c['date'].day}", "iso": c["date"].isoformat(),
                        "online": c["kind"] == "online", "test": c["test"]}
            for c in classes}


def build_grade(name: str, handbook: Path, videos: list[dict], dates: dict[int, dict]) -> dict:
    import schedule

    weeks, used, missing = [], {}, []
    texts = hb.week_texts(handbook)
    # The grade's own tests (Grade 2 and up) and final exam (every grade), not the calendar's school-wide test days
    labels = {t["week"]: f"Test {n}" for n, t in schedule.monthly_tests(texts, dates).items()}
    if fe := schedule.final_exam(texts, dates):
        labels[fe["week"]] = "Final exam"
    for week, text in sorted(texts.items()):
        if dates and week > max(dates) and not hb.video_refs(text):
            continue   # a handbook week after the last class, with no video: there's no class for it
        rows = []
        for r in hb.video_refs(text):
            v = hb.match_video(r, videos)
            if v:
                used.setdefault(v["title"], []).append(week)
            else:
                missing.append((week, r["ref"]))
            rows.append({"ref": r["ref"],
                         "video": {"title": v["title"], "url": hb.vimeo_link(v["url"])} if v else None})
        weeks.append({"week": week, **dates.get(week, {}), "test": labels.get(week), "refs": rows})

    def key(v):
        t = hb.parse_title(v["title"]) or {"theme": v["title"], "session": 0, "segment": 0}
        return (t["theme"].lower(), t["session"], t["segment"])

    all_videos = [{"title": v["title"], "url": hb.vimeo_link(v["url"]), "weeks": used.get(v["title"], [])}
                  for v in sorted(videos, key=key)]
    n_refs = sum(len(w["refs"]) for w in weeks)
    print(f"{name}: {len(weeks)} weeks, {n_refs} handbook references, "
          f"{n_refs - len(missing)} matched, {len(used)} of {len(videos)} videos used")
    for week, ref in missing:
        print(f"  NOT FOUND  week {week}: {ref}")
    return {"name": name, "short": short_name(name), "weeks": weeks, "videos": all_videos}


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Build the handbook week -> video page.")
    ap.add_argument("--refresh", action="store_true", help="Read the portal again instead of the cache")
    ap.add_argument("--op-item", help="1Password item for the portal login (if there is more than one)")
    ap.add_argument("--headed", action="store_true", help="Show the browser while reading the portal")
    ap.add_argument("--handbook", action="append", default=[], metavar="GRADE=PATH",
                    help='Use this handbook PDF for a grade, e.g. --handbook "Grade 2=C:/x.pdf"')
    ap.add_argument("-o", "--out", default=str(DEFAULT_OUT), help=f"Output page (default {DEFAULT_OUT})")
    args = ap.parse_args()

    data = load_portal(args)
    overrides = dict(h.split("=", 1) for h in args.handbook)

    dates = class_dates()
    grades = []
    for name in sorted(data["grades"], key=grade_order):
        g = data["grades"][name]
        path = Path(overrides[name]) if name in overrides else (
            HANDBOOK_DIR / g["handbook"] if g.get("handbook") else None)
        if not g.get("videos"):
            print(f"{name}: no videos, skipped")
            continue
        if not path or not path.exists():
            print(f"{name}: no handbook ({path}), skipped. Use --handbook \"{name}=PATH\".")
            continue
        grades.append(build_grade(name, path, g["videos"], dates))
    if not grades:
        sys.exit("Nothing to build.")

    page = TEMPLATE.read_text(encoding="utf-8")
    payload = json.dumps(grades, ensure_ascii=False).replace("</", "<\\/")
    updated = datetime.now().strftime("%d %b %Y")
    page = page.replace("__DATA__", payload).replace("__UPDATED__", html.escape(updated))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
