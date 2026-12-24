"""Shared helpers. Tests use a throwaway folder and a made-up language, never real study data."""

import contextlib
import importlib
import io
import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from unittest import mock

from tools import anki, store

REPO = Path(__file__).resolve().parents[1]

# A language with accents, genders and no politeness levels, official list or dictionary.
# If the core tools work for it, they hold no Korean assumptions.
PACK = {
    "code": "xx", "name": "Testish", "native_name": "Téstiño", "locale": "xx-XX",
    "deck": "Languages::Testish", "script": "[a-zà-ÿñ]", "latin_script": True,
}
PATH = {
    "points": [
        {"id": "gender", "level": 1, "form": "la / el", "meaning": "the, feminine and masculine",
         "examples": [{"text": "la niñá", "meaning": "the girl"}]},
        {"id": "plural", "level": 1, "form": "-s", "meaning": "plural", "needs": ["gender"],
         "examples": [{"text": "las niñás", "meaning": "the girls"}]},
        {"id": "past", "level": 1, "form": "-ó", "meaning": "past",
         "examples": [{"text": "cantó", "meaning": "sang"}]},
        {"id": "future", "level": 1, "form": "-rá", "meaning": "future", "confusable": ["past"],
         "examples": [{"text": "cantará", "meaning": "will sing"}]},
        {"id": "later", "level": 2, "form": "-ría", "meaning": "would", "outline": True},
    ],
    "can_do": [{"id": "describe", "level": 1, "task": "Describe a family photo.", "points": ["gender"]}],
}
SOUNDS = {
    "merged_contrasts": [["b", "v"]],
    "sets": [{
        "id": "r-rr", "title": "r and rr", "kind": "contrast", "choices": ["r", "rr"], "exit": 0.8,
        "ask": "Which word?", "explain": ["One tap or many."], "say": ["pero"],
        "items": [{"r": "pero", "rr": "perro"}, {"r": "caro", "rr": "carro", "_": "test"}],
    }],
}
EXAMS = {
    "sources": [{"name": "Exam office", "url": "https://example.org"}],
    "dates": [{"id": "form", "date": "2027-02-10", "what": "Application closes", "frees_time": True}],
}


def fresh_root(test):
    """A disposable project root. Inside the workspace, because a sandbox may not reach the system temp folder."""
    root = REPO / "tests" / f".test-root-{uuid.uuid4().hex}"
    pack = root / "languages" / "xx"
    pack.mkdir(parents=True)
    for name, value in (("pack", PACK), ("path", PATH), ("sounds", SOUNDS), ("exams", EXAMS)):
        (pack / f"{name}.json").write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def remove():
        if root.parent != REPO / "tests" or not root.name.startswith(".test-root-"):
            raise RuntimeError(f"unexpected test folder {root}")
        store.patiently(lambda: shutil.rmtree(root))

    test.addCleanup(remove)
    return root


def write_input(root, value, lang="xx"):
    folder = root / "learner" / lang
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "input.json").write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def tool(root, name, *args, ok=True):
    """Run a tool inside this process, against the disposable root. Fast, for logic."""
    module = importlib.import_module(f"tools.{name}")
    out, err, code = io.StringIO(), io.StringIO(), 0
    with mock.patch.object(store, "ROOT", root), mock.patch.object(anki, "is_open", lambda: False), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            module.main(list(args))
        except SystemExit as stop:
            code = stop.code or 0
    return _answer(name, args, ok, code, out.getvalue(), err.getvalue())


def process(root, name, *args, ok=True, env=None):
    """Run a tool the way the tutor does: a separate process, with Windows' own default encoding."""
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("AZURE_", "PYTHONUTF8", "PYTHONIOENCODING"))}
    clean.update({"TUTOR_ROOT": str(root), "ANKI_CONNECT_URL": "http://127.0.0.1:1", **(env or {})})
    done = subprocess.run([sys.executable, str(REPO / "tools" / f"{name}.py"), *args], capture_output=True,
                          cwd=REPO, env=clean, timeout=60)
    return _answer(name, args, ok, done.returncode, done.stdout.decode("utf-8"), done.stderr.decode("utf-8"))


def _answer(name, args, ok, code, out, err):
    if ok and code:
        raise AssertionError(f"{name} {' '.join(args)} failed:\n{out}{err}")
    if not ok and not code:
        raise AssertionError(f"{name} {' '.join(args)} should have failed:\n{out}")
    return out if ok else err
