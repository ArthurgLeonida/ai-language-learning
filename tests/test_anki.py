"""Cards and Anki, against a stand-in that behaves like AnkiConnect 6. No test touches a real collection."""

import json
import re
import shutil
import unittest
from unittest import mock

from tests import fresh_root, tool, write_input
from tools import anki, audio, packs, store


class FakeAnki:
    """The few AnkiConnect actions the tool uses, with the same refusals."""

    disk_full = False

    def __init__(self):
        self.models, self.decks, self.notes, self.media = {}, {"Default": 1, "Professor::paper": 1}, {}, {}
        self.configs = {1: {"id": 1, "name": "Default", "new": {"perDay": 20, "delays": [1, 10], "bury": False},
                            "rev": {"perDay": 200, "bury": False}, "lapse": {"delays": [10], "leechFails": 8}}}
        self.open, self.fail_after, self.calls, self.own_cards = True, None, [], []
        self.moved = set()       # notes the learner put in another deck

    def __call__(self, action, timeout=0, **p):
        self.calls.append(action)
        if not self.open:
            raise anki.AnkiUnreachable("Anki is closed")
        return getattr(self, action)(**p)

    def version(self):
        return 6

    def modelNames(self):
        return list(self.models)

    def modelFieldNames(self, modelName):
        return self.models[modelName]

    def createModel(self, modelName, inOrderFields, css, cardTemplates):
        self.models[modelName] = inOrderFields

    def deckNames(self):
        return list(self.decks)

    def createDeck(self, deck):
        self.decks[deck] = 1

    def getDeckConfig(self, deck):
        if deck.startswith("Filtered"):
            raise anki.AnkiError("int() argument must be a string or a real number, not 'NoneType'")
        if deck.startswith(("Broken", "Borrowed", "Lent", "Empty")):
            raise anki.AnkiError("'NoneType' object has no attribute 'get'")
        return json.loads(json.dumps(self.configs[self.decks[deck]]))

    def cloneDeckConfigId(self, name, cloneFrom):
        if any(config["name"] == name for config in self.configs.values()):
            return False
        new = max(self.configs) + 1
        self.configs[new] = {**json.loads(json.dumps(self.configs[int(cloneFrom)])), "id": new, "name": name}
        return new

    def setDeckConfigId(self, decks, configId):
        self.decks.update({deck: configId for deck in decks})
        return True

    def saveDeckConfig(self, config):
        self.configs[config["id"]] = config
        return True

    def findNotes(self, query):   # like the real one, it ignores case
        if '-"deck:' in query:
            only = re.match(r"nid:(\d+) ", query)
            return sorted(i for i in self.moved & set(self.notes) if not only or i == int(only.group(1)))
        return [i for i, note in self.notes.items() if f'"Key:{note["fields"]["Key"]}"'.lower() in query.lower()]

    def findCards(self, query):
        if '"deck:Empty' in query or ("-deck:filtered" in query and "Broken" not in query):
            return []
        if re.match('"deck:(Broken|Borrowed|Lent)', query):
            return [1]
        return self.own_cards if "-\"note:" in query else []

    def sync(self):
        pass

    def cardsInfo(self, cards):
        return [{"deckName": "Borrowed"}]         # where a borrowed card sits now

    def notesInfo(self, notes):
        return [{"fields": {k: {"value": v} for k, v in self.notes[i]["fields"].items()}} if i in self.notes else {}
                for i in notes]           # like the real one, an empty answer for a deleted note

    def addNote(self, note):
        if self.fail_after is not None and len(self.notes) >= self.fail_after:
            self.open = False
            raise anki.AnkiUnreachable("Anki is closed")
        if "refuse" in note["fields"]["Meaning"]:
            raise anki.AnkiError("cannot create note because it is empty")
        self.notes[len(self.notes) + 100] = note
        return len(self.notes) + 99

    def updateNoteFields(self, note):
        self.notes[note["id"]]["fields"].update(note["fields"])

    def storeMediaFile(self, filename, data, deleteExisting):
        assert deleteExisting is False
        if self.disk_full:
            raise anki.AnkiError("disk full")
        self.media[filename] = data


def card(word, **more):
    return {"word": word, "meaning": f"meaning of {word}", **more}


class AnkiTests(unittest.TestCase):
    def setUp(self):
        self.root = fresh_root(self)
        self.fake = FakeAnki()
        patcher = mock.patch.object(anki, "anki", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_tool(self, *args, **options):
        return tool(self.root, "anki", args[0], *args[1:], "--lang", "xx", **options)

    def add(self, *cards, **options):
        write_input(self.root, {"cards": list(cards)})
        return self.run_tool("add", "--values", **options)

    def queue(self):
        return json.loads((self.root / "learner/xx/cards.json").read_text(encoding="utf-8"))["cards"]

    def test_setup_touches_only_its_own_deck_and_settings(self):
        before = json.dumps(self.fake.configs[1])
        self.run_tool("setup")
        self.run_tool("setup")   # safe to repeat
        self.assertEqual(json.dumps(self.fake.configs[1]), before)
        self.assertEqual(self.fake.decks["Professor::paper"], 1)
        own = self.fake.decks["Languages::Testish"]
        self.assertNotEqual(own, 1)
        self.assertEqual(self.fake.decks["Languages::Testish::1 My words"], own)
        self.assertEqual(self.fake.configs[own]["new"]["perDay"], 7)
        self.assertEqual(len(self.fake.configs), 2)

    def test_a_deck_the_learner_already_has_is_left_alone(self):
        self.fake.decks["Languages::Testish"], self.fake.own_cards = 1, [5]
        self.assertIn("already have a deck", self.run_tool("setup", ok=False))
        self.assertEqual((self.fake.decks["Languages::Testish"], self.fake.models), (1, {}))

    def test_a_deck_that_replaced_ours_is_left_alone_too(self):
        self.run_tool("setup")
        for name in [name for name in self.fake.decks if name.startswith("Languages")]:
            del self.fake.decks[name]
        self.fake.decks["Languages::Testish"], self.fake.own_cards = 1, [5]
        self.assertIn("already have a deck", self.run_tool("setup", ok=False))
        self.assertEqual(self.fake.decks["Languages::Testish"], 1)

    def test_setup_repairs_a_deck_that_was_deleted(self):
        self.run_tool("setup")
        own = self.fake.decks["Languages::Testish"]
        self.fake.decks["Languages::Testish::2 Core words"] = 1
        self.run_tool("setup")
        self.assertEqual(self.fake.decks["Languages::Testish::2 Core words"], own)
        self.assertEqual(len(self.fake.configs), 2)
        for name in [name for name in self.fake.decks if name.startswith("Languages")]:
            del self.fake.decks[name]          # the settings group stays behind in Anki
        for _ in range(2):
            self.run_tool("setup")
            self.assertEqual(self.fake.configs[self.fake.decks["Languages::Testish"]]["name"], "Language tutor: Testish 2")
        self.run_tool("new-per-day", "0")

    def test_a_dropped_core_word_stays_away_and_a_twin_gets_a_context(self):
        core = [{"key": f"xx:{w}", "word": w, "meaning": w, "example": f"{w} aquí", "example_meaning": w} for w in ("uno", "dos")]
        with mock.patch.object(anki, "core_cards", lambda pack: core):
            self.run_tool("setup")
            self.run_tool("core")
            self.run_tool("drop", "xx:uno")
            self.assertIn("No more core words", self.run_tool("core"))
        self.add(card("dos", source="other:1", context="los dos"))
        self.assertEqual([c.get("context") for c in self.queue()], ["dos aquí", "los dos"])
        self.assertIn("Sent 2 cards. 0 still waiting", self.run_tool("push"))
        self.add(card("dos", source="other:2", context="a dos"))      # now both others have one already
        self.add(card("tres"))
        self.run_tool("push")
        self.assertIn("nothing on its front", self.add(card("tres", source="other:3", context="los tres")))

    def test_words_can_be_seen_before_they_become_cards(self):
        core = [{"key": f"xx:{w}", "word": w, "meaning": f"meaning {w}", "example": f"{w} aquí", "example_meaning": w}
                for w in ("uno", "dos", "", "tres", "cuatro")]
        with mock.patch.object(anki, "core_cards", lambda pack: core):
            shown = self.run_tool("next", "--count", "3")
            self.assertFalse((self.root / "learner/xx/cards.json").exists())
            self.assertIn("tres = meaning tres", shown)      # a word that cannot be a card does not take a place
            self.assertIn("core --count 3", shown)
            self.assertNotIn("cuatro", shown)
            self.assertIn("Queued 3 core words: uno, dos, tres.", self.run_tool("core", "--count", "3"))
            self.assertIn("cuatro", self.run_tool("next"))
        self.assertEqual([c["word"] for c in self.queue()], ["uno", "dos", "tres"])

    def test_in_the_first_weeks_words_are_not_queued_in_bulk(self):
        state = self.root / "learner/xx/state.json"
        core = [{"key": f"xx:w{n}", "word": f"palabra{n}", "meaning": "word"} for n in "abcdefghijkl"]
        with mock.patch.object(anki, "core_cards", lambda pack: core):
            store.write_json(state, {"first_weeks": {"since": "2026-12-23", "look": "2027-02-03"}})
            self.assertIn("taught before its card", self.run_tool("core", ok=False))
            self.run_tool("core", "--count", "2")
            store.write_json(state, {"first_weeks": {"since": "2026-12-23", "look": "2027-02-03", "ended": "2027-01-20"}})
            self.assertIn("Queued 10 core words", self.run_tool("core"))

    def test_words_that_differ_only_in_capitals_are_two_cards(self):
        self.run_tool("setup")
        self.add(card("Morgen"), card("morgen"))
        self.assertIn("Sent 2 cards", self.run_tool("push"))
        self.assertEqual(len({c["note_id"] for c in self.queue()}), 2)

    def test_a_core_word_joins_a_lesson_word_with_the_same_spelling(self):
        self.add(card("uno", source="other:1"))
        core = [{"key": "xx:uno", "word": "uno", "meaning": "one", "example": "uno aquí", "example_meaning": "one here"}]
        with mock.patch.object(anki, "core_cards", lambda pack: core):
            out = self.run_tool("core")
            self.assertIn("Queued 1 core words", out)
            self.assertIn("nothing on its front", out)
            self.assertIn("No more core words", self.run_tool("core"))
        self.assertEqual(self.queue()[1]["context"], "uno aquí")

    def test_a_card_that_changes_while_its_sound_is_made_waits(self):
        self.run_tool("setup")
        self.add(card("uno", example="uno viejo", example_meaning="old"))
        clip = self.root / "clip.wav"
        clip.write_bytes(b"RIFF1")

        def made(pack, cards):
            path = self.root / "learner/xx/cards.json"
            path.write_text(path.read_text(encoding="utf-8").replace("uno viejo", "uno nuevo"), encoding="utf-8")
            return [{"word": clip, "example": clip, "late": False} for _ in cards], []
        with mock.patch.object(audio, "for_cards", made):
            self.assertIn("Sent 0 cards. 1 still waiting", self.run_tool("push"))
            self.assertIn("Sent 1 cards", self.run_tool("push"))

    def test_lessons_hear_that_the_deck_was_never_made(self):
        with self.assertRaisesRegex(anki.AnkiUnreachable, "step 5"):
            anki.snapshot("xx")

    def test_an_unknown_card_field_is_named(self):
        self.add({**card("uno"), "sentence": "uno y dos"}, ok=False)
        self.assertEqual(self.queue(), [])

    def test_new_words_can_pause_but_only_in_the_own_settings(self):
        self.fake.decks["Languages::Testish"] = 1
        self.assertIn("own settings group", self.run_tool("new-per-day", "0", ok=False))
        self.assertEqual(self.fake.configs[1]["new"]["perDay"], 20)
        self.run_tool("setup")
        self.run_tool("new-per-day", "0")
        self.assertEqual(self.fake.configs[self.fake.decks["Languages::Testish"]]["new"]["perDay"], 0)
        self.assertIn("choose 0 to 15", self.run_tool("new-per-day", "40", ok=False))

    def test_a_card_travels_with_its_accents(self):
        self.run_tool("setup")
        self.add(card("niñá", example="la niñá <b>", example_meaning="the girl"))
        self.assertIn("Sent 1 cards", self.run_tool("push"))
        note = self.fake.notes[100]
        self.assertEqual(note["fields"]["Word"], "niñá")
        self.assertEqual(note["fields"]["Example"], "la niñá &lt;b&gt;")
        self.assertEqual(note["deckName"], "Languages::Testish::1 My words")
        self.assertEqual(set(note["fields"]), set(anki.FIELDS))

    def test_one_bad_card_never_blocks_the_others(self):
        self.run_tool("setup")
        self.add(card("uno"), {"word": "dos", "meaning": "refuse"}, card("tres"))
        out = self.run_tool("push")
        self.assertIn("Sent 2 cards. 1 still waiting", out)
        self.assertIn("dos: Anki said", out)

    def test_nothing_is_lost_or_sent_twice_when_anki_closes(self):
        self.run_tool("setup")
        self.add(card("uno"), card("dos"), card("tres"))
        self.fake.fail_after = 1
        self.assertIn("2 still waiting", self.run_tool("push"))
        self.fake.open, self.fake.fail_after = True, None
        self.assertIn("Sent 2 cards. 0 still waiting", self.run_tool("push"))
        self.assertEqual(len(self.fake.notes), 3)

    def with_sounds(self, *sounds):
        """Replace the download step. Each sound is (word path, example path, late)."""
        made = [dict(zip(("word", "example", "late"), sound)) for sound in sounds]
        return mock.patch.object(audio, "for_cards", return_value=(made, []))

    def test_cards_wait_for_a_recording_that_cannot_be_reached(self):
        self.run_tool("setup")
        self.add(card("uno"), card("dos"))
        with self.with_sounds((None, None, True), (None, None, False)):
            out = self.run_tool("push")
        self.assertIn("Sent 1 cards. 1 still waiting", out)
        self.assertIn("could not be downloaded", out)
        with self.with_sounds((None, None, True)):
            self.assertIn("Sent 1 cards. 0 still waiting", self.run_tool("push", "--silent"))

    def test_a_sound_anki_refuses_does_not_stop_the_other_cards(self):
        self.run_tool("setup")
        self.add(card("uno"), card("dos"))
        clip = self.root / "clip.wav"
        clip.write_bytes(b"RIFF1")
        self.fake.disk_full = True
        with self.with_sounds((clip, None, False), (None, None, False)):
            out = self.run_tool("push")
        self.assertIn("Sent 1 cards. 1 still waiting", out)
        self.assertIn("uno: Anki said disk full", out)

    def test_missing_sound_can_be_added_later_and_nothing_is_replaced(self):
        self.run_tool("setup")
        self.add(card("uno", example="uno y dos", example_meaning="one and two", extra=["listening"]), card("dos"))
        clip = self.root / "clip.wav"
        clip.write_bytes(b"RIFF1")
        with self.with_sounds((None, None, False), (clip, None, False)):
            self.run_tool("push")
        self.assertEqual(self.fake.notes[100]["fields"]["Listening"], "")
        before = dict(self.fake.notes[101]["fields"])
        with self.with_sounds((clip, clip, False)) as made:
            self.assertIn("Added sound to 1 cards", self.run_tool("sound"))
        self.assertEqual([c["word"] for c in made.call_args.args[1]], ["uno"])
        now = self.fake.notes[100]["fields"]
        self.assertTrue(now["Audio"].startswith("[sound:tutor-") and now["ExampleAudio"] and now["Listening"] == "y")
        self.assertEqual(self.fake.notes[101]["fields"], before)
        self.fake.notes[100]["fields"]["ExampleAudio"] = ""
        self.fake.notes[101]["fields"]["Audio"] = ""
        with self.with_sounds((None, None, False)) as made:
            out = self.run_tool("sound", "--limit", "1")
        self.assertEqual([c["word"] for c in made.call_args.args[1]], ["dos"])      # the silent word goes first
        self.assertIn("1 words still have no recording", out)
        self.assertIn("1 more cards were not looked at", out)
        self.assertNotIn("Run it again", out)      # that would look at the same card for ever

    def test_a_note_that_already_exists_is_recognised(self):
        self.run_tool("setup")
        self.add(card("uno"))
        self.run_tool("push")
        path = self.root / "learner/xx/cards.json"
        saved = json.loads(path.read_text(encoding="utf-8"))
        del saved["cards"][0]["note_id"]
        path.write_text(json.dumps(saved), encoding="utf-8")
        self.run_tool("push")
        self.assertEqual(len(self.fake.notes), 1)

    def test_cards_wait_while_anki_is_closed(self):
        self.fake.open = False
        self.add(card("uno"))
        self.assertIn("1 waiting", self.run_tool("list"))
        self.assertIn("Anki", self.run_tool("check", ok=False))

    def test_nothing_is_uploaded_before_the_learner_agrees(self):
        self.assertIn("nobody asked the learner yet", self.run_tool("sync", ok=False))
        self.run_tool("sync", "--allow", "no")
        self.run_tool("setup")
        self.add(card("uno"))
        self.assertIn("Nothing was synced", self.run_tool("sync"))      # another assistant, another day
        self.assertNotIn("sync", self.fake.calls)
        self.run_tool("sync", "--allow", "yes")
        self.assertNotIn("sync", self.fake.calls)
        self.run_tool("sync")
        self.assertEqual(self.fake.calls.count("sync"), 1)
        shutil.copytree(self.root / "languages/xx", self.root / "languages/yy")
        self.run_tool("sync", "--allow", "no")                          # Anki uploads all decks together
        self.assertIn("Nothing was synced", tool(self.root, "anki", "sync", "--lang", "yy"))
        self.assertEqual(self.fake.calls.count("sync"), 1)

    def test_incomplete_cards_are_refused_and_good_ones_kept(self):
        error = self.add(card("uno"), {"word": "dos"}, card("tres", example="uno dos"), {"word": "漢字", "meaning": "x"}, ok=False)
        self.assertIn("3 card(s) were refused", error)
        self.assertEqual([c["word"] for c in self.queue()], ["uno"])
        left = json.loads((self.root / "learner/xx/input.json").read_text(encoding="utf-8"))["cards"]
        self.assertEqual([c["word"] for c in left], ["dos", "tres", "漢字"])      # to correct and add again
        self.assertEqual(left[1]["example"], "uno dos")

    def test_a_card_the_learner_moved_is_theirs(self):
        self.run_tool("setup")
        self.add(card("uno"), card("dos"))
        self.run_tool("push")
        self.fake.moved, before = {100}, json.dumps(self.fake.notes[100])
        clip = self.root / "clip.wav"
        clip.write_bytes(b"RIFF1")
        with self.with_sounds((clip, None, False)) as made:
            out = self.run_tool("sound")
        self.assertEqual([c["word"] for c in made.call_args.args[1]], ["dos"])
        self.assertIn("1 cards were moved to another deck", out)
        write_input(self.root, {"meaning": "one"})
        self.assertIn("moved to another deck", self.run_tool("update", "xx:uno", "--values", ok=False))
        self.fake.moved = set()

        def slow(pack, cards):                  # moved, or given a sound, while the recordings are downloaded
            self.fake.moved = {100}
            self.fake.notes[101]["fields"]["Audio"] = "[sound:own.mp3]"
            return [{"word": clip, "example": None, "late": False}] * len(cards), []
        self.fake.notes[101]["fields"]["Audio"] = ""
        with mock.patch.object(audio, "for_cards", side_effect=slow):
            self.assertIn("Added sound to 0 cards", self.run_tool("sound"))
        self.assertEqual(self.fake.notes[101]["fields"]["Audio"], "[sound:own.mp3]")
        self.assertEqual(json.dumps(self.fake.notes[100]), before)

    def test_a_note_with_a_reused_number_is_not_changed(self):
        self.run_tool("setup")
        self.add(card("uno"))
        self.run_tool("push")
        self.fake.notes[100]["fields"]["Key"] = "someone:else"
        write_input(self.root, {"meaning": "one"})
        self.assertIn("Nothing was changed", self.run_tool("update", "xx:uno", "--values", ok=False))
        self.assertEqual(self.fake.notes[100]["fields"]["Meaning"], "meaning of uno")

    def test_a_sentence_edited_in_anki_never_gets_the_sound_of_the_old_one(self):
        self.run_tool("setup")
        self.add(card("uno", example="solo uno", example_meaning="only one"))
        self.run_tool("push")
        self.fake.notes[100]["fields"]["Example"] = "quiero&nbsp;uno"
        clip = self.root / "clip.wav"
        clip.write_bytes(b"RIFF1")
        with self.with_sounds((clip, clip, False)):
            self.assertIn("another word or sentence in Anki than here, so they got no sound: xx:uno", self.run_tool("sound"))
        self.assertEqual(self.fake.notes[100]["fields"]["ExampleAudio"], "")
        self.fake.notes[100]["fields"]["Example"] = "quiero uno"
        write_input(self.root, {"example": "quiero uno"})
        self.assertIn("says this already", self.run_tool("update", "xx:uno", "--values"))
        with self.with_sounds((clip, clip, False)) as made:
            self.assertIn("Added sound to 1 cards", self.run_tool("sound"))
        self.assertEqual(made.call_args.args[1][0]["example"], "quiero uno")

    def test_a_shared_settings_group_is_never_changed(self):
        self.run_tool("setup")
        own = self.fake.decks["Languages::Testish"]
        self.fake.decks.update({"Mine": own, "Filtered one": 0})
        before = json.dumps(self.fake.configs[own])
        self.assertIn("Mine", self.run_tool("new-per-day", "0", ok=False))
        self.run_tool("setup")
        self.assertEqual(json.dumps(self.fake.configs[own]), before)
        self.assertEqual(self.fake.decks["Mine"], own)
        self.assertNotEqual(self.fake.decks["Languages::Testish"], own)
        self.run_tool("new-per-day", "0")
        self.assertEqual(json.dumps(self.fake.configs[own]), before)
        now = self.fake.decks["Languages::Testish"]
        self.fake.decks["Languages::Testish::Mine too"] = now          # a deck of their own inside ours
        self.assertIn("Mine too", self.run_tool("new-per-day", "5", ok=False))
        self.fake.decks["Languages::Testish::Mine too"] = 1
        for unreadable in ("Broken", "Lent", "Empty"):      # with own cards, with all of them borrowed away, with none
            self.fake.decks[unreadable] = now
            self.assertIn(f"did not show the settings of the deck {unreadable}", self.run_tool("new-per-day", "5", ok=False))
            self.assertEqual(self.fake.configs[now]["new"]["perDay"], 0)
            del self.fake.decks[unreadable]
        self.fake.decks["Borrowed"] = 0                     # a filtered deck, whatever the error says
        self.run_tool("new-per-day", "5")

    def test_cards_of_a_deleted_deck_come_back_only_when_asked(self):
        self.run_tool("setup")
        self.add(card("uno"), card("dos"))
        self.run_tool("push")
        self.assertNotIn("not in Anki any more", self.run_tool("setup"))
        del self.fake.notes[100]
        self.assertIn("1 cards that were sent are not in Anki any more", self.run_tool("setup"))
        self.assertIn("0 still waiting", self.run_tool("push"))
        self.assertEqual(len(self.fake.notes), 1)                  # nothing returns by itself
        self.assertIn("1 cards wait to be sent again: uno", self.run_tool("requeue"))
        self.fake.notes[200] = self.fake.notes.pop(101)            # so that the stand-in picks a free number
        self.queue_note("dos", 200)
        self.run_tool("push")
        self.assertEqual(sorted(n["fields"]["Word"] for n in self.fake.notes.values()), ["dos", "uno"])

    def queue_note(self, word, number):
        path = self.root / "learner/xx/cards.json"
        saved = json.loads(path.read_text(encoding="utf-8"))
        next(c for c in saved["cards"] if c["word"] == word)["note_id"] = number
        path.write_text(json.dumps(saved), encoding="utf-8")

    def test_a_word_with_the_same_spelling_needs_a_clue_on_the_front(self):
        self.add(card("banco", source="a"))
        self.add(card("banco", source="b"), ok=False)
        self.add(card("banco", source="b", context="banco del parque"))
        self.assertEqual(len(self.queue()), 2)

    def test_a_lesson_adds_few_words_and_few_extra_cards(self):
        self.assertIn("at most 5", self.add(*[card(f"w{i}") for i in range(6)], ok=False))
        self.add(*[card(f"palabra{c}", extra=["listening", "typing"]) for c in "abc"])
        self.assertIn("card(s) were refused", self.add(card("palabrad", extra=["typing"]), ok=False))

    def test_an_update_is_shown_first_and_applied_only_as_shown(self):
        self.run_tool("setup")
        self.add(card("uno"))
        self.run_tool("push")
        write_input(self.root, {"meaning": "one"})
        preview = self.run_tool("update", "xx:uno", "--values")
        self.assertIn("'meaning of uno' -> 'one'", preview)
        self.assertEqual(self.fake.notes[100]["fields"]["Meaning"], "meaning of uno")
        token = preview.rsplit(" ", 1)[1].strip()
        self.run_tool("update", "xx:uno", "--values", "--apply", token)
        self.assertEqual(self.fake.notes[100]["fields"]["Meaning"], "one")
        self.assertEqual(self.queue()[0]["meaning"], "one")

    def test_core_words_come_in_order_and_only_once(self):
        core = [{"key": f"xx:c{i}", "word": f"palabra{chr(97 + i)}", "meaning": str(i)} for i in range(5)]
        (self.root / "languages/xx/core.json").write_text(json.dumps(core), encoding="utf-8")
        self.assertIn("Queued 3", self.run_tool("core", "--count", "3"))
        self.assertIn("Queued 2", self.run_tool("core", "--count", "3"))
        self.assertIn("No more core words", self.run_tool("core"))
        self.assertEqual([c["key"] for c in self.queue()], [c["key"] for c in core])

    def test_a_core_word_met_in_a_lesson_moves_to_the_front(self):
        core = [{"key": "xx:src", "word": "palabra", "meaning": "word", "source": "src"}]
        (self.root / "languages/xx/core.json").write_text(json.dumps(core), encoding="utf-8")
        self.run_tool("core")
        self.add(card("palabra", source="src"))
        self.assertEqual([c["from"] for c in self.queue()], ["mine"])

    def test_a_refused_card_does_not_push_out_the_core_word(self):
        core = [{"key": "xx:src", "word": "palabra", "meaning": "word", "source": "src"}]
        (self.root / "languages/xx/core.json").write_text(json.dumps(core), encoding="utf-8")
        self.run_tool("core")
        self.add(card("palabra", source="src", example="sin traducir"), ok=False)
        self.assertEqual([(c["word"], c["from"]) for c in self.queue()], [("palabra", "core")])

    def test_the_templates_use_only_known_fields_and_make_optional_cards_optional(self):
        import re
        used = set(re.findall(r"{{(?:[#/^]|type:)?(\w+)}}", json.dumps(anki.TEMPLATES)))
        self.assertEqual(used - {"FrontSide"} - set(anki.FIELDS), set())
        for template in anki.TEMPLATES[1:]:
            field = {"Listen": "Listening", "Type": "Typing"}[template["Name"]]
            self.assertRegex(template["Front"], rf"^{{{{#{field}}}}}.*{{{{/{field}}}}}$")
        with mock.patch.object(store, "ROOT", self.root):
            made = anki.fields({**card("uno"), "key": "k", "extra": ["listening"]}, packs.Pack("xx"))
        self.assertEqual(made["Listening"], "")   # no recording, so a listening card would be silent


if __name__ == "__main__":
    unittest.main()
