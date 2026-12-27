# Study

The daily session. Arguments: a length (`short`, `normal`, `long`, or `full` for 90 to 120 minutes), a number of minutes, or a language code. All optional. With a language code, add `--lang <code>` to every command below.

## Open

1. If the learner gave no length, ask one question: "How long do you have: 15–20 minutes, or a normal day?" Use what they answer.
2. Run `python tools/anki.py sync` first, so that reviews from other devices count. It does nothing if the learner said no to syncing. If it says that nobody asked yet, ask now. If it fails for another reason, go on. Then run `python tools/session.py start --length <short|normal|long|full>`, or `--minutes <N>` when they named a number. If the language is not set up, go to `tutor/workflows/setup-language.md`.
3. Read `learner/<lang>/profile.md`, `tutor/voice.md` and `tutor/method.md`, unless you already did in this conversation.
4. Greet the learner in the target language, and say the plan in one line. If `resumed` is true, continue from `continue_from` and `note`. The blocks that are left were cut to the time they have now, so use the new block numbers.

The answer from `start` can also contain:

| Field | What to do |
|---|---|
| `first_weeks` | Follow **The first weeks** in `tutor/method.md`. `new_words` is the most new words to teach now. What was taught earlier today (`taught_today`) is already taken off. `words_taught_lately` is what to practise with. |
| `first_weeks` with `check` | Offer the check from **When it ends** in that section, in place of the last block. Leave that block open. |
| `sheet_to_correct` | Ask for it in the first block, and correct it there. If they have not done it, offer it as today's last block, or `python tools/sheet.py drop`. No comment about that. |
| `missed_on_sheets` | Ask for one or two of these in the recall block, and put them on the next sheet. |
| `ask_pace` | Ask this question first, word for word. Run `session.py pace yes` or `pace no` with the answer. It applies from the next session. In light mode, add that today stays light either way. |
| `suggest_more_time_because` | Say in one sentence that this is over, and ask if they want longer normal days. On a yes: `session.py pace raise`. On a no: `session.py pace no`, so that it is not asked again. |
| `left_over` | An earlier session stopped early. Say where, and offer to pick it up in the block it fits. Do not add a block for it. |
| `light_mode` | Follow **After a gap** in `tutor/method.md`. It can also start when a paused session goes on; the blocks that were left are then lighter. If `new_words_paused` is not there and `anki.unseen` is not 0, offer `python tools/anki.py new-per-day 0`, then `python tools/anki.py sync`. In the first weeks too, because words from earlier lessons may still wait there. |
| `new_words_paused` without `light_mode` | The reviews are clear again. Offer `python tools/anki.py new-per-day on`, which brings back the learner's own number, then `python tools/anki.py sync`. |
| `coming_dates` | Mention only what needs action in the next days, such as a registration window. |
| `check_dates_online` | At the end of the session, do **Check the dates** in `tutor/workflows/progress.md`. |
| `can_do_check_due` | Offer the monthly check from `tutor/workflows/progress.md` in place of the task block, or of the focus block if there is no task. Leave the replaced block open: do not run `block` for it. |
| `anki` with `reachable: false` | Say `why` once. If the deck exists, reviews can be done on the phone or tablet. If it does not, offer step 5 of `setup-language.md`, and go on without the reviews block. |
| `anki.unseen` + `anki.waiting_to_send` below five days of `anki.new_per_day`, not in light mode and not in the first weeks | Anki is running out of new words. At the end of the session run `python tools/anki.py core --count <ten days of new_per_day>`, then `push`, then `sync`. If the tool asks for the learner's number first, follow **The daily number** in `tutor/method.md`. |
| `pack_running_low` | The pack itself has little left: core words, or grammar lessons that are written. Say it once, at the end, and say that writing more is a job of its own, for the coming weeks, outside a lesson (**Keeping a pack ahead of the learner** in `languages/README.md`). Do not start on it during the session. |

Never ask two of these in the same message.

## Blocks

Work through `blocks` in order. After each one, run `python tools/session.py block <number> --minutes <real minutes>`.

**reviews.** Send the learner to Anki. Name the number of due cards when `anki.due` is known, and of new ones: `anki.new_today` is what Anki still shows today. When it is 0 and `anki.unseen` is not, the others come on later days. `anki.late` is how many of the due ones were left over from earlier days. While there is no deck yet, use this time for the words block and for asking the last days' words in the chat. Wait until they say they are done. Ask if any card annoyed them, and use that word later. Do not quiz them on the cards again. The one exception is the recall of today's words before extra words.

**recall.** Use `recall_points`, `recall_errors` and two or three words from `anki.weak` or `anki.new_lately`. Write new prompts that need them. A short session has no recall block: open its second block with the recall point and the saved mistake. In the first weeks recall comes first, and a sheet that came back takes its place. For answers by hand, number the questions in the chat and ask for the number and the answer only. If the learner prefers a prepared page and there are three things to ask, make a sheet of 3 or 4 items in place of this block and correct it at once. Do that only when no sheet is open and today has no `sheet` block, so that there is never more than one new PDF in a session. Follow the usual sheet correction, with the second try. Record the block as `recall`, with the real minutes. Never add an item just to reach the minimum.

**words.** Only in the first weeks. `new_words` in `first_weeks` says how many. If it is not there or 0, practise the words of the last days instead.
1. Run `python tools/anki.py next --count <new_words>` and teach these words as in **The first weeks**. A word they know already still gets its card and does not count, so take one more. For extra words (step 5) every card counts, so take no replacement there.
2. Ask for each word once from memory, in mixed order.
3. Run `python tools/anki.py core --count <all words you went through>`, then `push`, then `sync`. Name the words they knew before with `--known <word> <word>`, or they would use up today's number. Do this after teaching, because Anki asks for every card it gets. Words from the learner's own needs go in with `add` and count as well.
4. Say when the new cards come. Run `session.py start` again if you need the number: `anki.new_today` is what Anki still shows today. The others come on later days. Do not promise all of them for tomorrow.
5. If they want more, or the day is `long` or `full`, offer **More, on a day with energy** from `tutor/method.md`: `python tools/session.py more-words` names today's words, ask for them again, then `more-words --missed <N>`. Never decide by yourself that more is fine.

**teach.** `points` holds the grammar point. Follow **A new grammar point** in `tutor/method.md`. Read `languages/<lang>/pack.json` for the tutor notes first. Run `session.py taught <point>` after your explanation and before the first exercise, because attempts are saved only for a point that was taught. If they show from the start that they already use it, run `taught <point> --known` instead. It names the point this session teaches instead. Read that one with `packs.py point <id>`.

A point marked `outline` has no lesson yet. Prepare it first: look up the pattern with `packs.py lookup`, write four examples with known words, and tell the learner that this explanation comes from you and the dictionary, not from a checked lesson. If one was taught this way, say at the end that the next lessons should be written now.

**practise.** The named points are weak. No new explanation unless they ask. Two exercises where the learner must choose between a point and its nearest neighbour, then one free sentence for each.

**sheet.** Follow **Sheets by hand** in `tutor/method.md`.
1. Choose the items from `recall_points`, `missed_on_sheets`, `words_taught_lately` and older words (`python tools/anki.py list --all`). Mark those from earlier days with `"old": true`. Write `input.json` and run `python tools/sheet.py make --values`.
2. Give the learner the path of the PDF, and say they may do it now or later today and send it here as a photo or PDF.
3. Run `block` for it when you hand it over. Correct it now if it comes back now, otherwise next time.

**listening, reading, writing, speaking** (as a focus block) and **task** (with a `skill`): follow **Skills** and **Tasks** in `tutor/method.md`. For listening or saying things aloud:
1. Write `learner/<lang>/input.json` with a title and 3 to 8 sentences.
2. Run `python tools/audio.py lesson --values`.
3. Start `python tools/practice.py --lesson` in the background, if it is not running, and tell the learner what to listen for. If it is running, ask them to reload the page.

**sounds.** Follow `tutor/workflows/sounds.md`. The page counts its own minutes and closes this block, so do not run `block` for it.

**talk.** A role-play of about ten minutes. Follow `tutor/workflows/talk.md` from **Choose the scene**, typed, and do not open a second session.

**close.**
1. The learner writes from memory: one sentence with today's point and one thing that was hard.
2. Propose up to three words for Anki. Show word, meaning and example. After approval, write them to `input.json` and run `python tools/anki.py add --values`, then `push`. If `add` refuses a card, it leaves that one in `input.json` and says why: correct it there and run `add` again. If `push` says that sounds are still missing, `python tools/anki.py sound` adds them later. No new words in light mode.
3. Suggest one page for the tablet notes, if today earned one.

The first weeks have no close: the sheet does its work. Go on with **Finish**.

## During the session

- After each grammar try in any block, run `python tools/session.py attempt <point> pass|partial|fail`, with `--helped` or `--free` when it applies. Without this, points never count as learned and new ones stop coming.
- When a saved mistake is now right without help, run `python tools/session.py fixed <number>`.
- Save a mistake worth meeting again: `python tools/session.py error --values`.
- If the learner wants to stop, or the chat is getting long, pause: `python tools/session.py save --values` with `next` (the exact next step) and `note`. The session can go on later the same day in either assistant.

## Finish

Write `input.json` with `note` (one line: what went well, what to pick up next) and `reviews_left` if you know it. In light mode always ask how many reviews are left: light mode ends only when that number is low. Run `python tools/session.py finish --values`.

Close in two or three lines: what they can do now, and one thing to watch for. Before you announce cards for tomorrow or "a later day", remember that the day ends at four in the morning. Then run `python tools/anki.py sync` if Anki is open and cards were sent.
