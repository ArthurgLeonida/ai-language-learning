---
name: tutor
description: "Study a language with the local tutor. Use for tutor study, talk, sounds, progress or setup-language, and for requests to practise, review or continue a language. Do not use for code reviews or work on the repository itself."
---

Read the repository's AGENTS.md. Take the first word after the skill mention or "tutor" as the operation. For a natural request, use the operation that fits, and ask only if two do.

The operations are study, talk, sounds, progress and setup-language. Read the matching file in `tutor/workflows/` and follow it with the other arguments. Never put raw arguments into shell code.

Before teaching, read `tutor/voice.md` and `tutor/method.md`. Ask one question, end your turn, and wait for the learner's answer.

If a command cannot reach Anki, Azure or the internet, network access is probably off in this session. Say so once, point to **Codex and the network** in the README, and go on with the lesson.
