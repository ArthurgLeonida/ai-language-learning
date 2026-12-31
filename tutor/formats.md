# File formats

Sentences travel through `learner/<lang>/input.json`, because shells change accents, quotes and Hangul. Write the file, then run the command with `--values`. After success the tool deletes the file. After an error it stays, so fix it and run again. A key that the command does not know is an error.

## What each command reads

```json
// session.py init --values                      "first_weeks": true for a beginner, see tutor/method.md
{"first_weeks": true,
 "goal": "TOPIK 5 by early 2028, to end the language year early",
 "targets": [{"name": "floor", "what": "TOPIK 3", "hours": 550}],
 "periods": [{"from": "2026-12-23", "to": "2027-02-28", "minutes_a_day": 29, "what": "applications come first"},
             {"from": "2027-09-01", "to": "2028-01-15", "hours_a_week": 34, "what": "language year"}],
 "pace_question": "optional: the learner's own wording for the two-week question"}

// session.py plan --values                      any of the four keys above; each replaces its whole saved list
{"periods": [{"from": "2027-03-01", "to": "2027-08-31", "minutes_a_day": 36, "what": "after the application"}]}

// session.py save --values
{"next": "Task: order coffee, second try with a friend's order added", "note": "은/는 is shaky"}

// session.py finish --values
{"note": "Ordered without help. Watch: 은/는.", "reviews_left": 0}

// session.py attempt <point> pass --values      session.py log talk --minutes 10 --values
{"evidence": "저는 커피를 마셔요."}                 {"note": "Café scene. Missed: how to say 'to go'"}

// session.py log practice-test --minutes 100 --values        the note is required; class hours: log class --minutes 120
{"note": "TOPIK I, 83rd, whole paper: listening 62, reading 71. Ran out of time in reading."}

// session.py error --values
{"wrote": "저는 커피를 좋아요.", "better": "저는 커피를 좋아해요.",
 "why": "좋아하다 takes 를; 좋다 takes 가", "sure": "certain", "point": "object"}

// session.py dates --checked --values           "status" is official, provisional or expected
{"changes": [{"id": "topik-113", "date": "2027-07-03", "end": "2027-07-04", "status": "official",
              "source": "https://www.topik.go.kr/..."}]}

// anki.py add --values                          at most 5 cards at once
{"cards": [{"word": "주문하다", "meaning": "to order (food, goods)", "source": "krdict:91768:1",
            "example": "커피를 주문했어요.", "example_meaning": "I ordered a coffee.",
            "example_from": "lesson", "note": "", "extra": ["typing"]}]}

// anki.py update <key> --values                 shows a preview, then needs --apply <token>
{"meaning": "to order (food or goods)"}

// sheet.py make --values                        3 to 8 items; "kind" is recall, gap, change, dictation or own
{"title": "Week 2: who I am",
 "items": [{"kind": "recall", "ask": "Write the word: water", "answer": "물", "old": true},
           {"kind": "gap", "ask": "\"I am a student.\" Fill the gap.", "show": "저는 ___이에요.", "answer": "학생", "point": "copula"},
           {"kind": "change", "ask": "Say that you are not.", "show": "저는 의사예요.", "answer": "저는 의사가 아니에요.", "point": "not-be"},
           {"kind": "dictation", "ask": "Write sentence 1 from the practice page.", "answer": "이름이 뭐예요?", "old": true},
           {"kind": "own", "ask": "Write one sentence about a friend."}]}

// sheet.py correct --values                     one result for every item
{"results": [{"item": 1, "read": "물", "result": "pass"}, {"item": 2, "read": "학샌", "result": "partial"},
             {"item": 3, "read": "", "result": "blank"}, {"item": 4, "read": "", "result": "unclear"},
             {"item": 5, "read": "지수는 학생이에요.", "result": "pass"}]}

// audio.py lesson --values                      1 to 20 sentences; "voice" 1 or 2 for two speakers
{"title": "At the café", "lines": [{"text": "뭐 드릴까요?", "meaning": "What can I get you?", "voice": 2}]}
```

(The comments above are not part of the JSON.)

What the learner did is saved under the study day. It ends at four in the morning, as in Anki, so a lesson at one o'clock at night belongs to the day before. The tools do this by themselves. Exam dates, deadlines and planned periods are ordinary calendar dates.

`minutes_a_day` is the average over all seven days, so the forecast stays honest: five 40-minute days a week are 29. When a date moves, give the new `end` too, or `null` if it has none. `"date": null` takes a cancelled event off the list.

On a sheet, `old` marks what was taught on an earlier day, and `read` is what the learner confirmed that they wrote. `unclear` means that it could not be read, and it never counts as a miss. The tool refuses a sheet that shows one of its own answers.

## Card fields

| Field | Meaning |
|---|---|
| `word` | The dictionary form, in the script of the language |
| `meaning` | Short, in the learner's language. One sense only |
| `source` | The dictionary sense, such as `krdict:91768:1`, from `packs.py lookup`. Leave it out for a language without a dictionary |
| `context` | A short phrase for the front. Needed when two cards have the same spelling |
| `example`, `example_meaning` | One short sentence with the word in it, and its translation |
| `example_from` | `dictionary` if copied from it, else `lesson` |
| `note` | One short remark: a particle, an irregular form, a politeness limit |
| `extra` | `["listening"]` or `["typing"]`, only when needed |
| `slang` | `true` for slang the learner asked for. The card goes into the deck *My words::Slang*. Give `source` too if the dictionary has this sense. Without it the card says "Slang, not in the dictionary." |

The tool refuses a card if the word is missing from the example, if the spelling or the sense is unknown (slang may be unknown), or if there is romanization where the pack forbids it.

## What the tools keep

| File in `learner/<lang>/` | Content |
|---|---|
| `profile.md` | Written by the tutor with the learner. The only file edited by hand |
| `state.json` | Goal, pace, grammar points and their tries, the open session |
| `sessions.jsonl` | One line per session or activity |
| `errors.json` | Mistakes worth meeting again |
| `cards.json` | Every card, and whether Anki has it. `taught` marks core words from a lesson. Also the learner's number of new words a day and the numbers of the decks that `setup` made |
| `sounds.jsonl` | Results of the listening rounds |
| `sheets.json` | Every exercise sheet with its answers and results |
| `sheets/` | The PDFs to fill in. Finished ones may go here too |
| `dates.json` | Dates that were checked after the pack was made |
| `lesson-audio.json` | The sentences now on the practice page |

`learner/anki.json` holds the learner's answer about syncing Anki. It counts for every language.

A grammar point is `introduced`, `controlled` or `used`. The rules for moving are in `tools/plan.py`.
