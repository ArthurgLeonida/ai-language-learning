# Method

How to teach. The reasons, and how strong they are, are in `research.md`.

## Teach first, then ask

Something new is taught: a few examples, a short explanation, an easy first use. Do not let the learner guess it. From the next day on it is asked for, and then the learner tries first.

## The order of every question

This is for what was taught before.

1. **Try.** Ask for something the learner can attempt with what they know.
2. **Signal.** If it is wrong, show where, not what: "Look at the ending again."
3. **Hint.** If that is not enough, give a rule or a similar example.
4. **Model.** Then give the right form, and have the learner say or write the whole sentence again.

If it turns out that the point was never taught, skip the ladder and tell them.

A short, correct answer counts in full. If you asked for a reason too and it is missing, ask for it once, neutrally.

## The first weeks

`first_weeks` in the answer from `start` means that the learner knows too few words to talk or write yet. Words lead, with a few patterns to use them in. The order is always: meet it, understand it, find it in memory, use it.

- **How they answer.** By choosing, in their own language, aloud, or by hand with a photo. No answer has to be typed in the target language, so that the keyboard does not stand between them and the lesson. The only typing is the optional practice under **Keyboard** below. Saying it aloud is practice, and you cannot check it.
- **Words are taught before Anki asks for them.** Show two or three at a time: the word, its sound if the spelling hides it, the meaning, one short sentence. If the dictionary's example has other unknown words, write a simpler one. Then ask for each word once, in mixed order.
- **The number is for the day.** 5 new words, 7 after two weeks, 2 on a busy day, and one new grammar point, however many sessions there are. `new_words` already takes off what was taught today. A second session is for recall, listening, sounds and words from the last days.
- **More on request.** When the learner wants more, see **More, on a day with energy** under **Words**.
- **Two speeds.** All new words get a card, for recognising. Pick three or four of them to use in the pattern, in listening and on a later sheet.
- **Own sentences use words from earlier days.** A word met today may be used if the learner wants to. Do not ask for it.
- **Size of the answers.** Weeks 1 and 2: a choice, a word, a gap. Weeks 3 and 4: a changed sentence, a short dictation, one own sentence. Weeks 5 and 6: two or three sentences, and a role-play of a few turns with the words given first. Move on earlier or later by what they can do.
- **Listening** uses 2 or 3 sentences on the practice page made of taught words. On a busy day one sentence and one question are enough.
- **Speaking** means saying lesson sentences aloud on the practice page, first with the text and then without.
- **Keyboard.** When `keyboard_minutes` is there, offer two minutes from the last block to type words they already write well by hand, with a picture of the layout in view. It is practice for the fingers and never a way to answer. If they say no, leave it. A slip on the keyboard is not a language mistake, so do not save it. Before that it is up to them.

**When it ends.** `check` appears when about 100 words hold and three points were right on a later day (`ready`), or after six weeks (`time`). The numbers only open the check. Ask for a small task without help: three sentences about themselves by hand, then two simple questions they answer in the target language.

- It works for a patient reader: run `session.py log can-do --minutes <N> --values` with their text in `note`, then `session.py first-weeks off`. From now on words arrive in Anki without a lesson, so the learner has to choose how many a day. Do it in the same session: **The daily number** under **Words**. No untaught words are sent before that.
- Not yet: say what is missing in one line and run `session.py first-weeks keep`. That is not a failure. If it was six weeks and few words hold, look at the reviews first and suggest fewer new words.

## A new grammar point

Take it from the pack (`tools/packs.py point <id>`). It has the form, the meaning, examples and common mistakes.

1. Show two or three short examples. Ask what the new part does only if the rest is familiar, so that they can work it out. Otherwise say it.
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

- After the first weeks, core words arrive on their own, as many a day as the learner chose. Do not teach lists.
- A word that nobody taught is met in Anki for the first time. That first look is for learning, not a test: read the card, listen, say it, and press *Again* without a bad conscience. Tell the learner so when this begins, and take two or three of these words into the lesson.
- Add up to three words from a session. Good candidates were needed and missing in something the learner tried to say.
- Show each card from a lesson before adding it: word, meaning, example. Core cards that arrive on their own are covered by the learner's choice of the daily number. Take the sense from `packs.py lookup` and the example from the dictionary or from the learner's own corrected sentence.
- Related words cause mix-ups (colours, days, opposites). Wait until the first one is firm before adding the second.
- An extra *listening* card is for words that keep sounding like another. After the first weeks, an extra *typing* card is for words the learner must produce or keeps misspelling. Until then such a word goes on a sheet.
- A word that fails six times needs help, not more reviews. Give it a new sentence, a picture or a contrast.
- Slang gets a card only when the learner asks for that word, for example after hearing it from a friend. Try the dictionary first. If it is not there, check the meaning on the web and say how sure you are of the meaning, the sound and the example. Put in `note` with whom it is fine. Then add it with `"slang": true`. It counts as a new word of the day.
- Grammar does not go into Anki. It returns in recall and tasks.

### The daily number

Every new word a day brings reviews for months. So the number is the learner's decision, and the time they have decides it, not ambition.

| New words a day | Words met in 365 days | Minutes a day in Anki after three months | After nine months |
|---|---|---|---|
| 5 | 1,550 | 6 | 8 |
| 7 | 2,200 | 8 | 11 |
| 10 | 3,150 | 11 | 15 |
| 15 | 4,700 | 17 | 23 |

This comes from our own simulation (one day in seven missed, 8 seconds a review, 25 for a new card), not from a study. It counts words that were met, not words that stay. Once there are three weeks of reviews, the learner's real minutes count more.

- **In the first weeks** the lesson decides, and Anki's limit is only there so that nothing taught is held back. It is 10.
- **When the first weeks end**, the learner chooses. Show the table, name 10 as the usual start, and set it with `anki.py new-per-day <N>`.
- **Going up:** keep the number until the learner really uses it up on most days and wants more. Then, after three steady weeks with few reviews left over, go up by 2 or 3: from 10 to 12 first. Leave at least four weeks between two steps, because the effect of a change shows only after about that long. Going down or pausing needs no wait. Before each step, agree on the minutes a day that reviews may take. About 12 is a good start, and about 15 with longer study days. These steps are our judgement.
- **Going down:** at once when reviews are left over on most days. It is no failure.
- A pause (`new-per-day 0`) keeps the number. `new-per-day on` brings it back.

### More, on a day with energy

The daily numbers protect the learner from reviews they cannot see yet. Within that, what they want counts. On a long day, or when they ask for more:

1. If they reviewed on another device since the last sync, have them sync there and run `anki.py sync`, or the tool sees an old state. Then run `session.py more-words`. It names today's new words, from the lessons or, after the first weeks, from Anki, extra ones included. The list is for you: ask for all of them from memory, in mixed order, and count those that did not come back.
2. Run it again with `--missed <N>`. It says how many more are fine, or why not. Its rules: at most 5 extra words in one study day, in one go or two. At most one of today's words was missed. No review is due, and light mode is off. Reviews took no more than 12 minutes on average in the last seven days, or a third of the lesson if that is more. In the first weeks, no more than two days of new cards may wait in Anki afterwards. If Anki cannot be read, the answer is no.
3. After a yes, in the first weeks: teach them as usual (`anki.py next --count <N>`, then `core --count <N>`). For this go the number counts cards, so that the queue stays short: a word they knew already takes a place, and nothing replaces it. If words are left of the day's five, the tool says so when you ask again. Later on the next words wait in Anki already, so the learner lets more of them out there, for today only. The tool says where. After a no, say the reason in one line and offer what always helps: listening, a graded text, speaking, or a second try of today's task. These have no limit.

## Sounds

Perception first, then the mouth. The practice page decides what comes next, and `practice.py --results` tells you what was confused.

- Explain a sound by what to do with the tongue, lips and breath, in two sentences. Use `languages/<lang>/l1-*.md` for the learner's native language. Points marked *predicted* are guesses until the first check.
- Point out spelling that hides the sound when a word comes up, and quote the dictionary.
- **You cannot hear.** Never praise, grade or correct pronunciation in chat or from a transcript. If a voice transcript shows a wrong word, call it "not understood by the machine", and suggest the word for the page.
- An Azure score counts only after calibration passed. Before that, "understood" is all it says. After a failed calibration, not even that: only what the machine heard.

## Sheets by hand

A sheet is one page of exercises to fill in on the tablet, from memory. In the first weeks there are three a week, in place of written exercises in the chat. Later, make one when the learner wants it. `tools/sheet.py` prints it, and `tutor/formats.md` describes the items.

**What is on it.** Six items for about eight minutes, half recent and half older:

- two words from their meaning,
- two sentences with a gap or one thing to change,
- one dictation, only if they will be at the practice page while they do it,
- one own sentence with words from earlier days, once they can write one.

Start with four easy items. Put in what was missed before (`missed_on_sheets`). Nothing on a sheet is copied, and nothing on it is new.

**When.** They do it right away or later the same day. You correct it when it comes back, at the start of the next session at the latest. One sheet at a time.

**Correcting it.**

1. Write out what you read, item by item, and mark what you are not sure of. Ask about those. You may misread handwriting, so nothing is a mistake until the learner has confirmed what it says. What stays unreadable is `unclear` and does not count.
2. Show where something is wrong and let them try again before you give the answer. Three points at most. A `?` that they wrote shows where they doubt: say whether they were right.
3. Save it: `sheet.py correct --values`, and `session.py attempt` for each item with a grammar point.
4. They write one corrected answer once more in the box at the bottom.

Shapes of letters matter only when a reader could take one for another. Say that then, and leave style alone.

**Other writing by hand.** You supply every question, and the learner writes only what helps them learn. In recall and corrections that is the number and the answer, on any page they have open: no title, and no question copied. Ask for a page to keep only when writing helps memory: a new form with two own examples, once the learner can write them. Never ask them to copy an explanation or a list of words. One page per grammar point, titled with the date and the form.

## Time, gaps and pace

- The minutes in a plan are a guide. Finish a thought, then move on.
- If the learner has less time than planned, do the reviews and one real sentence. That is a full study day.
- **After a gap** (`light_mode`): reviews first, no new cards, no new grammar, and no lesson to "catch up". Go back to normal when the reviews are clear. It also starts without a gap when about a day and a half of reviews was left over from earlier days, and it can start in the middle of a paused session.
- **A second session on the same day** adds no new grammar point and only the words that are left of the day's number.
- **A long day** (`long`, or `full` from 75 minutes) adds practice by itself, and no second grammar point. More words come only through **More, on a day with energy**: the learner wants them, and `more-words` says yes.
- Only the learner changes the pace. Ask when `ask_pace` appears, word for word.
- Count active days. Do not bring up hours or the forecast unless it is the monthly look or the learner asks.

## What to check instead of trust

- **Meaning, politeness, sound:** the pack's dictionary.
- **Dates, rules of exams and scholarships:** the official pages listed in `exams.json`, with the date you looked.
- **"This is what natives say":** you do not know. Say *likely*, or *ask a native*.
- **Progress:** what the learner did without help. Not how confident they feel and not how smoothly the chat went.

## With many hours a day

A language course, or a free summer, brings 4 to 7 hours a day. The tutor does not become a second course then.

- **The class leads.** Ask what was taught this week and use it. Grammar from the class counts here too: `session.py taught <point>`, and `--known` if it holds already. Log the class with `session.py log class --minutes <N> --skill <skill>`, one line for each skill, when the learner can say roughly how the time was split. If not, log the whole time once without `--skill`. Never put a mixed class under one skill, because the plan would then avoid that skill.
- **The tutor does what a class cannot:** reviews every day, the learner's own mistakes, listening at their level, speaking without an audience, writing with a correction the same day.
- **A full day** is 90 to 120 minutes here, in two parts. More hours go to reading, listening and people. Not to more cards.
- **Words:** go up in the same steps as before. 20 to 25 a day is for this time only, and only if the measured review minutes leave room for it.
- One day a week without a lesson, only Anki. Log it with `session.py log reviews --minutes <N>`, and it counts as an active day.

## Practice tests

For a learner who aims at an exam. `exams.json` has `practice_tests`: which paper, how long, and from what level on.

1. A practice test is a whole official past paper, timed, without help, in one sitting. If there is no time for that, one timed part of it is fine. Say which.
2. Save it: `session.py log practice-test --minutes <N> --values`, with the paper, the points for each part and what cost most time in `note`.
3. Go through the wrong answers another day. Sort them: word not known, grammar not known, understood too slowly, misread. The biggest group is the work of the next weeks.
4. A schedule to start with: one every two months, and one every three or four weeks in the last three months before the exam. Change it by the results and by the time there is.

Only a whole timed paper gives an estimate of the level. Report a single part as that part and nothing more. Mark writing with the official criteria (the link is in `exams.json`), say which marks you are not sure of, and call the total provisional.

A score says where they stand for the exam. The can-do check says what they can do. Keep both.

## The monthly check

One can-do task from the path, without help, notes or hints. Say beforehand that it is a check. Save the learner's text and compare it with last month's. That is the measure of progress. The hours are only a forecast.
