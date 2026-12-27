"""Recordings, synthetic voices and pronunciation scores.

    python tools/audio.py check              what is configured, and this month's use
    python tools/audio.py words              download recordings for the sound trainer
    python tools/audio.py lesson --values    put sentences from a lesson on the practice page:
                                             {"title": "...", "lines": [{"text", "meaning", "voice": 1 or 2}]}
    python tools/audio.py calibrate          test whether the scores can be trusted
    python tools/audio.py forget             delete generated speech (it can be made again)

Dictionary recordings are people and need no account. Azure Speech adds voices
for sentences and scores for your own recordings. It is optional: put
AZURE_SPEECH_KEY and AZURE_SPEECH_REGION in .env (see .env.example).

Your own recordings are sent to Azure for scoring and are never written to disk.
"""

import argparse
import base64
import collections
import concurrent.futures
import contextlib
import datetime as dt
import hashlib
import http.client
import io
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
import wave
from xml.sax.saxutils import escape, quoteattr

if __package__:
    from . import packs, store
else:
    import packs
    import store

# Azure's free tier gives 5 audio hours and 0.5 million characters a month. Stop a little earlier.
MAX_CHARACTERS = 450_000
MAX_SECONDS = int(4.5 * 3600)
MAX_CLIP_SECONDS = 28
SPEECH_A_MINUTE = 18   # the free tier refuses more than 20
RATE = 16_000
AGENT = "language-learning-tools"
REGION = re.compile(r"[a-z0-9]{3,30}")
CHINESE = re.compile("[\u3400-\u9fff\uf900-\ufaff\U00020000-\U0003ffff]")   # Azure bills these as two characters
UNDERSTOOD = 60          # below this, Azure did not recognise the word well enough to call it understood
TRUST_FROM = 0.8
MAX_LESSON_LINES = 20
GIVE_UP_AFTER = 5
NO_ANSWER = (urllib.error.URLError, OSError, http.client.HTTPException)   # the last one is an answer cut short
_counting = threading.Lock()
_lately = collections.deque(maxlen=SPEECH_A_MINUTE)


class AudioError(Exception):
    """A problem the learner can be told about. A lesson goes on without the sound."""


class Busy(AudioError):
    """Azure asks for a pause."""


class NotServed(AudioError):
    """The dictionary's server answered, but not with this recording."""


# ------------------------------------------------------------------- setup

def settings():
    """Read .env without letting it change anything else."""
    found = {}
    path = store.ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            name, sign, value = line.partition("=")
            name = name.strip()
            if sign and name in ("AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION"):
                found[name] = value.strip().strip("\"'")
    key = os.environ.get("AZURE_SPEECH_KEY") or found.get("AZURE_SPEECH_KEY", "")
    region = (os.environ.get("AZURE_SPEECH_REGION") or found.get("AZURE_SPEECH_REGION", "")).lower()
    if not key or not region:
        return None
    if not REGION.fullmatch(region):
        raise AudioError("AZURE_SPEECH_REGION should look like brazilsouth or koreacentral")
    return {"key": key, "region": region}


def configured():
    try:
        return settings() is not None
    except AudioError:
        return False


def _month_file():
    return store.ROOT / "data" / "azure-use.json"


def usage(month=None):
    month = month or dt.date.today().strftime("%Y-%m")
    saved = store.read_json(_month_file(), {})
    return saved.get(month, {"characters": 0, "seconds": 0})


@contextlib.contextmanager
def _only_program():
    """The practice page and a push can both use Azure at the same time, and both count here."""
    try:
        with store.only_one(_month_file().with_suffix(".lock")):
            yield
    except SystemExit:
        raise AudioError("another program is counting Azure's allowance, so nothing was sent; try again") from None


def _spend(characters=0, seconds=0):
    """Count before sending, so a failed call can only make the count too high."""
    month = dt.date.today().strftime("%Y-%m")
    with _counting, _only_program():
        saved = store.read_json(_month_file(), {})
        now = saved.get(month, {"characters": 0, "seconds": 0})
        if now["characters"] + characters > MAX_CHARACTERS or now["seconds"] + seconds > MAX_SECONDS:
            raise AudioError("this month's free Azure allowance is nearly used up, so nothing was sent")
        saved[month] = {"characters": now["characters"] + characters, "seconds": round(now["seconds"] + seconds, 1)}
        store.write_json(_month_file(), saved)


def _call(url, body, headers):
    request = urllib.request.Request(url, data=body, headers={"User-Agent": AGENT, **headers})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        if error.code == 429:
            raise Busy("Azure's free allowance or speed limit was reached; try again later") from None
        reasons = {401: "Azure refused the key; check .env", 403: "Azure refused the key or region; check .env"}
        raise AudioError(reasons.get(error.code, f"Azure answered with error {error.code}")) from None
    except NO_ANSWER as error:
        raise AudioError("Azure could not be reached; check the internet connection") from error


# ------------------------------------------------------------- recordings

def _folder(lang, name):
    folder = store.data_dir(lang) / "audio" / name
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _recording_stem(pack, source):
    stem = re.sub(r"[^A-Za-z0-9]+", "-", source)
    if not re.fullmatch(r"[a-z0-9:-]*", source):   # keep água and égua, or Morgen and morgen, apart
        stem += "-" + hashlib.sha256(source.encode("utf-8")).hexdigest()[:10]
    return _folder(pack.lang, "dictionary") / stem


def recording(pack, source):
    """The dictionary's own recording of a word, downloaded once. None when there is none."""
    ready = _downloaded(pack, source)
    if ready or not pack.can("recording_url"):
        return ready
    url = pack.run("recording_url", pack.data, source)
    suffix = os.path.splitext(url or "")[1].lower()
    if suffix not in (".wav", ".mp3"):
        return None
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (language-learning tools)"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            content = response.read(8_000_000)
            if response.length:   # what the server announced and did not send
                raise AudioError(f"the recording for {source} arrived incomplete")
    except urllib.error.HTTPError as error:
        if error.code in (404, 410):
            raise NotServed(f"the dictionary's server has no recording for {source}") from None
        raise AudioError(f"the recording for {source} could not be downloaded (error {error.code})") from None
    except NO_ANSWER as error:
        raise AudioError(f"the recording for {source} could not be downloaded") from error
    if not content.startswith((b"RIFF", b"ID3", b"\xff")):
        raise NotServed(f"the recording for {source} is not an audio file")
    path = _recording_stem(pack, source).with_suffix(suffix)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(content)
    store.swap(temporary, path)
    return path


def _downloaded(pack, source):
    stem = _recording_stem(pack, source)
    return next((path for path in (stem.with_suffix(".wav"), stem.with_suffix(".mp3")) if source and path.exists()), None)


def _speech_file(pack, text, voice):
    name = hashlib.sha256(f"{voice}\n{text}".encode()).hexdigest()[:24]
    return _folder(pack.lang, "speech") / f"{name}.mp3"


def _wait_for_a_turn():
    """Stay below the free tier's speed limit."""
    if len(_lately) == _lately.maxlen:
        time.sleep(max(0, 61 - (time.monotonic() - _lately[0])))
    _lately.append(time.monotonic())


def speech(pack, text, voice=None):
    """Synthetic speech for a sentence, made once and kept. None without an Azure key."""
    azure = settings()
    voices = pack.info.get("voices", {})
    voice = voice or voices.get("cards")
    if not azure or not voice or not text.strip():
        return None
    path = _speech_file(pack, text, voice)
    if path.exists():
        return path
    _spend(characters=len(text) + len(CHINESE.findall(text)))
    body = (f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang={quoteattr(pack.info["locale"])}>'
            f"<voice name={quoteattr(voice)}>{escape(text)}</voice></speak>").encode("utf-8")
    url = f"https://{azure['region']}.tts.speech.microsoft.com/cognitiveservices/v1"
    headers = {"Ocp-Apim-Subscription-Key": azure["key"], "Content-Type": "application/ssml+xml",
               "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3"}
    _wait_for_a_turn()
    try:
        content = _call(url, body, headers)
    except Busy:
        time.sleep(20)
        content = _call(url, body, headers)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(content)
    store.swap(temporary, path)
    return path


def _sentences_to_make(pack, cards):
    voice = pack.info.get("voices", {}).get("cards")
    if not voice or not configured():
        return 0
    return sum(1 for card in cards if card.get("example") and not _speech_file(pack, card["example"], voice).exists())


def for_cards(pack, cards):
    """Fetch or make the sound of many cards. Returns one {"word", "example", "late"} for each, and what went wrong.

    "late" means that a recording exists but could not be reached now, so the card is better
    sent another time. Missing sound for any other reason never blocks a card.
    """
    done, unreachable = [], []

    def download(card):
        if len(unreachable) >= GIVE_UP_AFTER and not done:
            return None, unreachable[0]   # the server is away, so do not wait for every card
        try:
            path = recording(pack, card.get("source", ""))
            if path:
                done.append(path)
            return path, None
        except AudioError as error:
            if not isinstance(error, NotServed):
                unreachable.append(error)
            return None, error

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:   # the server needs a second or two for each
        found = list(pool.map(download, cards))
    # When many cards all get "not found", the server has moved its files. That is no fact about the words.
    answered = len(cards) < GIVE_UP_AFTER or any(path for path, _ in found)
    sentences = _sentences_to_make(pack, cards)
    if sentences > SPEECH_A_MINUTE:
        print(f"Making {sentences} sentence recordings takes about {sentences // SPEECH_A_MINUTE + 1} minutes, "
              "because the free tier makes 20 a minute.", flush=True)
    sounds, notes, in_a_row = [], [], 0
    for card, (word, error) in zip(cards, found):
        late = error is not None and not (isinstance(error, NotServed) and answered)
        example = None
        if error is not None and not late:
            notes.append(str(error))
        if not late and in_a_row < 3:
            try:
                word = word or speech(pack, card["word"])
                example = speech(pack, card.get("example", ""))
                in_a_row = 0
            except AudioError as problem:
                in_a_row += 1
                notes.append(f"{card['word']}: {problem}")
        sounds.append({"word": word, "example": example, "late": late})
    return sounds, notes


# ------------------------------------------------------------------ scores

def clip_seconds(content):
    """Length of a WAV clip, after checking it is the one format Azure takes."""
    try:
        with wave.open(io.BytesIO(content)) as clip:
            shape = (clip.getnchannels(), clip.getsampwidth(), clip.getframerate())
            seconds = clip.getnframes() / clip.getframerate()
    except (wave.Error, EOFError, ZeroDivisionError) as error:
        raise AudioError("the recording is not a WAV file") from error
    if shape != (1, 2, RATE):
        raise AudioError("the recording must be 16 kHz mono WAV")
    if not 0.2 <= seconds <= MAX_CLIP_SECONDS:
        raise AudioError(f"the recording must be between 0.2 and {MAX_CLIP_SECONDS} seconds")
    return seconds


def score(pack, content, reference):
    """Ask Azure how closely a clip matches the text. The clip is sent, never stored here."""
    azure = settings()
    if not azure:
        raise AudioError("scoring needs an Azure key in .env")
    _spend(seconds=clip_seconds(content))
    ask = {"ReferenceText": reference, "GradingSystem": "HundredMark", "Granularity": "Phoneme",
           "Dimension": "Comprehensive", "EnableMiscue": True}
    reply = json.loads(_call(
        f"https://{azure['region']}.stt.speech.microsoft.com/speech/recognition/conversation/cognitiveservices/v1"
        f"?language={pack.info['locale']}&format=detailed", content, {
            "Ocp-Apim-Subscription-Key": azure["key"], "Accept": "application/json",
            "Content-Type": "audio/wav; codecs=audio/pcm; samplerate=16000",
            "Pronunciation-Assessment": base64.b64encode(json.dumps(ask).encode("utf-8")).decode("ascii")}))
    return read_score(reply)


def read_score(reply):
    """Keep what Azure can really say: which words were weak, and how fluent it was."""
    best = (reply.get("NBest") or [{}])[0]
    if reply.get("RecognitionStatus") != "Success" or not best:
        return {"heard": "", "written": [], "accuracy": None, "words": []}

    def numbers(item):
        return item.get("PronunciationAssessment", item)

    whole = numbers(best)
    return {
        "heard": best.get("Display") or best.get("Lexical", ""),
        "written": [best[key] for key in ("Display", "Lexical", "ITN") if best.get(key)],   # 십 can come back as 10
        "accuracy": whole.get("AccuracyScore"), "fluency": whole.get("FluencyScore"),
        "completeness": whole.get("CompletenessScore"),
        "words": [{"word": word.get("Word", ""), "accuracy": numbers(word).get("AccuracyScore"),
                   "problem": {"None": "", "Mispronunciation": "unclear", "Omission": "missing",
                               "Insertion": "extra"}.get(numbers(word).get("ErrorType"), "")}
                  for word in best.get("Words", [])],
    }


def understood(result, reference):
    """Did Azure recognise this text, and not a similar one? A high score alone does not say so."""
    def letters(value):
        return re.sub(r"[\W_]+", "", value).lower()

    return (result["accuracy"] is not None and result["accuracy"] >= UNDERSTOOD
            and letters(reference) in map(letters, result["written"])
            and not any(word["problem"] == "missing" for word in result["words"]))


def to_wav16(content):
    """Turn a mono or stereo 16-bit WAV of any rate into 16 kHz mono, for calibration clips."""
    with wave.open(io.BytesIO(content)) as clip:
        channels, width, rate = clip.getnchannels(), clip.getsampwidth(), clip.getframerate()
        frames = clip.readframes(clip.getnframes())
    if width != 2:
        raise AudioError("only 16-bit recordings can be converted")
    samples = memoryview(frames).cast("h")[::channels]
    count = int(len(samples) * RATE / rate)
    resampled = bytearray()
    for index in range(count):
        place = index * rate / RATE
        left = int(place)
        right = min(left + 1, len(samples) - 1)
        value = samples[left] + (samples[right] - samples[left]) * (place - left)
        resampled += int(value).to_bytes(2, "little", signed=True)
    out = io.BytesIO()
    with wave.open(out, "wb") as clip:
        clip.setnchannels(1)
        clip.setsampwidth(2)
        clip.setframerate(RATE)
        clip.writeframes(bytes(resampled))
    return out.getvalue()


def separation(right, wrong):
    """How often a correct reading scores above a wrong one: 1.0 always, 0.5 is guessing."""
    pairs = [(r > w) + 0.5 * (r == w) for r in right for w in wrong]
    return sum(pairs) / len(pairs) if pairs else 0.0


def trust(lang):
    """The last calibration. Until one passes, scores are shown as understood or not understood only."""
    return store.read_json(store.data_dir(lang) / "calibration.json", {"trusted": False})


# ------------------------------------------------------------- the trainer

def trainer_words(pack):
    """Every word the sound trainer can play or score, in order."""
    words = {}
    for group in pack.sounds.get("sets", []):
        for item in group.get("items", []):
            spoken = [item["word"]] if group["kind"] == "rule" else [w for c, w in item.items() if c != "_"]
            words.update(dict.fromkeys(spoken))
        words.update(dict.fromkeys(group.get("say", [])))
    return list(words)


def trainer_sources(pack):
    """{word: {voice: [dictionary entries]}}.

    A voice is a group of recordings that sound alike. The answers of one trial
    must come from one voice, or the learner can recognise the speaker instead of
    the sound. clips.json holds the groups; other words have a single recording.
    """
    found = {}
    for word in trainer_words(pack):
        voices = pack.clips.get(word)
        if not voices and pack.can("recording_source"):
            source = pack.run("recording_source", pack.data, word)
            voices = {"any": [source]} if source else None
        found[word] = voices or {}
    return found


def voice_clips(pack):
    """{word: {voice: [files]}} with only what is already on this computer."""
    ready = {}
    for word, voices in trainer_sources(pack).items():
        ready[word] = {voice: files for voice, sources in voices.items()
                       if (files := [path for path in (_downloaded(pack, s) for s in sources) if path])}
        if not voices:     # no dictionary recordings: use synthetic voices, each one a voice of its own
            for voice in pack.info.get("voices", {}).get("training", []):
                path = _speech_file(pack, word, voice)
                if path.exists():
                    ready[word][voice] = [path]
    return ready


# ------------------------------------------------------------ lesson sentences

def _lesson_file(lang):
    return store.learner_dir(lang) / "lesson-audio.json"


def lesson(pack):
    """Sentences the tutor put on the page: {"title", "lines": [{"text", "meaning", "file"}]}.

    "file" is None without an Azure key. The page then uses the browser's own voice.
    """
    saved = store.read_json(_lesson_file(pack.lang)) or {"title": "", "lines": []}
    voices = _lesson_voices(pack)
    lines = []
    for line in saved["lines"]:
        path = _speech_file(pack, line["text"], voices[line["voice"] - 1]) if voices else None
        lines.append({"text": line["text"], "meaning": line["meaning"], "voice": line["voice"],
                      "file": path if path and path.exists() else None})
    return {"title": saved["title"], "lines": lines}


def _lesson_voices(pack):
    voices = pack.info.get("voices", {}).get("training", [])
    return [voices[0], voices[-1]] if voices else []


# ---------------------------------------------------------------- commands

def cmd_lesson(args, pack):
    data = store.values(pack.lang, args.input, ("title", "lines"))
    given = data.get("lines")
    if not isinstance(given, list) or not 1 <= len(given) <= MAX_LESSON_LINES:
        store.fail(f'the input needs "lines": 1 to {MAX_LESSON_LINES} sentences')
    lines = []
    for line in given:
        voice = line.get("voice", 1)
        if voice not in (1, 2):
            store.fail('"voice" must be 1 or 2')
        lines.append({"text": store.text(line, "text", 200), "meaning": store.text(line, "meaning", 300, required=False),
                      "voice": voice})
    with store.lock(pack.lang):
        store.write_json(_lesson_file(pack.lang), {"title": store.text(data, "title", 80), "lines": lines})
        store.used(pack.lang, args.input)
    voices, made = _lesson_voices(pack), 0
    try:
        made = sum(speech(pack, line["text"], voices[line["voice"] - 1]) is not None for line in lines if voices)
    except AudioError as error:
        print(f"note: {error}")
    print(f"{len(lines)} sentences are on the practice page, {made} with an Azure voice."
          + ("" if made == len(lines) else " The others use the browser's voice, which is rougher."))


def cmd_check(args, pack):
    now = usage()
    if settings() is None:
        print("Azure: no key in .env. Word recordings and the listening trainer work; "
              "sentence voices and scores do not.")
    else:
        print(f"Azure: key found. This month: {now['characters']:,} of {MAX_CHARACTERS:,} characters, "
              f"{now['seconds'] / 60:.0f} of {MAX_SECONDS // 60} minutes.")
        checked = trust(pack.lang)
        print("Scores: " + ("trusted after calibration" if checked["trusted"] else
                            "not trusted yet; run calibrate") + ".")
    ready = voice_clips(pack)
    print(f"Sound trainer: {sum(bool(voices) for voices in ready.values())} of {len(ready)} words can be played.")


def cmd_words(args, pack):
    jobs = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for word, voices in trainer_sources(pack).items():
            for source in {source for sources in voices.values() for source in sources}:
                jobs[pool.submit(recording, pack, source)] = word
            if not voices and configured():
                for voice in pack.info.get("voices", {}).get("training", []):
                    jobs[pool.submit(speech, pack, word, voice)] = word
        print(f"Getting {len(jobs)} recordings. The first time takes a few minutes.", flush=True)
        failed = []
        for number, job in enumerate(concurrent.futures.as_completed(jobs), 1):
            if number % 100 == 0:
                print(f"{number} of {len(jobs)}", flush=True)
            try:
                if job.result() is None:
                    failed.append(jobs[job])
            except AudioError:
                failed.append(jobs[job])
    print(f"{len(jobs) - len(failed)} of {len(jobs)} recordings are ready."
          + (f" Not available: {' '.join(sorted(set(failed)))}" if failed else ""))


def cmd_calibrate(args, pack):
    """Score people's recordings against the right word and against a near neighbour."""
    if settings() is None:
        store.fail("calibration needs an Azure key in .env")
    clips, right, wrong, passed_wrong, missed_right = voice_clips(pack), [], [], [], 0
    for pair in pack.sounds.get("calibration", []):
        for spoken, other in (pair, pair[::-1]):
            clip = next((file for files in clips.get(spoken, {}).values() for file in files), None)
            if clip is None or clip.suffix != ".wav":
                continue
            content = to_wav16(clip.read_bytes())
            good, bad = score(pack, content, spoken), score(pack, content, other)
            right.append(good["accuracy"] or 0)
            wrong.append(bad["accuracy"] or 0)
            missed_right += not understood(good, spoken)
            if understood(bad, other):
                passed_wrong.append(f"{spoken} was taken for {other} ({wrong[-1]:.0f})")
    if len(right) < 6:
        store.fail("too few recordings for a calibration; run words first")
    value = separation(right, wrong)
    verdicts = 1 - (missed_right + len(passed_wrong)) / (2 * len(right))
    result = {"date": dt.date.today().isoformat(), "separation": round(value, 2), "verdicts": round(verdicts, 2),
              "clips": len(right), "trusted": min(value, verdicts) >= TRUST_FROM, "wrong_but_understood": passed_wrong}
    store.write_json(store.data_dir(pack.lang) / "calibration.json", result)
    print(f"A correct word scored above a wrong one {value:.0%} of the time over {len(right)} clips "
          f"({TRUST_FROM:.0%} is needed).")
    print(f"\"Understood\" was the right verdict in {verdicts:.0%} of the readings ({TRUST_FROM:.0%} is needed).")
    for line in passed_wrong:
        print(f"  understood although wrong: {line}")
    print("Scores are trusted." if result["trusted"] else
          "Scores are NOT trusted: the page will only show what Azure heard, without a verdict.")


def cmd_forget(args, pack):
    folder = store.data_dir(pack.lang) / "audio" / "speech"
    files = list(folder.glob("*.mp3")) if folder.is_dir() else []
    deleted = sum(store.remove(path, "Run forget again later.") for path in files)
    print(f"Deleted {deleted} generated clips.")


def main(argv=None):
    store.utf8()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, run in (("check", cmd_check), ("words", cmd_words), ("lesson", cmd_lesson),
                      ("calibrate", cmd_calibrate), ("forget", cmd_forget)):
        sub = commands.add_parser(name)
        sub.add_argument("--lang")
        if name == "lesson":
            sub.add_argument("--values", action="store_true", help="read learner/<lang>/input.json")
            sub.add_argument("--input", default="", help="read another JSON file instead")
        sub.set_defaults(run=run)
    args = parser.parse_args(argv)
    try:
        args.run(args, packs.Pack(store.choose_language(args.lang)))
    except AudioError as error:
        store.fail(str(error))


if __name__ == "__main__":
    main()
