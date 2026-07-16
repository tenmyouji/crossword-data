# crossword-data

A **constructor's clue/answer word-list database** for crosswords: a reference
of answer words with their historical clues, lengths, quality scores, and usage
frequency. Handy for crossword construction and autofill — e.g. "give me the
best-scoring 5-letter words matching `C_O__`."

Stored as a self-contained **SQLite** database (`crossword.db`) — no server
required. The schema and seed data are checked in so anyone can rebuild it.

## Contents

| File | What it is |
|------|------------|
| `crossword.db` | The generated SQLite database (committed). |
| `schema.sql` | Table / index / view definitions. |
| `build_db.py` | Rebuilds `crossword.db` from `schema.sql` + the CSV seeds + bundled word lists. |
| `import_wordlist.py` | Merge any `WORD;SCORE` (or plain) word list into `answers`. |
| `data/sources.csv` | Clue publishers (NYT, LAT, …). |
| `data/answers.csv` | Curated word-list seed: `answer, score`. |
| `data/clues.csv` | Historical clues: `answer, source, clue, pub_date, day_of_week`. |
| `data/curated_entries.csv` | App-quality entries: `answer, score, clue`. |
| `export_app_data.py` | Export the DB to the crossword4ipad app's JSON files. |
| `crossword_entries.json` | Generated: word/clue list for the iPad app. |
| `crossword_seed_puzzles.json` | Generated: solved seed puzzles for the iPad app. |
| `wordlists/common.owl` | Bundled 5k common-word list (public-domain source; see docs). |
| `queries.sql` | Example constructor queries. |
| `fill.py` | Grid-fill engine: fills a grid template from the DB (CSP solver). |
| `grids/` | Sample grid templates (`square4.txt`, `rect45.txt`). |
| `test_fill.py` | Tests for the fill engine. |
| `docs/construction-algorithms.md` | How crosswords are constructed (CSP fill) and how it maps here. |
| `docs/wordlists.md` | Word-list sources, licensing, and how to import more. |

## Schema

**`sources`** — clue publishers
`id`, `name`, `abbrev`

**`answers`** — the word list (one row per unique fill word)
`id`, `answer` (uppercase, letters only), `length`, `score` (0–100 quality
rating), `use_count` (number of clues on record)

**`clues`** — historical clues (many per answer)
`id`, `answer_id` → answers, `source_id` → sources, `clue`, `pub_date` (ISO
date, nullable), `day_of_week` (nullable; NYT-style difficulty proxy)

**`answer_summary`** (view) — `answer`, `length`, `score`, `use_count`,
`clue_count`, `source_count` for quick browsing / autofill ranking.

`length` and `use_count` are derived automatically at build time.

## Rebuilding the database

```sh
python3 build_db.py
```

Uses only the Python standard library — no dependencies. The script is
idempotent: it deletes and recreates `crossword.db` from the CSV seeds under
`data/` plus any word lists under `wordlists/` (currently ~5,048 answers). To add
data, edit the CSVs and/or drop a `WORD;SCORE` list into `wordlists/`, then re-run
it. To merge a list into an existing DB without a full rebuild, use
`import_wordlist.py` (see [`docs/wordlists.md`](docs/wordlists.md)).

## Querying

There's no `sqlite3` CLI in this environment, but Python's `sqlite3` module is
all you need. The core constructor query — pattern-match a slot, best fills
first (`_` = any single letter):

```sh
python3 -c "import sqlite3; [print(r) for r in sqlite3.connect('crossword.db').execute(\"SELECT answer, score FROM answers WHERE length=5 AND answer LIKE 'A_E__' ORDER BY score DESC, use_count DESC\")]"
```

All historical clues for a word:

```sh
python3 -c "import sqlite3; [print(r) for r in sqlite3.connect('crossword.db').execute(\"SELECT s.abbrev, c.clue, c.pub_date FROM clues c LEFT JOIN sources s ON s.id=c.source_id JOIN answers a ON a.id=c.answer_id WHERE a.answer='OREO' ORDER BY c.pub_date\")]"
```

See `queries.sql` for more (top fills by length, most-clued answers, the summary
view, late-week/hard entries).

## Filling a grid

`fill.py` turns the database into finished puzzles: give it a grid template and
it fills every Across/Down slot with real words, honoring crossings and
preferring higher-scored fill. It's the CSP solver from the research doc
(backtracking + MRV + forward checking, with `answers` as the word oracle).

```sh
python3 fill.py grids/square4.txt --seed 1
python3 fill.py grids/rect45.txt --seed 7 --min-score 25
python3 test_fill.py          # run the engine's tests
```

Template format: `#` = black square, `.` = empty white, `A`-`Z` = pre-filled.

**Word-list size is the binding constraint.** With the bundled ~5k-word list the
solver fills small open grids (4×4, 4×5) but *proves* no fill exists for a 5×5 or
a dense 7×7 — the search is complete, so that's the word list talking, not the
engine (exactly the point the research doc makes about list size). Import a larger
scored list (see [`docs/wordlists.md`](docs/wordlists.md)) to fill bigger,
black-squared grids.

For the full write-up of how crossword grids are filled — the CSP formulation,
search heuristics, the scoring layer, and how each maps onto this code and
database — see [`docs/construction-algorithms.md`](docs/construction-algorithms.md).

## Feeding the iPad app

This repo is the data source for the [`crossword4ipad`](https://github.com/tenmyouji/crossword4ipad)
app, which fetches two JSON files from this repo's root on `main`. Generate them
from the database with:

```sh
python3 export_app_data.py          # -> crossword_entries.json + crossword_seed_puzzles.json
python3 export_app_data.py --check  # validate + counts only
```

`crossword_entries.json` is the word/clue list (every exported word has a clue);
`crossword_seed_puzzles.json` is a set of solved puzzles generated by `fill.py`
and validated against the app's own rules. See
[`docs/app-integration.md`](docs/app-integration.md) for the formats, how the app
consumes them, and publishing notes.

## Note on the data

The **clues** and the curated **scores** in `data/*.csv` are a small illustrative
set (5 sources, ~60 hand-scored answers, ~40 clues) — plausible examples, not an
authoritative dataset. The bulk of the vocabulary comes from the bundled
`wordlists/common.owl` (5k public-domain common words at a default score), giving
~5,048 answers total. See [`docs/wordlists.md`](docs/wordlists.md) to import a
larger, professionally scored list for real fill work.
