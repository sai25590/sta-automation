"""Reading the Seattle Tamil Academy student handbooks and matching their video references
to the portal's "Conversation Videos by AKT" list.

The handbook names a video like "Video: Theme-Animals Session-3 Segment-1"; the portal
calls it "Grade2-Animals-Session 3-Vanakkam (Segment 1)".
"""
import difflib
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

# The handbooks' Tamil text extracts with some letters swapped ("வாரம் 12" comes out as
# "வோைம் 12" or "வாைம் 12"), so "week" is matched as a short word starting with வ.
WEEK_WORD = r"வ\S{1,6}"


def page_lines(reader) -> list[list[str]]:
    return [[l.strip() for l in (pg.extract_text() or "").splitlines() if l.strip()] for pg in reader.pages]


def week_starts(lines: list[list[str]]) -> dict[int, tuple[int, int]]:
    """week -> (page index, line index) of its heading: "வாரம் N" followed (within two
    lines; week 1 has an "Introduction" line in between) by "வகுப்புப்பாடம்" (classwork)."""
    starts = {}
    for i, ls in enumerate(lines):
        for j in range(len(ls) - 1):
            m = re.fullmatch(WEEK_WORD + r"\s*(\d{1,2})", ls[j])
            if m and any(l.startswith("வகுப்புப்") for l in ls[j + 1:j + 3]):
                starts.setdefault(int(m.group(1)), (i, j))
    return starts


def week_texts(handbook: Path) -> dict[int, str]:
    """week -> the text of that week's section (from its heading to the next week's)."""
    from pypdf import PdfReader

    lines = page_lines(PdfReader(handbook))
    starts = week_starts(lines)
    ordered = sorted(starts.items(), key=lambda kv: kv[1])
    texts = {}
    for n, (week, (pg, ln)) in enumerate(ordered):
        if n + 1 < len(ordered):
            npg, nln = ordered[n + 1][1]
        else:
            npg, nln = min(pg + 3, len(lines) - 1), len(lines[min(pg + 3, len(lines) - 1)])
        chunk = []
        for p in range(pg, npg + 1):
            a = ln if p == pg else 0
            b = nln if p == npg else len(lines[p])
            chunk.extend(lines[p][a:b])
        texts[week] = "\n".join(chunk)
    return texts


def _tokens(s: str) -> set[str]:
    return set(re.findall(r"[a-z]+", s.lower().replace("&", " and ")))


def video_refs(text: str) -> list[dict]:
    """References in order, without repeats:
    "Video: Theme-Jing Session-4 Segment-1", "See the Video-Theme-1(Jing) Session-4 Segment-3"."""
    refs, seen = [], set()
    for m in re.finditer(r"Video\s*[:\-]?\s*Theme-?\s*(.+?)\s+Session-?\s*(\d+)\s+Segment-?\s*(\d+)", text):
        key = (m.group(1).strip(), int(m.group(2)), int(m.group(3)))
        if key not in seen:
            seen.add(key)
            refs.append({"ref": re.sub(r"\s+", " ", m.group(0).strip()),
                         "theme": key[0], "session": key[1], "segment": key[2]})
    return refs


TITLE_RE = re.compile(r"^[^-]+-(.+?)-Session\s*(\d+)\s*-.*\(Segment\s*(\d+)\)")


def parse_title(title: str) -> dict | None:
    """"Grade2-Fruits and Taste-Session 1-Vanakkam (Segment 1)" -> theme, session, segment."""
    m = TITLE_RE.match(title)
    return {"theme": m.group(1), "session": int(m.group(2)), "segment": int(m.group(3))} if m else None


def match_video(ref: dict, videos: list[dict]) -> dict | None:
    """Session and segment must match exactly; the theme is matched loosely, because the
    handbook writes it in several ways ("Days & Numbers", "Theme-7 (Vegetables)",
    "Colors, flowers, fruits" for the portal's "Colors")."""
    best, best_score = None, 0.0
    for v in videos:
        t = parse_title(v["title"])
        if not t or t["session"] != ref["session"] or t["segment"] != ref["segment"]:
            continue
        theme, want = _tokens(t["theme"]), _tokens(ref["theme"])
        overlap = len(theme & want) / len(theme) if theme else 0
        score = overlap + 0.1 * difflib.SequenceMatcher(None, t["theme"].lower(), ref["theme"].lower()).ratio()
        if overlap and score > best_score:
            best, best_score = v, score
    return best


def vimeo_link(player_url: str) -> str:
    """https://player.vimeo.com/video/596913372?...&h=5eba5aaa7c -> https://vimeo.com/596913372/5eba5aaa7c"""
    u = urlparse(player_url)
    if "vimeo.com" not in u.netloc:
        return player_url
    vid = u.path.rstrip("/").rsplit("/", 1)[-1]
    h = parse_qs(u.query).get("h", [""])[0]
    return f"https://vimeo.com/{vid}/{h}" if h else f"https://vimeo.com/{vid}"


def extra_pages(lines: list[list[str]], week: int, exclude: set[int]) -> list[int]:
    """Pages outside the weekly sections that belong to `week`: homework printouts
    ("வாரம் 15:"), video songs ("(வாரம் 4)") and the picture pages at the back
    ("வாரம்" / "12"). A contents page that lists many weeks is skipped."""
    found = []
    for i, ls in enumerate(lines):
        if i in exclude:
            continue
        printout = pics = False
        parens = set()
        for j, l in enumerate(ls):
            if (m := re.fullmatch(WEEK_WORD + r"\s*(\d{1,2})\s*:", l)) and int(m.group(1)) == week:
                printout = True
            for n in re.findall(r"\(" + WEEK_WORD + r"\s*(\d{1,2})\)", l):
                parens.add(int(n))
            if re.fullmatch(WEEK_WORD, l) and j + 1 < len(ls) and ls[j + 1] == str(week):
                pics = True
        if printout or pics or parens == {week}:
            found.append(i)
    return found


def all_week_pages(handbook: Path) -> dict[int, dict]:
    """week -> {"section": [0-based pages], "extras": [pages elsewhere for that week]}."""
    from pypdf import PdfReader

    lines = page_lines(PdfReader(handbook))
    starts = week_starts(lines)
    ordered = sorted(starts.values())
    out = {}
    for week, (first, _) in starts.items():
        later = sorted(v for v in starts.values() if v > starts[week])
        if later:
            nxt_page, nxt_line = later[0]
            last = nxt_page if nxt_line > 2 else nxt_page - 1  # next week starts lower on that page
        else:
            last = min(first + 3, len(lines) - 1)
        section = list(range(first, max(first, last) + 1))
        in_sections = set(range(ordered[0][0], ordered[-1][0] + 1)) | set(section)
        extras = [i for i in extra_pages(lines, week, in_sections) if i not in section]
        out[week] = {"section": section, "extras": extras}
    return out
