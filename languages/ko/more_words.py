"""List the next common words that core.json does not teach yet, for whoever extends it.

    python languages/ko/more_words.py [--count 60] [--level B]

Prints each word with its dictionary senses. Choose one sense per card, write a
short English meaning and pick one of the dictionary's own examples. Do not take
the first sense blindly: 만나다 starts with roads that join, and 먹다 with going deaf.
The levels are the National Institute's: A beginner, B intermediate, C advanced.
Spread related words (colours, days, opposites) apart when you add them.
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path

import pack

DATA = pack.HERE.parents[1] / "data" / "ko"


def candidates(level, count):
    taught = {word["word"] for word in json.loads((pack.HERE / "core.json").read_text(encoding="utf-8"))["words"]}
    listed = pack.sources()["combined_words"]
    with (DATA / listed["file"]).open(encoding=listed["encoding"], newline="") as stream:
        rows = [row for row in csv.DictReader(stream, delimiter="\t") if row["nikl_level"] == level]
    rows.sort(key=lambda row: int(row["rank"] or 10 ** 6))
    found = []
    for row in rows:
        word = re.sub(r"\d+$", "", row["word"])
        if word in taught:
            continue
        taught.add(word)
        senses = [{"id": s["id"], "pos": s["pos"], "level": s["level"], "meaning": s["meaning"],
                   "phrases": s["phrases"][:4], "examples": s["examples"][:2]} for s in pack.lookup(DATA, word, 4)[:8]]
        if senses:
            found.append({"word": word, "hint": row["explanation"], "senses": senses})
        if len(found) == count:
            break
    return found


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--level", choices=("A", "B", "C"), default="B")
    args = parser.parse_args()
    print(json.dumps(candidates(args.level, args.count), ensure_ascii=False, indent=1))
