# Language packs

One folder per language, named with its code (`ko`, `ja`, `es`, `pt-br`). The core knows nothing about any language, so everything special belongs here. Start small: `pack.json`, fifteen grammar points and one sound set are a working pack. `python tools/packs.py validate --lang <code>` finds mistakes.

| File | Needed | Content |
|---|---|---|
| `pack.json` | yes | Name, script, politeness levels, voices, deck name, notes for the tutor |
| `path.json` | yes | Grammar points in teaching order, and can-do tasks |
| `sounds.json` | soon | Sound sets for the practice page |
| `clips.json` | no | Which recordings share a voice. Without it, generated voices are used, and they need an Azure key |
| `exams.json` | no | Exam dates with status and source, official pages to check |
| `core.json` | no | The first words, one card each |
| `sources.json` | with downloads | Where data comes from and its licence |
| `l1-<code>.md` | helps | What speakers of one native language find hard |
| `pack.py` | no | Dictionary and checks |

## pack.json

- `code`, `name`, `native_name`, `locale` (`ko-KR`), `deck` (`Languages::Korean`)
- `script`: a pattern that matches one letter of the script, such as `[가-힣]`. For the Latin script, also set `"latin_script": true`.
- `romanization`: `"never"` makes the card checks refuse it.
- `writing_boxes`: `true` prints a row of squares for single words on exercise sheets. It suits scripts written in blocks, such as Hangul, kana and Chinese characters. Without it there is a line.
- `register`: the politeness levels and the default one. Leave it out if the language has none.
- `focus`: the share of time per skill. It must add up to 1. Leave it out to use the defaults.
- `voices`: `cards` and `training` voices. Look up the names in Azure's current list.
- `tutor_notes`: short rules for the tutor that hold in every lesson.

## path.json

`points` is a list in teaching order. Each point has `id`, `level`, `form`, `meaning`, `examples` (`text`, `meaning`), and as needed `rule` (how to build it), `watch` (common mistakes), `needs` (ids that come before), `confusable` (ids to contrast), `official` (its number in an official list) and `dictionary` (its entry in the pack's dictionary). `"outline": true` marks a point that has no lesson yet. `can_do` lists tasks with the points they need.

Order the points by what lets the learner say something true about their life soonest, and compare the order with two established courses. Write the explanations yourself. Do not copy a course.

## sounds.json

`sets` is a list in training order, each with `id`, `title`, `kind`, `ask`, `explain`, `exit` (the score that finishes it, 0–1), `say` (words to record) and `status`: `published`, `predicted` or `rule`.

- `"kind": "contrast"`: `choices`, and items such as `{"ㅗ": "소", "ㅜ": "수"}`. Real words only.
- `"kind": "rule"`: items such as `{"word": "국물", "said": "궁물", "others": ["국물", "군물"]}`.
- `"_": "test"` keeps an item for checks. Hold back about a third, and at least four words in a rule set. `say` must not contain them, or the check would test memory.
- `first_voices`: start with voices whose name begins with this text.
- `merged_contrasts` lists pairs that most speakers no longer keep apart. They are never quizzed.

## pack.py

Every function is optional. The tools use what is there:

| Function | Used for |
|---|---|
| `fetch(data, refresh)` | Downloads into `data/<code>/` |
| `lookup(data, word)` | Senses with id, meaning, pronunciation and examples |
| `lookup_form(data, form)` | The dictionary form behind an inflected one |
| `check_card(card, data)` | A list of problems. An empty list means the card is fine |
| `core_cards(data)` | The first words as finished cards |
| `recording_url(data, source)`, `recording_source(data, word)` | Recordings of words |
| `validate(data)` | Extra checks of the pack against its sources |

Without a dictionary the tutor must mark meanings as unchecked. Look for an open one first: JMdict for Japanese, CC-CEDICT for Chinese, Kaikki (Wiktionary) for many others. Note the licence in `sources.json` before you use it.

## Things a new language may need

- **Gender or noun classes:** put the article in `word` (`la mesa`), so that it is learned with it.
- **Tones or pitch accent:** a sound set for them first, and the mark in `pronunciation`.
- **Two scripts or readings (Japanese):** the reading goes in `pronunciation`, and the example shows the word in use.
- **Few recordings:** generated voices are acceptable for vowels and tones. For consonants that learners confuse, look for recordings of people.
