"""Privacy, and that both assistants reach the same instructions. No model or network is used."""

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from tests import REPO, fresh_root, process, write_input

WORKFLOWS = ("study", "talk", "sounds", "progress", "setup-language")
PUBLIC = {"learner/README.md", "data/README.md"}


def read(path):
    return (REPO / path).read_text(encoding="utf-8")


def git(*args, paths=()):
    done = subprocess.run(["git", *args], cwd=REPO, capture_output=True, input=b"".join(p.encode() + b"\0" for p in paths))
    return {path.decode("utf-8") for path in done.stdout.split(b"\0") if path}


@unittest.skipUnless((REPO / ".git").exists() and shutil.which("git"), "needs a Git checkout")
class PrivacyTests(unittest.TestCase):
    def test_study_data_keys_and_downloads_are_ignored(self):
        private = {"learner/ko/profile.md", "learner/ko/state.json", "learner/ko/input.json", "learner/ko/sounds.jsonl",
                   "learner/ko/sheets.json", "learner/ko/sheets/2026-12-26.pdf", "learner/ko/sheets/photo.jpg",
                   "data/ko/krdict.sqlite", "data/ko/audio/speech/a.mp3", "data/azure-use.json", ".env", ".env.local",
                   "recording.wav", "export.apkg", ".claude/settings.local.json", ".codex/config.toml", "key.pem"}
        public = PUBLIC | {".env.example", ".claude/settings.json", ".claude/skills/study/SKILL.md",
                           ".agents/skills/tutor/SKILL.md", "languages/ko/core.json", "languages/ko/clips.json", "practice/app.js"}
        self.assertEqual(git("check-ignore", "--no-index", "-z", "--stdin", paths=private | public), private)

    def test_nothing_private_is_tracked(self):
        tracked = {path for path in git("ls-files", "-z") if path.startswith(("learner/", "data/"))}
        self.assertLessEqual(tracked, PUBLIC)
        self.assertEqual(git("ls-files", "-ci", "--exclude-standard", "-z"), set())

    def test_the_example_settings_hold_no_key(self):
        for line in read(".env.example").splitlines():
            if line.startswith("AZURE_SPEECH_KEY"):
                self.assertEqual(line.split("=", 1)[1].strip(), "")


class AssistantTests(unittest.TestCase):
    def test_every_command_leads_to_the_same_file(self):
        shared, codex = read("AGENTS.md"), read(".agents/skills/tutor/SKILL.md")
        self.assertTrue(read("CLAUDE.md").startswith("@AGENTS.md"))
        self.assertLess(len(shared.encode()), 32 * 1024)   # Codex stops reading there
        for name in WORKFLOWS:
            path = f"tutor/workflows/{name}.md"
            wrapper = read(f".claude/skills/{name}/SKILL.md")
            self.assertIn(f"`{name}`", shared)
            self.assertIn(name, codex)
            self.assertIn(path, wrapper)
            self.assertIn(f"\nname: {name}\n", wrapper)
            self.assertNotIn("$ARGUMENTS", read(path))
            self.assertIn(f"tutor {name}", read("README.md"))
        self.assertIn("tutor/workflows/", codex)
        self.assertEqual({p.stem for p in (REPO / "tutor/workflows").glob("*.md")}, set(WORKFLOWS))

    def test_skill_headers_can_be_read_as_yaml(self):
        for path in [*(REPO / ".claude/skills").glob("*/SKILL.md"), REPO / ".agents/skills/tutor/SKILL.md"]:
            header = path.read_text(encoding="utf-8").split("---\n")[1]
            for line in header.splitlines():
                key, _, value = line.partition(": ")
                self.assertRegex(key, r"^[a-z-]+$")
                if not re.fullmatch(r"[\w -]+", value):
                    self.assertIsInstance(json.loads(value), str, f"{path.parent.name}: {key} needs quotes")

    def test_both_assistants_get_the_core_teaching_rules(self):
        self.assertEqual(json.loads(read(".claude/settings.json"))["outputStyle"], "tutor")
        for text in (read("AGENTS.md"), read(".claude/output-styles/tutor.md")):
            for rule in ("One idea per message", "one question or task", "wait for the learner's answer",
                         "tries first", "at most three points", "certain, likely, or ask a native speaker",
                         "Never judge the learner's accent", "tools/packs.py"):
                self.assertIn(rule, text)

    def test_every_command_in_the_instructions_exists(self):
        import contextlib
        import importlib
        import io
        text = "\n".join(p.read_text(encoding="utf-8") for p in
                         [REPO / "README.md", REPO / "AGENTS.md", *(REPO / "tutor").rglob("*.md"),
                          *REPO.glob("*/README.md")])
        named = set(re.findall(r"\b(session|anki|audio|packs|sheet)\.py ([a-z][a-z-]+)", text))
        self.assertGreater(len(named), 20)
        helps = {}
        for tool, command in named:
            if tool not in helps:
                out = io.StringIO()
                with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
                    importlib.import_module(f"tools.{tool}").main(["--help"])
                helps[tool] = re.search(r"\{([a-z,-]+)\}", out.getvalue()).group(1).split(",")
            self.assertIn(command, helps[tool], f"{tool}.py has no {command}")

    def test_links_between_files_work(self):
        for path in [REPO / "README.md", *(REPO / "tutor").rglob("*.md"), *(REPO / "languages").rglob("*.md")]:
            for target in re.findall(r"\]\((?!https?://|#)([^)#]+)", path.read_text(encoding="utf-8")):
                self.assertTrue((path.parent / target).exists(), f"{path.name}: {target}")

    def test_a_session_started_by_one_process_goes_on_in_another(self):
        root = fresh_root(self)
        write_input(root, {"goal": "Falar com a família"})
        process(root, "session", "init", "--lang", "xx", "--values")
        process(root, "session", "start", "--length", "short")
        write_input(root, {"next": "Pergunte: ¿dónde está la niñá?", "note": "ção"})
        process(root, "session", "save", "--values")
        resumed = json.loads(process(root, "session", "start"))
        self.assertTrue(resumed["resumed"])
        self.assertEqual(resumed["continue_from"], "Pergunte: ¿dónde está la niñá?")


if __name__ == "__main__":
    unittest.main()
