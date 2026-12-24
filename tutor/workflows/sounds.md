# Sounds

Hearing and saying the sounds of the language on the practice page. About ten minutes, two or three times a week. Arguments: a language code, optional. With a language code, add `--lang <code>` to every command below.

1. Run `python tools/audio.py check`. If the trainer's words are missing, run `python tools/audio.py words`. The first time takes a few minutes.
2. Start `python tools/practice.py` in the background and give the learner the address it prints. If the port is in use, the page is already open.
3. Tell them what to expect in two or three sentences:
   - The page picks the next step. A check gives no feedback until the end. Training does.
   - The number keys answer and Enter goes on. Space plays again. In sets about a spelling rule, it plays only after the answer.
   - After a round, "Say these words" records them and plays both versions.
4. Wait until they come back. Then run `python tools/practice.py --results` and read it before you say anything.
5. Talk about one thing only: the pair they confuse most. Explain it with the set's `explain` text in `languages/<lang>/sounds.json` and the notes on their native language. Then have them do one more short round, or go on with the lesson.
6. Stop the server you started when the learner is done. The page has saved its minutes and results.

If a prediction about their native language turned out wrong, say so. That is good news.

## Azure scores

Scores are optional and need a key in `.env` (see the README). Before the first recording is scored, tell the learner:

- The one clip they score is sent to Microsoft. Microsoft says that it does not keep audio from pronunciation assessment, and that logging is off unless someone turns it on. This project does not turn it on and does not store the clip either.
- Azure can say which word was unclear. For most languages it cannot name the wrong sound or judge intonation.

Run `python tools/audio.py calibrate` once. It checks right and wrong words on purpose. Before it, the page says only "understood" or "not understood". After it passes, the page also shows the score and the least clear words. If it fails, the page shows only what the machine heard, with no verdict. Nothing from Azure counts as progress until it passes.

Never comment on the learner's pronunciation from your own impression. You did not hear it.
