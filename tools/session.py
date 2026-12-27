"""Run a study session and keep the learner's progress.

The tutor calls this instead of editing files, so dates, the pace rule and the
JSON are always right. Claude Code and Codex use the same files, so a session
paused in one can go on in the other.

    python tools/session.py init --lang ko --values       set a language up
    python tools/session.py start [--length short|normal|long|full] [--minutes N]
    python tools/session.py more-words [--missed N]       the learner wants more new words: today's words to ask for,
                                                          then with --missed how many more are fine, or why not
    python tools/session.py block <number> [--minutes N]  mark a block done
    python tools/session.py save --values                 pause: {"next": "...", "note": "..."}
    python tools/session.py finish --values               {"note": "...", "reviews_left": 0}
    python tools/session.py log <talk|sounds|reviews|can-do|class|practice-test> --minutes N [--skill speaking] [--values]
    python tools/session.py taught <point> [--known]
    python tools/session.py attempt <point> pass|partial|fail [--free] [--helped] [--values]
    python tools/session.py error --values                {"wrote", "better", "why", "sure", "point"}
    python tools/session.py fixed <error-number>
    python tools/session.py pace yes|no|raise|lower
    python tools/session.py first-weeks on|keep|off       a beginner's first weeks: start, go on after a check, end
    python tools/session.py plan --values                 change goal, targets, periods or pace_question
    python tools/session.py dates [--checked --values]    {"changes": [{"id", "date", "what", ...}]}
    python tools/session.py progress [--month]

Every command accepts --lang (default: the language studied last) and --date.
--values reads learner/<lang>/input.json. tutor/formats.md describes the files.
"""

import argparse
import secrets

if __package__:
    from . import packs, plan, store
else:
    import packs
    import plan
    import store

VERSION = 1
SURE = ("certain", "likely", "ask a native")
STATUSES = ("official", "provisional", "expected")
OPEN_ERRORS_SHOWN = 2
POINTS_SHOWN = 12
PLAN = ("goal", "targets", "periods", "pace_question")
LATELY_SHOWN = 25
DAYS_AHEAD, POINTS_LOW = 42, 24      # six weeks of new words, and of four grammar points a week, must be ready in the pack
TESTS_SHOWN = 3


# -------------------------------------------------------------------- files

def files(lang):
    folder = store.learner_dir(lang)
    return {"state": folder / "state.json", "sessions": folder / "sessions.jsonl",
            "errors": folder / "errors.json", "dates": folder / "dates.json", "sounds": folder / "sounds.jsonl",
            "sheets": folder / "sheets.json"}


def load(lang):
    state = store.read_json(files(lang)["state"])
    if state is None:
        store.fail(f"{lang} has not been set up; run the setup-language workflow")
    if state.get("version") != VERSION:
        store.fail(f"learner/{lang}/state.json has version {state.get('version')}, these tools expect {VERSION}")
    return state


def save(lang, state):
    store.write_json(files(lang)["state"], state)


def sessions_of(lang):
    return store.read_lines(files(lang)["sessions"])


def errors_of(lang):
    return store.read_json(files(lang)["errors"], [])


def events_of(lang, pack):
    return plan.merge_dates(pack.exams.get("dates", []), store.read_json(files(lang)["dates"], []))


def anki_view(lang):
    """What Anki knows right now, or a reason why that is unknown. A closed Anki never stops a lesson."""
    try:
        return _cards().snapshot(lang)
    except Exception as error:  # noqa: BLE001 - a lesson must start whatever Anki does
        view = {"reachable": False, "why": str(error) or type(error).__name__}
        try:
            return {**view, **_cards().saved_pace(lang)}
        except Exception:  # noqa: BLE001
            return view


def _cards():
    if __package__:
        from . import anki
    else:
        import anki
    return anki


def running_low(pack, state, per_day):
    """What the pack will soon have no more of, while there is time to write it. None when there is enough."""
    points = sum(not point.get("outline") and plan.point_state(state, point["id"])["status"] == "new" for point in pack.points)
    try:
        words = _cards().core_left(pack)
    except (Exception, SystemExit):  # noqa: BLE001 - without the dictionary a lesson still starts
        words = None
    low = {"core_words_left": words if words is not None and words < DAYS_AHEAD * (per_day or plan.PACE) else None,
           "written_grammar_lessons_left": points if points < POINTS_LOW else None}
    return {key: value for key, value in low.items() if value is not None} or None


def sounds_next(lang, pack, today):
    """Is there a sound set to work on? The same answer as on the practice page, monthly checks included."""
    if __package__:
        from . import sounds
    else:
        import sounds
    results = store.read_lines(files(lang)["sounds"])
    return sounds.next_step(pack.sounds.get("sets", []), results, today.isoformat())[0] is not None


def sheets_of(lang):
    return store.read_json(files(lang)["sheets"], [])


def open_sheet(sheets):
    """The newest sheet that was given out and not corrected yet."""
    return next((sheet for sheet in reversed(sheets) if sheet["status"] == "open"), None)


def missed_on_sheets(sheets, count=5):
    """Answers that were missed and not right on a later sheet, newest first. An unreadable answer is not a miss."""
    missed = {}
    for sheet in sheets:
        for result in sheet.get("results", []):
            item = sheet["items"][result["item"] - 1]
            if item.get("answer") and result["result"] != "unclear":
                missed.pop(item["answer"], None)
                if result["result"] != "pass":
                    missed[item["answer"]] = {"ask": item["ask"], "answer": item["answer"], "wrote": result.get("read", ""),
                                              "date": sheet["date"]}
    return list(missed.values())[::-1][:count]


def first_weeks_view(lang, state, sessions, today, anki, resumed):
    """What the tutor needs in a beginner's first weeks: how many words, and whether this phase may be over."""
    if not plan.in_first_weeks(state):
        return None
    cards = _cards()
    days, current = plan.days_since(state["first_weeks"]["since"], today), state["open"]
    to_come = {block["kind"]: block["minutes"] for block in current["blocks"] if not block["done"]}
    taught = len(cards.taught_today(lang, today))
    words = 0 if anki.get("new_per_day") == 0 else \
        plan.new_words(state, sessions, today, to_come.get("words", 0), anki.get("due"), taught, anki.get("usual_per_day"))
    keyboard = days >= plan.KEYBOARD_AFTER and current["length"] != "short" and not state["returning"] \
        and not any(block["kind"] == "sheet" for block in current["blocks"])
    check = None if resumed or state["returning"] or not plan.room_for_check(current["blocks"]) else \
        plan.first_weeks_check(state, today, anki.get("holding"))
    view = {"week": days // 7 + 1, "new_words": words, "taught_today": taught or None, "keyboard_minutes": 2 if keyboard else None,
            "words_holding": anki.get("holding"), "points_right_later": plan.solid_points(state),
            "check": check,
            "words_taught_lately": cards.taught_lately(lang, today)[:LATELY_SHOWN]}
    return {key: value for key, value in view.items() if value not in (None, [])}


# ------------------------------------------------------------------ closing

def close_open(lang, state, today, note="", extra=None):
    """Move the open session into the history. Only blocks that were done count."""
    session = state.pop("open", None)
    if not session:
        return None
    done = [{key: block[key] for key in ("kind", "skill", "minutes", "item") if key in block}
            for block in session["blocks"] if block["done"]]
    if not done:
        return None
    entry = {"date": session["date"], "kind": "study", "id": session["id"], "length": session["length"],
             "minutes": sum(block["minutes"] for block in done), "blocks": done,
             "note": note or session.get("note", ""), **(extra or {})}
    write_once(lang, entry)        # an interrupted finish is run again
    return entry


def write_once(lang, entry):
    if not any(line.get("id") == entry["id"] for line in sessions_of(lang)):
        store.add_line(files(lang)["sessions"], entry)


def finish_logging(lang, state, tidy=False):
    """Complete a `log` that was saved in the state first. If the computer stopped halfway, the next command does it.

    tidy also removes the input that this log was made from. A newer input, for another command, stays.
    """
    entry = state.get("logging")
    if entry:
        write_once(lang, entry)
        given = store.learner_dir(lang) / store.INPUT
        if tidy and entry["note"] and given.exists():
            try:
                raw = store.read_json(given)
                same = isinstance(raw, dict) and set(raw) == {"note"} and store.text(raw, "note") == entry["note"]
            except SystemExit:
                same = False
            if same:
                store.used(lang, "")
        if entry["kind"] == "can-do":
            state["can_do_checked"] = entry["date"]
        del state["logging"]
        save(lang, state)


def add_sound_minutes(lang, minutes, today):
    """Count time on the practice page once: in today's open session if it has a sound block, else on its own."""
    with store.lock(lang):
        state = load(lang)
        session = state.get("open") or {}
        block = next((b for b in session.get("blocks", []) if b["kind"] == "sounds"), None)
        if block and session["date"] == today.isoformat():
            block["minutes"] = minutes + (block["minutes"] if block["done"] else 0)
            block["done"] = True
            save(lang, state)
        else:
            store.add_line(files(lang)["sessions"], {
                "date": today.isoformat(), "kind": "sounds", "minutes": minutes,
                "blocks": [{"kind": "sounds", "minutes": minutes}], "note": ""})


# ----------------------------------------------------------------- commands

def _only(row, allowed, where):
    unknown = sorted(set(row) - set(allowed))
    if unknown:
        store.fail(f'unknown keys in {where}: {", ".join(unknown)}. Allowed: {", ".join(allowed)}')


def checked_plan(data):
    """Refuse a plan that would break the monthly look later."""
    def rows(key, allowed):
        value = data.get(key, [])
        if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
            store.fail(f'"{key}" must be a list of objects')
        for row in value:
            _only(row, allowed, key)
        return value

    def number(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0

    for target in rows("targets", ("name", "what", "hours")):
        store.text(target, "name", 60)
        store.text(target, "what", 300)
        if target.get("hours") is not None and not number(target["hours"]):
            store.fail('"hours" of a target must be a number')
    for period in rows("periods", ("from", "to", "minutes_a_day", "hours_a_week", "what")):
        for end in ("from", "to"):
            period[end] = store.day(store.text(period, end, 10)).isoformat()
        if period["from"] > period["to"]:
            store.fail(f"the period from {period['from']} ends before it starts")
        given = [key for key in ("minutes_a_day", "hours_a_week") if period.get(key) is not None]
        if len(given) != 1 or not number(period[given[0]]):
            store.fail('each period needs either "minutes_a_day" or "hours_a_week", as a number')
    for key in ("goal", "pace_question"):
        if key in data:
            store.text(data, key)
    return data


def cmd_init(args, lang, today):
    pack = packs.Pack(lang)
    data = checked_plan(store.values(lang, args.input, (*PLAN, "first_weeks")))
    beginner = data.get("first_weeks", False)
    if not isinstance(beginner, bool):
        store.fail('"first_weeks" must be true or false')
    with store.lock(lang):
        if files(lang)["state"].exists():
            store.fail(f"{pack.name} is already set up; nothing was changed. To change the plan, use plan --values")
        save(lang, {
            "version": VERSION, "lang": lang, "setup_date": today.isoformat(),
            "goal": store.text(data, "goal"), "targets": data.get("targets", []), "periods": data.get("periods", []),
            "pace": plan.new_pace(today, data.get("pace_question")),
            "points": {}, "returning": False, "dates_checked": pack.exams.get("checked"), "can_do_checked": None,
            **({"first_weeks": plan.new_first_weeks(today)} if beginner else {}),
        })
        store.used(lang, args.input)
    print(f"{pack.name} is set up. "
          + ("The first weeks put words first: 30 minutes on normal days, 15 on busy ones. " if beginner else
             "Normal days are 30–45 minutes, busy days 15–20. ")
          + f"The first pace check is on {plan.new_pace(today)['next_check']}.")


def cmd_plan(args, lang, today):
    data = checked_plan(store.values(lang, args.input, PLAN))
    if not data:
        store.fail(f"give at least one of: {', '.join(PLAN)}")
    with store.lock(lang):
        state = load(lang)
        for key, value in data.items():
            if key == "pace_question":
                state["pace"]["question"] = value
            else:
                state[key] = value
        save(lang, state)
        store.used(lang, args.input)
    print(f"Changed: {', '.join(data)}. progress --month shows the new forecast.")


def cmd_start(args, lang, today):
    pack = packs.Pack(lang)
    anki = anki_view(lang)
    with store.lock(lang):
        state = load(lang)
        finish_logging(lang, state, tidy=True)
        training = sounds_next(lang, pack, today)   # read everything that can fail before the history changes
        left_over, old = "", state.get("open")
        if old and old["date"] != today.isoformat():
            left_over = " ".join(filter(None, [old["note"], old["next"] and f"Next: {old['next']}"])) \
                or old.get("left_over", "")   # two unfinished days in a row must not lose it
            close_open(lang, state, today, note=f"{left_over} (Not closed on the day; only finished blocks were kept.)".strip())
        sessions, sheets = sessions_of(lang), sheets_of(lang)
        resumed = bool(state.get("open"))
        reviews = (anki.get("due"), anki.get("late"), anki.get("usual_per_day"))

        def planned(length):
            return plan.blocks(length, state, sessions, pack.points, pack.focus, today,
                               state["returning"], training, args.minutes, open_sheet(sheets) is not None)

        if not resumed:
            state["returning"] = plan.is_return(state, sessions, today, *reviews)
            length = plan.pick_length(state["pace"], args.length, args.minutes)
            state["open"] = {
                "id": secrets.token_hex(4), "date": today.isoformat(), "length": length, "next": "", "note": "", "left_over": left_over,
                "blocks": planned(length),
            }
        else:
            if not state["returning"] and plan.is_backlog(*reviews):     # Anki was closed before, or synced since
                state["returning"] = True
                state["open"]["next"] = ""       # it may name a block that is gone now
                state["open"]["blocks"] = plan.lighten(state["open"]["blocks"], planned(state["open"]["length"]))
            if args.minutes or args.length:      # back with less time than the plan needs
                state["open"]["blocks"] = plan.fit(state["open"]["blocks"],
                                                   args.minutes or plan.usual_minutes(state, args.length)[1])
        save(lang, state)

    events = events_of(lang, pack)
    current = state["open"]
    taught = [item for block in current["blocks"] for item in block.get("item", [])]
    recall = plan.to_recall(state, today, {"short": 1, "normal": 2, "long": 3, "full": 4}[current["length"]])
    errors = errors_of(lang)
    ask = None if resumed else plan.pace_question(state["pace"], today)
    quiet = resumed or state["returning"] or ask
    view = {
        "language": pack.name, "date": today.isoformat(), "resumed": resumed, "length": current["length"],
        "blocks": [{"number": i, **block} for i, block in enumerate(current["blocks"], 1)],
        "continue_from": current["next"], "note": current["note"], "left_over": current.get("left_over"),
        "days_since_last": plan.gap(sessions, today),
        "active_days_of_last_7": plan.active_days(sessions, today, 7),
        "light_mode": state["returning"],
        "new_words_paused": anki.get("new_per_day") == 0,
        "ask_pace": ask,
        "suggest_more_time_because": None if quiet else plan.room_to_grow(state["pace"], events, today),
        "check_dates_online": _older(state["dates_checked"], today, plan.DATES_EVERY) and bool(events),
        # The first weeks have a check of their own.
        "can_do_check_due": not plan.in_first_weeks(state) and _can_do_due(state, today)
                            and plan.room_for_check(current["blocks"]) and _can_do(pack, state) is not None,
        "first_weeks": first_weeks_view(lang, state, sessions, today, anki, resumed),
        "pack_running_low": running_low(pack, state, anki.get("usual_per_day")),
        "sheet_to_correct": _sheet(open_sheet(sheets)),
        "missed_on_sheets": missed_on_sheets(sheets),
        "coming_dates": [_event(event) for event in plan.upcoming(events, today)][:5],
        "recall_points": [{"id": name, "form": (pack.point(name) or {}).get("form", name),
                           "status": state["points"][name]["status"]} for name in recall],
        "recall_errors": plan.errors_to_revisit(errors, today, OPEN_ERRORS_SHOWN),
        "points": {name: pack.point(name) for name in taught},
        # A can-do note is the learner's whole text and a test's note its score, not a plan for the next session.
        "last_note": next((s["note"] for s in reversed(sessions) if s.get("note") and s["kind"] not in ("can-do", "practice-test")), ""),
        "anki": anki,
    }
    store.show({key: value for key, value in view.items() if value not in (None, "", [], {}, False)})


def _sheet(sheet):
    return sheet and {key: sheet[key] for key in ("id", "date", "title")}


def _older(checked, today, days):
    return checked is None or plan.days_since(checked, today) >= days


def _can_do_due(state, today):
    return _older(state["can_do_checked"] or state["setup_date"], today, plan.MONTHLY)


def _when(event):
    return event["date"] + (f" to {event['end']}" if event.get("end") else "")


def _event(event):
    keep = ("id", "date", "end", "what", "status")
    return {key: event[key] for key in keep if event.get(key)}


def cmd_more_words(args, lang, today):
    state, anki = load(lang), anki_view(lang)
    first = plan.in_first_weeks(state)
    words = _cards().taught_today(lang, today) if first else anki.get("new_words_today", [])
    if args.missed is None:
        if not first and not anki.get("reachable"):
            return print(f"Not now: Anki could not be read ({anki.get('why', 'closed')}).")
        if not words:
            return print("No new words yet today. The words of the day come first, and extra words after them.")
        return print(f"New today: {'; '.join(words)}. Ask for them from memory, without showing this list. "
                     "Then run this again with --missed <how many did not come back>.")
    taught = len(words) if first else anki.get("new_seen_today", 0)
    count, why = plan.more_words(state, sessions_of(lang), today, taught, args.missed, anki.get("due"),
                                 anki.get("unseen", 0) + anki.get("waiting_to_send", 0), anki.get("usual_per_day") or plan.PACE,
                                 anki.get("new_today", 0))
    if anki.get("new_per_day") == 0:
        count, why = 0, "new words are paused"
    if not count:
        return print(f"Not now: {why}. The extra time can go to listening, reading, speaking or the words of the last days.")
    print(f"Yes: up to {count} more words today. " + ("That is the number of cards for this time, so a word they knew already takes a place too. Teach them, then run core with the same --count." if first else
          f"The learner opens the deck in Anki and chooses Custom Study > Increase today's new card limit > {count}. It is for today only."))


def cmd_block(args, lang, today):
    with store.lock(lang):
        state = load(lang)
        session = state.get("open") or store.fail("no session is open; run start first")
        if not 1 <= args.number <= len(session["blocks"]):
            store.fail(f"there are {len(session['blocks'])} blocks in this session")
        block = session["blocks"][args.number - 1]
        block["done"] = True
        if args.minutes is not None:
            block["minutes"] = args.minutes
        save(lang, state)
    left = [f"{i} {b['kind']}" for i, b in enumerate(session["blocks"], 1) if not b["done"]]
    print("Saved. " + (f"Still open: {', '.join(left)}." if left else "All blocks are done; run finish."))


def cmd_save(args, lang, today):
    data = store.values(lang, args.input, ("next", "note"))
    with store.lock(lang):
        state = load(lang)
        session = state.get("open") or store.fail("no session is open; run start first")
        for key in ("next", "note"):
            if key in data:
                session[key] = store.text(data, key, required=False)
        save(lang, state)
        store.used(lang, args.input)
    print("Saved. This session can go on later today, in either assistant.")


def cmd_finish(args, lang, today):
    data = store.values(lang, args.input, ("note", "reviews_left"))
    left = data.get("reviews_left")
    if left is not None and (not isinstance(left, int) or left < 0):
        store.fail('"reviews_left" must be a whole number')
    note = store.text(data, "note", required=False)
    with store.lock(lang):
        state = load(lang)
        if not state.get("open"):
            store.fail("no session is open")
        entry = close_open(lang, state, today, note, {} if left is None else {"reviews_left": left})
        returning = state["returning"]
        if left is not None and returning:
            state["returning"] = left > plan.BACKLOG_LEAVE
        save(lang, state)
        store.used(lang, args.input)
    if returning and not state["returning"]:
        print("Light mode is over. If new words were paused, run: python tools/anki.py new-per-day on")
    elif returning and left is None:
        print('Light mode stays on, because "reviews_left" was not given.')
    if not entry:
        print("Closed. No block was marked done, so this day does not count as a study day.")
        return
    print(f"Saved {entry['minutes']} minutes. "
          f"Active days in the last 7: {plan.active_days(sessions_of(lang), today, 7)} (goal 5).")


def cmd_log(args, lang, today):
    data = store.values(lang, args.input, ("note",)) if args.values else {}
    block = {"kind": args.kind, "minutes": args.minutes}
    if args.skill:
        block["skill"] = args.skill
    with store.lock(lang):
        state = load(lang)
        entry = {"date": today.isoformat(), "kind": args.kind, "minutes": args.minutes, "blocks": [block],
                 "note": store.text(data, "note", required=args.kind == "practice-test")}
        begun = state.get("logging") or {}
        if {**begun, "id": ""} != {**entry, "id": ""}:      # or else it is the same command again, after it broke off
            finish_logging(lang, state, tidy=not args.values)
            state["logging"] = {**entry, "id": secrets.token_hex(4)}
            save(lang, state)
        write_once(lang, state["logging"])
        if args.values:
            store.used(lang, args.input)
        finish_logging(lang, state)
    print(f"Saved {args.minutes} minutes of {args.kind}.")


def cmd_taught(args, lang, today):
    pack = packs.Pack(lang)
    with store.lock(lang):
        state = load(lang)
        for name in args.points:
            if not pack.point(name):
                store.fail(f"there is no grammar point {name} in languages/{lang}/path.json")
            plan.introduce(state, name, today, args.known)
        fresh = plan.next_point(pack.points, state) if args.known else None
        replaced = [b for b in (state.get("open") or {}).get("blocks", [])
                    if fresh and b["kind"] == "teach" and not b["done"] and b["item"][0] in args.points]
        for block in replaced:
            block["item"] = [fresh["id"]]
        save(lang, state)
    print("Saved: " + ", ".join(f"{name} is {state['points'][name]['status']}" for name in args.points) + ".")
    if replaced:
        print(f"This session now teaches {fresh['id']}: {fresh['form']} ({fresh['meaning']}).")


def cmd_attempt(args, lang, today):
    data = store.values(lang, args.input, ("evidence",)) if args.values else {}
    with store.lock(lang):
        state = load(lang)
        if args.point not in state["points"]:
            store.fail(f"{args.point} has not been taught yet; run taught {args.point} first")
        before = state["points"][args.point]["status"]
        point = plan.attempt(state, args.point, args.result, today, args.free, args.helped,
                             store.text(data, "evidence", limit=500, required=False))
        save(lang, state)
        if args.values:
            store.used(lang, args.input)
    change = f"{before} -> {point['status']}" if before != point["status"] else f"still {point['status']}"
    print(f"{args.point}: {args.result}, {change}.")


def cmd_error(args, lang, today):
    data = store.values(lang, args.input, ("wrote", "better", "why", "sure", "point"))
    wrote, better = store.text(data, "wrote", 500), store.text(data, "better", 500)
    sure = data.get("sure")
    if sure not in SURE:
        store.fail(f'"sure" must be one of: {", ".join(SURE)}')
    with store.lock(lang):
        errors = errors_of(lang)
        point = data.get("point", "")
        same = next((e for e in errors if not e.get("fixed")
                     and (e["wrote"], e["better"], e["point"]) == (wrote, better, point)), None)
        if same:
            same.update({"times": same["times"] + 1, "last": today.isoformat()})
        else:
            same = {"number": max((e["number"] for e in errors), default=0) + 1, "wrote": wrote, "better": better,
                    "why": store.text(data, "why", 300), "sure": sure, "point": point,
                    "times": 1, "first": today.isoformat(), "last": today.isoformat()}
            errors.append(same)
        store.write_json(files(lang)["errors"], errors)
        store.used(lang, args.input)
    print(f"Saved as error {same['number']}, seen {same['times']} time(s).")


def cmd_fixed(args, lang, today):
    with store.lock(lang):
        errors = errors_of(lang)
        found = next((e for e in errors if e["number"] == args.number), None) or store.fail("no such error number")
        found["fixed"] = today.isoformat()
        store.write_json(files(lang)["errors"], errors)
    print(f"Error {args.number} is closed.")


def cmd_pace(args, lang, today):
    with store.lock(lang):
        state = load(lang)
        asked, answer = plan.pace_question(state["pace"], today), args.answer
        if answer == "no" and not asked and plan.room_to_grow(state["pace"], events_of(lang, packs.Pack(lang)), today):
            asked, answer = True, "not now"   # to the suggestion after a busy period, which is not the two-week question
        if answer in ("yes", "no") and not asked:
            store.fail("no pace question is due. If the learner asked for a change, use raise or lower")
        state["pace"] = plan.answer_pace(state["pace"], answer, today)
        save(lang, state)
    pace = state["pace"]
    print(f"Normal days are now {_usual(state)} minutes. "
          + (f"Next check on {pace['next_check']}." if pace["next_check"] else "No further check is planned."))


def _usual(state):
    low, high = plan.usual_minutes(state, state["pace"]["normal"])
    return str(low) if low == high else f"{low}–{high}"


def cmd_first_weeks(args, lang, today):
    with store.lock(lang):
        state = load(lang)
        running = plan.in_first_weeks(state)
        if args.answer == "on" and not running:
            state["first_weeks"] = plan.new_first_weeks(today)
        elif args.answer == "on":
            store.fail("the first weeks are already running; to go on after a check, use keep")
        elif not running:
            store.fail("the first weeks are not running")
        elif args.answer == "keep":
            plan.keep_first_weeks(state, today)
        else:
            state["first_weeks"]["ended"] = today.isoformat()
        save(lang, state)
    print({"on": "From the next session, words come first: 30 minutes on normal days, 15 on busy ones.",
           "keep": f"The first weeks go on. The next look is on {state['first_weeks'].get('look')} at the latest.",
           "off": "The first weeks are over. The next session follows the normal plan. From now on words arrive in Anki "
                  "without a lesson. Ask the learner how many new words a day they want, as described in tutor/method.md under "
                  "Words, then run: python tools/anki.py new-per-day <N>, core --count 50, push."}[args.answer])


def cmd_dates(args, lang, today):
    pack = packs.Pack(lang)
    if not args.checked:
        for event in plan.upcoming(events_of(lang, pack), today, days=400):
            print(f"{event['id']}: {_when(event)}  {event['what']} [{event.get('status', 'provisional')}]")
        for source in pack.exams.get("sources", []):
            print(f"source: {source['name']} {source['url']}")
        return
    changes = store.values(lang, args.input, ("changes",)).get("changes", [])
    if not isinstance(changes, list) or not all(isinstance(change, dict) for change in changes):
        store.fail('"changes" must be a list of objects')
    known = {event["id"]: event for event in events_of(lang, pack)}
    for change in changes:
        _check_change(change, known.get(change.get("id")))
    with store.lock(lang):
        state = load(lang)
        own = {event["id"]: event for event in store.read_json(files(lang)["dates"], [])}
        for change in changes:
            own[change["id"]] = {**own.get(change["id"], {}), **change, "checked": today.isoformat()}
        store.write_json(files(lang)["dates"], list(own.values()))
        state["dates_checked"] = today.isoformat()
        save(lang, state)
        store.used(lang, args.input)
    print(f"Saved {len(changes)} changed date(s). The next check is in two weeks.")


def _check_change(change, old):
    """A wrong date here would stay unnoticed until the event is close, or hide it."""
    name = change.get("id")
    if not isinstance(name, str) or not packs.POINT_ID.fullmatch(name):
        store.fail("each change needs an id in lowercase letters, digits and hyphens")
    _only(change, ("id", "date", "end", "what", "status", "source", "frees_time"), name)
    if change.get("status", STATUSES[0]) not in STATUSES:
        store.fail(f'the status of {name} must be one of: {", ".join(STATUSES)}')
    if old is None and not (change.get("what") and change.get("date")):
        store.fail(f'{name} is new, so it needs "what" and "date". The known ids are listed by: session.py dates')
    if not str(change.get("source", "")).startswith("https://"):
        store.fail(f"{name} needs the https source it was read from")
    for key in ("date", "end"):
        if change.get(key):
            change[key] = store.day(store.text(change, key, 10)).isoformat()
    if "date" in change and not change["date"]:
        change["end"] = None   # cancelled: an old end would hide the event if it comes back
    old = old or {}
    first = change.get("date") or old["date"]
    if old.get("end") and "end" not in change and first != old["date"]:
        store.fail(f'{name} ran until {old["end"]}. Give its new "end" too, or null if it is one day')
    last = change["end"] if "end" in change else old.get("end")
    if last and last < first:
        store.fail(f"{name} would end on {last}, before it starts on {first}")


def cmd_progress(args, lang, today):
    pack = packs.Pack(lang)
    state, sessions, errors = load(lang), sessions_of(lang), errors_of(lang)
    counts = {status: 0 for status in ("introduced", "controlled", "used")}
    for point in state["points"].values():
        counts[point["status"]] += 1
    skills = plan.minutes_by(plan.recent(sessions, today, plan.WINDOW_DAYS), "skill")
    anki = anki_view(lang)
    print(f"{pack.name}, {today.isoformat()}")
    print(f"Active days: {plan.active_days(sessions, today, 7)} of the last 7 (goal 5), "
          f"{plan.active_days(sessions, today, 28)} of the last 28")
    if anki.get("reachable"):
        print(f"Words: {anki['known']} known, {anki['learning']} being learned, {anki['unseen']} waiting; "
              f"{anki['due']} reviews due now")
        if anki.get("new_per_day") == 0:
            print("New words are paused. To start them again: python tools/anki.py new-per-day on")
    else:
        print(f"Words: Anki could not be read ({anki.get('why', 'closed')})")
    print(f"Grammar: {counts['used']} used on your own, {counts['controlled']} controlled, "
          f"{counts['introduced']} just introduced, of {len(pack.points)} on the path")
    for status in reversed(counts):
        names = [name for name, point in state["points"].items() if point["status"] == status][::-1]
        if names:
            more = f"; and {len(names) - POINTS_SHOWN} older ones" if len(names) > POINTS_SHOWN else ""
            print(f"  {status}: " + "; ".join(f"{name} ({(pack.point(name) or {}).get('form', name)})"
                                              for name in names[:POINTS_SHOWN]) + more)
    print(f"Open mistakes: {sum(not e.get('fixed') for e in errors)}")
    print("Last two weeks: " + (", ".join(f"{skill} {minutes} min" for skill, minutes in
                                          sorted(skills.items(), key=lambda kv: -kv[1])) or "no skill practice yet"))
    if plan.in_first_weeks(state):
        print(f"First weeks, since {state['first_weeks']['since']}: {anki.get('holding', '?')} of {plan.HOLDING_WORDS} words "
              f"holding, {plan.solid_points(state)} of {plan.SOLID_POINTS} grammar points right on a later day")
    missed = missed_on_sheets(sheets_of(lang))
    if missed:
        print("Missed on sheets: " + ", ".join(item["answer"] for item in missed))
    pace = state["pace"]
    print(f"Pace: {_usual(state)} minutes on normal days"
          + (f", next check {pace['next_check']}" if pace["next_check"] else ""))
    fresh = plan.next_point(pack.points, state)
    if fresh:
        print(f"Next grammar point: {fresh['id']}: {fresh['form']} ({fresh['meaning']})")
    for event in plan.upcoming(events_of(lang, pack), today)[:4]:
        print(f"Coming: {_when(event)}  {event['what']} [{event.get('status', 'provisional')}]")
    if not args.month:
        return

    hours = sum(s["minutes"] for s in sessions) / 60
    print(f"\nHours so far: {hours:.1f}")
    for line in plan.forecast(hours, state["periods"], today):
        print(f"  by {line['until']}: about {line['total']} h ({line['what']}, +{line['adds']} h)")
    for target in state["targets"]:
        print(f"  {target['name']}: {target['what']}" + (f", about {target['hours']} h" if target.get("hours") else ""))
    print("This is a forecast from planned time, not a measurement. The can-do check is the measurement.")
    low = running_low(pack, state, anki.get("usual_per_day"))
    if low:
        print("The pack is running low: " + ", ".join(f"{value} {key.replace('_', ' ')}" for key, value in low.items()))
    tests = [s for s in sessions if s["kind"] == "practice-test"][-TESTS_SHOWN:]
    for test in tests:
        print(f"Practice test {test['date']}: {test['note']}")
    advice = pack.exams.get("practice_tests")
    if advice and not tests:
        print(f"No practice test yet. {advice}")
    task = _can_do(pack, state)
    if task:
        print(f"Can-do check, without help: {task['task']}")
    elif pack.path.get("can_do"):
        missing = [name for name in pack.path["can_do"][0]["points"] if name not in state["points"]]
        print(f"No can-do task is ready yet. The first one still needs: {', '.join(missing)}")


def _can_do(pack, state):
    """The hardest task whose grammar has been taught."""
    ready = [task for task in pack.path.get("can_do", [])
             if all(name in state["points"] for name in task.get("points", []))]
    return ready[-1] if ready else None


# --------------------------------------------------------------------- main

def build_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name, run, needs_values=False):
        sub = commands.add_parser(name)
        sub.add_argument("--lang")
        sub.add_argument("--date", help="stand in for today, as YYYY-MM-DD")
        sub.add_argument("--values", action="store_true", default=needs_values,
                         help="read learner/<lang>/input.json")
        sub.add_argument("--input", default="", help="read another JSON file instead")
        sub.set_defaults(run=run)
        return sub

    add("init", cmd_init, True)
    sub = add("start", cmd_start)
    sub.add_argument("--length", choices=tuple(plan.LENGTHS))
    sub.add_argument("--minutes", type=_minutes)
    add("more-words", cmd_more_words).add_argument("--missed", type=_count,
                                                   help="how many of today's new words did not come back; leave it out to see the words")
    sub = add("block", cmd_block)
    sub.add_argument("number", type=int)
    sub.add_argument("--minutes", type=_minutes)
    add("save", cmd_save, True)
    add("finish", cmd_finish, True)
    sub = add("log", cmd_log)
    sub.add_argument("kind", choices=("talk", "sounds", "reviews", "can-do", "class", "practice-test"))
    sub.add_argument("--minutes", type=_minutes, required=True)
    sub.add_argument("--skill", choices=packs.SKILLS)
    sub = add("taught", cmd_taught)
    sub.add_argument("points", nargs="+")
    sub.add_argument("--known", action="store_true", help="already used correctly at placement")
    sub = add("attempt", cmd_attempt)
    sub.add_argument("point")
    sub.add_argument("result", choices=("pass", "partial", "fail"))
    sub.add_argument("--free", action="store_true", help="in the learner's own message, not an exercise on this point")
    sub.add_argument("--helped", action="store_true", help="after a hint or a model")
    add("error", cmd_error, True)
    add("fixed", cmd_fixed).add_argument("number", type=int)
    add("pace", cmd_pace).add_argument("answer", choices=("yes", "no", "raise", "lower"))
    add("first-weeks", cmd_first_weeks).add_argument("answer", choices=("on", "keep", "off"))
    add("plan", cmd_plan, True)
    add("dates", cmd_dates).add_argument("--checked", action="store_true")
    add("progress", cmd_progress).add_argument("--month", action="store_true")
    return parser


def _count(value):
    if int(value) < 0:
        raise ValueError
    return int(value)


def _minutes(value):
    number = int(value)
    if not 1 <= number <= 300:
        raise argparse.ArgumentTypeError("minutes must be between 1 and 300")
    return number


def main(argv=None):
    store.utf8()
    args = build_parser().parse_args(argv)
    if args.input:
        args.values = True
    args.run(args, store.choose_language(args.lang), store.day(args.date))


if __name__ == "__main__":
    main()
