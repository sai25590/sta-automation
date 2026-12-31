# sta-automation
Automation that is helpful for Seattle Tamil Academy teachers, parents and students

## Handbook videos by week (`video_index/`)

The student handbook names each week's conversation video like
`Video: Theme-Animals Session-3 Segment-1`, but the portal calls it
`Grade2-Animals-Session 3-Vanakkam (Segment 1)`. This builds one page,
[`docs/videos/index.html`](docs/videos/index.html), that shows the correct Vimeo link for every
handbook reference, by grade and week, with each week's class date. The page is searchable by
week number, month, theme or video title.

GitHub Pages publishes the `docs/` folder: the class prep site is the main page, and this video page is at `/videos/`.

### Rebuild

```bash
uv run video_index/build.py                                   # rebuild from the cached portal data
uv run video_index/build.py --refresh --op-item "ITEM NAME"   # read the portal again
git add docs/videos && git commit -m "Update video page" && git push
```

Use `--refresh` at the start of a school year or when new videos are added.

| Option | Description |
|--------|-------------|
| `--refresh` | Log in to catamilacademy.org and download the handbooks and video lists again |
| `--op-item NAME` | The 1Password login to use (needed when there is more than one catamilacademy.org login) |
| `--headed` | Show the browser while it reads the portal |
| `--handbook "GRADE=PATH"` | Use a handbook PDF from disk for a grade, e.g. `--handbook "Grade 2=C:/Downloads/x.pdf"` |
| `-o PATH` | Write the page somewhere else |

The build prints, for each grade, how many references matched. It lists any it couldn't match;
those show as "Not found in portal" on the page.

### Where the data comes from

One portal login provides both views:

- **Teacher:** Resources > *Conversation Videos by AKT for Teachers* (the teacher's grade) and
  Resources > *Student Resources for Teacher* > Syllabus (that grade's handbook).
- **Parent:** Parent Access > Child Information, with each child's handbook and AKT videos (KG to Grade 2 only).

Class dates come from the calendar PDF on <https://www.seattletamilacademy.org/calendar>; class days
are numbered in order as handbook weeks.

The handbooks and raw lists are cached in `data/`, which is not committed. Only the generated page is published.

### Needs

[uv](https://docs.astral.sh/uv/), Microsoft Edge, and the 1Password CLI (`op`) with the app unlocked. These are needed only for `--refresh`.

## Class prep site (the main page, `docs/`)

One screen per week for each grade (KG, Grade 2, Grade 3), so teachers don't have to dig through the
handbook PDF.

Quick tutorial (1 min 29 s, narrated and captioned): https://sai25590.github.io/sta-automation/demo/class-prep-tutorial.mp4
(the file is `docs/demo/class-prep-tutorial.mp4`, made by the scripts in `tutorial_video/`).

Demo video (4 min 44 s, with narration): https://sai25590.github.io/sta-automation/demo/class-prep-demo.mp4
(the file is `docs/demo/class-prep-demo.mp4`).

What each week shows:

- **Teach**: the week's classwork as a checklist.
- **Check**: last week's homework, which is due today.
- **Assign**: this week's homework, with a *Copy message* button for parents. In Grade 3 the teacher can choose one of the
  handbook's 30 sample conversation topics, which is added to the message (saved on that device only).
- **Videos**, **textbook pages** (from the school's online textbook) and the **original handbook pages**.
- **Monthly tests** (Grade 2 and up) and the **final exam** (every grade): from two weeks before each test, its model question paper or project brief, to view, download or print. Test N is on week 4×N, and the final exam on the last class (week 31; the handbook's week 32, which has no class, is left out). The class after a test is its only make-up day (with a different paper), and the site says so.

You can step between weeks (arrow keys, ‹ › buttons or swiping), and search with `/` for a week, month,
lesson, textbook page or any word.

The handbook pages and Claude's lists are encrypted with a shared teacher passcode (AES-GCM, key from
PBKDF2). The files on GitHub can't be read without it. Textbook images load from the school's own server.

### Rebuild

```bash
STA_PASSCODE="the passcode" uv run video_index/prep_build.py --ai-weeks all
git add docs && git commit -m "Update prep site" && git push
```

- It reuses the handbooks and video lists cached by `video_index/build.py --refresh`.
- `--grade "Grade 2"` builds one grade only. `--ai-weeks 11-15` asks Claude about those weeks only.
- Claude (Opus 5.6) writes the summary and the classwork and homework lists, and indexes each textbook
  the first time. Answers are cached in `data/claude_cache.json`, so a rebuild with the same handbooks
  costs nothing. A new school year costs about $10–15.
- To redo one week whose lists look wrong, use `--redo`. It asks Claude again for that week only and
  keeps every other week's saved answer, about $0.05–0.10 a week:
  `STA_PASSCODE="the passcode" uv run video_index/prep_build.py --grade "Grade 2" --redo 13`
  (`--redo 12-14` for several weeks).
- The conversation topics are in `data/conversation_topics.json` (typed from the handbook, pages 127–129 for Grade 3).
  It isn't in git because the repo is public; without it the build leaves the topic picker out.
- The salt is kept between builds, so a device that remembers the passcode keeps working. Changing
  the passcode means every teacher types the new one.
- Model question papers come from `--refresh` (teacher view: Student Resources > Model Question Paper; parent view: Curriculum Resources). They are samples, so they are published unencrypted in `docs/papers/`.
- `docs/prep/` only redirects old links to the main page.
- Textbooks are listed in `video_index/textbooks.json` (found under Parent Access > Child Information > Textbook).

Claude API sign-in: `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`
