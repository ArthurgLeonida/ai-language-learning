"""Exercise sheets: what may be on them, how they are corrected, and what comes back later. No browser is started."""

import json
import unittest
from datetime import date
from unittest import mock

from tests import fresh_root, tool, write_input
from tools import packs, session, sheet, store

ITEMS = [{"kind": "recall", "ask": "Write the word: girl", "answer": "niñá", "old": True},
         {"kind": "gap", "ask": "The cat.", "show": "___ gato", "answer": "el", "point": "gender"},
         {"kind": "own", "ask": "Write a sentence about a friend <b>"}]


def printed(source, target):
    target.write_bytes(b"%PDF-1.7 %%EOF")
    return True


class SheetTests(unittest.TestCase):
    def setUp(self):
        self.root = fresh_root(self)
        write_input(self.root, {"goal": "Talk to my family", "first_weeks": True})
        tool(self.root, "session", "init", "--lang", "xx", "--values", "--date", "2026-12-23")
        self.printer = mock.patch.object(sheet, "print_pdf", side_effect=printed)
        self.printer.start()
        self.addCleanup(mock.patch.stopall)
        self.folder = self.root / "learner/xx/sheets"

    def make(self, items=ITEMS, title="Week 1", day="2026-12-23", **options):
        write_input(self.root, {"title": title, "items": items})
        return tool(self.root, "sheet", "make", "--values", "--date", day, **options)

    def correct(self, *results, day="2026-12-24", name=(), **options):
        write_input(self.root, {"results": [dict(zip(("item", "result", "read"), row)) for row in results]})
        return tool(self.root, "sheet", "correct", *name, "--values", "--date", day, **options)

    def start(self, day, *args):
        return json.loads(tool(self.root, "session", "start", "--date", day, *args))

    def test_the_page_holds_the_exercises_and_never_the_answers(self):
        with mock.patch.object(sheet, "print_pdf", return_value=False):
            self.assertIn("print it to PDF", self.make())
        page = (self.folder / "2026-12-23.html").read_text(encoding="utf-8")
        self.assertIn("Write the word: girl", page)
        self.assertIn('<span class="gap"></span> gato', page)
        self.assertIn("friend &lt;b&gt;", page)
        self.assertNotIn("niñá", page)
        self.assertIn("niñá", tool(self.root, "sheet", "show"))

    def test_only_the_pdf_stays_when_it_was_printed(self):
        self.assertIn("2026-12-23.pdf", self.make())
        self.assertEqual([p.name for p in self.folder.iterdir()], ["2026-12-23.pdf"])
        self.assertFalse((self.root / "learner/xx/input.json").exists())

    def test_squares_only_where_the_pack_asks_for_them_and_always_as_many(self):
        with mock.patch.object(store, "ROOT", self.root):
            pack = packs.Pack("xx")
        made = {"id": "x", "title": "t", "items": sheet.checked_items(ITEMS)}
        self.assertNotIn('class="boxes"', sheet.page(made, pack))
        pack.info["writing_boxes"] = True
        self.assertEqual(sheet.page(made, pack).count("<i></i>"), 22)

    def test_a_sheet_that_shows_an_answer_is_refused(self):
        for items, title, place in (
                ([*ITEMS[:2], {"kind": "own", "ask": "Write about la niñá."}], "Week 1", "item 3"),
                (ITEMS, "La NIÑÁ", "the title"),
                ([{"kind": "recall", "ask": "Write: and", "answer": "y"}, *ITEMS[1:2],
                  {"kind": "own", "ask": "Write about", "show": "Ana y Luis"}], "Week 1", "item 3")):
            self.assertIn(f"can be read in {place}", self.make(items, title, ok=False))
        self.assertFalse((self.root / "learner/xx/sheets.json").exists())

    def test_mistakes_in_the_input_are_named_and_the_input_stays(self):
        for items, message in ((ITEMS[:2], "3 to 8 exercises"), ([*ITEMS[:2], {"kind": "copy", "ask": "x"}], '"kind" of item 3'),
                               ([*ITEMS[:2], {"kind": "recall", "ask": "x"}], '"answer" must be text'),
                               ([*ITEMS[:2], {"kind": "gap", "ask": "x", "show": "no gap", "answer": "z"}], "exactly one gap"),
                               ([*ITEMS[:2], {**ITEMS[2], "hint": "a"}], "unknown keys: hint"),
                               ([*ITEMS[:2], {**ITEMS[2], "point": "nope"}], "no grammar point nope")):
            self.assertIn(message, self.make(items, ok=False))
        self.assertTrue((self.root / "learner/xx/input.json").exists())

    def test_one_sheet_at_a_time(self):
        self.make()
        self.assertIn("still open", self.make(day="2026-12-25", ok=False))
        self.assertIn("dropped", tool(self.root, "sheet", "drop"))
        self.assertIn("2026-12-23-2", self.make())
        tool(self.root, "sheet", "drop")
        self.assertIn("no sheet is waiting", tool(self.root, "sheet", "drop", ok=False))

    def test_a_dropped_sheet_can_still_come_back(self):
        self.make()
        tool(self.root, "sheet", "drop")
        self.assertIn("2 of 3 right", self.correct((1, "pass", "niñá"), (2, "pass", "el"), (3, "blank"), name=("2026-12-23",)))

    def test_what_could_not_be_read_is_not_a_mistake(self):
        self.make()
        out = self.correct((1, "unclear"), (2, "fail", "la"), (3, "pass", "Ana canta."))
        self.assertIn("1 could not be read", out)
        self.assertIn("another day: el", out)
        self.assertNotIn("niñá", out)

    def test_every_item_needs_one_result_and_what_was_read(self):
        self.make()
        self.assertIn("items 1 to 3", self.correct((1, "pass", "niñá"), (1, "pass", "niñá"), (3, "blank"), ok=False))
        self.assertIn('"read" must be text', self.correct((1, "fail"), (2, "pass", "el"), (3, "blank"), ok=False))
        self.assertIn("must be one of", self.correct((1, "wrong", "x"), (2, "pass", "el"), (3, "blank"), ok=False))
        self.assertEqual(self.start("2026-12-24")["sheet_to_correct"]["id"], "2026-12-23")

    def test_a_miss_comes_back_until_it_is_right_on_a_later_sheet(self):
        self.make()
        self.correct((1, "fail", "nina"), (2, "pass", "el"), (3, "blank"))
        view = self.start("2026-12-25")
        self.assertEqual([(m["answer"], m["wrote"]) for m in view["missed_on_sheets"]], [("niñá", "nina")])
        self.assertIn("Missed on sheets: niñá", tool(self.root, "session", "progress", "--date", "2026-12-25"))
        self.make(day="2026-12-25")
        self.correct((1, "pass", "niñá"), (2, "pass", "el"), (3, "blank"), day="2026-12-25")
        self.assertNotIn("missed_on_sheets", self.start("2026-12-25"))

    def test_no_new_sheet_is_planned_while_one_is_open(self):
        self.assertEqual(self.start("2026-12-23")["blocks"][-1]["kind"], "sheet")
        self.make()
        view = self.start("2026-12-26")
        self.assertNotIn("sheet", [block["kind"] for block in view["blocks"]])
        self.assertEqual(view["sheet_to_correct"], {"id": "2026-12-23", "date": "2026-12-23", "title": "Week 1"})

    def test_without_a_browser_nothing_is_started(self):
        mock.patch.stopall()
        with mock.patch.object(sheet, "browser", return_value=None), mock.patch.object(sheet.subprocess, "run") as run:
            self.assertFalse(sheet.print_pdf(self.root / "a.html", self.root / "a.pdf"))
        run.assert_not_called()

    def test_the_browser_gets_its_own_profile_and_a_stuck_one_does_no_harm(self):
        mock.patch.stopall()
        stuck = sheet.subprocess.TimeoutExpired("browser", 1)
        with mock.patch.object(sheet, "browser", return_value="browser"), \
                mock.patch.object(sheet.subprocess, "run", side_effect=stuck) as run:
            self.assertFalse(sheet.print_pdf(self.root / "a.html", self.root / "a.pdf"))
        profile = next(arg for arg in run.call_args.args[0] if arg.startswith("--user-data-dir=")).partition("=")[2]
        self.assertFalse(sheet.Path(profile).exists())
        self.assertTrue(run.call_args.kwargs["timeout"])


class FirstWeeksSessionTests(unittest.TestCase):
    def setUp(self):
        self.root = fresh_root(self)
        write_input(self.root, {"goal": "Talk", "first_weeks": True})
        self.assertIn("30 minutes on normal days", self.run_tool("init", "--lang", "xx", "--values", "--date", "2026-12-23"))

    def run_tool(self, *args, **options):
        return tool(self.root, "session", *args, **options)

    def start(self, day, *args, **anki):
        with mock.patch.object(session, "anki_view", lambda lang: {"reachable": bool(anki), **anki}):
            return json.loads(self.run_tool("start", "--date", day, *args))

    def close(self, day):
        self.run_tool("block", "1", "--date", day)
        write_input(self.root, {"note": "ok"})
        self.run_tool("finish", "--values", "--date", day)

    def test_a_first_session_works_without_anki_and_says_how_many_words(self):
        view = self.start("2026-12-23")
        self.assertEqual([b["kind"] for b in view["blocks"]], ["recall", "reviews", "words", "teach", "sheet"])
        self.assertEqual(sum(b["minutes"] for b in view["blocks"]), 30)
        self.assertEqual((view["first_weeks"]["week"], view["first_weeks"]["new_words"]), (1, 5))

    def test_reviews_and_a_pause_come_before_new_words(self):
        self.assertEqual(self.start("2026-12-23", due=80, late=3, new_per_day=7)["first_weeks"]["new_words"], 0)
        self.assertEqual(self.start("2026-12-23", due=5, new_per_day=0)["first_weeks"]["new_words"], 0)
        self.assertEqual(self.start("2026-12-23", due=5, new_per_day=7)["first_weeks"]["new_words"], 5)

    def cards(self, *cards, **queue):
        store.write_json(self.root / "learner/xx/cards.json", {"format": 1, "ready": None, "cards": [
            {"key": f"xx:{word}", "word": word, "meaning": word.upper(), "added": added, **more} for word, added, more in cards], **queue})

    def test_a_second_session_the_same_day_starts_from_what_was_taught(self):
        self.cards(("uno", "2026-12-23", {"from": "core", "taught": True}), ("dos", "2026-12-23", {"from": "mine"}),
                   ("tres", "2026-12-23", {"from": "core"}), ("viejo", "2026-12-22", {"from": "mine"}))
        view = self.start("2026-12-23", due=0, new_per_day=10)["first_weeks"]
        self.assertEqual((view["taught_today"], view["new_words"]), (2, 3))

    def test_more_words_are_a_question_to_the_tool(self):
        self.start("2026-12-23")
        self.assertIn("come first", self.run_tool("more-words", "--date", "2026-12-23"))
        self.cards(*((f"palabra{n}", "2026-12-23", {"from": "core", "taught": True}) for n in "abcde"))

        def ask(missed, **anki):
            with mock.patch.object(session, "anki_view", lambda lang: {"reachable": True, "new_per_day": 10, "usual_per_day": 10, **anki}):
                return self.run_tool("more-words", "--missed", str(missed), "--date", "2026-12-23")
        shown = self.run_tool("more-words", "--date", "2026-12-23")
        self.assertIn("palabraa", shown)
        self.assertIn("palabrae", shown)
        self.assertIn("up to 5 more words", ask(1, due=0, unseen=5, waiting_to_send=0))
        self.assertIn("up to 2 more words", ask(1, due=0, unseen=15, waiting_to_send=3))
        self.assertIn("did not come back", ask(2, due=0, unseen=5))
        self.assertIn("paused", ask(0, due=0, unseen=5, new_per_day=0))
        self.assertIn("invalid", self.run_tool("more-words", "--missed", "-1", "--date", "2026-12-23", ok=False))
        self.run_tool("first-weeks", "off", "--date", "2026-12-23")
        self.assertIn("Increase today's new card limit > 3", ask(0, due=0, unseen=90, new_today=0, new_seen_today=12))
        with mock.patch.object(session, "anki_view", lambda lang: {"reachable": True, "new_words_today": ["nuevo = new"]}):
            self.assertIn("nuevo = new", self.run_tool("more-words", "--date", "2026-12-23"))
        self.assertIn("could not be read", self.run_tool("more-words", "--date", "2026-12-23"))

    def test_a_pause_and_the_learners_number_are_known_while_anki_is_closed(self):
        self.cards(per_day=15, paused=True)
        with mock.patch.object(store, "ROOT", self.root):
            view = session.anki_view("xx")
        self.assertEqual((view["reachable"], view["usual_per_day"], view["new_per_day"]), (False, 15, 0))
        del view["reachable"]
        self.assertEqual(self.start("2026-12-23", **view)["first_weeks"]["new_words"], 0)

    def test_reviews_that_piled_up_during_a_pause_change_the_rest_of_the_plan(self):
        self.start("2026-12-23", due=5, late=0)
        self.run_tool("block", "1", "--date", "2026-12-23")
        view = self.start("2026-12-23", due=130, late=120, usual_per_day=10)
        self.assertTrue(view["light_mode"])
        self.assertEqual([(b["kind"], b.get("done", False)) for b in view["blocks"]][:2], [("recall", True), ("reviews", False)])
        self.assertFalse({"words", "teach"} & {b["kind"] for b in view["blocks"]})
        self.assertEqual(view["first_weeks"]["new_words"], 0)

    def test_reviews_that_pile_up_after_the_reviews_block_come_again(self):
        self.start("2026-12-23", due=5, late=0)
        self.run_tool("block", "2", "--date", "2026-12-23")
        write_input(self.root, {"next": "teach the plural"})
        self.run_tool("save", "--values", "--date", "2026-12-23")
        view = self.start("2026-12-23", "--minutes", "10", due=130, late=120, usual_per_day=10)
        self.assertEqual([(b["kind"], b.get("done", False)) for b in view["blocks"]], [("reviews", True), ("reviews", False)])
        self.assertNotIn("continue_from", view)

    def test_a_day_with_room_for_reviews_only_has_no_check(self):
        self.assertNotIn("check", self.start("2027-02-05", "--minutes", "10", due=5)["first_weeks"])
        self.close("2027-02-05")
        self.assertEqual(self.start("2027-02-06", due=5)["first_weeks"]["check"], "time")

    def test_the_pace_is_told_in_the_minutes_of_the_first_weeks(self):
        self.assertIn("now 48 minutes", self.run_tool("pace", "raise", "--date", "2026-12-24"))

    def test_coming_back_for_a_short_rest_uses_the_minutes_of_the_first_weeks(self):
        self.start("2026-12-23")
        view = self.start("2026-12-23", "--length", "short")
        self.assertIn(sum(b["minutes"] for b in view["blocks"]), (13, 14, 15))      # never the 20 of a later short day

    def test_the_words_of_the_last_days_are_known_with_anki_closed(self):
        cards = [{"key": f"xx:{w}", "word": w, "meaning": w.upper(), "from": "core", "added": added}
                 for w, added in (("uno", "2026-12-22"), ("dos", "2026-12-23"), ("viejo", "2026-12-01"))]
        store.write_json(self.root / "learner/xx/cards.json", {"format": 1, "ready": None, "cards": cards})
        self.assertEqual(self.start("2026-12-23")["first_weeks"]["words_taught_lately"], ["dos = DOS", "uno = UNO"])

    def test_the_check_comes_when_the_numbers_are_there_and_rests_after_a_no(self):
        for point in ("gender", "plural", "past"):
            self.run_tool("taught", point, "--date", "2026-12-23")
            self.run_tool("attempt", point, "pass", "--date", "2026-12-24")
        self.assertNotIn("check", self.start("2026-12-24", holding=99)["first_weeks"])
        self.assertNotIn("check", self.start("2026-12-24", holding=120)["first_weeks"])     # the same session goes on
        self.close("2026-12-24")
        self.assertEqual(self.start("2026-12-26", holding=100)["first_weeks"]["check"], "ready")
        self.run_tool("first-weeks", "keep", "--date", "2026-12-26")
        self.close("2026-12-26")
        self.assertNotIn("check", self.start("2026-12-28", holding=130)["first_weeks"])
        self.close("2026-12-28")
        self.assertIn("120 of 100", self.progress(holding=120))
        self.assertIn("Pace: 30 minutes", self.progress())

    def progress(self, **anki):
        view = {"reachable": True, "known": 0, "learning": 0, "unseen": 0, "due": 0, **anki}
        with mock.patch.object(session, "anki_view", lambda lang: view):
            return self.run_tool("progress", "--date", "2026-12-28")

    def test_after_the_first_weeks_the_normal_plan_starts(self):
        self.assertIn("over", self.run_tool("first-weeks", "off", "--date", "2027-01-20"))
        view = self.start("2027-01-21")
        self.assertNotIn("first_weeks", view)
        self.assertEqual([b["kind"] for b in view["blocks"]], ["reviews", "recall", "teach", "sounds", "close"])
        self.assertIn("not running", self.run_tool("first-weeks", "keep", ok=False))
        self.run_tool("first-weeks", "on", "--date", "2027-01-21")
        self.assertIn("already running", self.run_tool("first-weeks", "on", ok=False))

    def test_the_monthly_task_waits_until_the_first_weeks_are_over(self):
        self.run_tool("taught", "gender", "--date", "2026-12-23")
        self.assertNotIn("can_do_check_due", self.start("2027-01-25"))
        self.run_tool("first-weeks", "off", "--date", "2027-01-25")
        self.assertTrue(self.start("2027-01-25")["can_do_check_due"])

    def test_the_switch_must_be_true_or_false(self):
        root = fresh_root(self)
        write_input(root, {"goal": "x", "first_weeks": "yes"})
        self.assertIn("true or false", tool(root, "session", "init", "--lang", "xx", "--values", ok=False))


if __name__ == "__main__":
    unittest.main()
