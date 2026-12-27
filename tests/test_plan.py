"""The teaching decisions: pace, breaks, balance and what counts as learned."""

import datetime as dt
import unittest

from tests import PATH
from tools import plan

START = dt.date(2026, 12, 23)
SHARES = {"grammar": .45, "listening": .17, "reading": .15, "writing": .12, "speaking": .11}


def day(offset):
    return START + dt.timedelta(days=offset)


def study(offset, *blocks):
    return {"date": day(offset).isoformat(), "blocks": [dict(zip(("kind", "skill", "minutes"), b)) for b in blocks]}


class PaceTests(unittest.TestCase):
    def test_the_question_waits_two_weeks_and_keeps_the_learners_words(self):
        pace = plan.new_pace(START, "Has your workload eased?")
        self.assertIsNone(plan.pace_question(pace, day(13)))
        self.assertEqual(plan.pace_question(pace, day(14)), "Has your workload eased?")
        self.assertEqual(plan.pace_question(pace, day(40)), "Has your workload eased?")

    def test_yes_starts_a_trial_and_then_asks_whether_to_keep_it(self):
        pace = plan.answer_pace(plan.new_pace(START), "yes", day(14))
        self.assertEqual((pace["normal"], pace["stage"]), ("long", "trial"))
        self.assertIsNone(plan.pace_question(pace, day(27)))
        self.assertEqual(plan.pace_question(pace, day(28)), plan.KEEP_QUESTION)
        kept = plan.answer_pace(pace, "yes", day(28))
        self.assertEqual((kept["normal"], kept["next_check"]), ("long", None))
        back = plan.answer_pace(pace, "no", day(28))
        self.assertEqual((back["normal"], back["stage"], back["next_check"]), ("normal", "start", day(42).isoformat()))

    def test_no_keeps_the_pace_and_asks_again_in_two_weeks(self):
        pace = plan.answer_pace(plan.new_pace(START), "no", day(16))
        self.assertEqual((pace["normal"], pace["next_check"]), ("normal", day(30).isoformat()))
        later = plan.answer_pace(plan.new_pace(START), "not now", day(3))     # to the suggestion, not to the question
        self.assertEqual(later["next_check"], day(14).isoformat())

    def test_the_learner_can_change_it_at_any_time(self):
        pace = plan.answer_pace(plan.new_pace(START), "raise", day(3))
        self.assertEqual((pace["normal"], pace["stage"]), ("long", "trial"))
        self.assertEqual(plan.answer_pace(pace, "lower", day(5))["normal"], "normal")

    def test_a_normal_day_follows_the_pace_and_a_busy_day_stays_short(self):
        raised = plan.answer_pace(plan.new_pace(START), "raise", START)
        self.assertEqual(plan.pick_length(plan.new_pace(START)), "normal")
        self.assertEqual(plan.pick_length(raised, "normal"), "long")
        self.assertEqual(plan.pick_length(raised, "short"), "short")
        self.assertEqual([plan.pick_length(raised, minutes=m) for m in (15, 24, 40, 60)],
                         ["short", "short", "normal", "long"])


class BreakTests(unittest.TestCase):
    def test_light_mode_starts_after_a_gap_and_ends_when_reviews_are_clear(self):
        history = [study(0, ("reviews", None, 10))]
        self.assertFalse(plan.is_return({}, history, day(3)))
        self.assertTrue(plan.is_return({}, history, day(4)))
        history.append(study(4, ("reviews", None, 10)))
        self.assertTrue(plan.is_return({"returning": True}, history, day(5), due=60))
        self.assertTrue(plan.is_return({"returning": True}, history, day(5), due=None))
        self.assertFalse(plan.is_return({"returning": True}, history, day(5), due=10))

    def test_a_large_backlog_also_starts_it_and_a_first_day_does_not(self):
        self.assertTrue(plan.is_return({}, [study(0)], day(1), due=150))
        self.assertFalse(plan.is_return({}, [], START, due=None))

    def test_a_full_day_of_a_faster_pace_is_not_a_backlog(self):
        def light(due, late, per_day, state=()):
            return plan.is_return(dict(state), [study(0)], day(1), due, late, per_day)
        self.assertEqual([light(110, 0, 15), light(140, 149, 15), light(150, 150, 15), light(300, 0, 15)], [False, False, True, True])
        self.assertEqual([light(60, 49, 2), light(60, 50, 2)], [False, True])          # never for a handful of cards
        returning = {"returning": True}
        self.assertEqual([light(90, 10, 15, returning), light(90, 40, 15, returning), light(300, 0, 15, returning)], [False, True, True])

    def test_the_practice_page_before_study_does_not_end_the_break(self):
        page = {"date": day(17).isoformat(), "kind": "sounds", "blocks": []}
        self.assertTrue(plan.is_return({}, [study(0), page], day(17)))
        talks = [{"date": day(n).isoformat(), "kind": "talk", "blocks": []} for n in (1, 2, 3)]
        self.assertFalse(plan.is_return({}, [study(0), *talks], day(4)))

    def test_light_mode_teaches_nothing_new(self):
        for length in plan.LENGTHS:
            made = plan.blocks(length, {"points": {}}, [], PATH["points"], SHARES, START, returning=True, sounds_left=True)
            self.assertNotIn("teach", [b["kind"] for b in made])


class BlockTests(unittest.TestCase):
    def make(self, length, state=None, history=(), **options):
        return plan.blocks(length, state or {"points": {}}, list(history), PATH["points"], SHARES, START, **options)

    def test_every_length_fits_its_promise(self):
        for sounds in (True, False):
            for length, (low, high) in plan.LENGTHS.items():
                total = sum(b["minutes"] for b in self.make(length, sounds_left=sounds))
                self.assertTrue(low <= total <= high, f"{length} takes {total}")

    def test_a_full_day_reaches_every_skill(self):
        self.assertEqual([plan.pick_length(plan.new_pace(START), None, n) for n in (74, 75, 120)], ["long", "full", "full"])
        made = self.make("full", sounds_left=True)
        self.assertEqual([b["kind"] for b in made if b["kind"] in ("teach", "listening", "reading", "writing", "sounds")],
                         ["teach", "listening", "reading", "writing", "sounds"])
        self.assertIn("speaking", [b.get("skill") for b in self.make("full")])

    def test_a_full_day_reaches_every_skill_whatever_leads_it(self):
        state = {"points": {}}
        for name in ("a", "b", "c"):
            plan.introduce(state, name, day(-9))
            state["points"][name]["status"] = "used"
        led = set()
        for skill in SHARES:
            for sounds in (True, False):
                made = self.make("full", state, [study(-3, *[("task", other, 1000 * share) for other, share in SHARES.items() if other != skill])], sounds_left=sounds)
                led.add(made[2]["skill"])
                skills = [b["skill"] for b in made if "skill" in b]
                self.assertLessEqual({"listening", "reading", "writing", "speaking"}, set(skills))
                self.assertEqual(len(skills), len(set(skills)))
                self.assertEqual("sounds" in [b["kind"] for b in made], sounds)
                self.assertTrue(90 <= sum(b["minutes"] for b in made) <= 120, made)
        self.assertEqual(led, set(SHARES))

    def test_a_day_has_one_new_point(self):
        state = {"points": {}}
        plan.introduce(state, "a", START)
        for length in plan.LENGTHS:
            self.assertNotIn("teach", [b["kind"] for b in self.make(length, state)])
        known = {"points": {}}
        plan.introduce(known, "a", START, known=True)
        self.assertIn("teach", [b["kind"] for b in self.make("normal", known)])      # found at placement, not taught

    def test_a_number_of_minutes_is_kept(self):
        for minutes in range(1, 91):
            for sounds in (True, False):
                for returning in (True, False):
                    length = plan.pick_length(plan.new_pace(START), None, minutes)
                    made = self.make(length, sounds_left=sounds, returning=returning, minutes=minutes)
                    self.assertLessEqual(sum(b["minutes"] for b in made), minutes, (minutes, made))
                    self.assertTrue(minutes < 5 or all(b["minutes"] >= 2 for b in made), made)
        for minutes in range(13, 31):                       # all of it is used, and a short day still teaches
            made = self.make(plan.pick_length(plan.new_pace(START), None, minutes), minutes=minutes)
            self.assertEqual(sum(b["minutes"] for b in made), minutes)
            self.assertIn("teach", [b["kind"] for b in made])

    def test_a_paused_session_is_cut_to_the_time_that_is_left(self):
        for length in plan.LENGTHS:
            for sounds in (True, False):
                whole = self.make(length, sounds_left=sounds)
                for finished in range(len(whole)):
                    for minutes in range(1, 61):
                        paused = [{**block, "done": i < finished} for i, block in enumerate(whole)]
                        before = [dict(block) for block in paused]
                        made = plan.fit(paused, minutes)
                        self.assertEqual(paused, before)
                        self.assertEqual(made[:finished], paused[:finished])
                        self.assertTrue(1 <= sum(b["minutes"] for b in made[finished:]) <= minutes, (minutes, made))
                        self.assertTrue(all(b["minutes"] > 0 for b in made))
                        if minutes >= sum(b["minutes"] for b in paused[finished:]):
                            self.assertEqual(made, paused)
        left = plan.fit([{**block, "done": i < 1} for i, block in enumerate(self.make("normal"))], 15)
        self.assertEqual([b["kind"] for b in left], ["reviews", "recall", "teach", "close"])

    def test_the_first_points_come_before_the_balance(self):
        sessions, state = [], {"points": {}}
        for offset in range(3):
            made = self.make("normal", state, sessions)
            self.assertEqual(made[2]["kind"], "teach")
            plan.introduce(state, made[2]["item"][0], day(offset - 3))
            sessions.append({"date": day(offset - 3).isoformat(), "blocks": made})
        self.assertNotEqual(self.make("normal", state, sessions)[2].get("skill"), "grammar")

    def test_short_days_teach_grammar_too(self):
        state, sessions = {"points": {}}, []
        for offset in range(20):
            today = START + dt.timedelta(days=offset)
            made = plan.blocks("short", state, sessions, PATH["points"], SHARES, today)
            for block in made:
                if block["kind"] == "teach":
                    plan.introduce(state, block["item"][0], today)
                    plan.attempt(state, block["item"][0], "pass", today + dt.timedelta(days=1))
            sessions.append({"date": today.isoformat(), "blocks": made})
        self.assertEqual(sessions[0]["blocks"][1]["kind"], "teach")
        self.assertGreater(len(state["points"]), 2)
        self.assertEqual(sum(b["minutes"] for b in plan.blocks("short", state, sessions, PATH["points"], SHARES, START, minutes=26)), 26)
        self.assertEqual(plan.pick_length({"normal": "normal"}, minutes=26), "short")

    def test_ten_minutes_is_reviews_only(self):
        self.assertEqual([b["kind"] for b in self.make("short", minutes=10)], ["reviews"])

    def test_a_first_normal_session_teaches_the_first_point(self):
        made = self.make("normal")
        self.assertEqual([b["kind"] for b in made], ["reviews", "recall", "teach", "task", "close"])
        self.assertEqual(made[2]["item"], ["gender"])

    def test_new_grammar_waits_while_too_much_is_fragile(self):
        state = {"points": {}}
        for i, name in enumerate(("gender", "plural", "past")):
            plan.introduce(state, name, day(i - 5))
        focus = self.make("normal", state)[2]
        self.assertEqual((focus["kind"], focus["item"]), ("practise", ["gender", "plural"]))

    def test_sounds_come_up_to_three_times_a_week_never_two_days_running(self):
        self.assertTrue(plan.sounds_due([], START, ["x"]))
        self.assertFalse(plan.sounds_due([], START, []))
        self.assertFalse(plan.sounds_due([study(-1, ("sounds", None, 10))], START, ["x"]))
        self.assertTrue(plan.sounds_due([study(-2, ("sounds", None, 10))], START, ["x"]))
        three = [study(-d, ("sounds", None, 10)) for d in (2, 4, 6)]
        self.assertFalse(plan.sounds_due(three, START, ["x"]))

    def test_a_pack_with_one_skill_besides_grammar_can_be_studied(self):
        shares = {"grammar": 0.6, "reading": 0.4, "listening": 0, "writing": 0, "speaking": 0}
        state, focus = {"points": {}}, set()
        for name in [f"p{n}" for n in range(plan.FIRST_POINTS)]:
            plan.introduce(state, name, day(-30))
            state["points"][name]["status"] = "used"
        for sessions in ([], [study(-1, ("teach", "grammar", 30))], [study(-1, ("reading", "reading", 30))]):
            for length in ("short", "normal", "long"):
                made = plan.blocks(length, state, sessions, PATH["points"], shares, START)
                focus.add(made[1 if length == "short" else 2]["skill"])
                self.assertEqual([b["skill"] for b in made if b["kind"] == "task"], [] if length == "short" else ["reading"])
        self.assertEqual(focus, {"grammar", "reading"})

    def test_a_month_of_sessions_reaches_every_skill(self):
        state, history, taught = {"points": {}}, [], [{"id": f"p{i}"} for i in range(40)]
        for offset in range(28):
            if offset % 7 > 4:
                continue
            made = plan.blocks("normal", state, history, taught, SHARES, day(offset), sounds_left=True)
            for b in made:
                if b["kind"] == "teach":
                    plan.introduce(state, b["item"][0], day(offset))
                if b["kind"] == "recall":
                    for name in plan.to_recall(state, day(offset), 2):
                        plan.attempt(state, name, "pass", day(offset))
            history.append({"date": day(offset).isoformat(), "blocks": made})
        minutes = plan.minutes_by(history, "skill")
        self.assertEqual(set(minutes), set(SHARES))
        self.assertGreaterEqual(len(state["points"]), 8)
        self.assertGreaterEqual(plan.minutes_by(history, "kind")["sounds"], 80)


class FirstWeeksTests(unittest.TestCase):
    """A beginner's first weeks: words lead, busy days stay small, and numbers alone never end the phase."""

    def setUp(self):
        self.state = {"points": {}, "first_weeks": plan.new_first_weeks(START)}

    def make(self, length, history=(), today=START, points=PATH["points"], **options):
        return plan.blocks(length, self.state, list(history), points, SHARES, today, **options)

    def test_the_agreed_days_take_30_and_15_minutes(self):
        normal = self.make("normal")
        self.assertEqual([(b["kind"], b["minutes"]) for b in normal],
                         [("recall", 3), ("reviews", 8), ("words", 5), ("teach", 6), ("sheet", 8)])
        busy = self.make("short", [study(-1, ("teach", "grammar", 6))])
        self.assertEqual([(b["kind"], b["minutes"]) for b in busy],
                         [("recall", 3), ("reviews", 8), ("words", 2), ("listening", 2)])

    def test_a_full_day_has_more_practice_and_nothing_more_that_is_new(self):
        for name in ("a", "b", "c"):
            plan.introduce(self.state, name, day(-9))
            plan.attempt(self.state, name, "pass", day(-8))
        for sounds in (True, False):
            made = self.make("full", sounds_left=sounds)
            self.assertEqual(sum(b["minutes"] for b in made), 90)
            self.assertEqual([sum(b["kind"] == kind for b in made) for kind in ("words", "teach", "practise", "reading")], [1, 1, 1, 1])
            self.assertLessEqual({"listening", "speaking"}, {b.get("skill") for b in made})
        self.assertGreaterEqual(sum(b["minutes"] for b in self.make("full", minutes=110)), 105)
        self.state["points"] = {}                   # the least there can be: no older points, no sounds, a sheet that is still out
        self.assertEqual(sum(b["minutes"] for b in self.make("full", sheet_open=True)), 90)

    def test_every_number_of_minutes_is_used_and_never_exceeded(self):
        histories = ([], [study(-1, ("teach", "grammar", 6))], [study(-1, ("sheet", "writing", 8))])
        for minutes in range(1, 91):
            length = plan.pick_length(plan.new_pace(START), None, minutes)
            for history in histories:
                for options in ({}, {"sounds_left": True}, {"sheet_open": True}, {"returning": True}):
                    made = self.make(length, history, minutes=minutes, **options)
                    total = sum(b["minutes"] for b in made)
                    self.assertLessEqual(total, minutes, made)
                    self.assertTrue(all(b["minutes"] > 0 for b in made))
                    if 13 <= minutes <= 50 and not options.get("returning"):
                        self.assertEqual(total, minutes, made)

    def run_weeks(self, pattern, weeks=6):
        taught, history = [{"id": f"p{i}"} for i in range(40)], []
        for offset in range(7 * weeks):
            today = day(offset)
            if offset % 7 >= len(pattern):
                continue
            made = self.make({"n": "normal", "s": "short"}[pattern[offset % 7]], history, today, taught, sounds_left=True)
            for b in made:
                if b["kind"] == "teach":
                    plan.introduce(self.state, b["item"][0], today)
            for name in plan.to_recall(self.state, today, 2):
                plan.attempt(self.state, name, "pass", today)
            history.append({"date": today.isoformat(), "length": {"n": "normal", "s": "short"}[pattern[offset % 7]], "blocks": made})
        return history

    def test_sheets_sounds_and_sentences_share_the_week(self):
        history = self.run_weeks("nnnnn")
        for week in range(6):
            kinds = [b["kind"] for s in history[5 * week:5 * week + 5] for b in s["blocks"]]
            self.assertEqual(kinds.count("sheet"), 3)
            self.assertEqual((kinds.count("sounds"), kinds.count("listening") + kinds.count("speaking")), (1, 1))

    def test_after_the_first_three_at_most_two_new_points_a_week(self):
        history = self.run_weeks("nnnnn")
        new = [sum(b["kind"] == "teach" for s in history[5 * w:5 * w + 5] for b in s["blocks"]) for w in range(6)]
        self.assertEqual(new[0], 3)
        self.assertLessEqual(max(new[1:]), 2)
        self.assertGreater(len(self.state["points"]), 8)

    def test_a_run_of_busy_days_still_meets_some_grammar(self):
        history = self.run_weeks("sssss")
        self.assertTrue(all(sum(b["minutes"] for b in s["blocks"]) == 15 for s in history))
        self.assertGreaterEqual(len(self.state["points"]), 5)

    def test_what_was_known_before_does_not_use_up_the_week(self):
        for name in ("a", "b", "c", "d"):
            plan.introduce(self.state, name, START, known=True)
        self.assertEqual(self.make("normal")[3]["kind"], "teach")

    def test_after_a_break_nothing_new_is_taught(self):
        for length in plan.LENGTHS:
            kinds = {b["kind"] for b in self.make(length, returning=True)}
            self.assertFalse(kinds & {"words", "teach"}, kinds)

    def test_new_words_grow_only_while_reviews_stay_short(self):
        def words(offset, minutes=5, spent=8, **options):
            return plan.new_words({**self.state, **options.pop("state", {})}, [study(offset - 1, ("reviews", None, spent))],
                                  day(offset), minutes, **options)
        self.assertEqual([words(3), words(13), words(14), words(20, spent=15)], [5, 5, 7, 5])
        self.assertEqual([words(20, minutes=2), words(20, minutes=0), words(20, due=70), words(20, state={"returning": True})],
                         [2, 0, 0, 0])
        self.assertEqual([words(20, due=99, per_day=10), words(20, due=100, per_day=10)], [7, 0])    # 70 is an ordinary day there

    def test_a_second_session_gets_the_words_the_first_one_left(self):
        def words(taught, minutes=5):
            return plan.new_words(self.state, [], day(3), minutes, taught=taught)
        self.assertEqual([words(0), words(2), words(5), words(9), words(1, minutes=2), words(2, minutes=2)], [5, 3, 0, 0, 1, 0])

    def test_a_second_session_practises_the_point_of_the_first(self):
        made = self.make("normal")
        name = next(b["item"][0] for b in made if b["kind"] == "teach")
        plan.introduce(self.state, name, START)
        again = next(b for b in self.make("normal") if b.get("skill") == "grammar")
        self.assertEqual((again["kind"], again["item"]), ("practise", [name]))
        self.assertIn("teach", [b["kind"] for b in self.make("normal", today=day(1))])

    def test_extra_words_have_a_limit_for_the_day_and_come_only_when_nothing_speaks_against_it(self):
        fine = {"taught": 5, "missed": 0, "due": 0, "waiting": 5, "per_day": 10}

        def more(sessions=(), state=(), **changes):
            return plan.more_words({**self.state, **dict(state)}, list(sessions), day(3), **{**fine, **changes})
        self.assertEqual(more(), (5, ""))
        self.assertEqual([more(**change)[0] for change in ({"missed": 1}, {"taught": 8}, {"waiting": 17}, {"taught": 3})], [5, 2, 3, 5])
        for change, reason in (({"missed": 2}, "did not come back"), ({"taught": 10}, "taught already"), ({"due": 3}, "still due"),
                               ({"due": 200}, "come first"), ({"due": None}, "could not be read"), ({"waiting": 20}, "20 cards wait"),
                               ({"state": {"returning": True}}, "come first"),
                               ({"sessions": [study(2, ("reviews", None, 14))]}, "too much of the lessons")):
            count, why = more(**change)
            self.assertEqual(count, 0, change)
            self.assertIn(reason, why)
        self.assertEqual(more(sessions=[study(2, ("reviews", None, 20), ("task", "reading", 40))])[0], 5)       # a third of an hour is fine
        self.state["first_weeks"]["ended"] = day(2).isoformat()        # from now on the daily words come without a lesson
        self.assertEqual([more(taught=n, waiting=200)[0] for n in (10, 13, 15)], [5, 2, 0])
        self.assertIn("still waiting", more(taught=6, waiting=200, still_new=4)[1])

    def test_the_check_needs_both_numbers_or_six_weeks(self):
        for name in ("a", "b", "c"):
            plan.introduce(self.state, name, START)
        self.assertIsNone(plan.first_weeks_check(self.state, day(20), 150))
        for name in ("a", "b", "c"):
            plan.attempt(self.state, name, "pass", day(1))
        self.assertEqual([plan.first_weeks_check(self.state, day(20), n) for n in (None, 99, 100)], [None, None, "ready"])
        self.assertEqual(plan.first_weeks_check(self.state, day(42), None), "time")
        plan.keep_first_weeks(self.state, day(42))
        self.assertEqual([plan.first_weeks_check(self.state, day(n), 100) for n in (43, 49, 56)], [None, "ready", "time"])
        self.state["first_weeks"]["ended"] = day(56).isoformat()
        self.assertIsNone(plan.first_weeks_check(self.state, day(90), 500))


class GrammarTests(unittest.TestCase):
    def setUp(self):
        self.state = {"points": {}}
        plan.introduce(self.state, "past", START)

    def attempt(self, result, offset, **options):
        return plan.attempt(self.state, "past", result, day(offset), **options)["status"]

    def test_the_same_day_proves_nothing(self):
        self.assertEqual(self.attempt("pass", 0, free=True), "introduced")

    def test_used_needs_a_week_no_help_and_the_learners_own_sentence(self):
        self.assertEqual(self.attempt("pass", 1), "controlled")
        self.assertEqual(self.attempt("pass", 3, free=True), "controlled")
        self.assertEqual(self.attempt("pass", 8), "controlled")
        self.assertEqual(self.attempt("pass", 8, free=True, helped=True), "controlled")
        self.assertEqual(self.attempt("pass", 9, free=True), "used")

    def test_help_and_partial_answers_do_not_count(self):
        self.assertEqual(self.attempt("pass", 2, helped=True), "introduced")
        self.assertEqual(self.attempt("partial", 3), "introduced")

    def test_two_failures_in_a_row_step_back(self):
        self.attempt("pass", 1)
        self.attempt("pass", 9, free=True)
        self.assertEqual(self.attempt("fail", 20), "used")
        self.assertEqual(self.attempt("fail", 21), "controlled")

    def test_practice_right_after_two_misses_does_not_undo_the_step_back(self):
        state = {"points": {}}
        plan.introduce(state, "a", day(-9), known=True)
        for result in ("fail", "fail", "pass"):
            plan.attempt(state, "a", result, START)
        self.assertEqual(state["points"]["a"]["status"], "introduced")
        self.assertEqual(plan.attempt(state, "a", "pass", day(1))["status"], "controlled")

    def test_the_longest_rested_point_comes_back_first(self):
        plan.introduce(self.state, "gender", day(-10), known=True)
        self.assertEqual(self.state["points"]["gender"]["status"], "controlled")
        self.assertEqual(plan.to_recall(self.state, day(1), 2), ["gender", "past"])
        self.assertEqual(plan.to_recall(self.state, START, 5), ["gender"])

    def test_a_point_waits_for_what_it_needs(self):
        self.assertEqual(plan.next_point(PATH["points"], {"points": {}})["id"], "gender")
        self.assertEqual(plan.next_point(PATH["points"][1:], {"points": {}})["id"], "past")

    def test_repeated_mistakes_come_back_first_but_never_the_same_day(self):
        errors = [{"number": 1, "last": day(-9).isoformat(), "times": 1},
                  {"number": 2, "last": day(-2).isoformat(), "times": 3},
                  {"number": 3, "last": START.isoformat(), "times": 9},
                  {"number": 4, "last": day(-20).isoformat(), "times": 9, "fixed": "x"}]
        self.assertEqual([e["number"] for e in plan.errors_to_revisit(errors, START, 5)], [2, 1])


class DateTests(unittest.TestCase):
    def test_newer_checks_win_and_old_events_disappear(self):
        official = [{"id": "a", "date": "2027-01-10", "what": "A"}, {"id": "b", "date": "2026-01-01", "what": "B"}]
        merged = plan.merge_dates(official, [{"id": "a", "date": "2027-01-15"}])
        self.assertEqual([(e["id"], e["date"]) for e in plan.upcoming(merged, START)], [("a", "2027-01-15")])

    def test_more_time_is_only_suggested_just_after_something_ends(self):
        event = [{"id": "x", "date": START.isoformat(), "what": "Form sent", "frees_time": True}]
        pace = plan.new_pace(START)
        self.assertIsNone(plan.room_to_grow(pace, event, START))
        self.assertEqual(plan.room_to_grow(pace, event, day(3)), "Form sent")
        self.assertIsNone(plan.room_to_grow(pace, event, day(30)))
        self.assertIsNone(plan.room_to_grow({**pace, "normal": "long"}, event, day(3)))

    def test_the_forecast_only_counts_time_that_is_left(self):
        periods = [{"from": "2026-01-01", "to": START.isoformat(), "minutes_a_day": 60},
                   {"from": day(1).isoformat(), "to": day(7).isoformat(), "hours_a_week": 14}]
        self.assertEqual([line["total"] for line in plan.forecast(5, periods, START)], [6, 20])


if __name__ == "__main__":
    unittest.main()
