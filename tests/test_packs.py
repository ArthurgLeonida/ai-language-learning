"""Every language pack in the repository, and the Korean pack's own checks.

The dictionary tests need the downloaded data and are skipped without it.
"""

import importlib.util
import itertools
import json
import re
import sqlite3
import unittest
from pathlib import Path
from unittest import mock

from tests import fresh_root, tool
from tools import anki, audio, packs, plan, store

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "data" / "ko"
CODES = sorted(path.parent.name for path in (REPO / "languages").glob("*/pack.json"))


def korean():
    spec = importlib.util.spec_from_file_location("korean_pack", REPO / "languages/ko/pack.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class EveryPack(unittest.TestCase):
    def test_every_pack_is_sound(self):
        self.assertIn("ko", CODES)
        for code in CODES:
            with self.subTest(code):
                self.assertEqual(packs.problems(packs.Pack(code)), [])

    def test_the_path_can_be_walked_to_its_end(self):
        for code in CODES:
            points, state = packs.Pack(code).points, {"points": {}}
            while point := plan.next_point(points, state):
                state["points"][point["id"]] = {"status": "used", "introduced": "2027-01-01", "seen": "2027-01-01", "attempts": []}
            self.assertEqual(len(state["points"]), len(points))

    def test_a_contrast_can_be_asked_and_checked_in_one_voice(self):
        for code in CODES:
            pack = packs.Pack(code)
            for group in pack.sounds["sets"]:
                if group["kind"] != "contrast" or not pack.clips:
                    continue
                for item in group["items"]:
                    words = [word for choice, word in item.items() if choice != "_"]
                    shared = set.intersection(*(set(pack.clips.get(word, {})) for word in words))
                    self.assertTrue(shared, f"{group['id']}: {words} share no voice")
                for held_out in (True, False):
                    half = [i for i in group["items"] if (i.get("_") == "test") == held_out]
                    for pair in itertools.combinations(group["choices"], 2):
                        self.assertTrue(any(set(pair) <= set(item) for item in half), f"{group['id']}: {pair} is never compared")

    def test_calibration_words_are_on_the_page(self):
        for code in CODES:
            pack = packs.Pack(code)
            words = set(audio.trainer_words(pack))
            self.assertEqual({w for pair in pack.sounds.get("calibration", []) for w in pair} - words, set())

    def test_dates_say_where_they_come_from(self):
        for code in CODES:
            events = packs.Pack(code).exams["dates"]
            self.assertEqual(len({e["id"] for e in events}), len(events))
            for event in events:
                plan.date(event["date"])
                self.assertLessEqual(event["date"], event.get("end", event["date"]))
                self.assertIn(event["status"], ("official", "provisional", "expected"))
                self.assertTrue(event["source"].startswith("https://"), event["id"])

    def test_a_broken_pack_is_described_not_crashed_on(self):
        root = fresh_root(self)
        path = root / "languages/xx/path.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["points"][0]["needs"] = ["later"]
        data["points"][1]["id"] = "Not An Id"
        path.write_text(json.dumps(data), encoding="utf-8")
        error = tool(root, "packs", "validate", "--lang", "xx", ok=False)
        self.assertIn("problems in languages/xx", error)

    def test_a_pair_that_is_never_compared_is_a_mistake_in_the_pack(self):
        root = fresh_root(self)
        path = root / "languages/xx/sounds.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["sets"][0]["choices"].append("l")
        data["sets"][0]["items"] += [{"r": "coro", "l": "colo"}, {"r": "hora", "l": "hola", "_": "test"}]
        path.write_text(json.dumps(data), encoding="utf-8")
        with mock.patch.object(store, "ROOT", root):
            found = " ".join(packs.problems(packs.Pack("xx")))
        self.assertIn("no training item compares rr with l", found)
        self.assertIn("no held-out item compares rr with l", found)
        self.assertNotIn("compares r with l", found)


class KoreanText(unittest.TestCase):
    """Checks that need no dictionary."""

    @classmethod
    def setUpClass(cls):
        cls.ko = korean()
        cls.pack = packs.Pack("ko")

    def test_politeness_is_labelled_only_when_it_is_clear(self):
        def label(text):
            return [name for _, name in self.ko.register(text)]
        self.assertEqual(label("저는 학생이에요."), ["해요체"])
        self.assertEqual(label("안녕하십니까?"), ["합니다체"])
        self.assertEqual(label("밥 먹었어?"), ["반말"])
        for casual in ("집에 가.", "커피 마셔.", "뭐 해?", "하지 마.", "이거 봐.", "너무 추워."):
            self.assertEqual(label(casual), ["반말"], casual)
        for open_ending in ("안녕하세요, 할머니!", "안녕하세요, 지수 언니!", "네, 어머니."):      # a name settles nothing
            self.assertEqual(label(open_ending), [None], open_ending)
        for casual in ("그게 뭐니?", "좋아요, 가자!", "빨리 일어나.", "이거 너무 비싸."):
            self.assertEqual(label(casual), ["반말"], casual)
        self.assertEqual(label("나는 학교에 갔다."), ["plain"])
        self.assertEqual(label("커피 두 잔"), [None])

    def test_the_first_words_are_complete_and_unique(self):
        core = json.loads((REPO / "languages/ko/core.json").read_text(encoding="utf-8"))
        self.assertIn("CC BY-SA", core["licence"])
        words = core["words"]
        self.assertGreater(len(words), 900)
        self.assertEqual(len({w["id"] for w in words}), len(words))
        for word in words:
            self.assertRegex(word["id"], r"^krdict:\d+:\d+$")
            self.assertNotRegex(word["meaning"], "[가-힣]")
            self.assertEqual("example" in word, "example_meaning" in word, word["word"])

    def test_no_romanization_in_what_the_learner_reads(self):
        text = json.dumps([self.pack.points, self.pack.sounds["sets"]], ensure_ascii=False)
        for slip in ("haeyo", "imnida", "eopseo", "annyeong", "gamsa", "juseyo", "ieyo", "seumnida"):
            self.assertNotIn(slip, text.lower())


@unittest.skipUnless((DATA / "krdict.sqlite").exists(), "needs: python tools/packs.py fetch --lang ko")
class KoreanDictionary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ko = korean()
        cls.pack = packs.Pack("ko")

    def test_common_words_are_not_lost_to_the_idioms_that_share_their_number(self):
        for word, meaning in (("사람", "person"), ("물", "water"), ("먹다", "eat"), ("하다", "do")):
            found = " ".join(sense["meaning"] for sense in self.ko.lookup(DATA, word))
            self.assertIn(meaning, found, word)
        base = sqlite3.connect(DATA / "krdict.sqlite")
        try:
            self.assertGreater(base.execute("SELECT COUNT(*) FROM entries").fetchone()[0], 53_000)
        finally:
            base.close()

    def test_a_spelling_with_several_words_keeps_them_apart(self):
        senses = self.ko.lookup(DATA, "먹다")
        self.assertGreater(len({sense["id"].split(":")[1] for sense in senses}), 1)

    def test_pronunciation_comes_from_the_dictionary(self):
        self.assertEqual(self.ko.lookup(DATA, "국물")[0]["pronunciation"].replace("ː", ""), "궁물")

    def test_an_inflected_form_leads_to_its_word(self):
        for form, word in (("먹어요", "먹다"), ("예뻐요", "예쁘다"), ("갔어요", "가다"), ("마셨어요?", "마시다"), ("더워요", "덥다"),
                           ("했습니다", "하다"), ("앉으세요", "앉다"), ("읽고", "읽다"), ("들어요", "듣다"), ("왔어", "오다"), ("공부해요", "공부하다"), ("일했어요", "일하다"),
                           ("전화합니다", "전화하다"), ("가져가요", "가져가다")):
            self.assertIn(word, self.ko.lookup_form(DATA, form), form)

    def test_polite_forms_from_the_path_lead_to_the_beginner_word(self):
        for form, word in (("드세요", "들다"), ("아니에요", "아니다"), ("계세요", "계시다"), ("주무세요", "주무시다"),
                           ("아세요", "알다"), ("만드세요", "만들다"), ("보냈어요", "보내다"), ("시작됐어요", "시작되다"),
                           ("가세요", "가다"), ("쓰세요", "쓰다"), ("주세요", "주다"), ("도우세요", "돕다")):
            self.assertIn(word, self.ko.lookup_form(DATA, form)[:3], form)
        self.assertLess(*(self.ko.lookup_form(DATA, "드세요").index(word) for word in ("들다", "드세다")))

    def test_the_everyday_sense_is_shown_even_when_it_is_far_down(self):
        out = tool(REPO, "packs", "lookup", "쓰다", "--lang", "ko")
        self.assertIn("krdict:71285:1", out)

    def test_a_form_that_is_also_a_headword_shows_both(self):
        found = json.loads(tool(REPO, "packs", "lookup", "가요", "--lang", "ko"))
        self.assertIn("가다", found["가요 can also be a form of"])
        self.assertTrue(any("go" in sense["meaning"] for sense in found["가다"]))
        self.assertIsInstance(found["가요"], list)

    def test_an_ending_can_be_looked_up_as_it_is_written(self):
        out = tool(REPO, "packs", "lookup", "-네요", "--lang", "ko")
        self.assertIn("krdict:85934", out)

    def test_the_example_must_hold_the_word_and_not_its_neighbour(self):
        def holds(word, sentence):
            found = next(s for s in self.ko.lookup(DATA, word) if s["level"])
            return not any("does not contain" in problem for problem in self.ko.check_card(
                {"word": word, "meaning": "x", "source": found["id"], "example": sentence, "example_meaning": "x"}, DATA))
        for word, sentence in (("가다", "내일 한국에 갈 거예요."), ("보다", "주말에 영화를 볼 거예요."), ("사다", "어제 산 옷이 마음에 들어요."),
                               ("공부하다", "저는 공부 안 해요."), ("계시다", "할머니는 집에 계세요."), ("돕다", "제가 도울게요."),
                               ("수영하다", "수영은 못 해요."), ("운동하다", "요즘 운동도 해요."), ("누구", "누가 왔어요?"),
                               ("가다", "비가 와도 간대요."), ("하다", "제가 할게요."), ("크다", "키가 큰가요?"), ("오다", "늦게 오느라고 못 봤어요."),
                               ("물", "찬물 말고 물 주세요."), ("물", "이건 물이에요."), ("책", "제 책과 공책이에요."), ("눈", "눈이 와요."), ("집", "집에서 쉬어요."),
                               ("뭐", "뭘 먹어요?"), ("이거", "이건 뭐예요?"),
                               ("공부하다", "공부를 열심히 할 거예요."), ("운동하다", "운동을 하고 쉬어요."), ("말하다", "말을 잘 못 해요."),
                               ("공부하다", "공부를 한 사람이에요."), ("공부하다", "공부를 꾸준히 해요."), ("운동하다", "운동을 정말 열심히 해요."),
                               ("청소하다", "청소를 깨끗하게 했어요."), ("공부하다", "공부를 한 대학생이에요."), ("공부하다", "공부를 한 분이에요."), ("공부하다", "지금 공부합니다."), ("이것", "이걸 주세요."), ("여기", "여긴 도서관이에요."),
                               ("배우다", "한국어를 배워요."), ("모르다", "잘 몰랐어요."), ("만들다", "제가 만든 빵이에요.")):
            self.assertTrue(holds(word, sentence), sentence)
        for word, sentence in (("좋아하다", "날씨가 좋아요."), ("재미있다", "영화가 재미없어요."), ("돌아가다", "한국에 돌아왔어요."),
                               ("나가다", "밖에 나와요."), ("살다", "어제 옷을 샀어요."), ("좋아하다", "좋아도 해요."),
                               ("공부하다", "공부는 재미있어요."), ("공부하다", "공부는 한 시간이면 충분해요."), ("운동하다", "운동은 정말 한 번만 쉬어요."), ("운동하다", "운동은 한 세트면 충분해요."), ("운동하다", "오늘 운동은 한 시간입니다."),
                               ("운동하다", "오늘 운동은 한 시간이에요."), ("운동하다", "운동은 한 시간이었어요."),
                               ("공부하다", "공부는 재미있지만 숙제를 해요."), ("운동하다", "운동 한국에서 배웠어요."),
                               ("요리하다", "요리도 맛있어요."), ("공부하다", "공부 하루만 쉬어요."), ("말하다", "정말 해요?"), ("전화하다", "전화를 받았어요."),
                               ("시작하다", "수업이 시작돼요."), ("배우다", "배가 아파요."),
                               ("물", "선물을 샀어요."), ("물", "물건이 많아요."), ("물", "물가가 비싸요."), ("책", "산책을 해요."), ("책", "책상이 커요."),
                               ("사다", "사람이 많아요."), ("가다", "비가 와요."), ("가다", "가방이 커요."), ("보다", "봄이 왔어요."), ("오다", "오늘 쉬어요."),
                               ("하다", "한국은 추워요."), ("일", "일요일에 만나요.")):
            self.assertFalse(holds(word, sentence), sentence)

    def test_every_core_card_passes_the_checks_it_will_meet_later(self):
        queue = {"cards": []}
        for card in anki.core_cards(self.pack):
            card["from"] = "core"
            self.assertEqual(anki.card_problems(card, self.pack, queue), [], card["word"])
            queue["cards"].append(card)

    def test_a_card_with_a_wrong_sense_or_a_wrong_politeness_is_refused(self):
        def problems(**card):
            return self.ko.check_card({"word": "먹다", "meaning": "to eat", "source": "krdict:58272:1", **card}, DATA)
        self.assertEqual(problems(), [])
        self.assertTrue(problems(source="krdict:1:1"))
        self.assertTrue(problems(word="마시다"))
        self.assertTrue(problems(example="안녕하세요. 밥 먹었어?", example_meaning="Hello. Did you eat?"))

    def test_slang_needs_no_dictionary_and_keeps_every_other_check(self):
        def problems(**card):
            return self.ko.check_card({"word": "꿀잼", "meaning": "great fun (slang)", "slang": True, **card}, DATA)
        self.assertEqual(problems(example="이 드라마 꿀잼이에요.", example_meaning="This drama is great fun."), [])
        self.assertEqual(problems(word="쩔다", example="이 노래 쩔어요.", example_meaning="This song is amazing."), [])
        self.assertTrue(problems(slang=False))
        self.assertTrue(problems(source="krdict:1:1"))                      # a source that is given has to be right
        self.assertTrue(problems(meaning="kkuljaem"))
        self.assertTrue(problems(example="이 드라마 좋아요.", example_meaning="This drama is good."))
        self.assertTrue(problems(example="안녕하세요. 이거 꿀잼이야.", example_meaning="Hello. This is great fun."))
        self.assertTrue(problems(example="이 드라마 꿀잼이에요.", example_meaning="x", example_from="dictionary"))


if __name__ == "__main__":
    unittest.main()
