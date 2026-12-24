"""The Seattle Tamil Academy school calendar (https://www.seattletamilacademy.org/calendar):
the date of every class, numbered as handbook weeks."""
import re
import sys
from datetime import date
from pathlib import Path

CALENDAR_PAGE = "https://www.seattletamilacademy.org/calendar"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]
SCHOOL_KINDS = ("in-person", "online")


def fetch_calendar_pdf(calendar_dir: Path) -> Path:
    """Download the calendar PDF linked from the calendar page (cached by file name, so a
    revised calendar, which gets a new link, is picked up). Falls back to the last copy."""
    import requests

    calendar_dir.mkdir(parents=True, exist_ok=True)
    try:
        page = requests.get(CALENDAR_PAGE, timeout=30).text
        links = sorted(set(re.findall(r"https://[^\"'\s\\]+/_files/ugd/[^\"'\s\\]+\.pdf", page)))
        if not links:
            raise RuntimeError("no calendar PDF link on the page")
        path = calendar_dir / links[0].rsplit("/", 1)[1]
        if not path.exists():
            resp = requests.get(links[0], timeout=60)
            resp.raise_for_status()
            path.write_bytes(resp.content)
        return path
    except Exception as e:  # offline or the page changed: use the newest cached calendar
        cached = sorted(calendar_dir.glob("*.pdf"), key=lambda p: p.stat().st_mtime)
        if not cached:
            sys.exit(f"Could not download the school calendar ({e}).")
        print(f"Could not download the calendar ({e}); using the saved copy.", file=sys.stderr)
        return cached[-1]


def _color(o, attr: str) -> tuple:
    c = o.get(attr)
    if c is None:
        return ()
    return tuple(round(float(x), 3) for x in (c if isinstance(c, (list, tuple)) else [c]))


def parse_calendar(pdf_path: Path) -> list[dict]:
    """Return every class day as {date, kind, test, week}, read from the calendar's shapes.

    The calendar is drawn as coloured boxes behind the day numbers, explained by a legend
    ("In-Person School", "Online School", "Holiday", ... each next to a swatch with an "a"
    in it); test days are circled. Colours are taken from the legend, not hard-coded."""
    import pdfplumber

    with pdfplumber.open(pdf_path) as pdf:
        page = pdf.pages[0]
        words = page.extract_words()
        text = page.extract_text() or ""
        rects, curves = page.rects, page.curves

    def words_in(o):
        return [w for w in words
                if o["x0"] - 1 <= (w["x0"] + w["x1"]) / 2 <= o["x1"] + 1
                and o["top"] - 1 <= (w["top"] + w["bottom"]) / 2 <= o["bottom"] + 1]

    # Legend: a swatch is a filled box (or the test-day circle) holding just "a".
    # Circles first: the test-day swatch is a circle drawn over a coloured box.
    legend = {}  # kind -> (shape type, colour key)
    swatch_ids = set()
    for typ, shapes in (("curve", curves), ("rect", rects)):
        for o in shapes:
            inside = [w["text"] for w in words_in(o)]
            if inside != ["a"]:
                continue
            mid = (o["top"] + o["bottom"]) / 2
            label = " ".join(w["text"] for w in sorted(words, key=lambda w: w["x0"])
                             if w["x0"] > o["x1"] and w["x0"] < o["x1"] + 200
                             and abs((w["top"] + w["bottom"]) / 2 - mid) < 4).lower()
            kind = ("test" if "test" in label else "online" if "online" in label
                    else "in-person" if "person" in label else "nsd-holiday" if "nsd" in label
                    else "holiday" if "holiday" in label else None)
            if kind:
                swatch_ids.add(id(o))
                if kind not in legend:
                    key = _color(o, "non_stroking_color") if typ == "rect" else _color(o, "stroking_color")
                    legend[kind] = (typ, key)
    missing = [k for k in ("in-person", "online", "test") if k not in legend]
    if missing:
        raise RuntimeError(f"Calendar legend not understood (missing {missing}).")
    legend_x = min(w["x0"] for w in words if w["text"] == "a")

    # Month headers: the 12 month names left of the legend, in a 3-column grid.
    headers = [w for w in words if w["text"] in MONTHS and w["x1"] < legend_x]
    if len(headers) != 12:
        raise RuntimeError(f"Expected 12 month headers in the calendar, found {len(headers)}.")
    centers = sorted({round((w["x0"] + w["x1"]) / 2) for w in headers})
    columns = []  # cluster the header centres into columns
    for c in centers:
        if columns and c - columns[-1][-1] < 40:
            columns[-1].append(c)
        else:
            columns.append([c])
    col_x = [sum(c) / len(c) for c in columns]

    m = re.search(r"(\d{4})\s*-\s*(\d{4})\s+Calendar", text)
    if not m:
        raise RuntimeError("Could not find the school year in the calendar title.")
    first_year, second_year = int(m.group(1)), int(m.group(2))

    def month_of(o) -> int:
        cx, cy = (o["x0"] + o["x1"]) / 2, (o["top"] + o["bottom"]) / 2
        col = min(range(len(col_x)), key=lambda i: abs(col_x[i] - cx))
        above = [h for h in headers if h["top"] < cy
                 and min(range(len(col_x)), key=lambda i: abs(col_x[i] - (h["x0"] + h["x1"]) / 2)) == col]
        if not above:
            raise RuntimeError("A coloured day is outside every month.")
        return MONTHS.index(max(above, key=lambda h: h["top"])["text"]) + 1

    def days_in(o) -> list[date]:
        month = month_of(o)
        year = first_year if month >= 7 else second_year
        out = []
        for w in words_in(o):
            digits = re.sub(r"\D", "", w["text"])  # the PDF has a stray "20`"
            if digits:
                out.append(date(year, month, int(digits)))
        return out

    kinds, tests = {}, set()
    for o in rects:
        if id(o) in swatch_ids or not o.get("fill"):
            continue
        if o["x1"] - o["x0"] < 10 or o["bottom"] - o["top"] < 8 or o["x0"] >= legend_x - 1:
            continue
        key = _color(o, "non_stroking_color")
        kind = next((k for k, (t, c) in legend.items() if t == "rect" and c == key), None)
        if kind:
            for d in days_in(o):
                kinds[d] = kind
    test_key = legend["test"][1]
    for o in curves:
        if id(o) in swatch_ids or o["x0"] >= legend_x - 1:
            continue
        if _color(o, "stroking_color") == test_key:
            tests.update(days_in(o))

    classes = []
    for d in sorted(kinds):
        if kinds[d] in SCHOOL_KINDS:
            classes.append({"date": d, "kind": kinds[d], "test": d in tests, "week": len(classes) + 1})
    if not classes:
        raise RuntimeError("No class days found in the calendar.")

    # Cross-check against the printed "Online School Days" list ("Oct 25  Week 7").
    by_date = {c["date"]: c for c in classes}
    for mon, day, week in re.findall(r"\b([A-Z][a-z]{2})\s+(\d{1,2})\s+Week\s+(\d+)", text):
        month = next(i + 1 for i, n in enumerate(MONTHS) if n.startswith(mon))
        d = date(first_year if month >= 7 else second_year, month, int(day))
        c = by_date.get(d)
        if not c or c["week"] != int(week):
            print(f"Warning: the calendar lists {mon} {day} as week {week}, but counting class days "
                  f"gives {'week ' + str(c['week']) if c else 'no class'}. Check the calendar.",
                  file=sys.stderr)
    return classes

