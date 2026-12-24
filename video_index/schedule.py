"""When each grade's tests are, from its handbook and the school calendar (used by both pages).

- Monthly tests (Grade 2 and up): the handbook names them "Test-N"; Test N is on week 4N, the
  calendar's test day (or the first test day after the handbook's last mention of it).
- The final exam (every grade): named in the handbook's last weeks, on the calendar's last class.
"""

import re

TEST_RE = re.compile(r"(?i)\btest\s*-?\s*(\d)\b")
FINAL_RE = re.compile(r"(?i)final\s*(test|exam)|final model paper|இறுதித்\s*\S?\s*\S*தர்வு|இறுதித்\S*தர்வு")


def monthly_tests(texts: dict[int, str], dates: dict) -> dict[int, dict]:
    """{n: {"week", "mentions"}} for each monthly test the handbook names."""
    mentions: dict[int, set[int]] = {}
    for week, text in texts.items():
        for m in TEST_RE.finditer(text):
            mentions.setdefault(int(m.group(1)), set()).add(week)
    test_days = sorted(w for w, d in dates.items() if d.get("test"))
    out = {}
    for n, ws in sorted(mentions.items()):
        if 4 * n in test_days or not test_days:
            week = 4 * n
        else:
            week = next((w for w in test_days if w >= max(ws)), 4 * n)
        out[n] = {"week": week, "mentions": ws}
    return out


def final_exam(texts: dict[int, str], dates: dict) -> dict | None:
    """{"week", "mentions"} for the final exam: only the handbook's last weeks count (earlier ones can
    say what "the final test paper" will ask). It's on the last class, even when the handbook has a
    week more than the calendar."""
    if not texts:
        return None
    ws = sorted(w for w, x in texts.items() if w > max(texts) - 4 and FINAL_RE.search(x))
    if not ws:
        return None
    return {"week": min(max(ws), max(dates) if dates else max(ws)), "mentions": set(ws)}
