"""Claude reads a handbook week (its PDF pages) and returns clean classwork and homework lists.

The handbook's Tamil text extracts with letters swapped, so Claude gets the pages as a PDF and
reads them visually. Answers are cached in data/claude_cache.json by their inputs, so a rebuild
never pays twice.

Credentials: ANTHROPIC_API_KEY if set, otherwise the `ant auth login` sign-in.
"""
import base64
import hashlib
import json
from pathlib import Path

MODEL = "claude-opus-5-6"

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
WEEK_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "classwork": {"type": "array", "items": ITEM},
        "homework": {"type": "array", "items": ITEM},
    },
    "required": ["summary", "classwork", "homework"],
    "additionalProperties": False,
}


def _load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def ask_claude(cache_file: Path, system: str, content: list, schema: dict, effort: str = "medium",
               key: str | None = None) -> dict:
    """One structured-output request, cached by its inputs (or by `key` standing in for the
    content, when the content bytes are not stable). Returns the JSON or {"error": ...}."""
    import anthropic

    digest = hashlib.sha256(json.dumps([MODEL, system, key or content, schema, effort],
                                       sort_keys=True).encode()).hexdigest()
    cache = _load(cache_file)
    if digest in cache:
        return cache[digest]
    try:
        client = anthropic.Anthropic()
        # Server-side fallbacks: if the model declines, the API re-runs the request on a
        # fallback model inside the same call.
        with client.beta.messages.stream(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            system=system,
            messages=[{"role": "user", "content": content}],
        ) as stream:
            response = stream.get_final_message()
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


def read_week(cache_file: Path, grade: str, week: int, pdf_bytes: bytes, key: str) -> dict:
    """`key` identifies the pages (handbook file hash + page numbers) for the cache."""
    content = [
        {"type": "document", "title": f"{grade} handbook, week {week}",
         "source": {"type": "base64", "media_type": "application/pdf",
                    "data": base64.b64encode(pdf_bytes).decode()}},
        {"type": "text", "text": f"Grade: {grade}. List week {week} (வாரம் {week}) only."},
    ]
    return ask_claude(cache_file, WEEK_SYSTEM, content, WEEK_SCHEMA, key=f"{key}|{grade}|{week}")
