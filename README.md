# crossword-data

Source-of-truth data for the [Crossword Pen](https://github.com/tenmyouji/crossword4ipad)
iPad app. The app fetches these files at launch from the `main` branch and caches
them on device, falling back to the copies bundled in the app when offline.

## Files

### `crossword_entries.json`

The word/clue dictionary the puzzle generator draws from. An array of entries:

```json
{ "answer": "HEART", "clue": "It beats in your chest", "score": 95 }
```

- `answer` — the word. Only A–Z letters are used (case-insensitive; other
  characters are stripped).
- `clue` — the clue shown to the player.
- `score` — quality/commonness from `0` to `100`. Higher scores are favored for
  easy puzzles; lower scores appear in harder puzzles.

### `crossword_seed_puzzles.json`

Hand-authored fallback puzzles used when the generator can't build a fresh grid
in time. An array of puzzles:

```json
{
  "size": 5,
  "difficulty": "easy",
  "sourceName": "easy-asymmetric-5-a",
  "solutionRows": ["ABOUT", "H#C#I", "EVENT", "A#A#L", "DANCE"],
  "clues": { "ABOUT": "Concerning", "EVENT": "Something that happens" }
}
```

- `size` — grid width/height in cells. `solutionRows` must contain exactly
  `size` rows, each `size` characters long.
- `difficulty` — one of `easy`, `medium`, `hard`.
- `sourceName` — a unique identifier for the puzzle.
- `solutionRows` — grid rows using `#` for black cells and A–Z for letters.
- `clues` — a clue for every across/down answer of length 2 or more.

## Updating

Edit a file and push to `main`. Installed apps pick up the change on their next
launch (existing puzzles in progress are unaffected). Keep the JSON valid — the
app silently keeps its cached/bundled copy if a downloaded file fails to decode.
