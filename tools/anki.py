"""Write vocabulary cards, send them to Anki and read back what Anki knows.

Anki is the only scheduler for words. This tool adds cards and reads results; it
never changes a review, and it touches only the decks and settings it created.
Cards wait in learner/<lang>/cards.json while Anki is closed, so a lesson never
depends on it.

    python tools/anki.py check
    python tools/anki.py setup                    create the deck, its settings and the card type
    python tools/anki.py next [--count 5]         show the next core words, to teach them before Anki asks for them
    python tools/anki.py core [--count 100] [--known <word> ...]
                                                  queue the next block of core words; --known names those the learner
                                                  knew before the lesson, which get a card and do not count as taught
    python tools/anki.py add --values             queue words from a lesson: {"cards": [{...}]}. "slang": true is for slang
                                                  the learner asked for; it gets a deck of its own and needs no dictionary
    python tools/anki.py list [--all]             show what is waiting
    python tools/anki.py drop <key>               take a waiting card out again
    python tools/anki.py push [--limit N] [--silent]
                                                  send the waiting cards
    python tools/anki.py requeue                  send cards again whose notes are gone from Anki
    python tools/anki.py sound [--limit N]        add missing sound to cards that were already sent
    python tools/anki.py update <key> --values    preview a change to a sent card
    python tools/anki.py update <key> --values --apply <token>
    python tools/anki.py new-per-day <N|on>       0 pauses new words after a break, on brings the learner's number back
    python tools/anki.py known                    words that are holding, for graded texts
    python tools/anki.py sync [--allow yes|no]    upload to the learner's AnkiWeb, or save whether that is allowed

Needs Anki open with the AnkiConnect add-on (code 2055492159). The card format is
described in tutor/formats.md.
"""

import argparse
import base64
import datetime as dt
import hashlib
import html
import json
import os
import re
import socket
import urllib.error
import urllib.request
from urllib.parse import urlsplit

if __package__:
    from . import packs, plan, store
else:
    import packs
    import plan
    import store

URL = os.environ.get("ANKI_CONNECT_URL", "http://127.0.0.1:8765")

MODEL = "Language Tutor v1"
FIELDS = ("Key", "Word", "Meaning", "Context", "Example", "ExampleMeaning", "Note",
          "Pronunciation", "Audio", "ExampleAudio", "Listening", "Typing", "Lang", "Source")
PRESET = "Language tutor: {name}"
MINE, CORE = "1 My words", "2 Core words"   # Anki takes new cards deck by deck, so your own words come first
SLANG = f"{MINE}::Slang"                    # inside your own words, because behind the core words its turn would never come
SLANG_NOTE = "Slang, not in the dictionary."

NEW_PER_DAY = plan.PACE      # words arrive here untaught, so this number decides how many
NEW_PER_DAY_TAUGHT = 10      # in the first weeks the lesson decides, and Anki must not hold back what was taught
MAX_NEW_PER_DAY = 30
MAX_PER_ADD = 5
MAX_TAUGHT = 10          # core words at once in the first weeks, where each one is taught before its card
EXTRA_SHARE = 0.30       # listening and typing cards, as a share of all words
EXTRA_FREE = 6           # the first few are allowed before the share means anything
HOLDING_DAYS = 4         # "known" for graded texts
MATURE_DAYS = 21
CARD_KEYS = ("word", "meaning", "context", "example", "example_meaning", "example_from", "note", "pronunciation",
             "source", "extra", "slang")

CSS = """.card { font-family: "Noto Sans KR", "Malgun Gothic", "Apple SD Gothic Neo", sans-serif; font-size: 22px;
  text-align: center; color: #1f2328; background: #fff; line-height: 1.5; }
.word { font-size: 44px; font-weight: 600; }
.context, .example { font-size: 26px; margin-top: .6em; }
.meaning { font-size: 26px; margin-top: .3em; }
.small { font-size: 17px; color: #57606a; }
.note { font-size: 17px; margin-top: .8em; }
.ask { font-size: 16px; color: #57606a; margin-bottom: .8em; }
hr { border: 0; border-top: 1px solid #d0d7de; margin: 1em 0; }
.nightMode.card { color: #e6edf3; background: #1c2128; }
.nightMode .small, .nightMode .ask { color: #9198a1; }"""

BACK = """<div class="meaning">{{Meaning}}</div>
{{#Pronunciation}}<div class="small" lang="{{Lang}}">[{{Pronunciation}}]</div>{{/Pronunciation}}
{{Audio}}
{{#Example}}<div class="example" lang="{{Lang}}">{{Example}}</div><div class="small">{{ExampleMeaning}}</div>{{/Example}}
{{ExampleAudio}}
{{#Note}}<div class="note">{{Note}}</div>{{/Note}}"""
WORD = '<div class="word" lang="{{Lang}}">{{Word}}</div>'
TEMPLATES = [
    {"Name": "Recognise",
     "Front": WORD + '\n{{#Context}}<div class="context" lang="{{Lang}}">{{Context}}</div>{{/Context}}',
     "Back": '{{FrontSide}}\n<hr id="answer">\n' + BACK},
    {"Name": "Listen",
     "Front": '{{#Listening}}<div class="ask">What does this word mean?</div>{{Audio}}{{/Listening}}',
     "Back": '{{FrontSide}}\n<hr id="answer">\n' + WORD + "\n" + BACK.replace("{{Audio}}\n", "")},
    {"Name": "Type",
     "Front": '{{#Typing}}<div class="ask">Type the word</div><div class="meaning">{{Meaning}}</div>'
              '<div class="small">{{ExampleMeaning}}</div>{{type:Word}}{{/Typing}}',
     "Back": '{{FrontSide}}\n<hr id="answer">\n' + WORD + "\n" + BACK},
]


class AnkiUnreachable(Exception):
    pass


class AnkiError(Exception):
    pass


def is_open():
    """Ask quickly. Windows takes about two seconds to give up on a closed port by itself."""
    place = urlsplit(URL)
    try:
        socket.create_connection((place.hostname, place.port or 80), timeout=0.4).close()
        return True
    except OSError:
        return False


def anki(action, timeout=15, **params):
    payload = json.dumps({"action": action, "version": 6, "params": params}).encode("utf-8")
    request = urllib.request.Request(URL, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            reply = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise AnkiUnreachable("Anki is closed or the AnkiConnect add-on is missing") from error
    if reply.get("error"):
        raise AnkiError(str(reply["error"]))
    return reply.get("result")


# ------------------------------------------------------------------- queue

def cards_file(lang):
    return store.learner_dir(lang) / "cards.json"


def load(lang):
    return store.read_json(cards_file(lang), {"format": 1, "ready": None, "cards": []})


def save(lang, queue):
    store.write_json(cards_file(lang), queue)


def find(queue, key):
    return next((card for card in queue["cards"] if card["key"] == key), None) or \
        store.fail(f"there is no card {key} in cards.json")


def is_waiting(card):
    return not card.get("note_id")


def card_problems(card, pack, queue):
    """Reasons to refuse one card. Each card is judged alone, so one bad card never blocks the others."""
    found = []
    word, script = card.get("word", ""), re.compile(pack.info["script"])
    if not word:
        return ["no word"]
    if not script.search(word):
        found.append(f"{word!r} is not written in {pack.info['native_name']}")
    if not card.get("meaning"):
        found.append("no meaning")
    elif script.search(card["meaning"]) and not pack.info.get("latin_script"):
        found.append("the meaning must be in the learner's language")
    if card.get("example"):
        if not script.search(card["example"]):
            found.append(f"the example is not written in {pack.info['native_name']}")
        if not card.get("example_meaning"):
            found.append("the example has no translation")
    if len(card.get("example", "")) > 90:
        found.append("the example is too long for a card; keep it under 90 characters")
    if set(card.get("extra", [])) - {"listening", "typing"}:
        found.append('"extra" may contain only listening and typing')
    if card.get("slang") not in (None, True):
        found.append('"slang" is true, or it is left out')
    twin = next((c for c in queue["cards"] if c["word"] == word and c["key"] != card["key"]), None)
    if twin and not card.get("context"):
        found.append(f"another card ({twin['key']}) has the same spelling, so this one needs a \"context\" phrase")
    if pack.can("check_card"):
        found += pack.run("check_card", card, pack.data)
    return found


def extras_left(queue):
    """How many more listening or typing cards fit under the limit."""
    used = sum(len(card.get("extra", [])) for card in queue["cards"])
    return max(EXTRA_FREE, int(len(queue["cards"]) * EXTRA_SHARE)) - used


def core_cards(pack):
    """The pack's core words in teaching order, ready to queue."""
    if pack.can("core_cards"):
        return pack.run("core_cards", pack.data)
    return store.read_json(pack.folder / "core.json", [])


def next_core(pack, queue, count):
    """The next core words that can become cards, and the reasons against others. The queue is not changed."""
    have = {card["key"] for card in queue["cards"]} | set(queue.get("dropped", []))
    trial, good, refused = {**queue, "cards": list(queue["cards"])}, [], []
    for card in core_cards(pack):
        if len(good) >= count:
            break
        if card["key"] in have:
            continue
        card = {**card, "from": "core", "added": store.day().isoformat()}
        if card.get("example") and not card.get("context") and any(c["word"] == card["word"] for c in trial["cards"]):
            card["context"] = card["example"]
        found = card_problems(card, pack, trial)
        if found:
            refused.append(f"{card['key']} {card.get('word')}: {'; '.join(found)}")
        else:
            trial["cards"].append(card)
            good.append(card)
    return good, refused


def taught_lately(lang, today, days=7):
    """Words that got a card in the last days, newest first. Read from the queue, so Anki may be closed."""
    recent = [c for c in load(lang)["cards"] if 0 <= (today - dt.date.fromisoformat(c["added"])).days < days]
    return [f"{c['word']} = {c['meaning']}" for c in sorted(recent, key=lambda c: c["added"], reverse=True)]


def taught_today(lang, today):
    """The words that were new to the learner today. Words they knew before, and words sent untaught, do not count."""
    return [f"{c['word']} = {c['meaning']}" for c in load(lang)["cards"]
            if c["added"] == today.isoformat() and (c["from"] == "mine" or c.get("taught"))]


def core_left(pack):
    """How many core words have no card yet, or None for a pack without such a list."""
    queue = load(pack.lang)
    have = {card["key"] for card in queue["cards"]} | set(queue.get("dropped", []))
    words = core_cards(pack)
    return sum(card["key"] not in have for card in words) if words else None


def saved_pace(lang):
    """What is known about new cards while Anki is closed."""
    queue = load(lang)
    return {"usual_per_day": usual_pace(lang, queue), **({"new_per_day": 0} if queue.get("paused") else {})}


def usual_pace(lang, queue):
    """The learner's own number of new cards a day, or where they start."""
    state = store.read_json(store.learner_dir(lang) / "state.json", {})
    return queue.get("per_day") or (NEW_PER_DAY_TAUGHT if plan.in_first_weeks(state) else NEW_PER_DAY)


# -------------------------------------------------------------------- Anki

def deck_names(pack):
    base = pack.info["deck"]
    return [base, f"{base}::{MINE}", f"{base}::{SLANG}", f"{base}::{CORE}"]


def deck_for(card, pack):
    inside = CORE if card["from"] == "core" else SLANG if card.get("slang") else MINE
    return f"{pack.info['deck']}::{inside}"


def only_deck(name):
    """A search for one deck. By itself, Anki also finds the decks inside it, and those may be the learner's."""
    return f'"deck:{_escaped(name)}" -"deck:{_escaped(name)}::*"'


def own_cards(pack):
    """A search for this tool's cards, in the decks it made and nowhere else."""
    return f'"note:{MODEL}" (' + " OR ".join(f"({only_deck(name)})" for name in deck_names(pack)) + ")"


def check_decks(pack, queue):
    """Refuse to write into a deck that only has the same name as one of ours. Its number tells them apart."""
    now, known = anki("deckNamesAndIds"), queue.get("decks", {})
    for name in deck_names(pack):
        if name not in now and name not in known and name.endswith(SLANG):
            continue        # a setup from before slang had a deck; every other card can still go out
        if name not in now:
            store.fail(f"the deck {name} is not in Anki any more. Nothing was changed. Run setup, which makes it again")
        if known.get(name) != now[name] if known else not is_own_group(anki("getDeckConfig", deck=name), pack):
            store.fail(f"the deck {name} is not the one this tool made, so nothing was changed. If it is the learner's own, "
                       "they can rename it in Anki. Then run setup")
    queue["decks"] = {**known, **{name: now[name] for name in deck_names(pack) if name in now}}


def is_foreign(name, pack, queue, ids):
    """Does a deck with one of our names belong to the learner? The saved numbers say it.

    A queue from before numbers were saved has none. Then the learner's cards or settings in it show it.
    """
    if name not in ids:
        return False
    if queue.get("decks"):
        return queue["decks"].get(name) != ids[name]
    group = anki("getDeckConfig", deck=name)
    return not is_own_group(group, pack) and bool(
        group.get("id") != 1 or anki("findCards", query=f'{only_deck(name)} -"note:{MODEL}"'))


def is_own_group(config, pack):
    return bool(re.fullmatch(re.escape(PRESET.format(name=pack.name)) + r"( \d+)?", (config or {}).get("name", "")))


def also_used_by(group_id, pack):
    """Another deck with this settings group, or None. A change to the group would change that deck too."""
    for name in anki("deckNames"):
        if name in deck_names(pack):
            continue
        try:
            config = anki("getDeckConfig", deck=name)
        except AnkiUnreachable:
            raise
        except AnkiError as error:
            if not _is_filtered(name, error):
                store.fail(f"Anki did not show the settings of the deck {name} ({error}), so it is not certain that "
                           "a change would stay in this project's own deck. No settings were changed")
            continue
        if config and config.get("id") == group_id:
            return name
    return None


def _is_filtered(name, error):
    """A filtered deck has no settings group, so asking for one fails. Any other failure must not pass for that.

    AnkiConnect fails to read the missing number in exactly one way. Should that text change, the cards show it too:
    each one is borrowed and sits in this very deck, while an ordinary deck's borrowed cards sit in another.
    """
    if re.fullmatch(r"int\(\) argument must be .*, not 'NoneType'", str(error).strip()):
        return True
    cards = anki("findCards", query=f'"deck:{_escaped(name)}"')
    return (bool(cards) and not anki("findCards", query=f'"deck:{_escaped(name)}" -deck:filtered')
            and all(card.get("deckName") == name for card in anki("cardsInfo", timeout=60, cards=cards[:500])))


def _escaped(name):
    """A deck name for a search, where * and _ would match anything."""
    return re.sub(r'([\\*_"])', r"\\\1", name)


def own_settings(pack):
    """This tool's own settings group. Refuses to hand back one that other decks share."""
    config = anki("getDeckConfig", deck=pack.info["deck"])
    if not is_own_group(config, pack) or config.get("id") == 1:
        store.fail(f"the deck {pack.info['deck']} does not use its own settings group; run setup")
    other = also_used_by(config["id"], pack)
    if other:
        store.fail(f"the deck {other} uses the same settings group, so a change would reach it too. Nothing was "
                   "changed. Run setup, which makes a new group for this deck only")
    return config


def moved_away(pack, note_id=None):
    """Notes of this tool with a card outside the decks it made. They are the learner's now."""
    # One known note is looked for by its number alone: the learner may have given it another type as well.
    elsewhere = " ".join(f"-({only_deck(name)})" for name in deck_names(pack))
    return set(anki("findNotes", query=(f"nid:{note_id} " if note_id else f'"note:{MODEL}" ') + elsewhere))


def live_fields(card, pack):
    """What this card's note says in Anki right now, or None when it is gone, moved or another note."""
    info = anki("notesInfo", notes=[card["note_id"]])
    now = own_fields((info and info[0]) or {})
    return now if now.get("Key") == card["key"] and not moved_away(pack, card["note_id"]) else None


def own_fields(info):
    """The fields of a note of this tool's type. A note with another type is the learner's, whatever it holds."""
    return {name: field["value"] for name, field in info.get("fields", {}).items()} if info.get("modelName") == MODEL else {}


def missing_from_anki(queue):
    """Cards that were sent and whose note is gone."""
    sent = [card for card in queue["cards"] if not is_waiting(card)]
    gone = []
    for start in range(0, len(sent), 100):
        some = sent[start:start + 100]
        infos = anki("notesInfo", timeout=60, notes=[card["note_id"] for card in some])
        gone += [card for card, info in zip(some, infos) if not (info or {}).get("fields")]
    return gone


def fields(card, pack, audio="", example_audio=""):
    def safe(value):
        return html.escape(value or "", quote=False).replace("\n", "<br>")
    spoken = card.get("pronunciation", "")
    unlisted = SLANG_NOTE if card.get("slang") and not card.get("source") else ""
    return {
        "Key": card["key"], "Word": safe(card["word"]), "Meaning": safe(card["meaning"]),
        "Context": safe(card.get("context")), "Example": safe(card.get("example")),
        "ExampleMeaning": safe(card.get("example_meaning")), "Note": safe(f"{unlisted} {card.get('note') or ''}".strip()),
        "Pronunciation": safe(spoken if spoken != card["word"] else ""),
        "Audio": audio, "ExampleAudio": example_audio,
        "Listening": "y" if "listening" in card.get("extra", []) and audio else "",
        "Typing": "y" if "typing" in card.get("extra", []) else "",
        "Lang": pack.info["code"], "Source": safe(card.get("source")),
    }


def store_sound(path):
    """Send a recording under a name made from its content, so nothing is ever overwritten."""
    content = path.read_bytes()
    name = f"tutor-{hashlib.sha256(content).hexdigest()[:20]}{path.suffix.lower()}"
    anki("storeMediaFile", filename=name, data=base64.b64encode(content).decode("ascii"), deleteExisting=False)
    return f"[sound:{name}]"


def note_with_key(key):
    """The note that holds this card, or None. Anki's search ignores case and has wildcards, so compare exactly."""
    escaped = key.replace("\\", "\\\\").replace('"', '\\"')
    ids = anki("findNotes", query=f'"note:{MODEL}" "Key:{escaped}"')
    notes = anki("notesInfo", notes=ids) if ids else []
    return next((number for number, note in zip(ids, notes)
                 if html.unescape(note.get("fields", {}).get("Key", {}).get("value", "")) == key), None)


def sounds_of(pack, cards):
    """The sound of each card by key, made before the queue is locked because it can take minutes."""
    if __package__:
        from . import audio
    else:
        import audio
    sounds, notes = audio.for_cards(pack, cards)
    for line in notes[:5]:
        print(f"note: {line}")
    if len(notes) > 5:
        print(f"note: and {len(notes) - 5} more like these")
    return {_sound_key(card): sound for card, sound in zip(cards, sounds)}


def _sound_key(card):
    """A card whose sentence changes while its sound is being made must not get the old sound."""
    return card["key"], card.get("example")


def new_cards_left(pack):
    """The new cards Anki still shows today, from its own list of decks. Limits for one day only are in it."""
    ids = anki("deckNamesAndIds", timeout=5)
    there = [name for name in deck_names(pack) if name in ids]      # AnkiConnect would create a deck that is not there
    left = {deck["deck_id"]: deck["new_count"] for deck in anki("getDeckStats", timeout=5, decks=there).values()}
    whole, *ours = [left.get(ids.get(name), 0) for name in deck_names(pack)]
    # A deck's count includes the decks inside it, and those may be the learner's.
    unseen = [len(anki("findCards", timeout=5, query=f'"note:{MODEL}" is:new -is:suspended {only_deck(name)}'))
              for name in deck_names(pack)[1:]]
    return min(whole, sum(map(min, ours, unseen)))


def snapshot(lang):
    """A short picture for lessons. Raises when there is nothing to see."""
    if not load(lang)["ready"]:
        raise AnkiUnreachable("the deck was never made; step 5 of setup-language makes it")
    if not is_open():
        raise AnkiUnreachable("Anki is closed or the AnkiConnect add-on is missing")
    pack = packs.Pack(lang)
    deck = own_cards(pack)
    words = f'{deck} "card:Recognise"'

    def count(query):
        return len(anki("findCards", timeout=5, query=query))

    def names(query, limit):
        ids = anki("findCards", timeout=5, query=query)[:limit]
        shown = anki("cardsInfo", timeout=10, cards=ids) if ids else []
        return [f"{plain(c['fields']['Word']['value'])} = {plain(c['fields']['Meaning']['value'])}"
                for c in shown if "Word" in c["fields"]]

    if pack.info["deck"] not in anki("deckNames", timeout=3):
        raise AnkiUnreachable("the deck is not in Anki any more; step 5 of setup-language makes it again")
    total, unseen = count(words), count(f"{words} is:new")
    known = count(f"{words} prop:ivl>={MATURE_DAYS}")
    per_day = anki("getDeckConfig", timeout=5, deck=pack.info["deck"])["new"]["perDay"]
    return {
        "reachable": True, "due": count(f"{deck} is:due"), "late": count(f"{deck} is:due prop:due<0"), "known": known,
        "unseen": unseen,
        "new_today": new_cards_left(pack), "new_seen_today": count(f"{deck} introduced:1"),
        "holding": count(f"{words} prop:ivl>={HOLDING_DAYS}"),
        "learning": total - unseen - known,
        "waiting_to_send": sum(is_waiting(c) for c in load(lang)["cards"]),
        "new_per_day": per_day, "usual_per_day": per_day or usual_pace(lang, load(lang)),
        "weak": names(f"{words} -is:new (rated:7:1 OR prop:lapses>=3 OR tag:leech)", 8),
        "new_lately": names(f"{words} introduced:3", 12),
        "new_words_today": names(f"{words} introduced:1", MAX_NEW_PER_DAY + plan.MORE_WORDS),
    }


def plain(value):
    return html.unescape(re.sub(r"<[^>]+>", " ", value)).strip()


# ---------------------------------------------------------------- commands

def cmd_check(args, pack):
    version = anki("version")
    ready = MODEL in anki("modelNames") and pack.info["deck"] in anki("deckNames")
    print(f"Anki is open (AnkiConnect API {version}). "
          + (f"The {pack.name} deck is ready." if ready else "Nothing has been created yet; run setup."))


def _change(lang, **values):
    with store.lock(lang):
        save(lang, {**load(lang), **values})


def cmd_setup(args, pack):
    lang, existing, saved = pack.lang, anki("deckNamesAndIds"), load(pack.lang)
    foreign = next((name for name in deck_names(pack) if is_foreign(name, pack, saved, existing)), None)
    if foreign:
        store.fail(f'there is a deck named {foreign} that this tool did not make. Nothing was changed. '
                   f'Rename it in Anki, or choose another "deck" in languages/{lang}/pack.json')
    if MODEL not in anki("modelNames"):
        anki("createModel", modelName=MODEL, inOrderFields=list(FIELDS), css=CSS, cardTemplates=TEMPLATES)
    elif tuple(anki("modelFieldNames", modelName=MODEL)) != FIELDS:
        store.fail(f'the card type "{MODEL}" in Anki has different fields; nothing was changed')
    if not saved.get("decks"):          # from before numbers were saved: these were checked above and are ours
        _change(lang, decks={name: existing[name] for name in deck_names(pack) if name in existing})
    for name in deck_names(pack):
        if name not in existing:
            anki("createDeck", deck=name)
            # At once, or a setup that breaks off here would not know its own deck again.
            _change(lang, decks={**load(lang).get("decks", {}), name: anki("deckNamesAndIds")[name]})
    groups = [anki("getDeckConfig", deck=name) for name in deck_names(pack)]
    own = next((group["id"] for group in groups if is_own_group(group, pack) and not also_used_by(group["id"], pack)), None)
    # A repair keeps the number of new words, also when the learner changed or paused it in Anki. A new group has none yet.
    kept = own is not None and not saved.get("new_group")
    if not kept:
        _change(lang, new_group=True)       # until its settings are saved, in case this breaks off in between
    for number in ("", *range(2, 10)):   # a deleted deck leaves its group behind, and Anki refuses the same name twice
        own = own or anki("cloneDeckConfigId", name=f"{PRESET.format(name=pack.name)} {number}".strip(), cloneFrom="1")
    if any(group["id"] != own for group in groups):   # also after one deck was deleted and made again
        if not own or not anki("setDeckConfigId", decks=deck_names(pack), configId=own):
            store.fail("Anki did not accept the deck's own settings group")
    config = own_settings(pack)
    per_day = config["new"]["perDay"] if kept else 0 if saved.get("paused") else usual_pace(lang, saved)
    config["new"].update({"perDay": per_day, "delays": [10.0], "bury": True})
    config["rev"].update({"perDay": 300, "bury": True})
    config["lapse"].update({"delays": [10.0], "leechFails": 6, "leechAction": 0})
    config.update({"buryInterdayLearning": True, "newGatherPriority": 0, "desiredRetention": 0.9, "autoplay": True})
    anki("saveDeckConfig", config=config)
    after = own_settings(pack)
    if after["new"]["perDay"] != per_day:
        store.fail("Anki did not keep the new settings")
    ids, queue = anki("deckNamesAndIds"), load(lang)
    _change(lang, ready=queue["ready"] or store.day().isoformat(), new_group=False,
            decks={**queue.get("decks", {}), **{name: ids[name] for name in deck_names(pack)}})
    print(f"Ready: deck {pack.info['deck']}, {f'{per_day} new words a day' if per_day else 'new words still paused'}, "
          "its own settings group. Other decks were not changed.")
    gone = missing_from_anki(load(lang))
    if gone:
        print(f"{len(gone)} cards that were sent are not in Anki any more. Ask the learner if they should come back. "
              "If so, run requeue, then push.")


def cmd_requeue(args, pack):
    """Put sent cards whose notes are gone back in the queue, for example after the deck was deleted."""
    with store.lock(pack.lang):
        queue = load(pack.lang)
        gone = missing_from_anki(queue)
        for card in gone:
            card.pop("note_id", None)
            card.pop("sent", None)
        save(pack.lang, queue)
    print(f"{len(gone)} cards wait to be sent again" + (": " + ", ".join(card["word"] for card in gone[:20]) if gone else "")
          + (f" and {len(gone) - 20} more." if len(gone) > 20 else "."))


def cmd_next(args, pack):
    """Show words before they become cards. core with the same count then queues exactly these."""
    good, refused = next_core(pack, load(pack.lang), args.count)
    for card in good:
        spoken = card.get("pronunciation")
        print(f"{card['word']}" + (f" [{spoken}]" if spoken and spoken != card["word"] else "")
              + f" = {card['meaning']}  ({card['key']})")
        if card.get("example"):
            print(f"  {card['example']} = {card['example_meaning']}")
        if card.get("note"):
            print(f"  note: {card['note']}")
    print(f"Teach these, then run: python tools/anki.py core --count {len(good)}" if good else "No more core words are left.")
    for line in refused:
        print(f"refused: {line}")


def cmd_core(args, pack):
    state = store.read_json(store.learner_dir(pack.lang) / "state.json", {})
    first, known = plan.in_first_weeks(state), set(args.known)
    if first and args.count - len(known) > MAX_TAUGHT:
        store.fail(f"in the first weeks every word is taught before its card, so queue at most {MAX_TAUGHT} at once: "
                   "show them with next, teach them, then run core with the same --count. Words they knew before go in --known")
    with store.lock(pack.lang):
        queue = load(pack.lang)
        ended = (state.get("first_weeks") or {}).get("ended")
        if ended and queue.get("per_day_chosen", "") < ended:
            store.fail("from now on words arrive in Anki without a lesson, so the learner decides how many. Ask how many new "
                       "words a day, then run new-per-day <N>, and this again")
        added, refused = next_core(pack, queue, args.count)
        strange = sorted(known - {card["word"] for card in added})
        if strange:
            store.fail(f"--known names words that are not among these {len(added)}: {', '.join(strange)}. Nothing was queued")
        for card in added:
            if first and card["word"] not in known:
                card["taught"] = True
            queue["cards"].append(card)
            _tell_twins_apart(queue, card)
        save(pack.lang, queue)
    print(f"Queued {len(added)} core words" + (": " + ", ".join(card["word"] for card in added) if 0 < len(added) <= MAX_TAUGHT else "")
          + "." + ("" if added or refused else " No more core words are left."))
    for line in refused:
        print(f"refused: {line}")


def cmd_add(args, pack):
    given = store.values(pack.lang, args.input, ("cards",)).get("cards")
    if not isinstance(given, list) or not given:
        store.fail('the input needs "cards": a list of cards')
    if len(given) > MAX_PER_ADD:
        store.fail(f"add at most {MAX_PER_ADD} words from one lesson; more would only pile up reviews")
    with store.lock(pack.lang):
        queue = load(pack.lang)
        accepted, refused = 0, []
        for raw in given:
            unknown = sorted(set(raw) - set(CARD_KEYS))
            card = {key: raw[key] for key in CARD_KEYS if raw.get(key)}
            card["key"] = f"{pack.lang}:{card.get('source') or card.get('word')}"
            card.update({"from": "mine", "added": store.day().isoformat()})
            old = next((c for c in queue["cards"] if c["key"] == card["key"]), None)
            moves = old is not None and is_waiting(old) and old["from"] == "core"
            others = {**queue, "cards": [c for c in queue["cards"] if c is not old]}
            found = card_problems(card, pack, others) if moves or not old else ["it is already in the deck"]
            if len(card.get("extra", [])) > extras_left(queue):
                found.append("too many listening and typing cards already; leave \"extra\" out")
            if unknown:
                found.append(f"unknown fields: {', '.join(unknown)}")
            if found:
                refused.append(raw)
                print(f"refused: {card.get('word')}: {'; '.join(found)}")
            else:
                queue["cards"] = [*others["cards"], card]   # a core word met in a lesson moves to the front
                accepted += 1
                print(f"queued: {card['word']} = {card['meaning']}  ({card['key']})")
                _tell_twins_apart(queue, card)
        save(pack.lang, queue)
        if not refused:
            store.used(pack.lang, args.input)
        elif accepted:
            store.keep(pack.lang, args.input, {"cards": refused})
    if refused:
        store.fail(f"{len(refused)} card(s) were refused and are still in the input; {accepted} were queued")


def _tell_twins_apart(queue, card):
    """The older card with the same spelling now needs a phrase on its front as well."""
    for other in queue["cards"]:
        if other is card or other["word"] != card["word"] or other.get("context"):
            continue
        if is_waiting(other) and other.get("example"):
            other["context"] = other["example"]
        else:
            print(f"note: {other['key']} ({other['meaning']}) has the same spelling and nothing on its front to tell it "
                  "apart. Offer the learner a \"context\" for it with update.")


def cmd_list(args, pack):
    cards = load(pack.lang)["cards"]
    shown = cards if args.all else [c for c in cards if is_waiting(c)]
    print(f"{len(cards)} cards, {sum(is_waiting(c) for c in cards)} waiting to be sent")
    for card in shown:
        print(f"  {card['key']}  {card['word']} = {card['meaning']}"
              + (f" | {card['example']} = {card['example_meaning']}" if card.get("example") else ""))


def cmd_drop(args, pack):
    with store.lock(pack.lang):
        queue = load(pack.lang)
        card = find(queue, args.key)
        if not is_waiting(card):
            store.fail("this card is already in Anki; suspend or delete it there")
        queue["cards"].remove(card)
        queue["dropped"] = [*queue.get("dropped", []), card["key"]]   # so core does not bring it back
        save(pack.lang, queue)
    print(f"Removed {card['word']} from the queue.")


def _next_to_send(queue, limit):
    """Waiting cards, the learner's own words first."""
    return sorted((card for card in queue["cards"] if is_waiting(card)), key=lambda card: card["from"] == "core")[:limit]


def cmd_push(args, pack):
    sounds = {}
    if load(pack.lang)["ready"]:
        anki("version")   # stop here when Anki is closed, before downloading anything
        sounds = sounds_of(pack, _next_to_send(load(pack.lang), args.limit))
    with store.lock(pack.lang):
        queue = load(pack.lang)
        if not queue["ready"]:
            store.fail("run setup first")
        check_decks(pack, queue)
        sent, silent, late, refused = 0, [], 0, []
        try:
            for card in _next_to_send(queue, args.limit):
                sound = sounds.get(_sound_key(card))
                if sound is None:
                    continue   # added or changed while the sound was made
                found = card_problems(card, pack, queue)
                if found:
                    refused.append(f"{card['word']}: {'; '.join(found)}")
                    continue
                deck = deck_for(card, pack)
                if deck not in queue["decks"]:
                    refused.append(f"{card['word']}: the deck {deck} was not made yet. Run setup once, then push again")
                    continue
                try:
                    present = note_with_key(card["key"])
                    if present:
                        card["note_id"] = present
                        save(pack.lang, queue)
                        continue
                    if sound["late"] and not args.silent:
                        late += 1
                        continue
                    audio, example_audio = (store_sound(sound[part]) if sound[part] else "" for part in ("word", "example"))
                    card["note_id"] = anki("addNote", note={
                        "deckName": deck, "modelName": MODEL, "fields": fields(card, pack, audio, example_audio),
                        "options": {"allowDuplicate": False, "duplicateScope": "collection"},
                        "tags": ["tutor", f"tutor::{pack.lang}", f"tutor::{card['from']}",
                                 *(["tutor::slang"] if card.get("slang") else [])]})
                except AnkiError as error:
                    refused.append(f"{card['word']}: Anki said {error}")
                    continue
                card["sent"] = store.day().isoformat()
                sent += 1
                if not audio:
                    silent.append(card["word"])
                save(pack.lang, queue)   # after every card, so a crash cannot send one twice
        except AnkiUnreachable as error:
            print(f"{error}. Everything not sent yet stays in the queue.")
    print(f"Sent {sent} cards. {sum(is_waiting(c) for c in queue['cards'])} still waiting.")
    if silent:
        print(f"Without a recording: {', '.join(silent)}. With an Azure key, anki.py sound can add one.")
    if late:
        print(f"{late} stay in the queue because their recordings could not be downloaded. Is there an internet connection? "
              "Push again later, or send them without sound with --silent.")
    for line in refused:
        print(f"refused: {line}")


def cmd_sound(args, pack):
    """Fill empty sound fields of cards that were already sent. Nothing that is there gets replaced."""
    check_decks(pack, load(pack.lang))
    cards = {card["note_id"]: card for card in load(pack.lang)["cards"] if not is_waiting(card)}
    away = moved_away(pack) & set(cards)
    lacking, ids = [], [number for number in cards if number not in away]
    for start in range(0, len(ids), 100):
        some = ids[start:start + 100]
        for number, info in zip(some, anki("notesInfo", timeout=60, notes=some)):
            now = own_fields(info)
            if now.get("Key") == cards[number]["key"] and (not now["Audio"] or (now["Example"] and not now["ExampleAudio"])):
                lacking.append((number, now))
    lacking.sort(key=lambda item: bool(item[1]["Audio"]))   # a silent word matters more than a silent example
    lacking, more = lacking[:args.limit], len(lacking[args.limit:])
    sounds = sounds_of(pack, [cards[number] for number, _ in lacking])
    check_decks(pack, load(pack.lang))                       # again, because that took a while
    cards = {card.get("note_id"): card for card in load(pack.lang)["cards"]}
    filled = words = examples = 0
    edited = []
    for number, _ in lacking:
        card, change = cards.get(number, {"key": ""}), {}
        sound = sounds.get(_sound_key(card))
        now = live_fields(card, pack) if sound else None     # the learner may have changed or moved it meanwhile
        if now is None:
            continue
        mine = fields(card, pack)
        if any(plain(now[name]) != plain(mine[name]) for name in ("Word", "Example")):
            edited.append(card["key"])      # the recording would say something else than the card
            continue
        if sound["word"] and not now["Audio"]:
            change["Audio"] = store_sound(sound["word"])
            if "listening" in card.get("extra", []):
                change["Listening"] = "y"
        if sound["example"] and now["Example"] and not now["ExampleAudio"]:
            change["ExampleAudio"] = store_sound(sound["example"])
        if change:
            anki("updateNoteFields", note={"id": number, "fields": change})
            filled += 1
        words += not (now["Audio"] or change.get("Audio"))
        examples += bool(now["Example"]) and not (now["ExampleAudio"] or change.get("ExampleAudio"))
    print(f"Added sound to {filled} cards.")
    if away:
        print(f"{len(away)} cards were moved to another deck, so they were left alone.")
    if edited:
        print(f"{len(edited)} cards have another word or sentence in Anki than here, so they got no sound: "
              f"{', '.join(edited[:10])}. Write the sentence as it is in Anki with update, then run this again.")
    if words:
        print(f"{words} words still have no recording.")
    if examples:
        print(f"{examples} example sentences still have no voice. Azure makes these, so they need a key in .env.")
    if more:
        print(f"{more} more cards were not looked at." + (" Run it again for those." if filled else ""))


def cmd_update(args, pack):
    allowed = ("meaning", "context", "example", "example_meaning", "example_from", "note", "pronunciation")
    changes = store.values(pack.lang, args.input, allowed)
    if not changes:
        store.fail(f"an update changes at least one of: {', '.join(allowed)}")
    with store.lock(pack.lang):
        queue = load(pack.lang)
        card = find(queue, args.key)
        new = {**card, **changes}
        found = card_problems(new, pack, queue)
        if found:
            store.fail("; ".join(found))
        current = {}
        if not is_waiting(card):
            check_decks(pack, queue)
            current = live_fields(card, pack)
            if current is None:
                store.fail("this card is no longer in the project's deck. It was deleted, or moved to another deck, where "
                           "only the learner changes it. Nothing was changed")
        fresh = fields(new, pack, current.get("Audio", ""), current.get("ExampleAudio", ""))
        if "example" in changes:
            fresh["ExampleAudio"] = ""   # the old recording says the old sentence
        old = current or fields(card, pack)
        change = {name: value for name, value in fresh.items()
                  if value != old.get(name) and name not in ("Listening", "Typing")}
        token = hashlib.sha256(json.dumps([card["key"], old, change], sort_keys=True).encode()).hexdigest()[:12]
        if change and args.apply != token:
            for name, value in change.items():
                print(f"{name}: {old.get(name, '')!r} -> {value!r}")
            print(f"Nothing was changed. To apply exactly this: --apply {token}")
            return
        if change and not is_waiting(card):
            anki("updateNoteFields", note={"id": card["note_id"], "fields": change})
        card.update(changes)
        save(pack.lang, queue)
        store.used(pack.lang, args.input)
    if not change:
        return print("The card says this already. The copy kept here now says the same.")
    print(f"Updated {card['word']}." + (" Its new sentence has no sound yet: run anki.py sound."
                                        if change.get("ExampleAudio") == "" else ""))


def cmd_new_per_day(args, pack):
    with store.lock(pack.lang):
        queue, config = load(pack.lang), own_settings(pack)
        check_decks(pack, queue)
        count = usual_pace(pack.lang, queue) if args.count == "on" else args.count
        if not 0 <= count <= MAX_NEW_PER_DAY:
            store.fail(f"choose 0 to {MAX_NEW_PER_DAY}; every new word a day costs about seven reviews a day later on")
        before = config["new"]["perDay"]
        config["new"]["perDay"] = count
        if not anki("saveDeckConfig", config=config):
            store.fail("Anki did not keep the new setting")
        if count or before:
            queue["per_day"] = count or before      # a pause remembers the number, also one that was set in Anki itself
        queue["paused"] = not count
        if args.count not in ("on", 0) and not plan.in_first_weeks(store.read_json(store.learner_dir(pack.lang) / "state.json", {})):
            queue["per_day_chosen"] = store.day().isoformat()      # a number from the first weeks is about taught words
        save(pack.lang, queue)
    print(f"{pack.name}: {count} new words a day." if count else
          f"{pack.name}: new words are paused. new-per-day on brings back {queue.get('per_day') or usual_pace(pack.lang, queue)} a day.")


def cmd_known(args, pack):
    ids = anki("findCards", query=f'{own_cards(pack)} "card:Recognise" prop:ivl>={HOLDING_DAYS}')
    words = []
    for start in range(0, len(ids), 500):
        words += [plain(c["fields"]["Word"]["value"]) for c in anki("cardsInfo", timeout=60, cards=ids[start:start + 500])]
    print(f"{len(words)} words are holding: " + " ".join(dict.fromkeys(words)))


def cmd_sync(args, pack):
    """Upload to AnkiWeb, only if the learner agreed.

    The answer is saved for every assistant, and once for all languages, because Anki uploads all decks together.
    """
    file = store.ROOT / "learner" / "anki.json"
    if args.allow:
        store.write_json(file, {"sync": args.allow, "date": store.day().isoformat()})
        return print(f"Saved for all languages: sync {'is allowed' if args.allow == 'yes' else 'stays off'}.")
    answer = store.read_json(file, {}).get("sync")
    if answer == "no":
        return print("Nothing was synced, because the learner wants sync off. If they change their mind: sync --allow yes")
    if answer != "yes":
        store.fail("nobody asked the learner yet. Sync uploads their whole Anki collection, with these cards and their "
                   "sentences, to their own AnkiWeb account. Ask, then run sync --allow yes or sync --allow no")
    try:
        anki("sync", timeout=300)
    except AnkiError as error:
        if "auth" in str(error):
            store.fail("Anki is not logged in to AnkiWeb. Press Sync in Anki once and log in")
        raise
    print("Anki synced with AnkiWeb.")


def main(argv=None):
    store.utf8()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, run in (("check", cmd_check), ("setup", cmd_setup), ("next", cmd_next), ("core", cmd_core), ("add", cmd_add),
                      ("list", cmd_list), ("drop", cmd_drop), ("push", cmd_push), ("requeue", cmd_requeue), ("sound", cmd_sound),
                      ("update", cmd_update), ("new-per-day", cmd_new_per_day), ("known", cmd_known), ("sync", cmd_sync)):
        sub = commands.add_parser(name)
        sub.add_argument("--lang")
        sub.set_defaults(run=run)
        if name == "sync":
            sub.add_argument("--allow", choices=("yes", "no"))
        if name in ("next", "core"):
            sub.add_argument("--count", type=int, default=5 if name == "next" else 100)
        if name == "core":
            sub.add_argument("--known", nargs="+", default=[], metavar="WORD", help="among these, words the learner knew before")
        if name in ("add", "update"):
            sub.add_argument("--values", action="store_true", help="read learner/<lang>/input.json")
            sub.add_argument("--input", default="", help="read another JSON file instead")
        if name == "list":
            sub.add_argument("--all", action="store_true")
        if name in ("drop", "update"):
            sub.add_argument("key")
        if name == "update":
            sub.add_argument("--apply", default="", metavar="TOKEN")
        if name in ("push", "sound"):
            sub.add_argument("--limit", type=int, default=100)
        if name == "push":
            sub.add_argument("--silent", action="store_true", help="also send cards whose recording is late")
        if name == "new-per-day":
            sub.add_argument("count", type=lambda value: value if value == "on" else int(value))
    args = parser.parse_args(argv)
    try:
        args.run(args, packs.Pack(store.choose_language(args.lang)))
    except AnkiUnreachable as error:
        store.fail(f"{error}. Open Anki and try again; waiting cards are safe.")
    except AnkiError as error:
        store.fail(f"Anki refused: {error}")


if __name__ == "__main__":
    main()
