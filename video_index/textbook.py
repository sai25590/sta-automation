"""Textbook references in a handbook week ("Lessons-16,17,18", "Pg 52 in Textbook") and the
textbook's page pictures, which the school serves publicly from its page-turning viewer."""
import re


def textbook_refs(text: str) -> tuple[list[int], list[int]]:
    """Lesson numbers and printed page numbers that a handbook week mentions."""
    lessons, pages = set(), set()
    for m in re.finditer(r"Lessons?\s*[-:]?\s*(\d+(?:\s*(?:,|&|and|-)\s*\d+)*)", text, re.I):
        lessons.update(int(n) for n in re.findall(r"\d+", m.group(1)))
    lines = text.splitlines()
    for i, line in enumerate(lines):
        # "Pg 52 in Textbook", "Lessons-36, 37 ... (Page-55, 56)"; not "pages 10,11,12 in the
        # handwriting book" or exercise book pages. "in Textbook" may wrap onto the next line.
        low = line.lower()
        near = low + " " + (lines[i + 1].lower() if i + 1 < len(lines) else "")
        if not ("textbook" in near or "lesson" in low) or "handwriting" in near or "exercise" in near:
            continue
        for m in re.finditer(r"\b(?:Pg|Page|Pages)\s*[-.:]?\s*(\d+(?:\s*(?:,|&|and|-)\s*\d+)*)", line, re.I):
            pages.update(int(n) for n in re.findall(r"\d+", m.group(1)))
    return sorted(lessons), sorted(pages)


def textbook_pages(index: list[dict], lessons: list[int], printed: list[int]) -> list[int]:
    """File page numbers (1-based) for those lessons and printed pages."""
    return sorted({p["page"] for p in index
                   if set(p["lessons"]) & set(lessons) or (p["printed_page"] and p["printed_page"] in printed)})


def page_image(base: str, page: int, thumb: bool = False) -> str:
    return f"{base}/files/{'thumb' if thumb else 'mobile'}/{page}.jpg"
