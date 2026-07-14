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
| `build_db.py` | Rebuilds `crossword.db` from `schema.sql` + the CSV seeds. |
| `data/sources.csv` | Clue publishers (NYT, LAT, …). |
| `data/answers.csv` | Word list: `answer, score`. |
| `data/clues.csv` | Historical clues: `answer, source, clue, pub_date, day_of_week`. |
| `queries.sql` | Example constructor queries. |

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

Uses only the Python standard library (`sqlite3` + `csv`) — no dependencies. The
script is idempotent: it deletes and recreates `crossword.db` from the CSV
seeds. To add data, edit the CSVs under `data/` and re-run it.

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

## Note on the seed data

The committed data is a small, illustrative starter set (a handful of sources,
~60 common answers, ~40 clues) so the structure is demonstrable and queries
return results out of the box. Scores and clue attributions are plausible
examples, not an authoritative dataset — grow it by extending the CSVs.
