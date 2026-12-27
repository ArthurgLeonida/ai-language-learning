"""Find, read and write the learner's files safely.

Every other tool goes through here, so UTF-8, whole-file writes and the
one-writer lock are decided in one place.

Text with accents, Hangul or quotes never travels on a command line. The tutor
writes a JSON object to learner/<lang>/input.json and passes --values; the tool
reads the file and removes it once the change is saved.
"""

import datetime as dt
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ROOT = Path(os.environ.get("TUTOR_ROOT") or REPO)

CODE = re.compile(r"[a-z]{2,3}(?:-[a-z0-9]{2,8})?")
INPUT = "input.json"
LOCK_WAIT = 5.0
DAY_STARTS = 4       # o'clock. Anki's day starts then too, unless the learner changed that in Anki


def utf8():
    """Windows consoles default to a legacy code page that silently damages other scripts."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def fail(message):
    print(f"error: {message}", file=sys.stderr)
    sys.exit(1)


def warn(message):
    print(f"warning: {message}", file=sys.stderr)


def check_code(lang):
    if not CODE.fullmatch(lang or ""):
        fail(f"{lang!r} is not a language code such as ko or pt-br")
    return lang


# ------------------------------------------------------------------- places

def languages_dir():
    own = ROOT / "languages"
    return own if own.is_dir() else REPO / "languages"


def pack_dir(lang):
    folder = languages_dir() / check_code(lang)
    if not folder.is_dir():
        fail(f"there is no language pack languages/{lang}/; run the setup-language workflow")
    return folder


def data_dir(lang):
    return ROOT / "data" / check_code(lang)


def learner_dir(lang):
    return ROOT / "learner" / check_code(lang)


def started_languages():
    base = ROOT / "learner"
    if not base.is_dir():
        return []
    found = [path.parent for path in base.glob("*/state.json")]
    return [path.name for path in sorted(found, key=lambda p: (p / "state.json").stat().st_mtime, reverse=True)]


def choose_language(lang):
    """The language asked for, or the one studied most recently."""
    if lang:
        return check_code(lang)
    found = started_languages()
    if not found:
        fail("no language has been set up yet; run the setup-language workflow")
    return found[0]


# -------------------------------------------------------------------- files

def read_json(path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        fail(f"{path} is damaged: {error}")


def patiently(action):
    """Windows refuses to replace or delete a file while an antivirus, a backup or an editor has it open.

    That usually lasts a moment, so try again for up to two seconds.
    """
    for attempt in range(20):
        try:
            return action()
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.1)


def swap(temporary, path):
    patiently(lambda: os.replace(temporary, path))


def remove(path, advice):
    """Delete a file. The work before it is already saved, so a file that stays is a warning and not a failure."""
    try:
        patiently(lambda: path.unlink(missing_ok=True))
        return True
    except PermissionError:
        warn(f"{path} could not be deleted, because another program has it open. {advice}")
        return False


def write_json(path, value):
    """Write a new file and swap it in, so an interrupted write cannot leave half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes((json.dumps(value, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    swap(temporary, path)


def read_lines(path):
    """One JSON object per line. A last line without its newline was cut off while it was written, so it is left out."""
    path = Path(path)
    if not path.exists():
        return []
    items = []
    for number, line in enumerate(path.read_bytes().split(b"\n")[:-1], 1):
        if line.strip():
            try:
                items.append(json.loads(line))
            except (json.JSONDecodeError, UnicodeDecodeError) as error:
                fail(f"{path} line {number} is damaged: {error}")
    return items


def add_line(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab+") as stream:
        stream.seek(0)
        old = stream.read()
        if old and not old.endswith(b"\n"):
            stream.truncate(old.rfind(b"\n") + 1)
        stream.write((json.dumps(value, ensure_ascii=False) + "\n").encode("utf-8"))


@contextmanager
def lock(lang):
    """Let one program at a time change a language's files, from either assistant."""
    folder = learner_dir(lang)
    with only_one(folder / ".lock"):
        yield folder


@contextmanager
def only_one(path):
    """Hold a lock file while something is read, changed and written again. It works between programs, not only threads."""
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + LOCK_WAIT
    while True:
        try:
            stream = path.open("x", encoding="utf-8")
            break
        except (FileExistsError, PermissionError):
            if time.monotonic() > deadline:
                fail(f"another program is writing to {path.parent}. Wait for it to finish. "
                     f"If nothing else is running, delete {path}")
            time.sleep(0.05)
    try:
        with stream:
            stream.write(str(os.getpid()))
        yield
    finally:
        remove(path, "Delete it by hand before the next command.")


# ------------------------------------------------------------------- inputs

def values(lang, given, allowed):
    """Read the JSON object the tutor prepared. given is a path, or "" for learner/<lang>/input.json.

    A key the command does not know is refused, because ignoring it would lose what it held.
    """
    path = Path(given) if given else learner_dir(lang) / INPUT
    if not path.exists():
        fail(f"write the JSON input to {path} first")
    data = read_json(path)
    if not isinstance(data, dict):
        fail(f"{path} must contain one JSON object")
    unknown = sorted(set(data) - set(allowed))
    if unknown:
        fail(f"{path.name} has unknown keys: {', '.join(unknown)}. This command reads: {', '.join(allowed)}")
    return data


def used(lang, given):
    """Remove the shared input file after its content was saved, so it cannot be applied twice."""
    if not given:
        remove(learner_dir(lang) / INPUT, "Its content was saved, so do not run the command again. Delete the file by hand.")


def keep(lang, given, rest):
    """After a partial success, leave only what was refused in the shared input file."""
    if not given:
        write_json(learner_dir(lang) / INPUT, rest)


def text(data, key, limit=2000, required=True):
    value = data.get(key, "")
    if not isinstance(value, str) or (required and not value.strip()):
        fail(f'"{key}" must be text')
    if len(value) > limit:
        fail(f'"{key}" is longer than {limit} characters')
    return value.strip()


def study_day(now=None):
    """Today, for studying. A lesson after midnight still belongs to the evening before, as in Anki."""
    return ((now or dt.datetime.now()) - dt.timedelta(hours=DAY_STARTS)).date()


def day(given=None):
    if not given:
        return study_day()
    try:
        return dt.date.fromisoformat(given)
    except ValueError:
        fail(f"{given!r} is not a date like 2027-01-31")


def show(value):
    print(json.dumps(value, ensure_ascii=False, indent=1))
