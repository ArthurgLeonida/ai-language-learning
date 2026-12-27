# Set up a language

Argument: a language code such as `ko`. This runs once per language, and takes about 30 minutes. It can stop after any step.

## 1. The pack

Run `python tools/packs.py validate --lang <code>`.

- **The pack exists:** run `python tools/packs.py fetch --lang <code>`. It downloads the dictionary and can take a few minutes.
- **There is no pack:** read `languages/README.md` and build one with the learner, starting from their goal. Tell them first that this is a project of its own, with checked sources, and takes a few hours. A small honest pack (`pack.json`, 15 grammar points, one sound set) is enough to start.

## 2. The learner

Read `learner/<code>/profile.md` if it exists, and ask only what it does not answer. One question at a time:

1. What do you want to do with the language, and by when?
2. What can you do already? Can you read the script?
3. How much time is there on a normal day, and on a busy one? What competes with it?
4. Which language should I explain in? Which languages do you speak well?
5. Which devices do you use for notes and for Anki? Can you write by hand on one, and how will a PDF get from this computer to it and back (a cloud folder, a cable, a message to yourself)?

Write `learner/<code>/profile.md`: goal, background, explanation language, devices, and interests that make good examples. Only what helps teaching.

## 3. Placement

Ten minutes, only for someone who is not a complete beginner. Look at four things on their own, because they can be far apart. Take words from the start of the pack's list (`python tools/anki.py next --count 20 --lang <code>` shows it and saves nothing).

1. **Reading the script:** three short words, read aloud to themselves. Do they know what these mean?
2. **Understanding:** the meaning of ten common words and two short sentences.
3. **Finding words in memory:** five words from their meaning, then two sentences about themselves.
4. **Writing by hand:** the same answers on the tablet or on paper, sent as a photo.

They may answer in their own language or by hand. Slow typing in the new script says nothing about their level, so leave it out. Go up until two answers in a row fail, and stop there without comment.

Knowing the script, or a few phrases, is not a level. Start at the first point they do not use correctly. Someone who knows fewer than about 100 words, or cannot write two sentences about themselves yet, starts with **the first weeks**: 30 minutes on a normal day and 15 on a busy one, words before anything else, and exercise sheets to fill in by hand. Say so, and why.

## 4. The plan

1. Look at `languages/<code>/exams.json`. Check anything important for the goal on the official pages.
2. Work out honest targets: a floor, a working target and a stretch. Say what the stretch would need in hours.
3. After two weeks the tutor asks if there is time for longer normal days. Unless the profile already has the learner's own words for that question, read them the usual one ("Do you have room to try 45–60 minutes on normal days?") and ask if they want other words. Write their choice in the profile.
4. Write `input.json` with `goal`, `targets`, `periods` and `pace_question`, word for word, and `"first_weeks": true` for a beginner. The format is in `tutor/formats.md`. Show the plan and ask if it is right.
5. Run `python tools/session.py init --lang <code> --values`.
6. For each grammar point they already use correctly, run `python tools/session.py taught <point> --known`.

## 5. Anki

Tell the learner exactly what will happen, then ask for a yes: a new deck named in `pack.json`, a card type called *Language Tutor v1*, and a settings group used by this deck only. Other decks stay as they are. Ask about syncing separately, because only a phone or tablet needs it: it uploads their whole Anki collection, with these cards, their sentences and the recordings, to their own AnkiWeb account. Save the answer with `python tools/anki.py sync --allow yes` or `--allow no`. From then on `sync` keeps to it in every session and with every assistant. If Anki is logged in to AnkiWeb, it usually also syncs by itself when it opens and closes. Only the learner can change that, in Anki's preferences.

1. Anki must be open with the AnkiConnect add-on (code 2055492159): `python tools/anki.py check`.
2. After the yes: `python tools/anki.py setup`.
   **If it says that cards sent earlier are not in Anki any more**, this is a repair and not a first setup. The learner's number of new words stays as it was. Ask whether the learner deleted them on purpose. If not, run `python tools/anki.py requeue`, then `push` until no more cards go out, then `sync`. Either way this step ends here: points 3 and 4 would add new cards on top.
3. **One test card first.** `python tools/anki.py next --count 1` shows the word. A beginner learns it now: say it, its meaning, its sentence, and ask for it once. Then run `python tools/anki.py core --count 1`, then `push`, then `sync`. Anki on the PC must be logged in to AnkiWeb for that. The learner syncs the phone or tablet by hand, then checks the card on both: script, sound, layout. Fix the format now. Changing a card type later forces a full one-way sync.
4. **In the first weeks, stop here.** Each word is taught in a session before its card is made, so more cards now would only be unknown words in the reviews. Otherwise, when it looks right: ask how many new words a day they want (**The daily number** in `tutor/method.md`) and run `new-per-day <N>`. Then `core --count 99`, `push`, `sync`. The recordings take a minute or two to download. With an Azure key the sentences need about six minutes more, so run `push` in the background and go on with step 6.
5. On AnkiDroid, automatic sync is off by default. It is under Settings > Sync.
6. **FSRS** is Anki's newer scheduler and is recommended, but it switches on for the whole collection. Explain that, and let them decide. Only they can turn it on, in the deck options. Never do it for them.

## 6. Sounds

Follow `tutor/workflows/sounds.md` for the first check. It takes about four minutes per set. Do the first two sets now and the others over the next days. Azure is optional and can wait.

## 7. The first real sentences

End with ten minutes that feel like the language: greet, say who you are, ask one thing back. A beginner hears and sees each sentence first, then says it with their own name. Then suggest a fixed moment in the day for `tutor study`, tied to something they do anyway.
