"""Claude reads the handbook and the textbooks for the class-prep site.

- read_week: one week of the handbook (its PDF pages) -> summary, classwork and homework lists,
  and the textbook lessons, pages and exercises the week refers to.
- index_textbook: every page picture of a textbook -> printed page number, lessons, exercises
  and title, so a lesson or printed page can be found in the book.

The handbook's Tamil text extracts with letters swapped, so Claude reads the pages visually.
Answers are cached in data/claude_cache.json by their inputs, so a rebuild never pays twice.
USAGE adds up the tokens and the estimated cost of the requests actually sent.

Credentials: ANTHROPIC_API_KEY if set, otherwise the `ant auth login` sign-in.
"""
import base64
import hashlib
import io
import json
from pathlib import Path

MODEL = "claude-opus-5-6"
PRICE_IN, PRICE_OUT = 4.00, 20.00   # US$ per million tokens (Claude Opus 5.6)
USAGE = {"calls": 0, "cached": 0, "input": 0, "output": 0}


def usage_line() -> str:
    cost = (USAGE["input"] * PRICE_IN + USAGE["output"] * PRICE_OUT) / 1e6
    return (f"Claude: {USAGE['calls']} requests sent ({USAGE['cached']} answered from the cache), "
            f"{USAGE['input']:,} input + {USAGE['output']:,} output tokens, about ${cost:.2f}")


WEEK_SYSTEM = """You read one week of a Tamil-school student handbook (California Tamil Academy \
curriculum, used at Seattle Tamizh Academy) and list what it asks for, so a teacher can prepare \
without reading the PDF.

The pages contain this week's classwork (வகுப்புப்பாடம்: what is taught in class) and homework \
(வீட்டுப்பாடம்: what students do at home before the next class). Pages from other weeks may \
appear at the edges: use only the week you are told.

Write:
- summary: one or two plain English sentences on what this class covers.
- classwork: every classwork item, in handbook order.
- homework: every homework item, in handbook order.
- textbook: what this week (classwork and homework) uses in the grade's textbook, named in the \
request: lesson numbers (பாடம் / Lesson), printed page numbers (பக்கம் / Pg / Page), and exercise \
numbers (பயிற்சி) only when the exercises are in that textbook. Leave out pages of the \
handwriting book (கையெழுத்துப் புத்தகம்), a separate exercise book, the reading list and the \
handbook itself. part: the textbook part (1 or 2) when the handbook names one, else 0.

For each item give a short English title (at most 8 words), details in one or two concrete \
sentences, and tamil: the key Tamil letters, words or titles the item is about, copied exactly \
in Tamil script, or "" if none. Keep the numbers the handbook gives: lesson numbers (பாடம்), \
exercise numbers (பயிற்சி), dictation lists, and page numbers, saying which book they belong to \
(textbook, handwriting book, exercise book, reading list). Mention a conversation video only as \
"Watch the conversation video" with its theme, session and segment. Do not add advice or items \
the handbook does not contain."""

ITEM = {
    "type": "object",
    "properties": {"title": {"type": "string"}, "details": {"type": "string"}, "tamil": {"type": "string"}},
    "required": ["title", "details", "tamil"],
    "additionalProperties": False,
}
INTS = {"type": "array", "items": {"type": "integer"}}
WEEK_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "classwork": {"type": "array", "items": ITEM},
        "homework": {"type": "array", "items": ITEM},
        "textbook": {
            "type": "object",
            "properties": {"lessons": INTS, "pages": INTS, "exercises": INTS, "part": {"type": "integer"}},
            "required": ["lessons", "pages", "exercises", "part"],
            "additionalProperties": False,
        },
    },
    "required": ["summary", "classwork", "homework", "textbook"],
    "additionalProperties": False,
}

INDEX_SYSTEM = """You index the pages of a Tamil school textbook (California Tamil Academy). For \
each page picture you are given its file page number. Read the page and report:
- printed_page: the page number printed on the page, or 0 if none is visible;
- lessons: the lesson numbers (பாடம் N) that start or continue on this page;
- exercises: the exercise numbers (பயிற்சி N) on this page;
- pesuvom: the பேசுவோம் (conversation) numbers on this page;
- title: the lesson or section title on the page, in Tamil, with a short English gloss in brackets.
A lesson that continues from the previous page without a heading still belongs to that page: \
carry the lesson number over."""

INDEX_SCHEMA = {
    "type": "object",
    "properties": {"pages": {"type": "array", "items": {
        "type": "object",
        "properties": {"page": {"type": "integer"}, "printed_page": {"type": "integer"}, "lessons": INTS,
                       "exercises": INTS, "pesuvom": INTS, "title": {"type": "string"}},
        "required": ["page", "printed_page", "lessons", "exercises", "pesuvom", "title"],
        "additionalProperties": False,
    }}},
    "required": ["pages"],
    "additionalProperties": False,
}


def _load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def ask_claude(cache_file: Path, system: str, content: list, schema: dict, effort: str = "medium",
               key: str | None = None, refresh: bool = False) -> dict:
    """One structured-output request, cached by its inputs (or by `key` standing in for the
    content, when the content bytes are not stable). Returns the JSON or {"error": ...}.
    With `refresh`, Claude is asked again and the new answer replaces the saved one."""
    import anthropic

    digest = hashlib.sha256(json.dumps([MODEL, system, key or content, schema, effort],
                                       sort_keys=True).encode()).hexdigest()
    cache = _load(cache_file)
    if digest in cache and not refresh:
        USAGE["cached"] += 1
        return cache[digest]
    try:
        client = anthropic.Anthropic()
        # Server-side fallbacks: if the model declines, the API re-runs the request on a
        # fallback model inside the same call.
        with client.beta.messages.stream(
            model=MODEL,
            max_tokens=32000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            system=system,
            messages=[{"role": "user", "content": content}],
        ) as stream:
            response = stream.get_final_message()
        USAGE["calls"] += 1
        USAGE["input"] += response.usage.input_tokens
        USAGE["output"] += response.usage.output_tokens
        if response.stop_reason != "end_turn":  # e.g. max_tokens, refusal, schema_enforcement_failed
            return {"error": f"Claude did not finish ({response.stop_reason})"}
        result = json.loads(next(b.text for b in reversed(response.content) if b.type == "text"))
    except anthropic.AuthenticationError:
        return {"error": "the Claude sign-in has expired: run ant auth login"}
    except anthropic.APIConnectionError:
        return {"error": "could not reach the Claude API"}
    except anthropic.APIStatusError as e:
        return {"error": f"Claude API error {e.status_code}: {e.message}"}
    except TypeError as e:  # the SDK found no credentials at all
        return {"error": f"no Anthropic credentials ({e})"}
    except (StopIteration, json.JSONDecodeError):
        return {"error": "Claude's answer could not be read"}
    cache = _load(cache_file)  # re-read: another run may have added answers meanwhile
    cache[digest] = result
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def read_week(cache_file: Path, grade: str, week: int, pdf_bytes: bytes, key: str, books: str,
              refresh: bool = False) -> dict:
    """`key` identifies the pages (handbook file hash + page numbers) for the cache;
    `books` names the grade's textbook, e.g. "Grade 3 - Exercise & TextBook (parts 1 and 2)"."""
    content = [
        {"type": "document", "title": f"{grade} handbook, week {week}",
         "source": {"type": "base64", "media_type": "application/pdf",
                    "data": base64.b64encode(pdf_bytes).decode()}},
        {"type": "text", "text": f"Grade: {grade}. Textbook: {books}. List week {week} (வாரம் {week}) only."},
    ]
    return ask_claude(cache_file, WEEK_SYSTEM, content, WEEK_SCHEMA, key=f"{key}|{grade}|{week}|{books}",
                       refresh=refresh)


def _small_jpeg(path: Path, width: int = 800) -> bytes:
    from PIL import Image

    img = Image.open(path).convert("RGB")
    if img.width > width:
        img = img.resize((width, round(img.height * width / img.width)))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70, optimize=True)
    return buf.getvalue()


def index_textbook(cache_file: Path, title: str, images: list[Path], batch: int = 22) -> list[dict] | dict:
    """Index every page (images in file-page order). Returns the pages or {"error": ...}."""
    pages = []
    for start in range(0, len(images), batch):
        content, names = [], []
        for n, path in enumerate(images[start:start + batch], start + 1):
            content.append({"type": "text", "text": f"File page {n}:"})
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                         "data": base64.b64encode(_small_jpeg(path)).decode()}})
            names.append(f"{n}:{path.stat().st_size}")
        content.append({"type": "text", "text": f"Index these pages of '{title}'."})
        print(f"    pages {start + 1}-{start + len(names)}...")
        res = ask_claude(cache_file, INDEX_SYSTEM, content, INDEX_SCHEMA, key=f"index|{title}|{names}")
        if "error" in res:
            return res
        pages += res["pages"]
    return sorted(pages, key=lambda p: p["page"])
