"""The sound path: which set is next, what a quiz contains and what a result means.

Pure functions. tools/practice.py serves the page, tools/session.py plans with it.
"""

import collections
import datetime as dt
import itertools

DRILL = 80               # trials in one training round, about seven minutes
CHECK = 24               # trials in a check, always with words never used in training
PAIR_CHECK = 12          # and at least this many for each pair of sounds, when a set has more than two
MAX_ROUNDS = 12          # then set it aside after its check, so that one stubborn set does not hold up the rest
CHECK_EVERY = 2          # training rounds between checks
MIN_EASY = 6             # words needed before a round can stay with the easiest voices
EASY_ROUNDS = 2          # training rounds that stay with a set's easiest voices
ACTIVE = 2               # sets in training at the same time
KEEP_DAYS = 30           # a passed set is checked again after this long
SLIP = 0.10


def of_set(results, set_id):
    return [r for r in results if r["set"] == set_id]


def rate(result):
    return result["correct"] / result["trials"] if result["trials"] else 0.0


def pair_name(a, b):
    return f"{a}/{b}"


def pairs_of(group):
    """Every two sounds a set compares. A rule set compares none."""
    return [pair_name(a, b) for a, b in itertools.combinations(group.get("choices", []), 2)]


def _complete(group, check):
    """Were all pairs asked about? With two sounds there is only one pair, so the total says it all."""
    tested = check.get("by_pair", {})
    return len(pairs_of(group)) < 2 or all(tested.get(pair, [0, 0])[1] for pair in pairs_of(group))


def weak_pairs(group, result):
    """Pairs of sounds this check shows as still mixed up, even when the total looks fine."""
    return [pair for pair, (right, total) in result.get("by_pair", {}).items()
            if total and right / total < group["exit"] - SLIP]


def status(group, results, today=None):
    """new, training, passed or aside, with the numbers behind it."""
    mine = of_set(results, group["id"])
    checks = [r for r in mine if r["mode"] == "check"]
    rounds = [r for r in mine if r["mode"] == "drill"]
    passed = [rate(check) >= group["exit"] and _complete(group, check) and not weak_pairs(group, check) for check in checks]
    found = {"id": group["id"], "title": group["title"], "rounds": len(rounds), "exit": group["exit"],
             "first_check": round(rate(checks[0]), 2) if checks else None,
             "last_check": round(rate(checks[-1]), 2) if checks else None,
             "first_passed": bool(passed and passed[0]), "weak_pairs": weak_pairs(group, checks[-1]) if checks else []}
    if not checks:
        found["stage"] = "new"
    elif passed[-1]:
        found["stage"] = "passed"
        found["passed_on"] = checks[-1]["date"]
    elif any(passed) and rate(checks[-1]) >= group["exit"] - SLIP and _complete(group, checks[-1]) and not found["weak_pairs"]:
        found["stage"] = "passed"      # a small dip on one check is noise
        found["passed_on"] = checks[-1]["date"]
    elif len(rounds) >= MAX_ROUNDS and mine[-1]["mode"] == "check":
        found["stage"] = "aside"
    else:
        found["stage"] = "training"
    return found


def next_step(sets, results, today):
    """(set, mode) for the next round: a refresher that is due, else the next of the active sets.

    Up to ACTIVE sets are trained in turn, so one stubborn contrast does not hold up all the others.
    """
    stages = {group["id"]: status(group, results) for group in sets}
    for group in sets:
        now = stages[group["id"]]
        if now["stage"] == "passed" and _days(now["passed_on"], today) >= KEEP_DAYS:
            return group, "check"
    active = [group for group in sets if stages[group["id"]]["stage"] == "training"]
    fresh = next((group for group in sets if stages[group["id"]]["stage"] == "new"), None)
    if fresh and len(active) < ACTIVE:
        return fresh, "check"          # the first check is the starting point, before any training
    if not active:
        return None, None
    order = [result["set"] for result in results]
    group = min(active, key=lambda g: max(i for i, name in enumerate(order) if name == g["id"]))
    since = 0
    for result in reversed(of_set(results, group["id"])):
        if result["mode"] == "check":
            break
        since += 1
    return group, "check" if since >= CHECK_EVERY else "drill"


def _days(earlier, today):
    return (dt.date.fromisoformat(today) - dt.date.fromisoformat(earlier)).days


def weak_choices(group, results):
    """How often each answer was missed lately, to practise the hard ones more."""
    seen, missed = {}, {}
    for result in of_set(results, group["id"])[-3:]:
        for choice, (right, total) in result.get("by_choice", {}).items():
            seen[choice] = seen.get(choice, 0) + total
            missed[choice] = missed.get(choice, 0) + total - right
    return {choice: missed[choice] / seen[choice] for choice in seen if seen[choice]}


def pick_items(group, mode):
    """Check rounds use only held-out words; drills never use them."""
    held_out = [item for item in group["items"] if item.get("_") == "test"]
    training = [item for item in group["items"] if item.get("_") != "test"]
    return (held_out or training) if mode == "check" else training


def _check_pairs(group, clips):
    """A check compares two sounds at a time, so that a mix-up of one pair cannot hide behind the others."""
    pools = {}
    for item in pick_items(group, "check"):
        present = [choice for choice in group["choices"] if choice in item]
        for a, b in itertools.combinations(present, 2):
            pools.setdefault(pair_name(a, b), []).extend(_pool(group, [{a: item[a], b: item[b]}], clips))
    return {pair: [{**trial, "pair": pair} for trial in pool] for pair, pool in pools.items() if pool}


def _shuffled(pool, count, rng):
    """count trials, with every one used equally often."""
    trials = []
    while len(trials) < count:
        again = pool[:]
        rng.shuffle(again)
        trials += again
    return trials[:count]


def _pool(group, items, clips):
    """Every playable trial. In a contrast, all the answers must exist in the same voice."""
    pool = []
    for item in items:
        if group["kind"] == "rule":
            files = [file for voice in clips.get(item["word"], {}).values() for file in voice]
            if files:
                pool.append({"word": item["word"], "answer": item["said"], "choice": group["id"],
                             "options": [item["said"], *item["others"]], "voices": {"any": [files]}})
            continue
        words = {choice: word for choice, word in item.items() if choice != "_"}
        have = [clips.get(word, {}) for word in words.values()]
        shared = [voice for voice in have[0] if all(voice in voices for voices in have)]
        for choice, word in words.items():
            if shared:
                pool.append({"answer": word, "choice": choice, "with": list(words), "options": list(words.values()),
                             "voices": {voice: [voices[voice] for voices in have] for voice in shared}})
    return pool


def _pairs_in(group, trial):
    """The pairs of sounds a training trial compares: the answer with each of the other choices shown."""
    order = group["choices"]
    return [pair_name(*sorted((trial["choice"], other), key=order.index)) for other in trial["with"] if other != trial["choice"]]


def playable(group, mode, clips):
    """The share of a set's words that can be asked about with the recordings at hand.

    0 when a whole pair of sounds would be left out, because nobody would notice that it was never asked about.
    """
    items = pick_items(group, mode)
    if not items:
        return 0.0
    pool = _pool(group, items, clips)
    if group["kind"] == "rule":
        return min(1.0, len(pool) / len(items))
    asked = set(_check_pairs(group, clips)) if mode == "check" else {pair for trial in pool for pair in _pairs_in(group, trial)}
    if set(pairs_of(group)) - asked:
        return 0.0
    return min(1.0, len(pool) / sum(len(set(item) - {"_"}) for item in items))


def quiz(group, mode, clips, results, rng):
    """A shuffled list of trials. clips is {word: {voice: [clip, ...]}}."""
    pool = _pool(group, pick_items(group, mode), clips)
    if not pool:
        return []
    count = CHECK if mode == "check" else DRILL
    if group["kind"] == "rule":        # asking the same word twice in a row would only test memory
        count = min(count, max(len(pool) * (1 if mode == "check" else 2), CHECK // 2))
    # Some contrasts are clearer in one kind of voice, so the first training rounds use only that one.
    first = group.get("first_voices")
    rounds = sum(r["mode"] == "drill" for r in of_set(results, group["id"]))
    if first and mode == "drill" and rounds < EASY_ROUNDS:
        easy = [{**trial, "voices": {v: files for v, files in trial["voices"].items() if v.startswith(first)}}
                for trial in pool]
        easy = [trial for trial in easy if trial["voices"]]
        pool = easy if len(easy) >= MIN_EASY else pool
    trials, last = [], None
    if group["kind"] == "rule":
        trials = _shuffled(pool, count, rng)
    elif mode == "check":
        pairs = _check_pairs(group, clips)
        each = max(PAIR_CHECK, CHECK // len(pairs)) if pairs else 0
        for pair_pool in pairs.values():
            trials += _shuffled(pair_pool, each, rng)
        rng.shuffle(trials)
    else:
        weak = weak_choices(group, results)
        # A pair of sounds with few recordings still comes up often enough, without wearing out its clips.
        asked = collections.Counter(pair for trial in pool for pair in _pairs_in(group, trial))
        weights = [(1 + 2 * weak.get(trial["choice"], 0)) * max(asked[pair] ** -0.5 for pair in _pairs_in(group, trial))
                   for trial in pool]
        for _ in range(count):
            for _ in range(6):
                trial = rng.choices(pool, weights)[0]
                if trial["answer"] != last:
                    break
            last = trial["answer"]
            trials.append(trial)

    made = []
    for trial in trials:
        hear = [rng.choice(files) for files in trial["voices"][rng.choice(list(trial["voices"]))]]
        shown = {key: value for key, value in trial.items() if key not in ("voices", "with")}
        if group["kind"] == "rule":
            shown["options"] = rng.sample(trial["options"], len(trial["options"]))
            made.append({**shown, "clip": hear[0]})
        else:
            made.append({**shown, "clip": hear[trial["options"].index(trial["answer"])], "hear": hear})
    return made


def result_errors(data, sets):
    """Check a result the page sent before it is stored."""
    group = next((g for g in sets if g["id"] == data.get("set")), None)
    if group is None:
        return ["unknown set"]
    if data.get("mode") not in ("check", "drill"):
        return ["mode must be check or drill"]
    trials, right = data.get("trials"), data.get("correct")
    if not isinstance(trials, int) or not isinstance(right, int) or not 0 <= right <= trials <= 500 or trials < 5:
        return ["trials and correct must be whole numbers, with at least 5 trials"]
    if data["mode"] == "check" and trials < CHECK // 2:
        return ["a check needs all its trials"]
    for key in ("by_choice", "by_pair"):
        for value in data.get(key, {}).values():
            if not (isinstance(value, list) and len(value) == 2 and all(isinstance(n, int) for n in value)
                    and 0 <= value[0] <= value[1]):
                return [f"{key} must hold [right, total] pairs"]
    if not isinstance(data.get("round", ""), str) or len(data.get("round", "")) > 40:
        return ["round must be a short text"]
    if not isinstance(data.get("minutes"), (int, float)) or not 0 <= data["minutes"] <= 120:
        return ["minutes must be between 0 and 120"]
    return []
