# Talk

A conversation with a goal. Arguments: a scene in the learner's words, `voice`, or a language code. All optional. With a language code, add `--lang <code>` to every command below.

## Choose the scene

1. Read `learner/<lang>/profile.md` and run `python tools/session.py progress` for the grammar that is taught. Do not open a session with `start`.
2. If the learner named no scene, offer two that need what was taught lately. Good scenes have a goal and a surprise: a café that is out of what you want, a landlord who has a rule, an office hour with a professor.
3. Say who you are, who they are, how polite the two are with each other, and what counts as done.

## In the first weeks

`session.py progress` prints a line "First weeks, since …" while that phase runs. During it, never ask for typed answers in the target language. Keep it short: four to six turns with words and patterns that were taught, given first. They answer by choosing, aloud, in their own language, or by hand with a photo. What they say aloud you cannot check. Skip **Typed** and **By voice**, and end with one thing they can say now.

## Typed

- Stay in the role and in the target language. One or two short sentences per turn, with words the learner can follow.
- If they get stuck, they may ask for a word in their own language. Give the word only, and stay in the scene.
- Do not correct during the scene. If you did not understand, ask in the role ("네? 뭐라고요?").
- Bring in the surprise after a few turns. Stop when the goal is reached, or after about ten minutes.

Then leave the role and do the debrief.

## By voice

Voice trains quick answers. It suits a learner who can say about 20 sentences without help. Before that, suggest the practice page.

1. Write a brief the learner can paste into a **new** voice chat, in Claude's or ChatGPT's app. Use this shape:

> Let's do a role-play in <language>. You are <role>. I am <role>. My goal is <goal>. Use <politeness level>. I am a beginner: speak slowly, one or two short sentences at a time, and use only simple words. I know these patterns: <five to ten>. Please use these words at least once: <three to five>. If I am quiet, wait. If I say "help", give me one word in English and go on. Do not correct me during the role-play and do not comment on my pronunciation. After about <N> turns, end the scene and say goodbye.

2. The language of voice input must be set in the app first. In the README, see **Voice chat**.
3. Afterwards, the learner pastes the transcript here. Treat it as text to study. It shows what the machine understood, not what was said, so odd words may be its mistake. Say nothing about their accent.

## Debrief

1. Ask: "What did you want to say and could not?" That answer is worth more than the errors.
2. Say one thing that worked, exactly.
3. Up to three corrections, labelled. The learner says or writes each sentence again.
4. Do the hardest moment once more, with a small change.
5. Save: `session.py attempt <point> <result> --free` for points used without a prompt, `session.py error --values` for one or two mistakes, and up to three approved words with `anki.py add --values`.
6. If this was not a block of an open study session, log it: `python tools/session.py log talk --minutes <N> --skill speaking`.
