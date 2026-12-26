"""Exercise sheets to fill in by hand on a tablet or on paper.

A sheet asks from memory for things that were taught before. The answers stay
here, so they are never on the page.

    python tools/sheet.py make --values           make a PDF: {"title", "items": [{"kind", "ask", "show", "answer", "old"}]}
    python tools/sheet.py list                    all sheets, and what was missed
    python tools/sheet.py show [id]               a sheet with its answers, for correcting (default: the open one)
    python tools/sheet.py correct [id] --values   {"results": [{"item": 1, "read": "...", "result": "pass"}]}
    python tools/sheet.py drop [id]               the learner will not hand it in

The PDF is printed by Edge or Chrome on this computer. Without one of them the
page stays as an HTML file, which any browser can print. tutor/formats.md
describes the input.
"""

import argparse
import html
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

if __package__:
    from . import packs, session, store
else:
    import packs
    import session
    import store

KINDS = {   # what the learner does, and the space to write in
    "recall": "word",        # a meaning, and they write the word
    "gap": "word",           # a sentence with ___ in it
    "change": "line",        # a sentence to change in one way
    "dictation": "line",     # a sentence they hear on the practice page
    "own": "lines",          # their own sentence, with words they know well
}
ITEM_KEYS = ("kind", "ask", "show", "answer", "old", "point")
RESULTS = ("pass", "partial", "fail", "blank", "unclear")
FEWEST, MOST = 3, 8
GAP = re.compile(r"_{2,}")
PRINT_SECONDS = 45

STYLE = """
@page { size: A4; margin: 13mm 14mm; }
* { box-sizing: border-box; }
body { margin: 0; color: #1f2328; font: 12.5pt/1.45 "Segoe UI", "Noto Sans", "Noto Sans KR", "Malgun Gothic", "Apple SD Gothic Neo", sans-serif; }
header { display: flex; justify-content: space-between; align-items: baseline; border-bottom: 1.5pt solid #1f2328; padding-bottom: 2mm; }
h1 { font-size: 17pt; margin: 0; }
.how { color: #57606a; font-size: 10.5pt; margin: 2.5mm 0 5mm; }
ol { list-style: none; margin: 0; padding: 0; counter-reset: item; }
li { counter-increment: item; position: relative; padding-left: 9mm; margin-bottom: 6mm; break-inside: avoid; }
li::before { content: counter(item); position: absolute; left: 0; font-weight: 700; }
.show { font-size: 17pt; margin-top: 1mm; }
.gap { display: inline-block; width: 26mm; border-bottom: 1.2pt solid #1f2328; margin: 0 1mm; }
.boxes { display: flex; margin-top: 2.5mm; }
.boxes i { width: 14mm; height: 14mm; border: .8pt solid #8c959f; margin-right: -.8pt; }
.line { height: 13mm; border-bottom: .8pt solid #8c959f; }
.again { break-inside: avoid; border: .8pt dashed #8c959f; border-radius: 2mm; padding: 3mm 4mm 5mm; margin-top: 7mm; color: #57606a; font-size: 10.5pt; }
"""


# ------------------------------------------------------------------- the page

def _space(kind, boxes):
    space = KINDS[kind]
    if space == "word" and boxes:
        return '<div class="boxes">' + "<i></i>" * 11 + "</div>"   # always as many, or they would give the length away
    return '<div class="line"></div>' * (2 if space == "lines" else 1)


def page(sheet, pack):
    code, boxes = html.escape(pack.info["code"], quote=True), pack.info.get("writing_boxes", False)
    rows = []
    for item in sheet["items"]:
        show = GAP.sub('<span class="gap"></span>', html.escape(item.get("show", "")))
        rows.append(f"<li><div>{html.escape(item['ask'])}</div>"
                    + (f'<div class="show" lang="{code}">{show}</div>' if show else "")
                    + _space(item["kind"], boxes) + "</li>")
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{html.escape(sheet["title"])}</title>'
            f"<style>{STYLE}</style></head><body>"
            f'<header><h1>{html.escape(sheet["title"])}</h1><span>{html.escape(sheet["id"])}</span></header>'
            '<p class="how">From memory, without notes or a dictionary. Not sure? Write it anyway and put a ? next to it.</p>'
            f'<ol>{"".join(rows)}</ol>'
            '<div class="again">After the correction: write one of the corrected answers again, from memory.'
            '<div class="line"></div></div></body></html>')


def browser():
    """Edge or Chrome, or None. Edge comes with Windows."""
    for name in ("msedge", "microsoft-edge", "google-chrome", "chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    places = [Path(os.environ[base]) / rest for base in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA") if os.environ.get(base)
              for rest in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe")]
    places += [Path("/Applications") / rest for rest in ("Google Chrome.app/Contents/MacOS/Google Chrome",
                                                         "Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
    return next((str(place) for place in places if place.is_file()), None)


def print_pdf(source, target):
    """Let the browser print the page. True if a whole PDF came out."""
    program = browser()
    if not program:
        return False
    profile = tempfile.mkdtemp(prefix="tutor-sheet-")   # its own profile, so the learner's open browser is left alone
    try:
        subprocess.run([program, "--headless", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                        "--disable-extensions", "--disable-background-networking", f"--user-data-dir={profile}",
                        "--no-pdf-header-footer", f"--print-to-pdf={target}", source.as_uri()],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=PRINT_SECONDS, check=False)
        for _ in range(20):          # the program can return a moment before the file is there
            if target.exists() and target.read_bytes()[-32:].rstrip().endswith(b"%%EOF"):
                return True
            time.sleep(0.1)
    except (OSError, subprocess.TimeoutExpired):
        pass
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    return False


# ------------------------------------------------------------------ the input

def _plain(value):
    return re.sub(r"[\W_]+", "", value).casefold()


def _shows(text, item):
    """Can the answer be read in this text? One letter or syllable is often a particle, which gives nothing away inside
    another word. As a word that was asked for, it does."""
    answer = _plain(item.get("answer", ""))
    if len(answer) > 1:
        return answer in _plain(text)
    return bool(answer) and item["kind"] == "recall" and any(_plain(word).startswith(answer) for word in text.split())


def checked_items(given, title=""):
    """Refuse a sheet that cannot be corrected later or that shows its own answers."""
    if not isinstance(given, list) or not all(isinstance(item, dict) for item in given) or not FEWEST <= len(given) <= MOST:
        store.fail(f'the input needs "items": {FEWEST} to {MOST} exercises')
    items = []
    for number, raw in enumerate(given, 1):
        unknown = sorted(set(raw) - set(ITEM_KEYS))
        if unknown:
            store.fail(f"item {number} has unknown keys: {', '.join(unknown)}. Allowed: {', '.join(ITEM_KEYS)}")
        if raw.get("kind") not in KINDS:
            store.fail(f'"kind" of item {number} must be one of: {", ".join(KINDS)}')
        if not isinstance(raw.get("old", False), bool):
            store.fail(f'"old" of item {number} must be true or false')
        item = {"kind": raw["kind"], "ask": store.text(raw, "ask", 200)}
        for key, limit in (("show", 120), ("answer", 120), ("point", 60)):
            value = store.text(raw, key, limit, required=key == "answer" and raw["kind"] != "own"
                               or key == "show" and raw["kind"] in ("gap", "change"))
            if value:
                item[key] = value
        if raw.get("old"):
            item["old"] = True
        if item["kind"] == "gap" and len(GAP.findall(item["show"])) != 1:
            store.fail(f'"show" of item {number} needs exactly one gap, written as ___')
        items.append(item)
    texts = {"the title": title, **{f"item {n}": f"{item['ask']} {item.get('show', '')}" for n, item in enumerate(items, 1)}}
    for number, item in enumerate(items, 1):
        for place, text in texts.items():
            if _shows(text, item):
                store.fail(f"the answer to item {number} can be read in {place}; the sheet must not show it")
    return items


def find(sheets, name):
    if name:
        return next((sheet for sheet in sheets if sheet["id"] == name), None) or store.fail(f"there is no sheet {name}")
    return session.open_sheet(sheets) or store.fail("no sheet is waiting; give the id of an older one")


# ------------------------------------------------------------------- commands

def cmd_make(args, pack, today):
    lang, file = pack.lang, session.files(pack.lang)["sheets"]
    data = store.values(lang, args.input, ("title", "items"))
    title = store.text(data, "title", 80)
    items = checked_items(data.get("items"), title)
    for item in items:
        if item.get("point") and not pack.point(item["point"]):
            store.fail(f"there is no grammar point {item['point']} in languages/{lang}/path.json")
    with store.lock(lang) as folder:
        sheets = session.sheets_of(lang)
        waiting = session.open_sheet(sheets)
        if waiting:
            store.fail(f"sheet {waiting['id']} is still open. Correct it first, or drop it if the learner will not do it")
        same_day = sum(sheet["date"] == today.isoformat() for sheet in sheets)
        sheet = {"id": today.isoformat() + (f"-{same_day + 1}" if same_day else ""), "date": today.isoformat(),
                 "title": title, "status": "open", "items": items}
        place = folder / "sheets"
        place.mkdir(exist_ok=True)
        source, target = place / f"{sheet['id']}.html", place / f"{sheet['id']}.pdf"
        source.write_bytes(page(sheet, pack).encode("utf-8"))
        printed = print_pdf(source, target)
        store.write_json(file, [*sheets, sheet])
        store.used(lang, args.input)
    if printed:
        store.remove(source, "It is only the source of the PDF.")
        print(f"Sheet {sheet['id']} is ready: {target}")
    else:
        print(f"Sheet {sheet['id']} is ready, but no browser could print it. Open {source} in a browser and print it to PDF.")
    if sheets and not any(item.get("old") for item in items):
        print("note: every item is new. About half should come from earlier days.")
    if any(item["kind"] == "dictation" for item in items):
        print("note: this sheet has a dictation. Put its sentences on the practice page with audio.py lesson.")


def cmd_list(args, pack, today):
    sheets = session.sheets_of(pack.lang)
    for sheet in sheets:
        right = sum(result["result"] == "pass" for result in sheet.get("results", []))
        print(f"{sheet['id']}  {sheet['title']}  [{sheet['status']}]"
              + (f"  {right} of {len(sheet['items'])} right" if sheet["status"] == "done" else ""))
    for item in session.missed_on_sheets(sheets, count=50):
        print(f"  missed on {item['date']}: {item['answer']} ({item['ask']})")
    if not sheets:
        print("No sheets yet.")


def cmd_show(args, pack, today):
    store.show(find(session.sheets_of(pack.lang), args.id))


def cmd_correct(args, pack, today):
    lang, file = pack.lang, session.files(pack.lang)["sheets"]
    given = store.values(lang, args.input, ("results",)).get("results")
    if not isinstance(given, list) or not given or not all(isinstance(row, dict) for row in given):
        store.fail('the input needs "results": a list with one entry for each item')
    with store.lock(lang):
        sheets = session.sheets_of(lang)
        sheet = find(sheets, args.id)
        if sheet["status"] == "dropped":
            sheet.pop("results", None)      # the learner did it after all
        results = []
        for row in given:
            unknown = sorted(set(row) - {"item", "read", "result"})
            if unknown:
                store.fail(f"unknown keys in results: {', '.join(unknown)}. Allowed: item, read, result")
            if row.get("result") not in RESULTS:
                store.fail(f'"result" must be one of: {", ".join(RESULTS)}')
            read = store.text(row, "read", 500, required=row["result"] in ("pass", "partial", "fail"))
            results.append({"item": row.get("item"), "read": read, "result": row["result"]})
        numbers = [result["item"] for result in results]
        if any(type(number) is not int for number in numbers) or sorted(numbers) != list(range(1, len(sheet["items"]) + 1)):
            store.fail(f"give one result for each of the items 1 to {len(sheet['items'])}")
        sheet.update({"status": "done", "corrected": today.isoformat(), "results": sorted(results, key=lambda r: r["item"])})
        store.write_json(file, sheets)
        store.used(lang, args.input)
    print(f"Saved: {sum(r['result'] == 'pass' for r in results)} of {len(results)} right.")
    unclear = sum(r["result"] == "unclear" for r in results)
    if unclear:
        print(f"{unclear} could not be read. That does not count as a mistake.")
    missed = [item["answer"] for item in session.missed_on_sheets(sheets, count=50)]
    if missed:
        print(f"To ask again on another day: {', '.join(missed[:5])}")


def cmd_drop(args, pack, today):
    with store.lock(pack.lang):
        sheets = session.sheets_of(pack.lang)
        sheet = find(sheets, args.id)
        if sheet["status"] != "open":
            store.fail(f"sheet {sheet['id']} is {sheet['status']}, not open")
        sheet["status"] = "dropped"
        store.write_json(session.files(pack.lang)["sheets"], sheets)
    print(f"Sheet {sheet['id']} is dropped. It does not count against the learner.")


def main(argv=None):
    store.utf8()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, run in (("make", cmd_make), ("list", cmd_list), ("show", cmd_show), ("correct", cmd_correct), ("drop", cmd_drop)):
        sub = commands.add_parser(name)
        sub.add_argument("--lang")
        sub.add_argument("--date", help="stand in for today, as YYYY-MM-DD")
        if name in ("show", "correct", "drop"):
            sub.add_argument("id", nargs="?")
        if name in ("make", "correct"):
            sub.add_argument("--values", action="store_true", help="read learner/<lang>/input.json")
            sub.add_argument("--input", default="", help="read another JSON file instead")
        sub.set_defaults(run=run)
    args = parser.parse_args(argv)
    lang = store.choose_language(args.lang)
    session.load(lang)   # stops with a clear message when the language is not set up
    args.run(args, packs.Pack(lang), store.day(args.date))


if __name__ == "__main__":
    main()
