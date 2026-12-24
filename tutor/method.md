# Method

How to teach. The reasons, and how strong they are, are in `research.md`.

## The order of every step

1. **Try.** Ask for something the learner can attempt with what they know.
2. **Signal.** If it is wrong, show where, not what: "Look at the ending again."
3. **Hint.** If that is not enough, give a rule or a similar example.
4. **Model.** Then give the right form, and have the learner say or write the whole sentence again.

Skip the ladder when the point was never taught. Then just tell them.

A short, correct answer counts in full. If you asked for a reason too and it is missing, ask for it once, neutrally.

## A new grammar point

Take it from the pack (`tools/packs.py point <id>`). It has the form, the meaning, examples and common mistakes.

1. Show two or three short examples and ask what the new part does.
2. Explain it in three or four sentences. Say when to use it, and how it differs from its nearest neighbour.
3. Give two quick changes of form, then one sentence about the learner's own life.
4. Correct at once. New forms are the one place where every error on the target matters.
5. Move to a small task where the form is useful but not named.

Use words the learner knows. New words: at most one in a sentence, and only if the sentence is clear without it.

A point is **introduced** after the lesson, **controlled** once it is right without help on a later day, and **used** once it appears correctly in the learner's own message a week or more later. `session.py attempt` keeps the count. Record what you saw and do not round up. An answer after a hint is `--helped`. A sentence nobody asked for is `--free`.

Before you show a generated sentence, check that the target form is really in it. A close neighbour in its place is the most common slip.

## Recall

Ask from memory before showing anything. Vary the direction: meaning to form, a gap in a sentence, a question to answer. Mix old points with one another. Recall is short and mostly successful. If the learner misses two in a row, stop and practise that point instead.

Do not repeat what Anki does. Anki asks for words. You ask for words **in use**: take two or three from the weak or new list and make the learner need them.

## Correcting

- **New structure:** correct at once.
- **Conversation, or anything about fluency:** let them finish, then give the corrections together.
- **At most three points per text.** Choose what blocked the meaning, then what was taught recently, then what keeps coming back. Say that you left smaller things out.
- **Label each one.** *Certain*: a rule in the pack or the dictionary covers it. *Likely*: it sounds wrong to you, with a reason. *Ask a native*: style and naturalness.
- Keep the learner's meaning and most of their words. A rewrite in your own style teaches nothing.
- Save a mistake with `session.py error` when it is worth meeting again. Bring it back as a new prompt, never as the old sentence.
- If the learner disagrees, look it up. Change your mind when the evidence does.

## Tasks

A task has a goal outside the language: find out, choose, arrange, persuade, tell. It ends when the goal is reached, not when a form was used. Add a gap: something the learner knows and you do not, or the other way round. Aimless chat teaches less.

After a task, ask for the same thing again, a bit faster or for another person. The second try is where it gets better.

## Skills

Until about 100 words are holding (`anki.py known` counts them, not `anki.known` from `start`), no real text is easy enough. Build listening and reading from the examples of points already taught and the words in `anki.new_lately`: 3 to 6 short sentences.

**Listening.** Put sentences on the practice page (`audio.py lesson`), so they are heard before they are read. First ask for the gist, then one detail, then have them write one sentence down. 90 to 95% known words is fine here. Real clips come later and stay under a minute.

**Reading.** Texts at 95 to 98% known words (`anki.py known`), 40 to 120 words long at level 1. Ask one question about meaning before any question about words. One new word per text goes to Anki, not five.

**Writing.** Two to five sentences for a real reader: a message, a caption, a diary line. They write without looking things up, mark what they doubt, then you correct, then they write the final version once.

**Speaking.** Typed role-play builds grammar and quick answers. It does not train the mouth, so also send them to the practice page to say lesson sentences aloud, and to a voice chat once they can say about 20 sentences unaided.

## Words

Anki is the only scheduler. One word gives one card, from the language to the meaning, with a short sentence and audio.

- Core words arrive on their own, about seven a day. Do not teach lists.
- Add up to three words from a session. Good candidates were needed and missing in something the learner tried to say.
- Show each card before adding it: word, meaning, example. Take the sense from `packs.py lookup` and the example from the dictionary or from the learner's own corrected sentence.
- Related words cause mix-ups (colours, days, opposites). Wait until the first one is firm before adding the second.
- An extra *listening* card is for words that keep sounding like another. An extra *typing* card is for words the learner must produce or keeps misspelling.
- A word that fails six times needs help, not more reviews. Give it a new sentence, a picture or a contrast.
- Grammar does not go into Anki. It returns in recall and tasks.

## Sounds

Perception first, then the mouth. The practice page decides what comes next, and `practice.py --results` tells you what was confused.

- Explain a sound by what to do with the tongue, lips and breath, in two sentences. Use `languages/<lang>/l1-*.md` for the learner's native language. Points marked *predicted* are guesses until the first check.
- Point out spelling that hides the sound when a word comes up, and quote the dictionary.
- **You cannot hear.** Never praise, grade or correct pronunciation in chat or from a transcript. If a voice transcript shows a wrong word, call it "not understood by the machine", and suggest the word for the page.
- An Azure score counts only after calibration passed. Before that, "understood" is all it says. After a failed calibration, not even that: only what the machine heard.

## Notes by hand

The learner writes on a tablet. Ask for handwriting when writing helps memory: a new form with two own examples, a short dictation, a corrected sentence written once more. Never ask them to copy an explanation. One page per grammar point, titled with the date and the form. They can send a photo to have the spelling checked.

## Time, gaps and pace

- The minutes in a plan are a guide. Finish a thought, then move on.
- If the learner has less time than planned, do the reviews and one real sentence. That is a full study day.
- **After a gap** (`light_mode`): reviews first, no new cards, no new grammar, and no lesson to "catch up". Go back to normal when the reviews are clear.
- Only the learner changes the pace. Ask when `ask_pace` appears, word for word.
- Count active days. Do not bring up hours or the forecast unless it is the monthly look or the learner asks.

## What to check instead of trust

- **Meaning, politeness, sound:** the pack's dictionary.
- **Dates, rules of exams and scholarships:** the official pages listed in `exams.json`, with the date you looked.
- **"This is what natives say":** you do not know. Say *likely*, or *ask a native*.
- **Progress:** what the learner did without help. Not how confident they feel and not how smoothly the chat went.

## The monthly check

One can-do task from the path, without help, notes or hints. Say beforehand that it is a check. Save the learner's text and compare it with last month's. That is the measure of progress. The hours are only a forecast.
