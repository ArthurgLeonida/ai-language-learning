"""Serve the sound trainer to this computer's own browser.

    python tools/practice.py [--lang ko] [--lesson] [--port 8733] [--no-browser]
    python tools/practice.py --results [--lang ko]        what the results say

The page plays recordings, asks what you heard, records you and compares. It
listens on 127.0.0.1 only: nothing on the network can open it. Your recordings
stay in the browser unless you press "Score", which sends that one clip to
Azure. No recording is ever written to disk.
"""

import argparse
import json
import os
import random
import secrets
import socket
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

if __package__:
    from . import audio, packs, session, sounds, store
else:
    import audio
    import packs
    import session
    import sounds
    import store

PAGE = store.REPO / "practice"
FILES = {"/": ("index.html", "text/html; charset=utf-8"),
         "/app.js": ("app.js", "text/javascript; charset=utf-8"),
         "/style.css": ("style.css", "text/css; charset=utf-8")}
SOUND_TYPES = {".wav": "audio/wav", ".mp3": "audio/mpeg"}
MAX_BODY = 1_200_000     # 28 seconds of 16 kHz WAV is about 0.9 MB
MAX_DISCARD = 20_000_000
CSP = "default-src 'self'; media-src 'self' blob:; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"


class Trainer:
    """One language's sound work, shared by the page's requests."""

    def __init__(self, lang, today=None):
        self.pack = packs.Pack(lang)
        self.lang = lang
        self.sets = self.pack.sounds.get("sets", [])
        self.file = session.files(lang)["sounds"]
        self.today = today or store.day
        self.words = frozenset(audio.trainer_words(self.pack))
        self.clips = {}          # public name -> file, so the page can never ask for a path
        self.names = {}
        self.lock = threading.Lock()
        self.visits = {}         # page visit -> whole minutes it has reported
        self.logged = {}         # page visit -> whole minutes already saved
        self.later = None        # the next try, while the tutor was saving something else

    def results(self):
        return store.read_lines(self.file)

    def clip_name(self, path):
        """A public name for a file. It must not reveal which word it is."""
        with self.lock:
            if path not in self.names:
                self.names[path] = secrets.token_urlsafe(9)
                self.clips[self.names[path]] = path
            return self.names[path]

    def named_clips(self):
        return {word: {voice: [self.clip_name(path) for path in paths] for voice, paths in voices.items()}
                for word, voices in audio.voice_clips(self.pack).items()}

    def overview(self):
        results = self.results()
        group, mode = sounds.next_step(self.sets, results, self.today().isoformat())
        scoring = audio.configured()
        return {
            "language": self.pack.name, "code": self.pack.info["code"], "locale": self.pack.info.get("locale", ""),
            "lesson": audio.lesson(self.pack)["title"],
            "sets": [{**sounds.status(g, results), "explain": g["explain"], "kind": g["kind"]} for g in self.sets],
            "next": group["id"] if group else None, "mode": mode,
            "scoring": scoring, "trusted": scoring and audio.trust(self.lang)["trusted"],
        }

    def group(self, set_id):
        return next((g for g in self.sets if g["id"] == set_id), None)

    def quiz(self, set_id, mode):
        group = self.group(set_id)
        if group is None or mode not in ("check", "drill"):
            return None
        clips = self.named_clips()
        if sounds.playable(group, mode, clips) < 0.5:
            return {"missing": True}     # the recordings have not been downloaded
        return {"set": set_id, "mode": mode, "kind": group["kind"], "ask": group["ask"], "title": group["title"],
                "trials": sounds.quiz(group, mode, clips, self.results(), random.SystemRandom())}

    def say(self, set_id):
        group = self.group(set_id)
        if group is None:
            return None
        clips = self.named_clips()
        return [{"word": word, "clip": next((names[0] for names in clips.get(word, {}).values()), None)}
                for word in group.get("say", [])]

    def lesson(self):
        return [{"word": line["text"], "meaning": line["meaning"], "voice": line["voice"],
                 "clip": self.clip_name(line["file"]) if line["file"] else None}
                for line in audio.lesson(self.pack)["lines"]]

    def keep_result(self, data):
        problems = sounds.result_errors(data, self.sets)
        if problems:
            return problems
        entry = {"date": self.today().isoformat(), "set": data["set"], "mode": data["mode"],
                 "trials": data["trials"], "correct": data["correct"], "minutes": round(float(data["minutes"]), 1),
                 "by_choice": data.get("by_choice", {}), "by_pair": data.get("by_pair", {}),
                 "confused": _confused(data.get("confused", {})), "round": data.get("round", "")}
        with store.lock(self.lang):
            # The page sends a round again when no answer came back, and the first try may have been saved.
            if not entry["round"] or all(old.get("round") != entry["round"] for old in self.results()):
                store.add_line(self.file, entry)
        return []

    def keep_time(self, minutes, visit=""):
        """Each visit to the page reports its own running total; only its new whole minutes are added.

        The page may be closed by now, so the minutes stay here until they are saved.
        """
        with self.lock:
            self.visits[visit] = max(self.visits.get(visit, 0), min(120, int(minutes)))
        self.save_time()

    def save_time(self, again=5):
        """Save what was reported. While the tutor holds the files, try again after some seconds. True when all is saved."""
        with self.lock:
            try:
                for visit, whole in self.visits.items():
                    fresh = whole - self.logged.get(visit, 0)
                    if fresh >= 1:
                        session.add_sound_minutes(self.lang, fresh, self.today())
                        self.logged[visit] = whole
            except SystemExit:
                if again and not (self.later and self.later.is_alive() and self.later is not threading.current_thread()):
                    self.later = threading.Timer(again, self.save_time)
                    self.later.daemon = True
                    self.later.start()
                return False
            return True

    def score(self, word, content):
        if word not in self.words and word not in {line["text"] for line in audio.lesson(self.pack)["lines"]}:
            raise audio.AudioError("only the words and sentences shown here can be scored")
        result = audio.score(self.pack, content, word)
        shown, trust = {"heard": result["heard"]}, audio.trust(self.lang)
        if trust["trusted"] or "date" not in trust:      # after a failed test the verdict means nothing
            shown["understood"] = audio.understood(result, word)
        if trust["trusted"]:
            shown["accuracy"] = result["accuracy"]
            shown["unclear"] = [part["word"] for part in result["words"] if part["problem"] in ("unclear", "missing")]
        return shown


def _confused(value):
    """Keep only short text -> count pairs from the page."""
    if not isinstance(value, dict):
        return {}
    return {str(k)[:40]: v for k, v in list(value.items())[:60] if isinstance(v, int) and 0 < v <= 500}


class Handler(BaseHTTPRequestHandler):
    trainer: Trainer = None
    token = ""
    allowed_hosts = frozenset()

    timeout = 5   # seconds without a byte before a connection is given up
    server_version = "practice"
    sys_version = ""

    def log_message(self, *args):
        pass   # nothing about the learner in the console

    def refuse(self, code, message):
        self.reply({"error": message}, code)

    def reply(self, value, code=200):
        self.send(json.dumps(value, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", code)

    def send(self, content, kind, code=200):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(content)

    def allowed(self, needs_token):
        """Another website open in the browser must not be able to read or write anything here."""
        if self.headers.get("Host", "") not in self.allowed_hosts:
            return False
        origin = self.headers.get("Origin")
        if origin and origin.removeprefix("http://") not in self.allowed_hosts:
            return False
        return not needs_token or secrets.compare_digest(self.headers.get("X-Practice", ""), self.token)

    def do_GET(self):
        url = urlsplit(self.path)
        if not self.allowed(needs_token=url.path.startswith("/api/")):
            return self.refuse(403, "not allowed")
        if url.path in FILES:
            name, kind = FILES[url.path]
            content = (PAGE / name).read_text(encoding="utf-8")
            return self.send(content.replace("{{token}}", self.token).encode("utf-8"), kind)
        if url.path.startswith("/clip/"):
            path = self.trainer.clips.get(url.path.removeprefix("/clip/"))
            if path is None or not path.is_file():
                return self.refuse(404, "no such clip")
            return self.send(path.read_bytes(), SOUND_TYPES[path.suffix])
        ask = {key: values[0] for key, values in parse_qs(url.query).items()}
        if url.path == "/api/overview":
            return self.reply(self.trainer.overview())
        if url.path == "/api/quiz":
            made = self.trainer.quiz(ask.get("set"), ask.get("mode"))
        elif url.path == "/api/say":
            made = self.trainer.say(ask.get("set"))
        elif url.path == "/api/lesson":
            made = self.trainer.lesson()
        else:
            made = None
        return self.reply(made) if made is not None else self.refuse(404, "not found")

    def discard(self, length):
        """Read what a refused request sent. If it stays unread, Windows can drop the answer with the connection."""
        if self.headers.get("Expect"):   # the sender waits for our answer before it sends anything
            return
        left = min(int(length), MAX_DISCARD) if length.isdigit() else 0
        deadline = time.monotonic() + self.timeout
        try:
            while left > 0 and time.monotonic() < deadline:
                part = self.rfile.read1(min(left, 65536))
                if not part:
                    return
                left -= len(part)
        except OSError:   # it stopped sending; it still gets its answer
            pass

    def do_POST(self):
        url = urlsplit(self.path)
        length = self.headers.get("Content-Length", "")
        if not self.allowed(needs_token=True):
            self.discard(length)
            return self.refuse(403, "not allowed")
        if not length.isdigit() or int(length) > MAX_BODY:
            self.discard(length)
            return self.refuse(413, "too large")
        body = self.rfile.read(int(length))
        if url.path == "/api/score":
            word = parse_qs(url.query).get("word", [""])[0]
            try:
                return self.reply(self.trainer.score(word, body))
            except audio.AudioError as error:
                return self.refuse(400, str(error))
        try:
            data = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return self.refuse(400, "not JSON")
        if not isinstance(data, dict):
            return self.refuse(400, "not an object")
        try:
            if url.path == "/api/result":
                problems = self.trainer.keep_result(data)
                return self.refuse(400, "; ".join(problems)) if problems else self.reply(self.trainer.overview())
            if url.path == "/api/time":
                minutes, visit = data.get("minutes"), data.get("visit", "")
                if not isinstance(minutes, (int, float)) or not 0 <= minutes <= 600:
                    return self.refuse(400, "minutes must be a number")
                if not isinstance(visit, str) or len(visit) > 40:
                    return self.refuse(400, "visit must be a short text")
                self.trainer.keep_time(minutes, visit)
                return self.reply({"ok": True})
        except SystemExit:   # the tools stop like this when the learner's files are locked
            return self.refuse(503, "The tutor is saving something else.")
        return self.refuse(404, "not found")


class Server(ThreadingHTTPServer):
    # On Windows this setting would let a second trainer share the port, and the open page would lose its server.
    allow_reuse_address = os.name != "nt"


def make_server(lang, port=0, today=None):
    handler = type("PageHandler", (Handler,), {})
    handler.trainer = Trainer(lang, today)
    handler.token = secrets.token_urlsafe(24)
    server = Server(("127.0.0.1", port), handler)
    actual = server.server_address[1]
    handler.allowed_hosts = frozenset({f"127.0.0.1:{actual}", f"localhost:{actual}"})
    return server


def show_results(lang):
    pack = packs.Pack(lang)
    results = store.read_lines(session.files(lang)["sounds"])
    today = store.day().isoformat()
    for group in pack.sounds.get("sets", []):
        now = sounds.status(group, results)
        if now["stage"] == "new":
            continue
        print(f"{group['id']}: {group['title']} - {now['stage']}, first check {now['first_check']:.0%}, "
              f"last check {now['last_check']:.0%}, exit {group['exit']:.0%}, {now['rounds']} training rounds")
        if now["weak_pairs"]:
            print(f"  still mixed up in the last check: {', '.join(now['weak_pairs'])}")
        missed = {}
        for result in sounds.of_set(results, group["id"])[-4:]:
            for pair, count in result.get("confused", {}).items():
                missed[pair] = missed.get(pair, 0) + count
        worst = sorted(missed.items(), key=lambda kv: -kv[1])[:4]
        if worst:
            print("  most confused: " + ", ".join(f"{pair} ({count})" for pair, count in worst))
        if group.get("status") == "predicted" and now["first_check"] is not None:
            verdict = "not a problem for you" if now["first_passed"] else "confirmed by your first check"
            print(f"  prediction for your native language: {verdict}")
    group, mode = sounds.next_step(pack.sounds.get("sets", []), results, today)
    print(f"Next: {group['title']} ({mode})" if group else "Every set is passed or set aside.")


def main(argv=None):
    store.utf8()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lang")
    parser.add_argument("--port", type=int, default=8733)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--lesson", action="store_true", help="open the page at the sentences from today's lesson")
    parser.add_argument("--results", action="store_true")
    args = parser.parse_args(argv)
    lang = store.choose_language(args.lang)
    if args.results:
        return show_results(lang)
    session.load(lang)   # stops with a clear message when the language is not set up
    try:
        server = make_server(lang, args.port)
    except (OSError, socket.error):
        store.fail(f"port {args.port} is in use. The trainer may already be open at http://localhost:{args.port}")
    address = f"http://localhost:{server.server_address[1]}" + ("/#lesson" if args.lesson else "")
    print(f"The sound trainer is at {address}\nClose it with Ctrl+C.", flush=True)
    if not args.no_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        trainer = server.RequestHandlerClass.trainer
        if not trainer.save_time(again=0) and not trainer.save_time(again=0):
            print("Some practice minutes could not be saved.")


if __name__ == "__main__":
    main()
