"""Load a language pack and use its dictionary.

    python tools/packs.py list
    python tools/packs.py validate [--lang ko]
    python tools/packs.py fetch [--lang ko] [--refresh]
    python tools/packs.py lookup <word> [<word> ...] [--lang ko]
    python tools/packs.py point <point-id> [--lang ko]

languages/README.md describes what a pack contains. Single words are safe on the
command line; sentences are not, so they go through the JSON input file.
"""

import argparse
import importlib.util
import itertools
import re
import sys

if __package__:
    from . import store
else:
    import store

POINT_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SKILLS = ("grammar", "listening", "reading", "writing", "speaking")
FOCUS = {"grammar": 0.45, "listening": 0.17, "reading": 0.15, "writing": 0.12, "speaking": 0.11}
MIN_RULE_TESTS = 4


class Pack:
    def __init__(self, lang):
        self.lang = lang
        self.folder = store.pack_dir(lang)
        self.info = store.read_json(self.folder / "pack.json")
        if not isinstance(self.info, dict):
            store.fail(f"languages/{lang}/pack.json is missing")
        self.path = store.read_json(self.folder / "path.json", {"points": []})
        self.sounds = store.read_json(self.folder / "sounds.json", {"sets": []})
        self.clips = store.read_json(self.folder / "clips.json", {}).get("clips", {})
        self.exams = store.read_json(self.folder / "exams.json", {"dates": []})
        self.data = store.data_dir(lang)
        self._code = None

    @property
    def name(self):
        return self.info["name"]

    @property
    def points(self):
        return self.path.get("points", [])

    @property
    def focus(self):
        return {**FOCUS, **self.info.get("focus", {})}

    def point(self, point_id):
        return next((point for point in self.points if point["id"] == point_id), None)

    @property
    def code(self):
        """The pack's own Python module, when it has one."""
        path = self.folder / "pack.py"
        if self._code is None and path.exists():
            spec = importlib.util.spec_from_file_location(f"language_pack_{self.lang.replace('-', '_')}", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            self._code = module   # only when it is complete, because downloads ask from several threads
        return self._code

    def can(self, name):
        return self.code is not None and hasattr(self.code, name)

    def run(self, name, *args, **options):
        if not self.can(name):
            store.fail(f"the {self.name} pack has no {name}")
        try:
            return getattr(self.code, name)(*args, **options)
        except FileNotFoundError as error:
            store.fail(str(error))


def problems(pack):
    """Everything that would break a lesson later, found before the first one."""
    found = []
    info = pack.info
    for key in ("code", "name", "native_name", "deck", "script"):
        if not isinstance(info.get(key), str) or not info[key]:
            found.append(f'pack.json needs "{key}"')
    if info.get("code") != pack.lang:
        found.append("pack.json has a different code from its folder")
    try:
        re.compile(info.get("script", ""))
    except re.error as error:
        found.append(f'"script" is not a valid pattern: {error}')
    if not isinstance(info.get("writing_boxes", False), bool):
        found.append('"writing_boxes" must be true or false')
    unknown = set(info.get("focus", {})) - set(SKILLS)
    if unknown:
        found.append(f"unknown skills in focus: {', '.join(sorted(unknown))}")
    if abs(sum(pack.focus.values()) - 1) > 0.01:
        found.append("the focus shares must add up to 1")
    if not any(share > 0 for skill, share in pack.focus.items() if skill != "grammar"):
        found.append("the focus needs a share for at least one skill besides grammar")

    seen = set()
    for point in pack.points:
        name = point.get("id", "?")
        if not POINT_ID.fullmatch(name):
            found.append(f"{name}: ids use lowercase letters, digits and hyphens")
        if name in seen:
            found.append(f"{name}: the id appears twice")
        for key in ("form", "meaning"):
            if not point.get(key):
                found.append(f'{name}: needs "{key}"')
        if not isinstance(point.get("level"), int):
            found.append(f'{name}: needs a numeric "level"')
        for needed in point.get("needs", []):
            if needed not in seen:
                found.append(f"{name}: needs {needed}, which is not taught before it")
        if not point.get("outline") and not point.get("examples"):
            found.append(f'{name}: needs examples, or "outline": true until it is written')
        seen.add(name)
    for point in pack.points:
        for other in point.get("confusable", []):
            if other not in seen:
                found.append(f"{point['id']}: unknown confusable point {other}")

    merged = [frozenset(pair) for pair in pack.sounds.get("merged_contrasts", [])]
    for group in pack.sounds.get("sets", []):
        found += [f"sound set {group.get('id', '?')}: {problem}" for problem in _sound_problems(group, merged)]
    if pack.can("validate"):
        found += pack.code.validate(pack.data)
    return found


def _sound_problems(group, merged):
    found = [f'needs "{key}"' for key in ("id", "title", "kind", "exit", "ask", "explain", "items") if not group.get(key)]
    if found:
        return found
    items = group["items"]
    if group["kind"] == "rule":
        for item in items:
            options = [item.get("said"), *item.get("others", [])]
            if not item.get("word") or None in options or len(options) < 2 or len(set(options)) != len(options):
                found.append(f"{item} needs a word, how it is said, and different wrong answers")
    elif group["kind"] == "contrast":
        choices = set(group.get("choices", []))
        if len(choices) < 2:
            found.append("needs at least two choices")
        found += [f"quizzes {' and '.join(sorted(pair))}, which sound the same" for pair in merged if pair <= choices]
        for item in items:
            named = set(item) - {"_"}
            if len(named) < 2 or not named <= choices or len({item[c] for c in named}) != len(named):
                found.append(f"{item} does not match the choices")
        for a, b in itertools.combinations(group.get("choices", []), 2):
            both = [item.get("_") == "test" for item in items if a in item and b in item]
            for held_out, name in ((False, "training"), (True, "held-out")):
                if held_out not in both:
                    found.append(f"no {name} item compares {a} with {b}, so mixing them up would not be noticed")
    else:
        return ['"kind" must be contrast or rule']
    held_out = [item for item in items if item.get("_") == "test"]
    words = {word for item in held_out for word in
             ([item.get("word")] if group["kind"] == "rule" else [value for key, value in item.items() if key != "_"])}
    if not held_out:
        found.append("needs held-out words, marked with \"_\": \"test\"")
    elif group["kind"] == "rule" and len(held_out) < MIN_RULE_TESTS:
        found.append(f"needs {MIN_RULE_TESTS} held-out words, or a lucky guess can pass the check")
    found += [f"\"say\" gives away the held-out word {word}" for word in group.get("say", []) if word in words]
    return found


# ---------------------------------------------------------------- commands

def cmd_list(args):
    started = store.started_languages()
    for path in sorted(store.languages_dir().glob("*/pack.json")):
        info = store.read_json(path)
        print(f"{info['code']}: {info['name']}" + (" (you are studying this)" if info["code"] in started else ""))


def cmd_validate(args):
    pack = Pack(store.choose_language(args.lang))
    found = problems(pack)
    for problem in found:
        print(f"problem: {problem}")
    if found:
        store.fail(f"{len(found)} problems in languages/{pack.lang}/")
    written = sum(not point.get("outline") for point in pack.points)
    print(f"{pack.name}: {len(pack.points)} grammar points ({written} written, {len(pack.points) - written} outlined), "
          f"{len(pack.sounds.get('sets', []))} sound sets. No problems.")


def cmd_fetch(args):
    pack = Pack(store.choose_language(args.lang))
    if not pack.can("fetch"):
        print(f"The {pack.name} pack has nothing to download.")
        return
    try:
        pack.code.fetch(pack.data, refresh=args.refresh)
    except (OSError, RuntimeError) as error:
        store.fail(f"the download stopped: {error}")
    print("The dictionary is ready.")


def cmd_lookup(args):
    pack = Pack(store.choose_language(args.lang))
    result = {}
    for word in map(str.strip, args.words):
        senses = pack.run("lookup", pack.data, word)
        result[word] = _short(senses) or "not in the dictionary"
        # Common forms are often headwords too: 가요 is a kind of song, and also "goes".
        bases = [base for base in pack.run("lookup_form", pack.data, word) if base != word] if pack.can("lookup_form") else []
        if bases:
            result[f"{word} can also be a form of"] = bases
        for base in bases[:3]:
            result[base] = _short(pack.run("lookup", pack.data, base))
    store.show(result)


def _short(senses):
    """The first senses in full. The others without examples, because the everyday one can be far down the list."""
    return [{key: value for key, value in sense.items()
             if value and (key not in ("audio", "forms") if place < 8 else key in ("id", "pos", "level", "meaning", "explanation"))}
            for place, sense in enumerate(senses)]


def cmd_point(args):
    pack = Pack(store.choose_language(args.lang))
    point = pack.point(args.id)
    if not point:
        store.fail(f"there is no grammar point {args.id} in languages/{pack.lang}/path.json")
    store.show(point)


def main(argv=None):
    store.utf8()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list").set_defaults(run=cmd_list)
    for name, run in (("validate", cmd_validate), ("fetch", cmd_fetch), ("lookup", cmd_lookup), ("point", cmd_point)):
        sub = commands.add_parser(name)
        sub.add_argument("--lang")
        sub.set_defaults(run=run)
        if name == "fetch":
            sub.add_argument("--refresh", action="store_true", help="download everything again")
        if name == "lookup":
            sub.add_argument("words", nargs="+")
        if name == "point":
            sub.add_argument("id")
    # An ending such as -네요 would be taken for an option. A space in front keeps it a word.
    given = sys.argv[1:] if argv is None else argv
    args = parser.parse_args([f" {part}" if part.startswith("-") and not part.isascii() else part for part in given])
    args.run(args)


if __name__ == "__main__":
    main()
