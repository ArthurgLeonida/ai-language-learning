"""The sound path, audio limits and the practice page's server."""

import collections
import datetime as dt
import http.client
import io
import json
import os
import random
import socket
import subprocess
import sys
import threading
import unittest
import urllib.error
import wave
from pathlib import Path
from unittest import mock

from tests import REPO, SOUNDS, fresh_root, tool, write_input
from tools import audio, packs, practice, sounds, store

GROUP = SOUNDS["sets"][0]


def result(mode, correct, trials=20, date="2027-01-01", **more):
    return {"set": "r-rr", "mode": mode, "correct": correct, "trials": trials, "date": date, "minutes": 5, **more}


def clip(seconds=1.0, rate=16000, channels=1):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x01\x00" * int(seconds * rate) * channels)
    return out.getvalue()


class PathTests(unittest.TestCase):
    def step(self, *results, today="2027-01-02"):
        group, mode = sounds.next_step(SOUNDS["sets"], list(results), today)
        return group and group["id"], mode

    def test_a_set_starts_with_a_check_then_trains_then_checks_again(self):
        self.assertEqual(self.step(), ("r-rr", "check"))
        first = result("check", 10)
        self.assertEqual(self.step(first), ("r-rr", "drill"))
        self.assertEqual(self.step(first, result("drill", 60, 80)), ("r-rr", "drill"))
        self.assertEqual(self.step(first, result("drill", 60, 80), result("drill", 70, 80)), ("r-rr", "check"))

    def test_someone_who_already_hears_it_skips_the_training(self):
        self.assertEqual(self.step(result("check", 19)), (None, None))
        self.assertTrue(sounds.status(GROUP, [result("check", 19)])["first_passed"])

    def test_a_passed_set_returns_after_a_month(self):
        self.assertEqual(self.step(result("check", 19), today="2027-01-31"), ("r-rr", "check"))

    def test_a_set_is_put_aside_instead_of_drilled_forever(self):
        stuck = [result("check", 10)] + [result("drill", 50, 80)] * sounds.MAX_ROUNDS + [result("check", 11)]
        self.assertEqual(sounds.status(GROUP, stuck)["stage"], "aside")
        self.assertEqual(self.step(*stuck), (None, None))
        self.assertEqual(self.step(*stuck[:-1]), ("r-rr", "check"))      # never before its last check
        self.assertEqual(sounds.status(GROUP, [*stuck[:-1], result("check", 19)])["stage"], "passed")

    def test_a_good_total_cannot_hide_one_pair_that_is_mixed_up(self):
        group = {**GROUP, "exit": 0.75, "choices": ["a", "b", "c"]}
        check = result("check", 30, 36, by_pair={"a/b": [12, 12], "a/c": [6, 12], "b/c": [12, 12]})
        now = sounds.status(group, [check])
        self.assertEqual((now["stage"], now["weak_pairs"], now["first_passed"]), ("training", ["a/c"], False))
        better = {**check, "by_pair": {"a/b": [10, 12], "a/c": [9, 12], "b/c": [11, 12]}}
        self.assertEqual(sounds.status(group, [check, better])["stage"], "passed")
        self.assertEqual(sounds.status(group, [better, check])["stage"], "training")     # also after it passed once
        unasked = result("check", 24, 24, by_pair={"a/b": [12, 12], "b/c": [12, 12]})
        self.assertEqual(sounds.status(group, [unasked])["stage"], "training")

    def test_two_sets_take_turns_and_a_third_waits(self):
        sets = [{**GROUP, "id": name} for name in "abc"]
        did = lambda name, mode, correct=10: {**result(mode, correct), "set": name}
        order = [did("a", "check"), did("b", "check")]
        self.assertEqual(sounds.next_step(sets, order[:1], "2027-01-02")[0]["id"], "b")
        self.assertEqual(sounds.next_step(sets, order, "2027-01-02")[0]["id"], "a")
        order.append(did("a", "drill"))
        self.assertEqual(sounds.next_step(sets, order, "2027-01-02")[0]["id"], "b")
        order.append(did("b", "check", 19))
        self.assertEqual(sounds.next_step(sets, order, "2027-01-02"), (sets[2], "check"))

    def test_checks_use_held_out_words_and_training_never_does(self):
        self.assertEqual([i["r"] for i in sounds.pick_items(GROUP, "check")], ["caro"])
        self.assertEqual([i["r"] for i in sounds.pick_items(GROUP, "drill")], ["pero"])


class VoiceTests(unittest.TestCase):
    """A learner must not be able to answer by recognising who is speaking."""

    CLIPS = {"pero": {"low": ["p1"], "high": ["p2"]}, "perro": {"low": ["q1"]}}

    def quiz(self, clips, mode="drill"):
        return sounds.quiz(GROUP, mode, clips, [], random.Random(1))

    def test_every_answer_of_a_trial_exists_in_the_same_voice(self):
        for trial in self.quiz(self.CLIPS):
            self.assertIn(trial["clip"], ("p1", "q1"))
            self.assertEqual(trial["hear"], ["p1", "q1"])

    def test_words_without_a_shared_voice_are_not_quizzed(self):
        self.assertEqual(self.quiz({"pero": {"high": ["p2"]}, "perro": {"low": ["q1"]}}), [])

    def test_the_first_rounds_can_stay_with_the_clearest_voices(self):
        words = [(f"a{i}", f"b{i}") for i in range(4)]
        group = {**GROUP, "first_voices": "low", "items": [{"r": a, "rr": b} for a, b in words]}
        clips = {w: {"low-x": [f"{w}-low"], "high-x": [f"{w}-high"]} for pair in words for w in pair}
        clips["a0"].pop("low-x")
        heard = lambda results: {t["clip"].split("-")[1] for t in sounds.quiz(group, "drill", clips, results, random.Random(2))}
        self.assertEqual(heard([]), {"low"})
        self.assertEqual(heard([result("drill", 40, 80)] * 2), {"low", "high"})

    def test_both_answers_are_asked_about_equally_often(self):
        answers = [t["answer"] for t in self.quiz(self.CLIPS)]
        self.assertEqual(len(answers), sounds.DRILL)
        self.assertTrue(30 <= answers.count("pero") <= 50)


class PairTests(unittest.TestCase):
    """Three sounds are three pairs, and each one has to be asked about."""

    GROUP = {**GROUP, "choices": ["a", "b", "c"], "items": [
        {"a": "a1", "b": "b1"}, {"a": "a2", "b": "b2"}, {"b": "b3", "c": "c3"}, {"a": "a4", "c": "c4"},
        {"a": "ta", "b": "tb", "c": "tc", "_": "test"}, {"a": "ta2", "b": "tb2", "_": "test"}]}
    CLIPS = {word: {"low": [word]} for item in GROUP["items"] for key, word in item.items() if key != "_"}

    def test_a_check_asks_about_every_pair_equally_often(self):
        trials = sounds.quiz(self.GROUP, "check", self.CLIPS, [], random.Random(3))
        self.assertEqual(collections.Counter(t["pair"] for t in trials), {p: sounds.PAIR_CHECK for p in ("a/b", "a/c", "b/c")})
        for trial in trials:
            self.assertEqual(len(trial["options"]), 2)
            self.assertIn(trial["choice"], trial["pair"].split("/"))
            self.assertTrue(trial["answer"].startswith("t"))
        self.assertEqual(collections.Counter(t["choice"] for t in trials if t["pair"] == "a/c"), {"a": 6, "c": 6})

    def test_a_round_waits_for_the_recordings_of_every_pair(self):
        self.assertEqual([sounds.playable(self.GROUP, mode, self.CLIPS) for mode in ("check", "drill")], [1.0, 1.0])
        without = lambda gone: {word: voices for word, voices in self.CLIPS.items() if word != gone}
        self.assertEqual(sounds.playable(self.GROUP, "check", without("tc")), 0)
        self.assertEqual(sounds.playable(self.GROUP, "drill", without("c4")), 0)
        self.assertGreater(sounds.playable(self.GROUP, "check", without("tb2")), 0.5)

    def test_a_pair_with_few_words_is_still_trained(self):
        pairs = collections.Counter()
        for seed in range(10):
            for trial in sounds.quiz(self.GROUP, "drill", self.CLIPS, [], random.Random(seed)):
                pairs["/".join(sorted(option[0] for option in trial["options"]))] += 1
        self.assertGreater(min(pairs.values()) / sum(pairs.values()), 0.2)


class ResultTests(unittest.TestCase):
    def test_the_page_cannot_store_nonsense(self):
        good = {"set": "r-rr", "mode": "check", "trials": 20, "correct": 12, "minutes": 3, "by_choice": {"r": [6, 10]}}
        self.assertEqual(sounds.result_errors(good, SOUNDS["sets"]), [])
        for bad in ({"set": "x"}, {"mode": "exam"}, {"correct": 21}, {"trials": 4, "correct": 4}, {"trials": 8, "correct": 8},
                    {"minutes": "3"}, {"by_choice": {"r": [11, 10]}}, {"by_pair": {"r/rr": [3, 2]}}, {"trials": 9999}):
            self.assertTrue(sounds.result_errors({**good, **bad}, SOUNDS["sets"]), bad)


class AudioTests(unittest.TestCase):
    def setUp(self):
        self.root = fresh_root(self)
        for patcher in (mock.patch.object(store, "ROOT", self.root),
                        mock.patch.dict("os.environ", {"AZURE_SPEECH_KEY": "secret-key", "AZURE_SPEECH_REGION": "brazilsouth"})):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.pack = packs.Pack("xx")
        self.pack.info["voices"] = {"cards": "xx-Voice"}

    def test_speech_is_made_once_and_counted(self):
        with mock.patch.object(audio, "_call", return_value=b"ID3sound") as call:
            first = audio.speech(self.pack, "olá <b> & ção")
            self.assertEqual(audio.speech(self.pack, "olá <b> & ção"), first)
        call.assert_called_once()
        self.assertIn("olá &lt;b&gt; &amp; ção".encode(), call.call_args.args[1])
        self.assertEqual(audio.usage()["characters"], 13)
        with mock.patch.object(audio, "_call", return_value=b"ID3sound"):
            audio.speech(self.pack, "漢字 한글")          # only Chinese characters are billed twice
        self.assertEqual(audio.usage()["characters"], 13 + 7)

    def test_nothing_is_sent_beyond_the_free_allowance(self):
        with mock.patch.object(audio, "MAX_CHARACTERS", 10), mock.patch.object(audio, "_call") as call:
            with self.assertRaises(audio.AudioError):
                audio.speech(self.pack, "a much longer sentence")
        call.assert_not_called()

    def test_two_programs_count_their_use_together(self):
        held = audio._month_file().with_suffix(".lock")
        with store.only_one(held), mock.patch.object(store, "LOCK_WAIT", 0.05), mock.patch("sys.stderr"), \
                mock.patch.object(audio, "_call") as call, self.assertRaisesRegex(audio.AudioError, "another program"):
            audio.speech(self.pack, "pero")
        call.assert_not_called()
        self.assertFalse(held.exists())
        script = "from tools import audio\nfor _ in range(20): audio._spend(characters=1)"
        running = [subprocess.Popen([sys.executable, "-c", script], cwd=REPO, env={**os.environ, "TUTOR_ROOT": str(self.root)})
                   for _ in range(3)]
        self.assertEqual([one.wait(timeout=60) for one in running], [0, 0, 0])
        self.assertEqual(audio.usage()["characters"], 60)

    def test_only_short_16k_clips_are_sent(self):
        for bad in (b"not audio", clip(rate=44100), clip(seconds=40), clip(seconds=0.05), clip(channels=2)):
            with mock.patch.object(audio, "_call") as call, self.assertRaises(audio.AudioError):
                audio.score(self.pack, bad, "pero")
            call.assert_not_called()
        self.assertAlmostEqual(audio.clip_seconds(audio.to_wav16(clip(rate=44100, channels=2))), 1.0, places=2)

    def test_both_shapes_of_azures_answer_are_read(self):
        nested = {"RecognitionStatus": "Success", "NBest": [{"Display": "pero", "PronunciationAssessment": {"AccuracyScore": 91},
                  "Words": [{"Word": "pero", "PronunciationAssessment": {"AccuracyScore": 91, "ErrorType": "Mispronunciation"}}]}]}
        flat = {"RecognitionStatus": "Success", "NBest": [{"Display": "pero", "AccuracyScore": 91,
                "Words": [{"Word": "pero", "AccuracyScore": 91, "ErrorType": "Mispronunciation"}]}]}
        self.assertEqual(audio.read_score(nested), audio.read_score(flat))
        self.assertEqual(audio.read_score(flat)["words"][0]["problem"], "unclear")
        self.assertIsNone(audio.read_score({"RecognitionStatus": "NoMatch"})["accuracy"])

    @staticmethod
    def heard(text, accuracy=95, **word):
        return audio.read_score({"RecognitionStatus": "Success", "NBest": [{"Display": text, "Lexical": text.lower(),
            "AccuracyScore": accuracy, "Words": [{"Word": text, "AccuracyScore": accuracy, "ErrorType": "None", **word}]}]})

    def test_understood_means_this_word_and_not_a_similar_one(self):
        self.assertTrue(audio.understood(self.heard("Pero."), "pero"))
        self.assertFalse(audio.understood(self.heard("Perro."), "pero"))
        self.assertFalse(audio.understood(self.heard("Pero.", accuracy=30), "pero"))
        self.assertFalse(audio.understood(self.heard("Pero.", ErrorType="Omission"), "pero"))
        self.assertFalse(audio.understood(audio.read_score({"RecognitionStatus": "NoMatch"}), "pero"))

    def calibrate(self, score):
        words = ["pero", "perro", "caro", "carro", "coro", "corro"]
        self.pack.sounds = {"calibration": [words[i:i + 2] for i in (0, 2, 4)]}
        files = {}
        for word in words:
            (self.root / f"{word}.wav").write_bytes(clip())
            files[word] = {"low": [self.root / f"{word}.wav"]}
        spoken = iter([word for i in (0, 2, 4) for word in (words[i], words[i], words[i + 1], words[i + 1])])
        with mock.patch.object(audio, "voice_clips", return_value=files), mock.patch("builtins.print"), \
                mock.patch.object(audio, "score", side_effect=lambda pack, content, reference: score(next(spoken), reference)):
            audio.cmd_calibrate(None, self.pack)
        return audio.trust("xx")

    def test_calibration_tests_the_verdict_and_not_only_the_score(self):
        self.assertTrue(self.calibrate(lambda said, wanted: self.heard(said, 95 if said == wanted else 40))["trusted"])
        # Scores in the right order, but the wrong word is taken for the one that was asked for.
        found = self.calibrate(lambda said, wanted: self.heard(wanted, 95 if said == wanted else 80))
        self.assertEqual((found["separation"], found["trusted"], len(found["wrong_but_understood"])), (1.0, False, 6))

    def test_settings_may_have_spaces_and_a_cut_download_is_not_kept(self):
        (self.root / ".env").write_text("AZURE_SPEECH_KEY = abc\nAZURE_SPEECH_REGION = brazilsouth\n", encoding="utf-8")
        with mock.patch.dict("os.environ", {"AZURE_SPEECH_KEY": "", "AZURE_SPEECH_REGION": ""}):
            self.assertEqual(audio.settings(), {"key": "abc", "region": "brazilsouth"})
        reply = mock.MagicMock(length=900, read=lambda n: b"RIFF-half")
        reply.__enter__.return_value = reply
        with mock.patch.object(packs.Pack, "can", return_value=True), \
                mock.patch.object(packs.Pack, "run", return_value="https://example.org/a.wav"), \
                mock.patch.object(audio.urllib.request, "urlopen", return_value=reply):
            with self.assertRaises(audio.AudioError):
                audio.recording(self.pack, "dictionary:1")
            reply.length = 0
            self.assertTrue(audio.recording(self.pack, "dictionary:1").exists())

    def test_words_in_any_script_keep_their_own_recording(self):
        names = {audio._recording_stem(self.pack, f"kaikki:{word}").name.lower() for word in ("água", "égua", "水", "Morgen", "morgen")}
        self.assertEqual(len(names), 5)
        self.assertEqual(audio._recording_stem(self.pack, "krdict:91768:1").name, "krdict-91768-1")

    def test_the_key_never_shows_up(self):
        out = tool(self.root, "audio", "check", "--lang", "xx")
        self.assertIn("key found", out)
        self.assertNotIn("secret-key", out)

    def test_a_card_without_sound_is_still_a_card(self):
        with mock.patch.object(audio, "_call", side_effect=audio.AudioError("offline")) as call:
            sounds, notes = audio.for_cards(self.pack, [{"word": f"pero {n}"} for n in range(9)])
        self.assertEqual(sounds, [{"word": None, "example": None, "late": False}] * 9)
        self.assertEqual((call.call_count, len(notes)), (3, 3))   # it stops asking a service that is away

    def test_only_a_recording_that_cannot_be_reached_is_late(self):
        found = {"a": self.root / "a.wav", "b": audio.NotServed("no such file"), "c": audio.AudioError("offline"), "d": None}

        def recording(pack, source):
            if isinstance(found[source], Exception):
                raise found[source]
            return found[source]
        cards = [{"word": name, "source": name} for name in found]
        with mock.patch.object(audio, "recording", side_effect=recording), \
                mock.patch.object(audio, "speech", return_value=None):
            sounds, _ = audio.for_cards(self.pack, cards)
            self.assertEqual([sound["late"] for sound in sounds], [False, False, True, False])
            self.assertFalse(audio.for_cards(self.pack, cards[1:2])[0][0]["late"])
            # When the server has none of many words, the server is the problem and not the words.
            many = audio.for_cards(self.pack, cards[1:2] * audio.GIVE_UP_AFTER)[0]
            self.assertTrue(all(sound["late"] for sound in many))

    def test_only_a_missing_file_means_that_there_is_no_recording(self):
        def refuse(code):
            return urllib.error.HTTPError("https://example.org/a.wav", code, "no", {}, None)
        with mock.patch.object(packs.Pack, "can", return_value=True), \
                mock.patch.object(packs.Pack, "run", return_value="https://example.org/a.wav"):
            for problem, missing in ((refuse(404), True), (refuse(503), False), (http.client.IncompleteRead(b""), False)):
                with mock.patch.object(audio.urllib.request, "urlopen", side_effect=problem):
                    with self.assertRaises(audio.AudioError) as caught:
                        audio.recording(self.pack, "dictionary:1")
                    self.assertEqual(isinstance(caught.exception, audio.NotServed), missing)

    def test_speech_keeps_to_the_free_tiers_speed(self):
        clock = [0.0]
        with mock.patch.object(audio, "_call", side_effect=[audio.Busy("slow down")] + [b"ID3"] * 40), \
                mock.patch.object(audio, "time", mock.Mock(   # only there: storing a file may really have to wait
                    monotonic=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + s))), \
                mock.patch.object(audio, "_lately", audio.collections.deque(maxlen=audio.SPEECH_A_MINUTE)):
            for number in range(40):
                self.assertTrue(audio.speech(self.pack, f"frase {number}"))
        self.assertGreaterEqual(clock[0], 120)

    def test_separation_measures_whether_scores_mean_anything(self):
        self.assertEqual(audio.separation([90, 95], [20, 30]), 1.0)
        self.assertEqual(audio.separation([100, 100], [100, 100]), 0.5)


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.root = fresh_root(self)
        patcher = mock.patch.object(store, "ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        write_input(self.root, {"goal": "x"})
        tool(self.root, "session", "init", "--lang", "xx", "--date", "2026-12-23")
        self.path = self.root / "clip.wav"
        self.path.write_bytes(clip())
        finder = mock.patch.object(audio, "voice_clips", lambda pack: {
            w: {"low": [self.path]} for w in ("pero", "perro", "caro", "carro")})
        finder.start()
        self.addCleanup(finder.stop)
        self.server = practice.make_server("xx", today=lambda: dt.date(2026, 12, 23))
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.token = self.server.RequestHandlerClass.token

    def ask(self, method, path, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.request(method, path, body, {"X-Practice": self.token, **headers})
        reply = connection.getresponse()
        content = reply.read()
        connection.close()
        return reply.status, content

    def test_only_this_computer_can_reach_it(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_other_websites_and_missing_tokens_are_refused(self):
        self.assertEqual(self.ask("GET", "/api/overview")[0], 200)
        self.assertEqual(self.ask("GET", "/api/overview", **{"X-Practice": "guess"})[0], 403)
        self.assertEqual(self.ask("GET", "/api/overview", Origin="https://evil.example")[0], 403)
        self.assertEqual(self.ask("GET", "/", Host="evil.example")[0], 403)
        self.assertEqual(self.ask("POST", "/api/result", "{}", Origin="null")[0], 403)

    def test_minutes_count_once_when_the_lock_cannot_be_deleted(self):
        delete, lock = Path.unlink, self.root / "learner" / "xx" / ".lock"

        def unlink(path, *args, **options):
            if path == lock:
                raise PermissionError(32, "in use", str(path))
            return delete(path, *args, **options)

        with mock.patch.object(Path, "unlink", unlink), mock.patch.object(store, "warn"):
            self.assertEqual(self.ask("POST", "/api/time", '{"minutes": 4, "visit": "a"}')[0], 200)
        store.remove(lock, "")
        self.assertEqual(self.ask("POST", "/api/time", '{"minutes": 5, "visit": "a"}')[0], 200)
        days = store.read_lines(self.root / "learner" / "xx" / "sessions.jsonl")
        self.assertEqual(sum(block["minutes"] for day in days for block in day["blocks"]), 5)

    def test_a_refused_recording_still_gets_its_answer(self):
        for _ in range(10):   # an answer sent before the recording was read was lost now and then
            self.assertEqual(self.ask("POST", "/api/score?word=pero", b"x" * 300_000, **{"X-Practice": "old"})[0], 403)
            self.assertEqual(self.ask("POST", "/api/score?word=pero", b"x" * 3_000_000)[0], 413)

    def test_a_refused_upload_that_never_comes_does_not_wait_for_it(self):
        self.server.RequestHandlerClass.timeout = 0.3
        for extra in ("Expect: 100-continue\r\n", ""):
            with socket.create_connection(("127.0.0.1", self.port), timeout=5) as connection:
                connection.sendall(f"POST /api/score HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n{extra}"
                                   "Content-Length: 5000\r\n\r\n".encode())
                if not extra:
                    connection.sendall(b"only the start")
                self.assertIn(b" 403 ", connection.recv(4096).split(b"\r\n")[0])

    def test_files_outside_the_page_cannot_be_read(self):
        for path in ("/../learner/xx/state.json", "/clip/../../state.json", "/clip/C:%5CWindows%5Cwin.ini", "/.env"):
            self.assertEqual(self.ask("GET", path)[0], 404, path)

    def test_a_round_from_quiz_to_saved_result(self):
        status, body = self.ask("GET", "/api/quiz?set=r-rr&mode=check")
        quiz = json.loads(body)
        self.assertEqual((status, len(quiz["trials"])), (200, 24))
        self.assertEqual({t["answer"] for t in quiz["trials"]}, {"caro", "carro"})
        self.assertNotIn(b"caro", quiz["trials"][0]["clip"].encode())
        self.assertEqual(self.ask("GET", f"/clip/{quiz['trials'][0]['clip']}")[1], self.path.read_bytes())
        done = {"set": "r-rr", "mode": "check", "trials": 24, "correct": 12, "minutes": 2, "by_choice": {},
                "confused": {"caro heard as carro": 6}}
        status, body = self.ask("POST", "/api/result", json.dumps(done))
        self.assertEqual((status, json.loads(body)["mode"]), (200, "drill"))
        self.assertIn("caro heard as carro", (self.root / "learner/xx/sounds.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(self.ask("POST", "/api/result", json.dumps({**done, "correct": 99}))[0], 400)
        for name in ("one", "one", "two"):         # "one" is sent again, because its answer got lost
            self.assertEqual(self.ask("POST", "/api/result", json.dumps({**done, "mode": "drill", "round": name}))[0], 200)
        self.assertEqual([r["round"] for r in store.read_lines(self.root / "learner/xx/sounds.jsonl")], ["", "one", "two"])
        self.assertEqual(self.ask("POST", "/api/result", json.dumps({**done, "round": 7}))[0], 400)
        self.assertEqual(self.ask("POST", "/api/result", "[]")[0], 400)

    def test_lesson_sentences_can_be_heard_and_scored(self):
        self.assertEqual(json.loads(self.ask("GET", "/api/lesson")[1]), [])
        write_input(self.root, {"title": "At the café", "lines": [
            {"text": "¿Un café?", "meaning": "A coffee?"}, {"text": "Sí", "meaning": "Yes", "voice": 2}]})
        self.assertIn("2 sentences are on the practice page, 0 with an Azure voice", tool(self.root, "audio", "lesson", "--values", "--lang", "xx"))
        lines = json.loads(self.ask("GET", "/api/lesson")[1])
        self.assertEqual([(line["word"], line["voice"], line["clip"]) for line in lines], [("¿Un café?", 1, None), ("Sí", 2, None)])
        self.assertEqual(json.loads(self.ask("GET", "/api/overview")[1])["lesson"], "At the café")
        with mock.patch.object(audio, "score", return_value={"heard": "", "accuracy": None, "words": []}):
            self.assertEqual(self.ask("POST", "/api/score?word=S%C3%AD", clip())[0], 200)

    def test_time_is_counted_once_and_inside_an_open_session(self):
        sessions = self.root / "learner/xx/sessions.jsonl"
        self.ask("POST", "/api/time", '{"minutes": 3.7}')
        self.ask("POST", "/api/time", '{"minutes": 5.2}')
        self.assertEqual([json.loads(line)["minutes"] for line in sessions.read_text().splitlines()], [3, 2])
        state = store.read_json(self.root / "learner/xx/state.json")
        state["open"] = {"date": "2026-12-23", "length": "normal", "blocks": [{"kind": "sounds", "minutes": 10, "done": False}]}
        store.write_json(self.root / "learner/xx/state.json", state)
        self.ask("POST", "/api/time", '{"minutes": 9}')
        self.ask("POST", "/api/time", '{"minutes": 11}')
        block = store.read_json(self.root / "learner/xx/state.json")["open"]["blocks"][0]
        self.assertEqual((block["done"], block["minutes"]), (True, 6))
        self.assertEqual(len(sessions.read_text().splitlines()), 2)

    def test_each_visit_to_the_page_counts_its_own_time(self):
        for visit, minutes in (("a", 10), ("a", 10), ("b", 1), ("b", 12), ("a", 11)):
            self.ask("POST", "/api/time", json.dumps({"visit": visit, "minutes": minutes}))
        saved = store.read_lines(self.root / "learner/xx/sessions.jsonl")
        self.assertEqual(sum(line["minutes"] for line in saved), 11 + 12)
        self.assertEqual(self.ask("POST", "/api/time", json.dumps({"visit": "x" * 50, "minutes": 1}))[0], 400)

    def test_a_round_is_not_lost_while_the_tutor_saves(self):
        done = json.dumps({"set": "r-rr", "mode": "check", "trials": 24, "correct": 12, "minutes": 2, "by_choice": {}})
        with mock.patch.object(store, "LOCK_WAIT", 0.05), mock.patch("sys.stderr"):
            with store.lock("xx"):
                self.assertEqual(self.ask("POST", "/api/result", done)[0], 503)
                self.assertEqual(self.ask("POST", "/api/time", '{"minutes": 5}')[0], 200)      # the page may close now
            self.assertEqual(self.ask("POST", "/api/result", done)[0], 200)
            trainer = self.server.RequestHandlerClass.trainer
            self.assertTrue(trainer.later.daemon)
            trainer.later.cancel()
            self.assertTrue(trainer.save_time())
            self.assertTrue(trainer.save_time())
        self.assertEqual([line["minutes"] for line in store.read_lines(self.root / "learner/xx/sessions.jsonl")], [5])

    def test_a_second_trainer_cannot_share_the_port(self):
        with self.assertRaises(OSError):
            practice.make_server("xx", self.port)

    def test_scores_stay_plain_until_calibration_passes(self):
        answer = AudioTests.heard("pero", 88)
        with mock.patch.object(audio, "score", return_value=answer):
            shown = json.loads(self.ask("POST", "/api/score?word=pero", clip())[1])
            self.assertEqual(shown, {"heard": "pero", "understood": True})
            store.write_json(self.root / "data/xx/calibration.json", {"date": "2026-12-23", "trusted": False})
            self.assertEqual(json.loads(self.ask("POST", "/api/score?word=pero", clip())[1]), {"heard": "pero"})
            store.write_json(self.root / "data/xx/calibration.json", {"date": "2026-12-23", "trusted": True})
            self.assertEqual(json.loads(self.ask("POST", "/api/score?word=pero", clip())[1])["accuracy"], 88)
            self.assertEqual(self.ask("POST", "/api/score?word=other", clip())[0], 400)
        self.assertEqual(list(self.root.rglob("*.wav")), [self.path])   # the learner's recording was not kept


if __name__ == "__main__":
    unittest.main()
