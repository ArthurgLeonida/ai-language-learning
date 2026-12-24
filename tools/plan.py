"""Decide what a session contains. Pure functions: no files, no clock, no network.

The numbers here are teaching decisions. tutor/research.md says which of them
come from studies and which are rules of thumb.
"""

import datetime as dt

LENGTHS = {"short": (15, 20), "normal": (30, 45), "long": (45, 60)}

# Pace
CHECK_DAYS = 14
RAISE_QUESTION = "Do you have room to try 45–60 minutes on normal days?"
KEEP_QUESTION = "The two-week trial of 45–60 minutes is over. Do you want to keep it on normal days?"

# Coming back after missed days
GAP_DAYS = 4            # three or more days without a session
BACKLOG_ENTER = 100     # due reviews that also trigger the light mode
BACKLOG_LEAVE = 25

# Balance
WINDOW_DAYS = 14
MAX_FRAGILE_POINTS = 3  # new grammar waits while this many points were never used correctly on a later day
FIRST_POINTS = 3           # grammar comes first until this many points were taught
SOUND_DAYS_APART = 2
SOUNDS_PER_WEEK = 3

# Grammar points: how long each stage may rest before it comes back in a warm-up
REST_DAYS = {"introduced": 1, "controlled": 5, "used": 30}
USED_AFTER_DAYS = 7
KEEP_ATTEMPTS = 12

# The least that a block is worth doing for, when the learner named a number of minutes.
LEAST = {"reviews": 8, "recall": 2, "sounds": 8, "task": 6, "talk": 6, "close": 2}
LEAST_FOCUS = 8

DATES_EVERY = 14
MONTHLY = 28


def date(value):
    return dt.date.fromisoformat(value)


def days_since(value, today):
    return None if not value else (today - date(value)).days


# --------------------------------------------------------------------- pace

def new_pace(today, question=None):
    return {"normal": "normal", "stage": "start", "question": question or RAISE_QUESTION,
            "next_check": (today + dt.timedelta(days=CHECK_DAYS)).isoformat(), "history": []}


def pace_question(pace, today):
    """The question to ask now, word for word, or None."""
    if not pace["next_check"] or today < date(pace["next_check"]):
        return None
    return KEEP_QUESTION if pace["stage"] == "trial" else pace["question"]


def answer_pace(pace, answer, today):
    """Apply yes, no, raise or lower. Only the learner's answer ever changes the pace.

    "not now" answers the suggestion after a busy period. The two-week question keeps its own date.
    """
    later = (today + dt.timedelta(days=CHECK_DAYS)).isoformat()
    if answer == "raise" or (answer == "yes" and pace["stage"] == "start"):
        change = {"normal": "long", "stage": "trial", "next_check": later}
    elif answer == "yes":
        change = {"normal": "long", "stage": "raised", "next_check": None}
    elif answer == "lower" or (answer == "no" and pace["stage"] == "trial"):
        change = {"normal": "normal", "stage": "start", "next_check": later}
    else:
        change = {} if answer == "not now" else {"next_check": later}
    return {**pace, **change, "history": [*pace["history"], {"date": today.isoformat(), "answer": answer}]}


def pick_length(pace, asked=None, minutes=None):
    """Turn what the learner said into a length. "normal" means whatever their normal day is now."""
    if minutes is not None:
        return "short" if minutes < LENGTHS["normal"][0] else "normal" if minutes <= 45 else "long"
    if asked in (None, "normal"):
        return pace["normal"]
    return asked


# ------------------------------------------------------------------ history

def recent(sessions, today, days):
    return [s for s in sessions if 0 <= (today - date(s["date"])).days < days]


def active_days(sessions, today, days):
    return len({s["date"] for s in recent(sessions, today, days)})


def minutes_by(sessions, key):
    totals = {}
    for session in sessions:
        for block in session.get("blocks", []):
            if block.get(key):
                totals[block[key]] = totals.get(block[key], 0) + block.get("minutes", 0)
    return totals


def gap(sessions, today):
    """Whole days since the last session, or None before the first one."""
    last = max((s["date"] for s in sessions), default=None)
    return days_since(last, today)


def is_return(state, sessions, today, due=None):
    """Light mode after a break: no new cards and no new grammar until the reviews are clear."""
    # Time on the practice page or a talk earlier today does not end a break.
    missed = gap([s for s in sessions if s.get("kind", "study") == "study" or s["date"] != today.isoformat()], today)
    if missed is not None and missed >= GAP_DAYS:
        return True
    if state.get("returning"):
        return due is None or due > BACKLOG_LEAVE
    return due is not None and due >= BACKLOG_ENTER


# ------------------------------------------------------------------ grammar

def point_state(state, point_id):
    return state["points"].get(point_id, {"status": "new", "attempts": []})


def fragile(state):
    """Points that were taught but never used correctly on a later day, oldest first."""
    found = [(p["introduced"], name) for name, p in state["points"].items() if p["status"] == "introduced"]
    return [name for _, name in sorted(found)]


def next_point(points, state):
    for point in points:
        if point_state(state, point["id"])["status"] == "new":
            if all(point_state(state, needed)["status"] != "new" for needed in point.get("needs", [])):
                return point
    return None


def introduce(state, point_id, today, known=False):
    """Record a taught point. known=True is for things the learner already uses, found at placement."""
    before = point_state(state, point_id)
    if before["status"] != "new":
        return before
    status = "controlled" if known else "introduced"
    state["points"][point_id] = {"status": status, "introduced": today.isoformat(),
                                 "seen": today.isoformat(), "attempts": []}
    return state["points"][point_id]


def attempt(state, point_id, result, today, free=False, helped=False, evidence=""):
    """Record one try and move the point when the evidence is good enough.

    introduced -> controlled: correct without help on a later day.
    controlled -> used: correct without help in the learner's own message, a week or more after it was taught.
    Two failures in a row move it back one step, and a right answer on the same day does not undo that.
    """
    point = state["points"].get(point_id)
    if point is None:
        raise KeyError(point_id)
    tried = {"date": today.isoformat(), "result": result, "free": free, "helped": helped}
    if evidence:
        tried["evidence"] = evidence
    point["attempts"] = [*point["attempts"], tried][-KEEP_ATTEMPTS:]
    point["seen"] = today.isoformat()
    age = (today - date(point["introduced"])).days
    missed_today = any(a["date"] == tried["date"] and a["result"] == "fail" for a in point["attempts"])
    clean = result == "pass" and not helped and not missed_today
    if clean and point["status"] == "introduced" and age >= 1:
        point["status"] = "controlled"
    if clean and point["status"] == "controlled" and free and age >= USED_AFTER_DAYS:
        point["status"] = "used"
    if [a["result"] for a in point["attempts"][-2:]] == ["fail", "fail"]:
        point["status"] = {"used": "controlled"}.get(point["status"], "introduced")
    return point


def to_recall(state, today, count):
    """The points that have rested longest for their stage. Anki does not hold grammar, so this does."""
    waiting = []
    for name, point in state["points"].items():
        rested = days_since(point["seen"], today)
        if rested >= 1:
            waiting.append((-(rested / REST_DAYS[point["status"]]), point["introduced"], name))
    return [name for _, _, name in sorted(waiting)[:count]]


# ------------------------------------------------------------------ errors

def errors_to_revisit(errors, today, count):
    """Open mistakes from earlier days: repeated ones first, then the oldest."""
    waiting = [e for e in errors if not e.get("fixed") and e["last"] < today.isoformat()]
    return sorted(waiting, key=lambda e: (-e.get("times", 1), e["last"]))[:count]


# ----------------------------------------------------------------- the plan

def least_practised(sessions, today, shares, leave_out=()):
    """The skill furthest below its share of the last two weeks."""
    done = minutes_by(recent(sessions, today, WINDOW_DAYS), "skill")
    total = sum(done.get(skill, 0) for skill in shares) or 1
    choices = ([skill for skill in shares if skill not in leave_out and shares[skill] > 0]
               or [skill for skill in shares if skill != "grammar" and shares[skill] > 0])   # a pack with few skills repeats one
    return max(choices, key=lambda skill: (shares[skill] - done.get(skill, 0) / total, shares[skill]))


def sounds_due(sessions, today, sounds_left):
    if not sounds_left:
        return False
    days = {s["date"] for s in recent(sessions, today, 7)
            for block in s.get("blocks", []) if block.get("kind") == "sounds"}
    return len(days) < SOUNDS_PER_WEEK and (not days or days_since(max(days), today) >= SOUND_DAYS_APART)


def blocks(length, state, sessions, points, shares, today, returning=False, sounds_left=False, minutes=None):
    """The ordered blocks of one session. Minutes are a guide for the tutor, not a timer."""
    made = _blocks(length, state, sessions, points, shares, today, returning, sounds_left, minutes)
    return made if minutes is None else fit(made, minutes)


def fit(made, minutes):
    """The blocks with what is not done yet cut to the time the learner has. Finished blocks stay as they are."""
    def least(block):
        return min(block["minutes"], LEAST.get(block["kind"], LEAST_FOCUS))    # some are planned shorter already

    still = [block for block in made if not block["done"]]
    for kind in ("talk", "sounds", "task", "recall", "close"):      # reviews and the focus go last
        if sum(map(least, still)) > minutes and len(still) > 1:
            still = [block for block in still if block["kind"] != kind] or still
    if sum(map(least, still)) > minutes:
        still = [{**still[0], "minutes": min(still[0]["minutes"], minutes)}]
    still = [dict(block) for block in still]
    while sum(block["minutes"] for block in still) > minutes:
        longest = max(reversed(still), key=lambda block: block["minutes"] - least(block))
        longest["minutes"] -= 1
    return [block for block in made if block["done"]] + still


def _blocks(length, state, sessions, points, shares, today, returning, sounds_left, minutes):
    def block(kind, minutes, skill=None, item=None):
        made = {"kind": kind, "minutes": minutes, "done": False}
        if skill:
            made["skill"] = skill
        if item:
            made["item"] = item
        return made

    if minutes is not None and minutes < 13:
        return [block("reviews", minutes)]

    speak = least_practised(sessions, today, shares, leave_out=("grammar",))
    if returning:
        if length == "short":
            return [block("reviews", 13), block("recall", 4, "speaking")]
        return [block("reviews", 15), block("recall", 5, "speaking"), block("task", 12, speak), block("close", 3)]
    def focus(minutes):
        weak = fragile(state)
        # Nobody can write or read much with one fixed phrase, so the first points come one after the other.
        early = len(state["points"]) < FIRST_POINTS and len(weak) < MAX_FRAGILE_POINTS
        skill = "grammar" if early else least_practised(sessions, today, shares)
        if skill != "grammar":
            return block(skill, minutes, skill)
        fresh = next_point(points, state)
        if len(weak) >= MAX_FRAGILE_POINTS or fresh is None:
            older = weak[:2] or to_recall(state, today, 2)
            return block("practise", minutes, "grammar", older) if older else block(speak, minutes, speak)
        return block("teach", minutes, "grammar", [fresh["id"]])

    if length == "short":
        total = minutes or 17
        reviews = min(9, total // 2)
        return [block("reviews", reviews), focus(total - reviews)]
    train = sounds_due(sessions, today, sounds_left)
    if length == "normal":
        first = focus(12)
        other = least_practised(sessions, today, shares, leave_out=("grammar", first.get("skill")))
        middle = block("sounds", 10) if train else block("task", 9, other)
        return [block("reviews", 11), block("recall", 3), first, middle, block("close", 3)]
    first = focus(15)
    other = least_practised(sessions, today, shares, leave_out=("grammar", first.get("skill")))
    extra = block("sounds", 10) if train else block("talk", 10, "speaking")
    return [block("reviews", 12), block("recall", 4), first, block("task", 10, other), extra, block("close", 4)]


# -------------------------------------------------------------------- dates

def merge_dates(official, own):
    """The pack's dates with the learner's newer checks on top."""
    merged = {event["id"]: dict(event) for event in official}
    for event in own:
        merged[event["id"]] = {**merged.get(event["id"], {}), **event}
    return sorted((e for e in merged.values() if e.get("date")), key=lambda e: e["date"])


def upcoming(events, today, days=45):
    """Events that are close or happening now."""
    last = today + dt.timedelta(days=days)
    return [e for e in events if date(e["date"]) <= last and date(e.get("end") or e["date"]) >= today]


def room_to_grow(pace, events, today):
    """A reason to suggest more time, once, right after something that used the learner's time is over."""
    if pace["normal"] == "long":
        return None
    answered = max((h["date"] for h in pace["history"]), default="")
    over = [e for e in events if e.get("frees_time") and (e.get("end") or e["date"]) >= answered
            and 0 < (today - date(e.get("end") or e["date"])).days <= CHECK_DAYS]
    return over[-1]["what"] if over else None


# ----------------------------------------------------------------- forecast

def forecast(done_hours, periods, today):
    """Hours at the end of each planned period. A period has from, to, and minutes_a_day or hours_a_week."""
    total, lines = done_hours, []
    for period in periods:
        start, end = max(today, date(period["from"])), date(period["to"])
        days = (end - start).days + 1
        if days <= 0:
            continue
        weekly = period.get("hours_a_week")
        hours = days / 7 * weekly if weekly else days * period["minutes_a_day"] / 60
        total += hours
        lines.append({"until": period["to"], "what": period.get("what", ""), "adds": round(hours), "total": round(total)})
    return lines
