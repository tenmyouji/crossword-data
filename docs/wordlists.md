# Word lists

Fill quality and even fill *feasibility* scale directly with the size and
curation of the word list (see
[`construction-algorithms.md`](construction-algorithms.md)). The hand-written CSV
seed in [`../data/answers.csv`](../data/answers.csv) is only ~60 words —
illustrative, not enough to fill real grids. This repo therefore also bundles a
larger open word list and ships a generic importer so you can add more.

## What's bundled

**`../wordlists/common.owl`** — 5,000 common English words (plain, one per line,
no scores). Bundled and loaded automatically by
[`../build_db.py`](../build_db.py) at a default score of 50 ("common word you
wouldn't hesitate to use"). Bundled entries **do not** override the curated CSV
seed's scores; they only fill gaps.

After a build the `answers` table holds ~5,048 entries — enough that most short-
and medium-length patterns return candidates.

### Attribution & license

`common.owl` comes from **[crossword-owl](https://github.com/gregpoulos/crossword-owl)**
by Greg Poulos, released under **Creative Commons Attribution 4.0 International
(CC BY 4.0)** — https://creativecommons.org/licenses/by/4.0/. That file is itself
Michael Wehar's `5000-more-common.txt`, released into the **public domain**
([Public-Domain-Word-Lists](https://github.com/mwehar/Public-Domain-Word-Lists)).
The file is redistributed here unmodified.

## Importing a larger / your own list

`answers` is just a vocabulary table, so any word list can be merged in with the
importer:

```sh
# WORD;SCORE format, or plain one-word-per-line
python3 import_wordlist.py path/to/list.txt
python3 import_wordlist.py list.owl --default-score 50 --min-score 25
python3 import_wordlist.py https://example.com/list.txt   # http(s) URL also works
```

- Accepts `WORD;SCORE` (the de-facto Crossword Compiler / Crossfire format) or a
  bare word per line (scored at `--default-score`).
- Normalizes to uppercase A–Z; skips entries under 3 letters or with non-letters.
- **Upserts**: run standalone, an existing word's score is *updated* to the
  imported value (`--min-score` filters out low-quality entries first).
- To make a list part of the reproducible build instead, drop a `.owl`/`.txt`
  file into `wordlists/` and re-run `python3 build_db.py` — bundled lists are
  loaded with `update_existing=False`, so they never clobber curated scores.

## Larger open lists worth knowing about

These are the standard community word lists. **Check each one's own terms before
redistributing it** — this repo does not vendor them because their redistribution
terms are less clear-cut than the public-domain list above. All are in
`WORD;SCORE` form and import directly with `import_wordlist.py`.

| List | Approx. size | Notes |
|------|-------------:|-------|
| [Spread the Wordlist](https://www.spreadthewordlist.com/) (Husic / Henestroza) | ~314k | Data-driven, free for constructors; scored 0–100. |
| Peter Broda's word list | ~427k | Long-standing, free for community use; scored & unscored versions. |
| [crossword-owl](https://github.com/gregpoulos/crossword-owl) (`broda.owl`, `wordnet-scrabble.owl`) | large | `wordnet-scrabble` is under the WordNet license; `broda` per Broda's terms. |
| [christophsjones/crossword-wordlist](https://github.com/christophsjones/crossword-wordlist) | ~170k | Aggregated from NYT/WSJ/WaPo, Broda, Norvig frequencies, handpicks. |

To use one you have rights to, download it and run
`python3 import_wordlist.py <file> --min-score <n>` (a `--min-score` of ~25–50
keeps obscure crosswordese out).
