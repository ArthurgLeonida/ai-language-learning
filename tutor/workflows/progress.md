# Progress

Arguments: `month` for the longer look, or a language code. With a language code, add `--lang <code>` to every command below.

1. Run `python tools/session.py progress`.
2. Tell the learner, in this order and in a few lines: active days, what they can do now that they could not before, and the next step. Name one weak spot only if there is something to do about it today.
3. Suggest one thing to do now: `tutor study`, `tutor sounds` or `tutor talk`.

Class hours count when they are logged (`session.py log class`). If the learner has a course and none are there, ask.

In the first weeks, name the words that hold and the patterns that were right later. They say more than anything else at this stage.

Do not show hours or the forecast here. Do not compare with other learners.

## The monthly look

In the first weeks there is no can-do task. Their own check is in **The first weeks** in `tutor/method.md`. The steps below start after them.

When the learner asks for `month`, or `can_do_check_due` came up in a session:

1. Run `python tools/session.py progress --month`.
2. Offer the can-do task it names. Rules: no help, no notes, no dictionary, one try. For speaking, they may record it on their phone and type what they said.
3. Judge it by one question: did it do its job for a patient reader? Then name two strengths and the one thing to work on this month.
4. Save it: put the learner's text in `note` in `input.json` and run `python tools/session.py log can-do --minutes <N> --values`. Compare it with the text from last month in `learner/<lang>/sessions.jsonl`.
5. For an exam learner: the last practice tests are listed, or the advice from the pack when there is none yet. Follow **Practice tests** in `tutor/method.md`. If a line says that the pack is running low, tell the learner and offer to write more in a session of its own.
6. Now the forecast. Say that it is built from planned time, and that the can-do task is the measurement. If the plan has changed, write `periods` or `targets` to `input.json` and run `python tools/session.py plan --values`. A list replaces the whole saved list, so read the present one in `learner/<lang>/state.json` and write every entry that still applies. Say what the change does to the targets. No pressure and no pep talk.

## Check the dates

About every two weeks, when `check_dates_online` is true, or when the learner asks:

1. Run `python tools/session.py dates` to see the saved dates and the official sources.
2. Open the official pages. Look for changes, for new dates, and for anything still marked *expected*. News sites and blogs can point to a date, but only an official page changes it.
3. Write the changes to `input.json` and run `python tools/session.py dates --checked --values`. A date that moves needs its new `end` too, or `null` if it has none. With no changes, use an empty list. If the pages cannot be opened, do not mark them as checked. Say so.
4. Tell the learner only what changed or needs action, with its source and date. If a busy period is over, ask if they want longer days. Never raise the pace yourself.

Do not send anything about the learner in a search or a web request.
