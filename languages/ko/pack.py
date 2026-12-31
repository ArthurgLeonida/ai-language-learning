"""Korean data and checks: the learner's dictionary, the word order and card checks.

The core tools load this file through tools/packs.py. What a pack may define is
described in languages/README.md. Everything downloaded stays in data/ko/, which
Git ignores.

Meaning, pronunciation and example sentences come from the National Institute's
learner's dictionary (krdict), so a card never depends on a model's memory.
"""

import csv
import json
import os
import re
import sqlite3
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
INDEX = "krdict.sqlite"
INDEX_VERSION = 3

LEVELS = {"초급": 1, "중급": 2, "고급": 3}
LEVEL_NAMES = {1: "beginner", 2: "intermediate", 3: "advanced", 0: "unmarked"}
LANGUAGES = {"영어": "en", "스페인어": "es"}
POS = {
    "명사": "noun", "대명사": "pronoun", "수사": "numeral", "동사": "verb", "형용사": "adjective",
    "관형사": "determiner", "부사": "adverb", "감탄사": "interjection", "조사": "particle",
    "의존 명사": "dependent noun", "보조 동사": "auxiliary verb", "보조 형용사": "auxiliary adjective",
    "어미": "ending", "접사": "affix", "품사 없음": "expression",
}
UNITS = {"단어": "word", "구": "phrase", "문법‧표현": "grammar"}
OLD_AUDIO_HOST = "dicmedia.korean.go.kr"
AUDIO_HOST = "krdicmedia.korean.go.kr"
AGENT = {"User-Agent": "Mozilla/5.0 (language-learning tools)"}


def sources():
    return json.loads((HERE / "sources.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- download

def _read(url, timeout=60):
    request = urllib.request.Request(url, headers=AGENT)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _save(url, path, timeout=600):
    """Download to a temporary name first, so a broken transfer never looks finished."""
    temporary = path.with_name(path.name + ".tmp")
    request = urllib.request.Request(url, headers=AGENT)
    with urllib.request.urlopen(request, timeout=timeout) as response, temporary.open("wb") as out:
        while chunk := response.read(1 << 20):
            out.write(chunk)
    os.replace(temporary, path)


def _dictionary_url(source):
    """The download number changes with every release, so read it from the download page."""
    page = _read(source["page"]).decode("utf-8", "replace")
    found = re.search(r"batchDownload\('(\d+)'\)[^>]*>\s*Json", page, re.I)
    if not found:
        raise RuntimeError("the dictionary's download page changed; no JSON download was found")
    return source["download"].format(seq=found.group(1))


def _official_url(source):
    page = _read(source["page"]).decode("utf-8", "replace")
    detail = re.search(r'value="(uddi:[0-9a-zA-Z_:-]+)"', page)
    if not detail:
        raise RuntimeError(f"no file was found on {source['page']}")
    reply = json.loads(_read(
        "https://www.data.go.kr/tcs/dss/selectFileDataDownload.do"
        f"?publicDataPk={source['public_data_pk']}&publicDataDetailPk={detail.group(1)}&fileExtsn=csv"
    ).decode("utf-8"))
    return ("https://www.data.go.kr/cmm/cmm/fileDownload.do"
            f"?atchFileId={reply['atchFileId']}&fileDetailSn={reply['fileDetailSn']}&insertDataPrcus=N")


def fetch(data, log=print, refresh=False):
    """Download what is missing and build the index. Safe to run again."""
    data = Path(data)
    data.mkdir(parents=True, exist_ok=True)
    listed = sources()
    finders = {
        "dictionary": _dictionary_url,
        "official_words": _official_url,
        "official_grammar": _official_url,
        "combined_words": lambda source: source["download"],
    }
    for key, finder in finders.items():
        source = listed[key]
        path = data / source["file"]
        if path.exists() and not refresh:
            log(f"{source['file']}: already here")
            continue
        log(f"{source['file']}: downloading ({source['name']})")
        _save(finder(source), path)
    if refresh or not index_ready(data):
        log("building the dictionary index (about a minute)")
        count = build(data)
        log(f"indexed {count} entries")
    return data / INDEX


# ------------------------------------------------------------------- index

def _many(value):
    return value if isinstance(value, list) else [] if value is None else [value]


def _feats(node):
    """krdict writes features as one object or a list, and some have no value."""
    result = {}
    for feat in _many((node or {}).get("feat")):
        if feat.get("att"):
            result.setdefault(feat["att"], feat.get("val") or "")
    return result


def _examples(sense):
    for item in _many(sense.get("SenseExample")):
        kind, lines = "", []
        for feat in _many(item.get("feat")):
            if feat.get("att") == "type":
                kind = feat.get("val") or ""
            elif str(feat.get("att", "")).startswith("example") and feat.get("val"):
                lines.append(feat["val"].strip())
        if lines:
            yield kind, "\n".join(lines)


def _entry_rows(entry):
    code = str(entry.get("val") or "")
    feats = _feats(entry)
    # Idioms and proverbs carry the id of the word they belong to. Indexing them by that id
    # would replace the word itself, and it hits the commonest words hardest.
    unit = UNITS.get(feats.get("lexicalUnit", ""))
    if not unit:
        return None
    lemmas = [_feats(lemma).get("writtenForm", "") for lemma in _many(entry.get("Lemma"))]
    word = next((lemma for lemma in lemmas if lemma), "")
    if not code or not word:
        return None
    pronunciation = audio = ""
    forms = []
    for form in _many(entry.get("WordForm")):
        details = _feats(form)
        if details.get("type") == "발음":
            pronunciation = pronunciation or details.get("pronunciation", "")
            audio = audio or details.get("sound", "")
        elif details.get("type") == "활용":
            if details.get("writtenForm"):
                forms.append(details["writtenForm"])
            for extra in _many(form.get("FormRepresentation")):
                extra_details = _feats(extra)
                if extra_details.get("type") == "준말" and extra_details.get("writtenForm"):
                    forms.append(extra_details["writtenForm"])
    row = (
        code, word, feats.get("homonym_number", "0"), feats.get("partOfSpeech", ""),
        LEVELS.get(feats.get("vocabularyLevel", ""), 0), pronunciation,
        audio.replace("//" + OLD_AUDIO_HOST, "//" + AUDIO_HOST), feats.get("origin", ""),
        json.dumps(forms, ensure_ascii=False), unit,
        feats.get("semanticCategory", ""),
    )
    senses, examples = [], []
    for index, sense in enumerate(_many(entry.get("Sense")), 1):
        number = int(sense.get("val") or index)
        glosses = {}
        for equivalent in _many(sense.get("Equivalent")):
            details = _feats(equivalent)
            language = LANGUAGES.get(details.get("language", ""))
            if language:
                glosses[language] = (details.get("lemma", ""), details.get("definition", ""))
        english, spanish = glosses.get("en", ("", "")), glosses.get("es", ("", ""))
        senses.append((code, number, _feats(sense).get("definition", ""), *english, *spanish))
        examples += [(code, number, order, kind, text)
                     for order, (kind, text) in enumerate(_examples(sense), 1)]
    return row, senses, examples


def build(data):
    data = Path(data)
    archive = data / sources()["dictionary"]["file"]
    temporary = data / (INDEX + ".tmp")
    temporary.unlink(missing_ok=True)
    count = 0
    base = sqlite3.connect(temporary)
    try:
        base.executescript("""
            PRAGMA journal_mode = OFF;
            PRAGMA synchronous = OFF;
            CREATE TABLE entries (code TEXT PRIMARY KEY, word TEXT, homonym TEXT, pos TEXT, level INTEGER,
                                  pronunciation TEXT, audio TEXT, origin TEXT, forms TEXT, unit TEXT, category TEXT);
            CREATE TABLE senses (code TEXT, number INTEGER, definition TEXT, en TEXT, en_definition TEXT,
                                 es TEXT, es_definition TEXT, PRIMARY KEY (code, number));
            CREATE TABLE examples (code TEXT, number INTEGER, position INTEGER, kind TEXT, text TEXT);
        """)
        with zipfile.ZipFile(archive) as bundle:
            for name in sorted(bundle.namelist()):
                if not name.lower().endswith(".json"):
                    continue
                with bundle.open(name) as stream:
                    lexicon = json.load(stream)["LexicalResource"]["Lexicon"]
                for entry in _many(lexicon.get("LexicalEntry")):
                    rows = _entry_rows(entry)
                    if not rows:
                        continue
                    row, senses, examples = rows
                    base.execute("INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?,?,?)", row)
                    base.executemany("INSERT INTO senses VALUES (?,?,?,?,?,?,?)", senses)
                    base.executemany("INSERT INTO examples VALUES (?,?,?,?,?)", examples)
                    count += 1
        base.executescript(f"""
            CREATE INDEX by_word ON entries (word);
            CREATE INDEX by_sense ON examples (code, number);
            PRAGMA user_version = {INDEX_VERSION};
        """)
        base.commit()
    finally:
        base.close()
    if not count:
        temporary.unlink(missing_ok=True)
        raise RuntimeError("the dictionary archive had no entries")
    os.replace(temporary, data / INDEX)
    return count


def _open(data):
    path = Path(data) / INDEX
    if not path.exists():
        raise FileNotFoundError("the Korean dictionary is not here yet; run: python tools/packs.py fetch --lang ko")
    base = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    base.row_factory = sqlite3.Row
    return base


def index_ready(data):
    try:
        base = _open(data)
    except FileNotFoundError:
        return False
    try:
        return base.execute("PRAGMA user_version").fetchone()[0] == INDEX_VERSION
    except sqlite3.DatabaseError:
        return False
    finally:
        base.close()


# ------------------------------------------------------------------ lookup

def _sense(base, entry, sense, examples=4):
    lines = base.execute("SELECT kind, text FROM examples WHERE code = ? AND number = ? ORDER BY position",
                         (entry["code"], sense["number"])).fetchall()
    sentences = [line["text"] for line in lines if line["kind"] == "문장"]
    phrases = [line["text"] for line in lines if line["kind"] == "구"]
    return {
        "id": f"krdict:{entry['code']}:{sense['number']}",
        "word": entry["word"],
        "unit": entry["unit"],
        "pos": POS.get(entry["pos"], entry["pos"]),
        "level": LEVEL_NAMES[entry["level"]],
        "pronunciation": entry["pronunciation"],
        "origin": entry["origin"],
        "audio": entry["audio"],
        "meaning": sense["en"],
        "explanation": sense["en_definition"],
        "spanish": sense["es"],
        "definition": sense["definition"],
        "examples": sorted(sentences, key=len)[:examples],
        "phrases": sorted(phrases, key=len)[:examples],
        "forms": json.loads(entry["forms"]),
    }


def lookup(data, word, examples=4):
    """Every sense of a written form, easiest entries first.

    Spelling alone is not enough: the first 먹다 in the dictionary means "to go deaf".
    """
    base = _open(data)
    try:
        entries = base.execute("SELECT * FROM entries WHERE word = ?", (word.strip(),)).fetchall()
        entries.sort(key=lambda e: (e["level"] or 9, e["pos"].startswith("보조"), int(e["homonym"] or 0)))
        return [_sense(base, entry, sense, examples)
                for entry in entries
                for sense in base.execute("SELECT * FROM senses WHERE code = ? ORDER BY number", (entry["code"],))]
    finally:
        base.close()


def sense(data, sense_id, examples=4):
    match = re.fullmatch(r"krdict:(\d+):(\d+)", sense_id or "")
    if not match:
        return None
    base = _open(data)
    try:
        entry = base.execute("SELECT * FROM entries WHERE code = ?", (match.group(1),)).fetchone()
        row = base.execute("SELECT * FROM senses WHERE code = ? AND number = ?", match.groups()).fetchone()
        return _sense(base, entry, row, examples) if entry and row else None
    finally:
        base.close()


STEM_ENDINGS = ("으세요", "세요", "습니다", "습니까", "고", "지만", "지", "는데", "는", "네요", "거든요", "자", "겠어요", "을게요", "을까요")


CONTRACTED = {6: (20, "어"), 9: (8, "아"), 14: (13, "어")}     # vowels: ㅕ from ㅣ+어, ㅘ from ㅗ+아, ㅝ from ㅜ+어


def lookup_form(data, form):
    """Headwords that have this inflected form, for example 먹어요, 갔어요 or 더워.

    The dictionary lists the main forms of each verb. Polite 요, the past and a few
    endings that sit on the bare stem are taken off here. It finds candidates; it is
    not a full analysis.
    """
    form = form.strip(" .?!")
    tries = [form, form.removesuffix("요")]
    if form.endswith("세요") and len(form) > 2:
        tries.append(form[:-2] + "니")              # it has the same stem and is listed: 드니 for 드세요, 들으니 for 들으세요
    past = tries[1].removesuffix("어").removesuffix("습니다")
    if past and _final(past[-1]) == 20:             # 20 is ㅆ: 먹었 -> 먹어, 갔 -> 가
        tries.append(past[:-1] + chr(ord(past[-1]) - 20))
    for attempt in tries[:]:                        # some verbs are listed only in full: 마셔 is 마시어
        vowel = (ord(attempt[-1]) - 0xAC00) % 588 // 28 if attempt and _final(attempt[-1]) == 0 else None
        if vowel in CONTRACTED:
            full, ending = CONTRACTED[vowel]
            tries.append(attempt[:-1] + chr(ord(attempt[-1]) + (full - vowel) * 28) + ending)
    stems = [form[:-len(ending)] + "다" for ending in STEM_ENDINGS if form.endswith(ending) and len(form) > len(ending)]
    # Most 하다 verbs and some others have no forms in the dictionary: 공부해요, 일했어요, 전화합니다, 가져가요.
    stems += [attempt[:-1] + "하다" for attempt in tries if attempt.endswith("해") and len(attempt) > 1]
    stems += [form[:-3] + "하다"] if form.endswith("합니다") else []
    stems += [form[:-2] + "시다"] if form.endswith("세요") else []           # 계세요, 주무세요
    stems += [form[:-2] + "다"] if form.endswith("에요") else []             # 아니에요
    stems += [attempt[:-1] + "되다" for attempt in tries if attempt.endswith("돼")]
    stems += [attempt + "다" for attempt in tries[1:]]                       # 보냈어요 -> 보내
    base = _open(data)
    try:
        found = []
        for attempt in dict.fromkeys(tries):
            found += base.execute("SELECT word, level FROM entries WHERE forms LIKE ?", (f'%"{attempt}"%',)).fetchall()
        for stem in stems:
            found += base.execute("SELECT word, level FROM entries WHERE word = ?", (stem,)).fetchall()
        easiest = {}
        for row in found:
            easiest[row["word"]] = min(row["level"] or 9, easiest.get(row["word"], 9))
        return sorted(easiest, key=easiest.get)     # beginner words first: 들다 before 드세다 for 드세요
    finally:
        base.close()


# -------------------------------------------------------------- politeness

POLITE, FORMAL, CASUAL, PLAIN = "해요체", "합니다체", "반말", "plain"
NOT_AN_ENDING = {"필요", "중요", "주요", "수요", "개요", "동요", "소요", "강요", "가요", "요"}
CASUAL_ENDINGS = ("아", "어", "해", "야", "지", "네", "래", "게", "까", "니", "냐", "자", "봐", "줘", "돼", "거든", "잖아",
                  "와", "셔", "려", "켜", "져", "쳐", "워", "줘", "춰", "어라", "아라", "구나")
# Whole words, because these endings are too short to settle anything inside a longer word.
CASUAL_WORDS = {"가", "와", "봐", "해", "자", "줘", "사", "타", "마", "써", "커", "꺼", "돼", "만나", "떠나", "끝나", "바빠",
                "나빠", "아파", "고파", "배고파", "예뻐", "기뻐", "슬퍼", "몰라", "달라", "빨라", "불러", "골라",
                "나가", "들어가", "돌아가", "올라가", "내려가", "가져가", "일어나", "보내", "지내", "힘내", "비싸", "다녀",
                "보여", "이겨", "바꿔", "나눠", "눌러", "잘라", "올라", "배불러", "둬", "펴", "켜", "막혀", "어때", "빨개", "하얘"}
# -니까 also joins clauses ("because"), and people are often named at the end: 안녕하세요, 할머니!
NOT_CASUAL = ("니까", "어머니", "할머니", "아주머니", "언니", "아버지")


def _final(syllable):
    """The final consonant of a Hangul syllable as an index, 0 for none, None for other characters."""
    code = ord(syllable) - 0xAC00
    return code % 28 if 0 <= code < 11172 else None


def register(text):
    """Label how each sentence ends. None means the ending does not settle it.

    This only catches clear mismatches. It is a filter for mistakes, not a full classifier.
    """
    labels = []
    for sentence in re.split(r"(?<=[.!?。…])\s+|\n+", text.strip()):
        clean = re.sub(r"[^가-힣]+$", "", sentence)
        if not clean:
            continue
        last = clean.split()[-1]
        before = _final(last[-3]) if len(last) > 2 else None
        label = None
        if last.endswith("십시오") or (last.endswith(("니다", "니까", "시다")) and before == 17):
            label = FORMAL
        elif last.endswith("요") and last not in NOT_AN_ENDING:
            label = POLITE
        elif last.endswith("다") and len(last) > 1:
            past_or_present = _final(last[-2]) in (4, 20)   # ㄴ다, ㅆ다
            label = PLAIN if past_or_present or last.endswith("이다") else None
        elif last in CASUAL_WORDS or (len(last) > 1 and last.endswith(CASUAL_ENDINGS) and not last.endswith(NOT_CASUAL)):
            label = CASUAL
        labels.append((sentence.strip(), label))
    return labels


# ------------------------------------------------------------- card checks

INITIALS = "g kk n d tt r m b pp s ss  j jj ch k t p h".split(" ")
VOWELS = "a ae ya yae eo e yeo ye o wa wae oe yo u wo we wi yu eu ui i".split(" ")
FINALS = " k k k n n n t l k m l l l p l m p p t t ng t t k t p t".split(" ")
ENGLISH_NOW = {"kimchi", "gimbap", "kimbap", "bulgogi", "bibimbap", "taekwondo", "hanbok", "hangul", "hangeul",
               "ramen", "ramyeon", "soju", "makgeolli", "tteokbokki", "naengmyeon", "jajangmyeon", "ondol",
               "hanok", "samgyeopsal", "won", "seoul", "busan", "jeju", "piano", "radio", "taxi", "banana"}


def romanize(word):
    """Letter-by-letter romanization, used only to recognise it on cards and refuse it."""
    out = []
    for character in word:
        code = ord(character) - 0xAC00
        if 0 <= code < 11172:
            out.append(INITIALS[code // 588] + VOWELS[code % 588 // 28] + FINALS[code % 28])
    return "".join(out)


MERGED = {8: 9, 11: 10, 13: 14, 20: 6}     # vowels: 보 -> 봐, 되 -> 돼, 배우 -> 배워, 마시 -> 마셔


def _inflected(entry):
    """Beginnings that a sentence with this word can contain. A near neighbour (좋다 for 좋아하다) must not match."""
    word = entry["word"].strip("-")
    found = {word, *entry["forms"]}
    if entry["pos"].endswith(("verb", "adjective")) and word.endswith("다") and len(word) > 1:
        stem = word[:-1]
        forms = {form.strip() for form in entry["forms"]} - {""}
        if _final(stem[-1]) != 8:                        # 도우니 -> 도우, but 사니 of 살다 would let 샀어요 in
            forms |= {form[:-1] for form in forms if form.endswith("니") and len(form) > 1}
        vowel = (ord(stem[-1]) - 0xAC00) % 588 // 28 if _final(stem[-1]) == 0 else None
        if vowel in MERGED:
            forms.add(stem[:-1] + chr(ord(stem[-1]) + (MERGED[vowel] - vowel) * 28))
        if stem.endswith("시"):
            forms.add(stem[:-1] + "세")                  # 계시다 -> 계세요
        if stem.endswith("하"):
            forms.add(stem[:-1] + "해")
        for form in {stem, *forms}:
            found.add(form)
            final = _final(form[-1])
            if final == 0 or (final == 4 and form != stem) or (final == 8 and form == stem):
                ends = (0, 4, 8, 16, 17) if final == 8 else (0, 4, 8, 16, 17, 20)
                if form.endswith("는"):
                    ends = (0, 4)                        # 오는 -> 오느라고, but 오늘 is another word
                found |= {form[:-1] + chr(ord(form[-1]) - final + end) for end in ends}   # 가 -> 간, 갈, 감, 갑, 갔
    elif entry["pos"] == "pronoun" and _final(word[-1]) == 0:
        found |= {word[:-1] + chr(ord(word[-1]) + end) for end in (4, 8)}          # 이건, 뭘, 여긴, 전
        found |= {"누가"} if word == "누구" else set()
    if word.endswith(("것", "거")):
        found |= {word[:-1] + short for short in ("거", "건", "걸", "게")}
    return {form for form in found if form}


# What can follow a word of one syllable. Without this, 물 is found in 선물 and 물건, and 사다 in 사람.
AFTER_NOUN = set("에의도만하한부까마조처보예인일임입라란래씩째쯤뿐밖나든께게네니들같죠지었고서짜")
AFTER_OPEN_NOUN, AFTER_CLOSED_NOUN = AFTER_NOUN | set("는가를와랑로요여야였다"), AFTER_NOUN | set("은이을과으아")
AFTER_OPEN_STEM = set("서고는며면지기게셨려요야라신러도자시느던겠더곤까세다나셔실십오레니네냐거건든듯길죠군구")
AFTER_ADDED = {4: set("다고지데단대답댔댄댑들걸냐가"), 8: set("게까래지걸수거텐"), 16: set(), 17: set("니시")}   # ㄴ, ㄹ, ㅁ, ㅂ
ATTACHED = {"particle", "auxiliary verb", "auxiliary adjective", "expression", "affix", "ending"}    # written onto another word


BETWEEN = ("안 못 잘 더 다 또 좀 조금 많이 자주 매일 같이 함께 다시 혼자 빨리 정말 진짜 아주 너무 계속 항상 늘 가끔 "
           "[가-힣]+히 [가-힣]+게").split()        # 열심히, 꾸준히, 재미있게
ONE_OF = "시간 번 개 명 달 가지 잔 권 장 살 마리 주 해 쪽 곳 병 그릇 대 과목 학기 주일 군데 끼 줄 마디 세트 바퀴 시즌 단계 판".split()      # 한 here is the number
ON_COUNTER = ("(?:씩|쯤|정도|이면|면|만|도|은|는|이|가|을|를|에|의|이나|나|이라도|라도|으로|로|까지|부터|째)*"
              "(?:입니[다까]|이에요|예요|이다|이고|이지만|이라서?|이니까|이었[가-힣]*|였[가-힣]*|인데[가-힣]*)?(?![가-힣])")      # but not 한 대학생


def _apart(stem, sentence):
    """A 하다 verb written in two words: 공부 안 해요, 운동을 해요. The noun alone is not the verb: 공부는 재미있어요."""
    noun = stem[:-1]
    if not stem.endswith("하") or not noun or noun[-1] in "아어":      # not 좋아하다
        return False
    start = "(?<![가-힣])" if len(noun) == 1 else ""                     # 말을 해요, but not 정말 해요
    follow = "".join(sorted(AFTER_OPEN_STEM))
    does = (f"했|하여|[하해][{follow}]|해(?![가-힣])|합[니시]|함(?![가-힣])"
            + "".join(f"|{syllable}(?:[{''.join(sorted(AFTER_ADDED[final]))}]|(?![가-힣]))" for syllable, final in (("한", 4), ("할", 8))))
    does = f"(?!한 (?:{'|'.join(ONE_OF)}){ON_COUNTER})(?:{does})"                       # 공부는 한 시간이면 충분해요
    return bool(re.search(rf"{start}{re.escape(noun)}[을를은는도만]? (?:(?:{'|'.join(BETWEEN)}) ){{0,2}}(?:{does})", sentence))


def _holds(entry, sentence):
    """Is this word in the sentence, and not only its letters inside another word?"""
    forms, word = _inflected(entry), entry["word"].strip("-")
    verb = entry["pos"].endswith(("verb", "adjective")) and word.endswith("다")
    stem = word[:-1] if verb else word
    if len(stem) > 1 or entry["pos"] in ATTACHED:
        return any(form in sentence for form in forms) or verb and _apart(stem, sentence)
    listed = {form.strip() for form in entry["forms"]} | {stem}
    for form in forms:
        final = _final(form[-1])
        if not verb:
            allowed = AFTER_CLOSED_NOUN if final else AFTER_OPEN_NOUN
            allowed = allowed | {"로"} if final == 8 else allowed      # 물로, 말로
        elif final == 0 and len(form) == 1:
            allowed = AFTER_OPEN_STEM
        elif final in AFTER_ADDED and form not in listed:
            allowed = AFTER_ADDED[final]
        else:
            allowed = None          # 먹, 갔 or 가니: any ending may follow
        for found in re.finditer(rf"(?<![가-힣]){re.escape(form)}([가-힣]?)", sentence):
            if allowed is None or (not found.group(1) and (final != 16 or allowed)) or found.group(1) in allowed:
                return True
    return False


def check_card(card, data):
    """Problems that make a card unsafe to learn from. An empty list means it may go out."""
    entry = sense(data, card.get("source"), examples=10 ** 6)
    unlisted = card.get("slang") is True and not card.get("source")
    if unlisted:
        # The dictionary rarely has slang, so nothing vouches for the meaning. The form of the card is still checked.
        entry = {"word": card["word"], "pos": "verb" if card["word"].endswith("다") else "noun", "origin": "",
                 "forms": [], "examples": [], "phrases": []}
    if not entry:
        return [f"no dictionary sense {card.get('source')!r}; look the word up again"]
    problems = []
    if card["word"] != entry["word"]:
        problems.append(f"the word is {card['word']} but {card['source']} is {entry['word']}")
    english = " ".join([card.get("meaning", ""), card.get("example_meaning", ""), card.get("note", "")]).lower()
    spelled = romanize(entry["word"])
    borrowed = re.search(r"[A-Za-z]{2}", entry["origin"])   # 호텔 really is "hotel"
    if spelled not in ENGLISH_NOW and not borrowed and len(spelled) > 1 and re.search(rf"(?<![a-z]){re.escape(spelled)}(?![a-z])", english):
        # Short ones such as "do" or "i" are English words too, so only a bare meaning counts.
        if len(spelled) > 3 or card.get("meaning", "").strip().lower() == spelled:
            problems.append(f"'{spelled}' is romanization, not a meaning")
    example = card.get("example", "")
    if example:
        if not _holds(entry, example):
            problems.append(f"the example does not contain {entry['word']}")
        known = "\n".join(entry["examples"] + entry["phrases"] + ([] if unlisted else dialogue(data, card["source"])))
        if card.get("example_from") == "dictionary":
            if example not in known:
                problems.append("the example is marked as the dictionary's but is not in it word for word")
        else:
            problems += [f"'{sentence}' ends in {label}, not {POLITE}"
                         for sentence, label in register(example) if label not in (POLITE, FORMAL, None)]
    return problems


def dialogue(data, sense_id):
    code, number = sense_id.split(":")[1:]
    base = _open(data)
    try:
        rows = base.execute("SELECT text FROM examples WHERE code = ? AND number = ? AND kind = '대화'",
                            (code, number)).fetchall()
        return [row["text"] for row in rows]
    finally:
        base.close()


# -------------------------------------------------------------- recordings

def recording_url(data, source):
    """Where the dictionary keeps the recording of this entry."""
    match = re.fullmatch(r"krdict:(\d+)(?::\d+)?", source or "")
    if not match:
        return None
    base = _open(data)
    try:
        row = base.execute("SELECT audio FROM entries WHERE code = ?", (match.group(1),)).fetchone()
    finally:
        base.close()
    url = row["audio"] if row else ""
    return url if url.startswith(f"https://{AUDIO_HOST}/") else None


def recording_source(data, word):
    """The easiest entry with this spelling that has a recording. Long vowels are skipped when possible."""
    base = _open(data)
    try:
        rows = base.execute("""SELECT code FROM entries WHERE word = ? AND audio LIKE ? AND unit = 'word' AND pos != '접사'
                               ORDER BY pronunciation LIKE '%ː%', level = 0, level""",
                            (word, f"https://{AUDIO_HOST}/%")).fetchall()
    finally:
        base.close()
    return f"krdict:{rows[0]['code']}" if rows else None


# --------------------------------------------------------------- core deck

def core_cards(data):
    """The first words in teaching order, as finished cards. core.json holds the order and the wording."""
    words = json.loads((HERE / "core.json").read_text(encoding="utf-8"))["words"]
    spelled = Counter(word["word"] for word in words)
    base = _open(data)
    try:
        spoken = {f"krdict:{row['code']}": row["pronunciation"] for row in
                  base.execute("SELECT code, pronunciation FROM entries")}
    finally:
        base.close()
    cards = []
    for word in words:
        card = {"key": f"ko:{word['id']}", "word": word["word"], "meaning": word["meaning"],
                "example": word.get("example"), "example_meaning": word.get("example_meaning"),
                "example_from": "dictionary", "note": word.get("note"),
                "pronunciation": spoken.get(word["id"].rpartition(":")[0]), "source": word["id"]}
        if spelled[word["word"]] > 1:   # 배 is a belly, a boat and a pear: the front needs a clue
            card["context"] = word.get("context") or word.get("example")
        cards.append({key: value for key, value in card.items() if value})
    return cards


# -------------------------------------------------------------- validation

def _grammar_name(text):
    """The official list numbers its entries (에1, -고1 2)); the path does not."""
    return re.sub(r"\s*\d*\s*\d?\)?$", "", text.strip()).strip("-").strip()


def grammar(data, name):
    """The dictionary's own explanation of an ending or pattern, for example -고 싶다."""
    return [{"explanation": item["explanation"], "definition": item["definition"], "examples": item["examples"][:3]}
            for item in lookup(data, name, 6) if item["unit"] == "grammar" or item["level"] != "unmarked"][:3]


def validate(data):
    """Checks that need the downloaded lists. Without them nothing is reported."""
    data, found = Path(data), []
    if not index_ready(data):
        return found
    path = json.loads((HERE / "path.json").read_text(encoding="utf-8"))
    listed = sources()["official_grammar"]
    if (data / listed["file"]).exists():
        with (data / listed["file"]).open(encoding=listed["encoding"], newline="") as stream:
            official = {_grammar_name(row[1]) for row in csv.reader(stream)
                        if {"초급", "중급"} & set(row[2:4])}
        covered = {_grammar_name(name) for point in path["points"] for name in point.get("official", [])}
        found += [f"the official pattern {name} is not on the path" for name in sorted(official - covered)]
        found += [f"path.json names an official pattern that does not exist: {name}"
                  for name in sorted(covered - official)]
    for point in path["points"]:
        for name in point.get("dictionary", []):
            if not lookup(data, name, 0):
                found.append(f"{point['id']}: the dictionary has no entry {name}")
        for example in point.get("examples", []):
            wanted = {point["register"]} if point.get("register") else {POLITE, FORMAL}      # a lesson on casual speech says so
            wrong = [label for _, label in register(example["text"]) if label not in {None, *wanted}]
            if wrong:
                found.append(f"{point['id']}: {example['text']} is {wrong[0]}, not {' or '.join(sorted(wanted))}")
    for group in json.loads((HERE / "sounds.json").read_text(encoding="utf-8"))["sets"]:
        for item in group["items"]:
            if group["kind"] == "rule":
                spoken = {s["pronunciation"].replace("ː", "") for s in lookup(data, item["word"], 0)}
                if item["said"] not in spoken:
                    found.append(f"{group['id']}: the dictionary says {spoken} for {item['word']}")
    return found
