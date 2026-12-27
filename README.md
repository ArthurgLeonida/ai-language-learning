# Language tutor

Learn a language by talking with Claude Code or Codex. The tutor plans short sessions, teaches new things first, asks for them from memory later, and checks what it teaches against a real dictionary. Anki schedules the words. A page on your own computer trains your ear and lets you compare your voice with a native speaker's.

Korean is ready. [Other languages](languages/README.md) need a pack, and the tutor can build one with you.

## Start

You need Python 3.9 or newer, and Claude Code or Codex. For words, add [Anki](https://apps.ankiweb.net/) with the AnkiConnect add-on (Tools > Add-ons > Get Add-ons, code `2055492159`).

1. Open this folder in your assistant.
2. Send `tutor setup-language ko`. It takes about 30 minutes and can stop after any step.
3. From then on, send `tutor study` once a day.

| In chat | Claude Code | Codex | What it does |
|---|---|---|---|
| `tutor study [short\|normal\|long\|full]` | `/study` | `$tutor study` | The daily session. A short day is 15–20 minutes, a full one 90–120 |
| `tutor talk [scene]` | `/talk` | `$tutor talk` | A role-play with a goal, typed or by voice, then a debrief |
| `tutor sounds` | `/sounds` | `$tutor sounds` | The practice page for hearing and saying sounds |
| `tutor progress [month]` | `/progress` | `$tutor progress` | Active days, what holds, coming dates. Once a month, a real check |
| `tutor setup-language <code>` | `/setup-language` | `$tutor setup-language` | A new language |

You can also just say what you want: "Fifteen minutes of Korean, please."

Use one assistant at a time. Both read the same files, so a session you pause in one can go on in the other.

## How it teaches

- **New things are taught, old things are asked for.** Nobody has to guess a new word. What you were taught before you try from memory: then comes a signal, a hint, and only then the answer. You get three corrections at most, each marked *certain*, *likely* or *ask a native speaker*.
- **Beginners start with words.** The first weeks are 30 minutes on a normal day and 15 on a busy one: a few new words, explained before Anki asks for them, one pattern to use them in, and a sheet to fill in by hand. You need no foreign keyboard. This ends when you can do a small task alone, not on a fixed date.
- **After that a session has a fixed shape:** Anki, a short recall, one focus, a small real task, a close. The focus goes to what you practised least.
- **A grammar point counts as learned** when you use it by yourself, a week or more later.
- **Missed days are fine.** After a break the reviews come first and nothing new is added until they are clear.
- **You decide the pace.** The tutor asks every two weeks whether you have more time. It never adds time by itself. You also choose how many new words come each day, and on a day with energy you can ask for more: if today's words are still there and the reviews are done, you get up to five extra.
- **A study day ends at four in the morning,** as in Anki. A lesson after midnight belongs to the evening before.

The reasons, with sources and how strong each one is, are in [tutor/research.md](tutor/research.md).

## Pronunciation

Start in the first week, with your ears. Three tools, each for what it can really do:

1. **Practice page** (`tutor sounds`), ten minutes, two or three times a week. You hear a word and choose what it was. Then you say it, and compare.
2. **Voice chat** with Claude or ChatGPT, once you can say about 20 sentences without help. The tutor writes a brief to paste in. It is good for quick answers. It cannot judge your accent, because the tutor only gets a transcript.
3. **A teacher**, later. One lesson a month finds what no tool finds.

### Voice chat

Set the language of voice input first. In the Claude app on Android: Settings > Voice and dictation > Language. On the web and the desktop: Settings > General > Voice. Paste the transcript back into the tutor's chat for the debrief.

### Scores from Azure (optional)

With a free key the page can also tell you which word was unclear, and cards get audio for their sentences.

1. Create a *Speech* resource in the [Azure portal](https://portal.azure.com) with the pricing tier **Free F0**. Signing up may ask for a card. F0 stops at its limit instead of charging.
2. Copy `.env.example` to `.env`, and fill in the key and the region. Git ignores this file.
3. Run `python tools/audio.py calibrate`. It tests whether Azure can tell a right word from a wrong one. Before that, the page says only "understood" or "not understood". If the test fails, it shows only what Azure heard.

Only the clip you score is sent. Microsoft states that it [does not keep audio](https://learn.microsoft.com/en-us/azure/ai-foundry/responsible-ai/speech-service/speech-to-text/data-privacy-security) from pronunciation assessment, and that [logging is off by default](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/logging-audio-transcription). The page never writes your recordings to disk.

## Anki and the tablet

- Setup creates one deck, one card type and one settings group for it. Your other decks stay as they are.
- New words wait in a queue while Anki is closed. Send them with `python tools/anki.py push`.
- Cards sent before you had an Azure key have no sentence audio. `python tools/anki.py sound` adds it, 100 cards at a time.
- On a phone or tablet, use AnkiDroid with the same AnkiWeb account. Turn on automatic sync there. It is off by default. Syncing uploads your Anki collection to that account. If you review only on this computer, you do not need it. Setup asks you, and the tutor keeps to your answer. Anki itself also syncs when it opens and closes if it is logged in. That is a setting in Anki's preferences.
- The tutor tells you when a handwritten page is worth it, and what to call it: `2026-12-23 은/는`. Any notes app will do. You can send a photo to have your spelling checked.

### Exercise sheets

Three times a week in the first weeks, and later when you ask for one, the tutor makes a one-page PDF. Edge or Chrome prints it in the background. It lies in `learner/<language>/sheets/`.

1. Send the PDF to your tablet, in any way you like, and open it in an app that lets you write on it.
2. Fill it in from memory, now or later the same day.
3. Send it back as a PDF or a photo: attach it in the chat, or save it in the same folder and say so.

The tutor first writes out what it read, so that its misreading never becomes your mistake.

## Codex and the network

Codex blocks internet access for commands by default. On Windows (tested with version 0.180) it still reaches Anki on your own computer, so lessons and cards work. What does not work is downloading recordings and dictionary files, and Azure. To allow the internet for one session:

```
codex --config sandbox_workspace_write.network_access=true
```

This opens the internet for every command in that session. On macOS or Linux, Codex may block Anki too. Cards then wait in the queue until a session can reach it.

## Your data

`learner/` holds your progress and `data/` holds downloads. Git ignores both, so make your own backup of `learner/`. The practice page answers only to this computer. What leaves your computer:

- What you write to your assistant, and the sheets and photos you send it.
- If you sync Anki: your whole collection, to your own private AnkiWeb account. That includes the cards made here, the sentences on them and their recordings.
- If you add an Azure key: the words, sentences and clips that go to Azure.

Without a key, the page reads lesson sentences with the browser's own voice. In Chrome that is often an online voice from Google, which then receives the sentence.

## What the Korean pack holds

About 1,850 core words, which cover almost all of the official beginner list, and grammar lessons for levels 1 and 2. Levels 3 and 4 are outlined: every pattern of the official list has its place, but its lesson is written shortly before you get there. Level 5 has no lessons here yet. The official list this pack uses ends at level 4, but the [national curriculum](https://klp.korean.go.kr/kcenter/attach/download.do?attachSeq=63090#page=59) also has 56 grammar points each for levels 5 and 6, and these can guide the next part. The tutor says when a pack is running low, and [languages/README.md](languages/README.md) says how to write more.

## Development

The tools use Python's standard library only.

```
python -m unittest discover -s tests
python tools/packs.py validate --lang ko
```

## Licence

The code and the documents are under the [MIT licence](LICENSE), with one exception: `languages/ko/core.json`.

Its Korean words, meanings and examples come from the [Korean Learners' Dictionary](https://krdict.korean.go.kr) of the National Institute of Korean Language (한국어기초사전, 국립국어원), [CC BY-SA 2.0 KR](https://creativecommons.org/licenses/by-sa/2.0/kr/). The file is an adapted extract, so it stays under that licence. If you share it or a changed version, name the source and keep the licence.

The dictionary's recordings have their own terms, so they are downloaded to your computer and never shared from here.
