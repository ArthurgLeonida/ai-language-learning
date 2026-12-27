"""The session tool as the tutor uses it: separate processes, real files, other scripts."""

import datetime as dt
import json
import unittest
from pathlib import Path
from unittest import mock

from tests import fresh_root, process, tool, write_input
from tools import anki, plan, session, store

HANGUL = "국물이 뜨거워요. “아주” 뜨거워요! 100% ^^ 'ção'"


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.root = fresh_root(self)
        write_input(self.root, {"goal": "Talk to my family", "pace_question": "Has it eased — really?",
                                "targets": [{"name": "floor", "what": "level 1", "hours": 200}],
                                "periods": [{"from": "2026-12-23", "to": "2027-01-21", "minutes_a_day": 30, "what": "at home"}]})
        self.run_tool("init", "--lang", "xx", "--date", "2026-12-23")

    def run_tool(self, *args, **options):
        return tool(self.root, "session", *args, **options)

    def start(self, date, *args):
        return json.loads(self.run_tool("start", "--date", date, *args))

    def finish(self, date, note="ok", **more):
        write_input(self.root, {"note": note, **more})
        return self.run_tool("finish", "--date", date)

    def study(self, date, **more):
        view = self.start(date)
        for block in view["blocks"]:
            self.run_tool("block", str(block["number"]), "--date", date)
        self.finish(date, **more)
        return view

    def file(self, name):
        return (self.root / "learner" / "xx" / name).read_text(encoding="utf-8")

    def test_setup_happens_once(self):
        write_input(self.root, {"goal": "again"})
        self.assertIn("already set up", self.run_tool("init", "--lang", "xx", ok=False))
        self.assertIn("Talk to my family", self.file("state.json"))

    def test_any_script_survives_real_processes_and_a_change_of_assistant(self):
        self.start("2026-12-23")
        write_input(self.root, {"next": HANGUL, "note": "çãé"})
        process(self.root, "session", "save", "--date", "2026-12-23")
        again = json.loads(process(self.root, "session", "start", "--date", "2026-12-23"))
        self.assertEqual((again["continue_from"], again["note"]), (HANGUL, "çãé"))
        self.assertTrue(again["resumed"])
        write_input(self.root, {"wrote": HANGUL, "better": "뜨거워요", "why": "x", "sure": "likely"})
        self.run_tool("error")
        self.assertIn("뜨거워요", self.file("errors.json"))

    def test_the_input_file_is_used_once(self):
        self.start("2026-12-23")
        write_input(self.root, {"next": "a"})
        self.run_tool("save", "--date", "2026-12-23")
        self.assertIn("write the JSON input", self.run_tool("save", "--date", "2026-12-23", ok=False))

    def test_a_first_session_works_with_anki_closed(self):
        view = self.start("2026-12-23")
        self.assertEqual(view["length"], "normal")
        self.assertFalse(view["anki"]["reachable"])
        self.assertIn("gender", view["points"])
        self.assertNotIn("ask_pace", view)

    def test_the_pace_question_appears_on_time_and_word_for_word(self):
        self.study("2027-01-04")
        view = self.study("2027-01-06")
        self.assertEqual(view["ask_pace"], "Has it eased — really?")
        self.assertIn("45–60", self.run_tool("pace", "yes", "--date", "2027-01-06"))
        self.assertEqual(self.start("2027-01-07")["length"], "long")
        self.assertIn("no pace question is due", self.run_tool("pace", "yes", "--date", "2027-01-08", ok=False))

    def test_only_finished_blocks_count(self):
        self.start("2026-12-23")
        self.assertIn("does not count", self.finish("2026-12-23"))
        self.start("2026-12-24")
        self.run_tool("block", "1", "--minutes", "14", "--date", "2026-12-24")
        self.assertIn("Saved 14 minutes", self.finish("2026-12-24"))

    def test_a_session_left_open_is_closed_the_next_day(self):
        self.start("2026-12-23")
        self.run_tool("block", "1", "--date", "2026-12-23")
        view = self.start("2026-12-24")
        self.assertNotIn("resumed", view)
        self.assertEqual(view["days_since_last"], 1)
        self.assertEqual(json.loads(self.file("sessions.jsonl"))["minutes"], 11)

    def test_a_break_brings_light_mode_until_reviews_are_clear(self):
        self.study("2026-12-23")
        view = self.start("2026-12-28")
        self.assertTrue(view["light_mode"])
        self.assertNotIn("teach", [b["kind"] for b in view["blocks"]])
        self.run_tool("block", "1", "--date", "2026-12-28")
        self.finish("2026-12-28", reviews_left=80)
        self.assertTrue(self.start("2026-12-29")["light_mode"])
        self.run_tool("block", "1", "--date", "2026-12-29")
        self.finish("2026-12-29", reviews_left=5)
        self.assertNotIn("light_mode", self.start("2026-12-30"))

    def test_grammar_and_errors_come_back(self):
        self.run_tool("taught", "gender", "--date", "2026-12-23")
        for _ in range(2):
            write_input(self.root, {"wrote": "el niñá", "better": "la niñá", "why": "feminine", "sure": "certain",
                                    "point": "gender"})
            self.run_tool("error", "--date", "2026-12-23")
        view = self.start("2026-12-25")
        self.assertEqual(view["recall_points"][0]["id"], "gender")
        self.assertEqual(view["recall_errors"][0]["times"], 2)
        self.assertIn("introduced -> controlled", self.run_tool("attempt", "gender", "pass", "--date", "2026-12-25"))
        self.run_tool("fixed", "1")
        self.assertNotIn("recall_errors", self.start("2026-12-25"))

    def test_wrong_names_and_labels_are_refused(self):
        self.assertIn("no grammar point", self.run_tool("taught", "subjunctive", ok=False))
        self.assertIn("has not been taught", self.run_tool("attempt", "gender", "pass", ok=False))
        write_input(self.root, {"wrote": "a", "better": "b", "why": "c", "sure": "very"})
        self.assertIn("must be one of", self.run_tool("error", ok=False))

    def test_date_checks_need_a_source(self):
        self.study("2026-12-23")
        self.assertTrue(self.start("2026-12-24")["check_dates_online"])
        write_input(self.root, {"changes": [{"id": "form", "date": "2027-01-15"}]})
        self.assertIn("https source", self.run_tool("dates", "--checked", "--date", "2026-12-24", ok=False))
        write_input(self.root, {"changes": [{"id": "form", "date": "2027-01-15", "source": "https://example.org/x"}]})
        self.run_tool("dates", "--checked", "--date", "2026-12-24")
        view = self.start("2026-12-24")
        self.assertNotIn("check_dates_online", view)
        self.assertEqual(view["coming_dates"][0]["date"], "2027-01-15")

    def test_a_wrong_or_half_moved_date_is_refused(self):
        source = {"id": "form", "source": "https://example.org"}
        def check(*changes, ok=True):
            write_input(self.root, {"changes": list(changes)})
            return self.run_tool("dates", "--checked", "--values", "--date", "2027-01-20", ok=ok)
        check({**source, "date": "2027-02-01", "end": "2027-02-10"})
        self.assertIn("ran until 2027-02-10", check({**source, "date": "2027-02-12"}, ok=False))
        self.assertIn("before it starts", check({**source, "date": "2027-02-12", "end": "2027-02-10"}, ok=False))
        self.assertIn("is not a date", check({**source, "end": "10 Feb"}, ok=False))
        self.assertIn('needs "what" and "date"', check({**source, "id": "new", "what": "New exam"}, ok=False))
        self.assertIn("list of objects", check("form", ok=False))
        check({**source, "date": "2027-02-01", "status": "official"})      # the same date again needs no end
        check({**source, "date": "2027-02-12", "end": None})
        self.assertIn("form: 2027-02-12", self.run_tool("dates", "--date", "2027-01-20"))
        self.assertIn("unknown keys in form: ends", check({**source, "ends": "2027-02-14"}, ok=False))
        self.assertIn("status of form", check({**source, "status": "confirmed"}, ok=False))
        check({**source, "date": "2027-01-15", "end": "2027-01-29"})
        self.assertIn("Coming: 2027-01-15 to 2027-01-29", self.run_tool("progress", "--date", "2027-01-20"))
        check({**source, "date": None})
        check({**source, "what": "Form", "date": "2027-02-20"})     # back again, without its old end
        self.assertIn("form: 2027-02-20  Form", self.run_tool("dates", "--date", "2027-01-20"))

    def test_progress_reads_well_and_keeps_the_forecast_for_the_month(self):
        self.study("2026-12-23")
        short = self.run_tool("progress", "--date", "2026-12-24")
        self.assertIn("Active days: 1 of the last 7", short)
        self.assertNotIn("Hours", short)
        month = self.run_tool("progress", "--month", "--date", "2026-12-24")
        self.assertIn("by 2027-01-21", month)
        self.assertIn("not a measurement", month)

    def test_what_was_left_open_is_picked_up_another_day(self):
        for blocks_done in (0, 1):
            with self.subTest(blocks_done=blocks_done):
                day = f"2026-12-2{4 + 2 * blocks_done}"
                self.start(day)
                if blocks_done:
                    self.run_tool("block", "1", "--date", day)
                write_input(self.root, {"next": f"Order tea {day}", "note": "gender is shaky"})
                self.run_tool("save", "--date", day)
                later = day[:-1] + str(int(day[-1]) + 1)
                self.assertEqual(self.start(later)["left_over"], f"gender is shaky Next: Order tea {day}")
                self.assertEqual(self.start(later)["left_over"], f"gender is shaky Next: Order tea {day}")   # and after a resume
                self.finish(later)
        self.assertIn("Order tea 2026-12-26", self.file("sessions.jsonl"))

    def test_the_last_note_survives_other_activities(self):
        self.study("2026-12-23")
        self.run_tool("log", "talk", "--minutes", "10", "--date", "2026-12-23")
        write_input(self.root, {"note": "The learner's whole text"})
        self.run_tool("log", "can-do", "--minutes", "10", "--values", "--date", "2026-12-23")
        self.assertEqual(self.start("2026-12-24")["last_note"], "ok")

    def test_class_hours_and_practice_tests_are_kept(self):
        self.run_tool("log", "class", "--minutes", "120", "--skill", "listening", "--date", "2026-12-23")
        self.assertIn('"note" must be text', self.run_tool("log", "practice-test", "--minutes", "100", "--date", "2026-12-23", ok=False))
        self.assertIn("No practice test yet. Take one.", self.month(practice_tests="Take one."))
        write_input(self.root, {"note": "Level 1 paper: 130 of 200"})
        self.run_tool("log", "practice-test", "--minutes", "100", "--values", "--date", "2026-12-23")
        shown = self.month(practice_tests="Take one.")
        self.assertIn("Practice test 2026-12-23: Level 1 paper: 130 of 200", shown)
        self.assertNotIn("Take one.", shown)
        self.assertNotIn("last_note", self.start("2026-12-24"))          # a score is not a plan for the next session

    def month(self, **exams):
        file = self.root / "languages/xx/exams.json"
        file.write_text(json.dumps({**json.loads(file.read_text(encoding="utf-8")), **exams}), encoding="utf-8")
        return self.run_tool("progress", "--month", "--date", "2026-12-24")

    def test_a_log_that_was_interrupted_counts_once(self):
        def log(minutes="10"):
            write_input(self.root, {"note": f"{HANGUL} "})
            return self.run_tool("log", "can-do", "--minutes", minutes, "--values", "--date", "2026-12-23")

        def lines():
            return [json.loads(line) for line in self.file("sessions.jsonl").splitlines()]
        path = self.root / "learner/xx/sessions.jsonl"
        path.write_text("", encoding="utf-8")
        for number, (where, name) in enumerate(((session, "save"), (store, "add_line"), (store, "used")), start=1):
            with mock.patch.object(where, name, side_effect=OSError), self.assertRaises(OSError):
                log()
            log()                                        # the same command again
            self.assertEqual(len(lines()), number, name)
        with mock.patch.object(store, "add_line", side_effect=OSError), self.assertRaises(OSError):
            log("20")
        self.assertEqual(len(lines()), 3)
        self.start("2026-12-24")                         # nobody tried again, and it still counts
        self.assertFalse((self.root / "learner/xx/input.json").exists())      # so a late second try cannot count it twice
        self.assertEqual([(line["minutes"], line["note"]) for line in lines()][3:], [(20, HANGUL)])
        with mock.patch.object(store, "add_line", side_effect=OSError), self.assertRaises(OSError):
            log("30")
        write_input(self.root, {"next": "something else"})
        self.start("2026-12-24")
        self.assertTrue((self.root / "learner/xx/input.json").exists())       # prepared for another command
        state = json.loads(self.file("state.json"))
        self.assertEqual((state["can_do_checked"], "logging" in state), ("2026-12-23", False))

    def test_a_pack_with_little_left_says_so_in_time(self):
        self.assertEqual(self.start("2026-12-23")["pack_running_low"], {"written_grammar_lessons_left": 4})        # an outline is no lesson
        core = [{"key": f"xx:{n}", "word": "palabra", "meaning": "word"} for n in range(session.DAYS_AHEAD * plan.PACE)]
        with mock.patch.object(session, "POINTS_LOW", 1), mock.patch.object(anki, "core_cards", lambda pack: core):
            self.assertNotIn("pack_running_low", self.start("2026-12-23"))
            core.pop()
            self.assertEqual(self.start("2026-12-23")["pack_running_low"], {"core_words_left": 293})
            self.assertIn("running low: 293 core words left", self.run_tool("progress", "--month", "--date", "2026-12-23"))

    def test_the_day_ends_at_four_in_the_morning_as_in_anki(self):
        self.assertEqual([store.study_day(dt.datetime(2027, 1, 1, *time)).isoformat() for time in ((0, 30), (3, 59), (4, 0), (23, 59))],
                         ["2026-12-31", "2026-12-31", "2027-01-01", "2027-01-01"])

    def test_a_break_for_ten_minutes_has_no_monthly_check(self):
        for name in ("gender", "plural"):
            self.run_tool("taught", name, "--date", "2026-12-23")
        self.assertNotIn("can_do_check_due", self.start("2027-01-25", "--minutes", "10"))
        self.assertTrue(self.start("2027-01-26").get("can_do_check_due"))

    def test_a_key_the_command_does_not_know_is_refused_and_kept(self):
        write_input(self.root, {"text": "My whole can-do text"})
        self.assertIn("unknown keys: text", self.run_tool("log", "can-do", "--minutes", "5", "--values", ok=False))
        self.assertIn("My whole can-do text", self.file("input.json"))

    def test_a_plan_that_would_break_the_forecast_is_refused(self):
        period = {"from": "2027-01-01", "to": "2027-02-01", "minutes_a_day": 30}
        for bad in ({"targets": ["level 1"]}, {"targets": [{"name": "floor"}]}, {"periods": {}},
                    {"periods": [{**period, "minutes_a_day": "30"}]}, {"periods": [{**period, "hours_a_week": 3}]},
                    {"periods": [{**period, "wat": "busy"}]}, {"targets": [{"name": "floor", "what": "level 1", "hour": 250}]},
                    {"periods": [{"to": "2027-02-01", "minutes_a_day": 30}]}, {"periods": [{**period, "to": "2026-12-01"}]}):
            write_input(self.root, bad)
            self.run_tool("plan", ok=False)
        write_input(self.root, {"periods": [period], "goal": "Pass level 2", "pace_question": "More time now?"})
        self.assertIn("Changed: periods, goal, pace_question", self.run_tool("plan"))
        self.assertIn("about 16 h", self.run_tool("progress", "--month", "--date", "2026-12-23"))
        self.assertEqual(self.start("2027-01-06")["ask_pace"], "More time now?")

    def test_light_mode_says_how_it_ends(self):
        self.study("2026-12-23")
        self.assertTrue(self.start("2026-12-30")["light_mode"])
        self.run_tool("block", "1", "--date", "2026-12-30")
        self.assertIn("Light mode stays on", self.finish("2026-12-30"))
        self.start("2026-12-31")
        self.run_tool("block", "1", "--date", "2026-12-31")
        self.assertIn("Light mode is over", self.finish("2026-12-31", reviews_left=2))

    def test_the_pace_question_comes_at_the_first_session_even_after_a_break(self):
        self.study("2026-12-23")
        view = self.start("2027-01-07")
        self.assertTrue(view["light_mode"])
        self.assertIn("ask_pace", view)

    def test_two_unfinished_days_in_a_row_do_not_lose_the_note(self):
        self.start("2026-12-23")
        write_input(self.root, {"next": "Order tea", "note": "gender is shaky"})
        self.run_tool("save", "--date", "2026-12-23")
        self.start("2026-12-24")
        self.assertEqual(self.start("2026-12-25")["left_over"], "gender is shaky Next: Order tea")
        self.finish("2026-12-25")

    def test_a_finish_that_was_interrupted_counts_once(self):
        self.start("2026-12-23")
        self.run_tool("block", "1", "--date", "2026-12-23")
        state = self.root / "learner" / "xx" / "state.json"
        before = state.read_bytes()
        self.finish("2026-12-23")
        state.write_bytes(before)      # the line was added, but the open session was still there
        self.finish("2026-12-23", note="again")
        self.assertEqual(len(self.file("sessions.jsonl").splitlines()), 1)

    def test_more_time_is_suggested_once(self):
        self.study("2027-02-11")   # the application closed on 2027-02-10
        self.run_tool("pace", "no", "--date", "2027-02-11")
        self.study("2027-02-12")
        self.assertNotIn("suggest_more_time_because", self.start("2027-02-13"))

    def test_coming_back_with_less_time_gives_a_shorter_plan(self):
        self.start("2026-12-23", "--minutes", "45")
        self.run_tool("block", "1", "--minutes", "11", "--date", "2026-12-23")
        view = self.start("2026-12-23", "--minutes", "15")
        self.assertTrue(view["resumed"])
        self.assertEqual((view["blocks"][0]["done"], view["blocks"][0]["minutes"]), (True, 11))
        self.assertLessEqual(sum(b["minutes"] for b in view["blocks"] if not b["done"]), 15)
        again = self.start("2026-12-23")
        self.assertEqual(again["blocks"], view["blocks"])
        self.run_tool("block", str(view["blocks"][-1]["number"]), "--date", "2026-12-23")
        self.assertIn("Saved", self.finish("2026-12-23"))

    def test_a_no_to_more_time_leaves_the_two_week_question_where_it_was(self):
        self.study("2027-01-30")
        self.run_tool("pace", "no", "--date", "2027-01-30")            # the two-week question: again on 13 February
        self.study("2027-02-09", reviews_left=0)        # back after the gap, reviews clear
        self.assertIn("suggest_more_time_because", self.study("2027-02-11"))
        self.assertIn("2027-02-13", self.run_tool("pace", "no", "--date", "2027-02-11"))
        self.assertIn("ask_pace", self.start("2027-02-13"))

    def test_two_mistakes_with_one_correction_stay_two(self):
        for wrote, why in (("la nino", "article"), ("el nina", "ending"), ("la nino", "article")):
            write_input(self.root, {"wrote": wrote, "better": "el nino", "why": why, "sure": "certain"})
            self.run_tool("error", "--values", "--date", "2026-12-23")
        self.assertEqual([(e["wrote"], e["times"]) for e in json.loads(self.file("errors.json"))], [("la nino", 2), ("el nina", 1)])

    def test_the_monthly_sound_check_gets_a_block(self):
        lines = self.root / "learner/xx/sounds.jsonl"
        lines.write_text(json.dumps({"set": "r-rr", "mode": "check", "correct": 24, "trials": 24, "minutes": 2,
                                     "date": "2026-12-23"}) + "\n", encoding="utf-8")
        due = lambda date: any(b["kind"] == "sounds" for b in self.start(date, "--length", "long")["blocks"])
        self.assertFalse(due("2026-12-26"))
        self.finish("2026-12-26")
        self.assertTrue(due("2027-01-24"))

    def test_a_point_already_known_makes_room_for_the_next_one(self):
        self.assertIn("gender", self.start("2026-12-23")["points"])
        self.assertIn("now teaches plural", self.run_tool("taught", "gender", "--known", "--date", "2026-12-23"))
        self.assertEqual(list(self.start("2026-12-23")["points"]), ["plural"])
        out = self.run_tool("progress")
        self.assertIn("controlled: gender (la / el)", out)
        self.assertIn("Next grammar point: plural: -s", out)

    def test_the_monthly_check_waits_until_a_task_is_ready(self):
        self.assertNotIn("can_do_check_due", self.start("2027-01-25"))
        self.assertIn("still needs: gender", self.run_tool("progress", "--month", "--date", "2027-01-25"))
        self.run_tool("taught", "gender", "--date", "2027-01-25")
        self.assertTrue(self.start("2027-01-25")["can_do_check_due"])

    def test_a_session_is_never_written_twice(self):
        self.start("2026-12-23")
        self.run_tool("block", "1", "--date", "2026-12-23")
        sounds = self.root / "learner" / "xx" / "sounds.jsonl"
        sounds.write_text("not json\n", encoding="utf-8")
        for _ in range(2):
            self.run_tool("start", "--date", "2026-12-24", ok=False)
        store.remove(sounds, "")
        self.start("2026-12-24")
        self.assertEqual(len(self.file("sessions.jsonl").splitlines()), 1)

    def test_unusual_line_breaks_and_a_cut_line_do_no_harm(self):
        self.study("2026-12-23")
        self.start("2026-12-24")
        self.run_tool("block", "1", "--date", "2026-12-24")
        self.finish("2026-12-24", note="first\u2028second\u0085third")
        path = self.root / "learner" / "xx" / "sessions.jsonl"
        path.write_bytes(path.read_bytes() + '{"date": "2026-12-24", "note": "국'.encode()[:-1])   # the power went off here
        self.assertEqual(self.start("2026-12-25")["last_note"], "first\u2028second\u0085third")
        self.run_tool("log", "talk", "--minutes", "5", "--date", "2026-12-25")
        self.assertEqual(len(store.read_lines(path)), 3)

    def test_two_writers_cannot_overlap(self):
        lock = self.root / "learner" / "xx" / ".lock"
        lock.write_text("1")
        with mock.patch.object(store, "LOCK_WAIT", 0.1):
            self.assertIn("another program", self.run_tool("taught", "gender", ok=False))
        store.remove(lock, "")
        self.run_tool("taught", "gender")
        self.assertFalse(lock.exists())

    def test_a_file_another_program_has_open_for_a_moment_is_still_deleted(self):
        folder, delete, busy = self.root / "learner" / "xx", Path.unlink, {".lock": 3, "input.json": 3}

        def unlink(path, *args, **options):
            if busy.get(path.name):
                busy[path.name] -= 1
                raise PermissionError(32, "in use", str(path))
            return delete(path, *args, **options)

        self.run_tool("start", "--date", "2026-12-23")
        write_input(self.root, {"note": "Went well"})
        with mock.patch.object(Path, "unlink", unlink):
            self.run_tool("finish", "--values", "--date", "2026-12-23")
        self.assertEqual(busy, {".lock": 0, "input.json": 0})
        self.assertFalse((folder / ".lock").exists() or (folder / "input.json").exists())

    def test_a_file_that_stays_open_is_named_and_the_work_is_saved_once(self):
        delete = Path.unlink

        def unlink(path, *args, **options):
            if path.name == "input.json":
                raise PermissionError(32, "in use", str(path))
            return delete(path, *args, **options)

        self.run_tool("start", "--date", "2026-12-23")
        self.run_tool("block", "1", "--date", "2026-12-23")
        write_input(self.root, {"note": "Went well"})
        with mock.patch.object(Path, "unlink", unlink), mock.patch.object(store, "warn") as warn:
            self.run_tool("finish", "--values", "--date", "2026-12-23")
        self.assertIn("do not run the command again", warn.call_args[0][0])
        folder = self.root / "learner" / "xx"
        self.assertFalse((folder / ".lock").exists())
        self.assertEqual(len(store.read_lines(folder / "sessions.jsonl")), 1)

    def test_a_damaged_file_is_reported_not_replaced(self):
        path = self.root / "learner" / "xx" / "state.json"
        path.write_text("{", encoding="utf-8")
        self.assertIn("damaged", self.run_tool("start", ok=False))
        self.assertEqual(path.read_text(encoding="utf-8"), "{")


if __name__ == "__main__":
    unittest.main()
