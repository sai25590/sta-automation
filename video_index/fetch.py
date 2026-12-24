"""Read the handbooks and "Conversation Videos by AKT" lists from the CTA portal
(https://www.catamilacademy.org/cta/login.aspx).

One login sees two views:
- Teacher: Resources > Conversation Videos by AKT for Teachers (the teacher's own grade)
  and Resources > Student Resources for Teacher (that grade's handbook).
- Parent: Parent Access > Child Information, one tab per child, with Curriculum Resources
  (the handbook) and, for KG to Grade 2, the AKT video list.

Each grade found is saved as {"handbook": file name, "videos": [{title, url}]}.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

PORTAL_LOGIN = "https://www.catamilacademy.org/cta/login.aspx"


# ---------------------------------------------------------------- 1Password

def op_cli() -> str:
    op = shutil.which("op")
    if not op:  # PATH not refreshed yet: try winget's location
        winget = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
        op = next((str(p) for p in winget.glob("AgileBits.1Password.CLI_*/op.exe")), None)
    if not op:
        sys.exit("The 1Password CLI ('op') was not found: winget install AgileBits.1Password.CLI")
    return op


def run_op(*args: str) -> str:
    r = subprocess.run([op_cli(), *args], capture_output=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        sys.exit(f"1Password CLI error: {r.stderr.strip()}\nIs the 1Password app unlocked?")
    return r.stdout


def credentials(op_item: str | None) -> tuple[str, str]:
    """The portal login: `op_item` (a 1Password item name or id), or the only Login item
    whose website is catamilacademy.org."""
    if not op_item:
        items = json.loads(run_op("item", "list", "--categories", "Login", "--format", "json"))
        found = [it for it in items
                 if any("catamilacademy" in (u.get("href") or "") for u in it.get("urls", []))]
        if len(found) != 1:
            names = ", ".join(f"'{it['title']}'" for it in found)
            sys.exit(f"Found {len(found)} 1Password logins for catamilacademy.org ({names}). "
                     "Pass the teacher login with --op-item NAME.")
        op_item = found[0]["id"]
    fields = json.loads(run_op("item", "get", op_item, "--reveal", "--format", "json")).get("fields", [])
    by = {(f.get("purpose") or f.get("label") or "").upper(): f.get("value") for f in fields}
    if not by.get("USERNAME") or not by.get("PASSWORD"):
        sys.exit(f"The 1Password item '{op_item}' needs a username and a password.")
    return by["USERNAME"], by["PASSWORD"]


# ---------------------------------------------------------------- portal

def _videos(frame) -> list[dict]:
    return frame.eval_on_selector_all(
        "a[id$=_ankVideo]", "els => els.map(e => ({title: e.textContent.trim(), url: e.href}))")


def fetch_portal(op_item: str | None, handbook_dir: Path, headed: bool = False,
                 debug_dir: Path | None = None) -> dict[str, dict]:
    from playwright.sync_api import sync_playwright

    user, password = credentials(op_item)
    handbook_dir.mkdir(parents=True, exist_ok=True)
    grades: dict[str, dict] = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=not headed)
        ctx = browser.new_context(viewport={"width": 1600, "height": 1000}, accept_downloads=True)
        page = ctx.new_page()
        page.set_default_timeout(45_000)

        def frame():
            page.wait_for_function("() => !!window.frames['contentFrame']")
            f = page.frame(name="contentFrame")
            f.wait_for_load_state("networkidle")
            return f

        def postback(selector: str, url_part: str):
            f = frame()
            with page.expect_response(lambda r: url_part in r.url and r.request.method == "POST"):
                f.click(selector)
            page.wait_for_timeout(500)
            return frame()

        def menu(top: str, item: str):
            page.get_by_text(top, exact=True).first.hover()
            page.get_by_text(item, exact=True).click()
            page.wait_for_timeout(1000)

        papers_dir = handbook_dir.parent / "papers"
        papers_dir.mkdir(parents=True, exist_ok=True)
        PAPER = re.compile(r"(Test\s*-?\s*\d+|Final).*Model|Model.*(Test\s*-?\s*\d+|Final)", re.I)

        def download(link, label: str, folder: Path | None = None) -> str:
            fname = link.inner_text().strip()
            target = (folder or handbook_dir) / fname
            if not target.exists():
                print(f"  Downloading {fname}...")
                with page.expect_download(timeout=120_000) as dl:
                    link.click()
                dl.value.save_as(target)
            return fname

        try:
            page.goto(PORTAL_LOGIN)
            page.fill("#Txt_Mail_Id", user)
            page.fill("#Txt_Password", password)
            page.click("#Btn_Login")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(1500)
            if "login.aspx" in page.url.lower():
                raise RuntimeError("Portal login failed: check the 1Password item (--op-item).")

            # ---- teacher view
            if page.get_by_text("Conversation Videos by AKT for Teachers", exact=True).count():
                menu("Resources", "Conversation Videos by AKT for Teachers")
                f = frame()
                options = [o for o in f.eval_on_selector_all(
                    "#ddlGrade option", "os => os.map(o => ({value: o.value, label: o.textContent.trim()}))")
                    if o["value"] != "0"]
                for o in options:
                    f = frame()
                    f.select_option("#ddlGrade", o["value"])
                    f = postback("#btnBook", "AKTVideos")
                    vids = _videos(f)
                    grades.setdefault(o["label"], {"handbook": None, "videos": []})["videos"] = vids
                    print(f"  Teacher: {o['label']}: {len(vids)} videos")

                menu("Resources", "Student Resources for Teacher")
                f = frame()
                f.wait_for_selector("[id$=_ddlOther]")
                rows = f.locator("tr:has([id$=_ddlOther])")
                for i in range(rows.count()):
                    row = frame().locator("tr:has([id$=_ddlOther])").nth(i)
                    grade = next((c.strip() for c in row.locator("td").all_inner_texts()
                                  if re.match(r"^(Grade|Kinder|Pre)", c.strip(), re.I)), None)
                    if not grade:
                        continue
                    row.locator("[id$=_ddlOther]").select_option("Syllabus")
                    with page.expect_response(lambda r: "TeacherStudentResources" in r.url
                                              and r.request.method == "POST"):
                        row.locator("[id$=_vi]").click()
                    page.wait_for_timeout(500)
                    link = frame().locator("a[id$=_lnkName]", has_text=re.compile("handbook", re.I)).first
                    if link.count():
                        grades.setdefault(grade, {"handbook": None, "videos": []})["handbook"] = \
                            download(link, grade)
                        print(f"  Teacher: {grade}: handbook {grades[grade]['handbook']}")
                    # the same row's "Model Question Paper" files: sample test papers
                    row = frame().locator("tr:has([id$=_ddlOther])").nth(i)
                    opt = next(o.strip() for o in row.locator("[id$=_ddlOther] option").all_inner_texts()
                               if "model" in o.lower())
                    row.locator("[id$=_ddlOther]").select_option(label=opt)
                    with page.expect_response(lambda r: "TeacherStudentResources" in r.url
                                              and r.request.method == "POST"):
                        row.locator("[id$=_vi]").click()
                    page.wait_for_timeout(500)
                    links = frame().locator("a[id$=_lnkName]", has_text=PAPER)
                    papers = [download(links.nth(j), grade, papers_dir) for j in range(links.count())]
                    grades.setdefault(grade, {"handbook": None, "videos": []})["papers"] = papers
                    print(f"  Teacher: {grade}: {len(papers)} model question papers")
                    break  # the page shows one grade's files at a time; a teacher has one grade

            # ---- parent view
            page.goto(page.url)  # back to the home page with a fresh menu
            menu("Parent Access", "Child Information")
            f = frame()
            f.wait_for_selector(".rtsTxt")
            names = [t.strip() for t in f.locator(".rtsTxt").all_inner_texts()]
            for i, name in enumerate(names):
                if i:
                    f = postback(f".rtsLI:nth-child({i + 1}) .rtsLink", "ChildInformation")
                f.wait_for_selector("#lnkCurrResources")
                grade = f.evaluate("""(name) => {
                    const td = [...document.querySelectorAll('td')].find(t => t.textContent.trim() === name);
                    const row = td && td.parentElement;
                    return row ? ([...row.cells].map(c => c.textContent.trim())
                                  .find(t => /^(Grade|Kinder|Pre)/i.test(t)) || '') : '';
                }""", name)
                has_videos = bool(f.locator("#lnkAKTVideos").count())
                g = grades.setdefault(grade, {"handbook": None, "videos": []})
                f = postback("#lnkCurrResources", "ChildInformation")
                link = f.locator("a[id^=DG_Syllabus]", has_text=re.compile("handbook", re.I)).first
                if link.count() and not g["handbook"]:
                    g["handbook"] = download(link, grade)
                if not g.get("papers"):
                    links = f.locator("a", has_text=PAPER)
                    g["papers"] = [download(links.nth(j), grade, papers_dir) for j in range(links.count())]
                    print(f"  Parent: {name} ({grade}): {len(g['papers'])} model question papers")
                if not has_videos:  # Grade 3 and up: handbook only
                    print(f"  Parent: {name} ({grade}): handbook {g['handbook']}, no AKT videos")
                    continue
                f = postback("#lnkAKTVideos", "ChildInformation")
                f.wait_for_selector("a[id$=_ankVideo]")
                if not g["videos"]:
                    g["videos"] = _videos(f)
                print(f"  Parent: {name} ({grade}): handbook {g['handbook']}, {len(g['videos'])} videos")
        except Exception:
            if debug_dir:
                debug_dir.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(debug_dir / "debug_portal.png"), full_page=True)
                print(f"Saved debug_portal.png to {debug_dir}", file=sys.stderr)
            raise
        finally:
            browser.close()
    return grades
