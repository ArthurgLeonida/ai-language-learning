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
LEAST = {"reviews": 8, "recall": 2, "words": 2, "sheet": 6, "sounds": 8, "task": 6, "talk": 6, "close": 2}
LEAST_FOCUS = 8

# The first weeks of a beginner ("The first weeks" in tutor/method.md): words lead, with a few patterns to use them in.
FIRST_WEEKS = {"short": 15, "normal": 30, "long": 48}   # minutes
MOST = {"recall": 5, "reviews": 15, "words": 8, "teach": 14, "practise": 14}   # more time goes into these first weeks blocks
MOST_OTHERS = 10
WHOLE_PLAN = 26            # with fewer minutes than this it is a busy day
LONG_PLAN = 43
NEW_POINTS_A_WEEK = 2      # once the first points were taught
GRAMMAR_REST = 4           # days without grammar after which a busy day gets some too
SHEETS_PER_WEEK = 3
SHEET_DAYS_APART = 2
WORDS_BUSY, WORDS_START, WORDS_LATER = 2, 5, 7   # new words in a session
WORDS_START_DAYS = 14
REVIEWS_TOO_LONG = 12      # minutes on average; new words stay at the lower number
REVIEWS_FIRST = 60         # due reviews that leave no room for new words
HOLDING_WORDS = 100        # the first weeks can end when this many words hold ...
SOLID_POINTS = 3           # ... and this many points were right without help on a later day
FIRST_WEEKS_LOOK = 42      # look at it after this many days in any case
LOOK_AGAIN, TRY_AGAIN = 14, 7
KEYBOARD_AFTER = 28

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
                                 "seen": today.isoformat(), "attempts": [], **({"known": True} if known else {})}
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


def _due(kind, sessions, today, a_week, days_apart):
    days = {s["date"] for s in recent(sessions, today, 7)
            for block in s.get("blocks", []) if block.get("kind") == kind}
    return len(days) < a_week and (not days or days_since(max(days), today) >= days_apart)


def sounds_due(sessions, today, sounds_left):
    return bool(sounds_left) and _due("sounds", sessions, today, SOUNDS_PER_WEEK, SOUND_DAYS_APART)


def blocks(length, state, sessions, points, shares, today, returning=False, sounds_left=False, minutes=None,
           sheet_open=False):
    """The ordered blocks of one session. Minutes are a guide for the tutor, not a timer."""
    if in_first_weeks(state):
        minutes = minutes or FIRST_WEEKS[length]
        return _stretch(fit(_first_weeks_blocks(minutes, state, sessions, points, shares, today, returning,
                                                sounds_left, sheet_open), minutes), minutes)
    made = _blocks(length, state, sessions, points, shares, today, returning, sounds_left, minutes)
    return made if minutes is None else fit(made, minutes)


def fit(made, minutes):
    """The blocks with what is not done yet cut to the time the learner has. Finished blocks stay as they are."""
    def least(block):
        return min(block["minutes"], LEAST.get(block["kind"], LEAST_FOCUS))    # some are planned shorter already

    still = [block for block in made if not block["done"]]
    for kind in ("talk", "sheet", "sounds", "task", "recall", "close", "words"):      # reviews and the focus go last
        if sum(map(least, still)) > minutes and len(still) > 1:
            still = [block for block in still if block["kind"] != kind] or still
    if sum(map(least, still)) > minutes:
        still = [{**still[0], "minutes": min(still[0]["minutes"], minutes)}]
    still = [dict(block) for block in still]
    while sum(block["minutes"] for block in still) > minutes:
        longest = max(reversed(still), key=lambda block: block["minutes"] - least(block))
        longest["minutes"] -= 1
    return [block for block in made if block["done"]] + still


def block(kind, minutes, skill=None, item=None):
    made = {"kind": kind, "minutes": minutes, "done": False}
    if skill:
        made["skill"] = skill
    if item:
        made["item"] = item
    return made


def _blocks(length, state, sessions, points, shares, today, returning, sounds_left, minutes):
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


# --------------------------------------------------------- the first weeks

def new_first_weeks(today):
    return {"since": today.isoformat(), "look": (today + dt.timedelta(days=FIRST_WEEKS_LOOK)).isoformat()}


def in_first_weeks(state):
    phase = state.get("first_weeks")
    return bool(phase) and not phase.get("ended")


def solid_points(state):
    return sum(point["status"] != "introduced" for point in state["points"].values())


def first_weeks_check(state, today, holding=None):
    """Why it is time to see whether the first weeks are over, or None. Numbers only open the check: what ends the
    first weeks is a small task done alone, because recognising 100 words does not show that they can be used."""
    if not in_first_weeks(state):
        return None
    phase = state["first_weeks"]
    if today >= date(phase["look"]):
        return "time"
    ready = holding is not None and holding >= HOLDING_WORDS and solid_points(state) >= SOLID_POINTS
    return "ready" if ready and today >= date(phase.get("wait", phase["since"])) else None


def keep_first_weeks(state, today):
    """After a check that did not end them: try again in a week when the numbers are there, look in two in any case."""
    state["first_weeks"].update({"wait": (today + dt.timedelta(days=TRY_AGAIN)).isoformat(),
                                 "look": (today + dt.timedelta(days=LOOK_AGAIN)).isoformat()})


def new_words(state, sessions, today, minutes, due=None):
    """How many words to teach in a words block of this many minutes. It is a ceiling: reviews come first."""
    if not minutes or state.get("returning") or (due or 0) >= REVIEWS_FIRST:
        return 0
    if minutes < 4:
        return WORDS_BUSY
    spent = [b["minutes"] for s in recent(sessions, today, 7) for b in s.get("blocks", []) if b["kind"] == "reviews"]
    too_long = bool(spent) and sum(spent) / len(spent) > REVIEWS_TOO_LONG
    early = days_since(state["first_weeks"]["since"], today) < WORDS_START_DAYS
    return WORDS_START if early or too_long else WORDS_LATER


def _first_weeks_blocks(minutes, state, sessions, points, shares, today, returning, sounds_left, sheet_open):
    def pattern(minutes):
        weak, fresh = fragile(state), next_point(points, state)
        lately = [p for p in state["points"].values() if not p.get("known") and days_since(p["introduced"], today) < 7]
        room = len(state["points"]) < FIRST_POINTS or len(lately) < NEW_POINTS_A_WEEK
        if fresh and room and len(weak) < MAX_FRAGILE_POINTS:
            return block("teach", minutes, "grammar", [fresh["id"]])
        older = weak[:2] or to_recall(state, today, 2) or list(state["points"])[:2]
        return block("practise", minutes, "grammar", older) if older else ear_or_mouth(minutes)

    def ear_or_mouth(minutes, leave_out=()):
        """Sounds and sentences take turns, so that sounds do not use up every day without a sheet."""
        last = next((b["kind"] for s in reversed(sessions) if s.get("length") != "short" for b in reversed(s["blocks"])
                     if b["kind"] in ("sounds", "listening", "speaking")), None)
        if last != "sounds" and "sounds" not in leave_out and sounds_due(sessions, today, sounds_left):
            return block("sounds", minutes)
        skill = least_practised(sessions, today, shares, leave_out=("grammar", "reading", "writing", *leave_out))
        return block(skill, minutes, skill)

    def last_block(minutes):
        if not sheet_open and _due("sheet", sessions, today, SHEETS_PER_WEEK, SHEET_DAYS_APART):
            return block("sheet", minutes, "writing")
        return ear_or_mouth(minutes)

    if minutes < 13:
        return [block("reviews", minutes)]
    if returning:
        start = [block("recall", 3), block("reviews", 12)]
        return start if minutes < WHOLE_PLAN else [*start, last_block(10)]
    if minutes < WHOLE_PLAN:
        grammar = max((s["date"] for s in sessions for b in s["blocks"] if b.get("skill") == "grammar"), default=None)
        if grammar is None or days_since(grammar, today) >= GRAMMAR_REST:   # or a run of busy days would teach none
            return [block("recall", 2), block("reviews", 7), pattern(6)]
        return [block("recall", 3), block("reviews", 8), block("words", 2), block("listening", 2, "listening")]
    if minutes < LONG_PLAN:
        return [block("recall", 3), block("reviews", 8), block("words", 5), pattern(6), last_block(8)]
    first = last_block(8)
    second = ear_or_mouth(8, leave_out=(first["kind"], first.get("skill")))
    return [block("recall", 4), block("reviews", 12), block("words", 6), pattern(10), first, second]


def _stretch(made, minutes):
    """Share out the time that is left, a minute at a time, up to what each block is good for."""
    while made and sum(b["minutes"] for b in made) < minutes:
        room = [b for b in made if b["minutes"] < MOST.get(b["kind"], MOST_OTHERS)]
        if not room:
            break
        for b in room[:minutes - sum(b["minutes"] for b in made)]:
            b["minutes"] += 1
    return made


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
