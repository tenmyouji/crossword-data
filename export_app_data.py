#!/usr/bin/env python3
"""Export crossword.db into the JSON files the crossword4ipad app consumes.

The app (tenmyouji/crossword4ipad) fetches two files from the ROOT of this repo
on the `main` branch and decodes them with these Swift shapes:

  crossword_entries.json      -> [ { "answer": String, "clue": String, "score": Int } ]
  crossword_seed_puzzles.json -> [ { "size": Int, "difficulty": "easy|medium|hard",
                                     "sourceName": String, "solutionRows": [String],
                                     "clues": { "ANSWER": "clue", ... } } ]

Entries: every answer that has a clue (the app requires a clue on each entry), one
clue per answer, best score kept.

Seed puzzles: generated with the fill engine (fill.py) over the clued-only
vocabulary so every filled word has a clue. Larger puzzles are independent 5x5
blocks on the diagonal (matching the app's own paired-5 / triple-5 layouts);
words are kept globally unique within a puzzle so no answer is both Across and
Down. Each puzzle is validated against the app's own rules before it is emitted.

Usage:
    python3 export_app_data.py            # writes both files to the repo root
    python3 export_app_data.py --check    # validate only, write nothing

Stdlib only.
"""

import argparse
import json
import os
import sqlite3

import fill

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(HERE, "crossword.db")
ENTRIES_OUT = os.path.join(HERE, "crossword_entries.json")
SEEDS_OUT = os.path.join(HERE, "crossword_seed_puzzles.json")

# A 5x5 "lattice" block: three Across and three Down 5-letter words, with the
# other cells left as single unchecked squares (as the app's seed puzzles do).
BLOCK = [".....", ".#.#.", ".....", ".#.#.", "....."]
BLOCK_SIZE = 5

# Difficulty -> minimum word score (higher = more common/easier fill).
DIFFICULTY_MIN_SCORE = {"easy": 78, "medium": 55, "hard": 35}


def clue_map(conn):
    """One clue per answer (earliest on record), for answers that have one."""
    rows = conn.execute(
        "SELECT a.answer, "
        "(SELECT clue FROM clues WHERE answer_id = a.id ORDER BY id LIMIT 1) "
        "FROM answers a "
        "WHERE EXISTS (SELECT 1 FROM clues WHERE answer_id = a.id)"
    ).fetchall()
    return {answer: clue for answer, clue in rows}


# --------------------------------------------------------------------------- #
# Entries
# --------------------------------------------------------------------------- #

def build_entries(conn):
    clues = clue_map(conn)
    scores = dict(conn.execute("SELECT answer, score FROM answers"))
    entries = [
        {"answer": answer, "clue": clue, "score": scores[answer]}
        for answer, clue in clues.items()
    ]
    entries.sort(key=lambda e: e["answer"])
    return entries


# --------------------------------------------------------------------------- #
# Seed puzzles
# --------------------------------------------------------------------------- #

def generate_block(min_score, seed, exclude):
    """Fill one 5x5 lattice block; return (rows[str], set(words)) or None."""
    for attempt in range(12):
        grid = fill.Grid(BLOCK, allow_unchecked=True)
        try:
            assignment = fill.fill(
                grid, db_path=DB_PATH, min_score=min_score, seed=seed + attempt,
                max_seconds=8, require_clue=True, exclude=exclude)
        except fill.NoFill:
            continue
        # Black cells render as '#'; every white cell now carries a letter.
        rows = ["".join(grid.letters[i][j] for j in range(BLOCK_SIZE))
                for i in range(BLOCK_SIZE)]
        return rows, set(assignment.values())
    return None


def generate_puzzle(size, difficulty, index):
    """Compose a size x size puzzle from size/5 diagonal blocks."""
    n_blocks = size // BLOCK_SIZE
    min_score = DIFFICULTY_MIN_SCORE[difficulty]
    grid = [[fill.BLACK] * size for _ in range(size)]
    used = set()
    base_seed = 1000 * size + 100 * index  # deterministic (index encodes difficulty)

    for b in range(n_blocks):
        result = generate_block(min_score, base_seed + 7 * b, used)
        if result is None:
            return None
        block_rows, words = result
        used |= words
        r0 = c0 = b * BLOCK_SIZE
        for i in range(BLOCK_SIZE):
            for j in range(BLOCK_SIZE):
                grid[r0 + i][c0 + j] = block_rows[i][j]

    solution_rows = ["".join(row) for row in grid]
    return {
        "size": size,
        "difficulty": difficulty,
        "sourceName": f"{difficulty}-{size}-{chr(ord('a') + index)}",
        "solutionRows": solution_rows,
        "words": used,
    }


def extract_entries(solution_rows):
    """Across/Down answers (maximal runs of length > 1), matching the app."""
    size = len(solution_rows)
    across, down = [], []
    for r in range(size):
        run = ""
        for c in range(size):
            ch = solution_rows[r][c]
            if ch != fill.BLACK:
                run += ch
            else:
                if len(run) > 1:
                    across.append(run)
                run = ""
        if len(run) > 1:
            across.append(run)
    for c in range(size):
        run = ""
        for r in range(size):
            ch = solution_rows[r][c]
            if ch != fill.BLACK:
                run += ch
            else:
                if len(run) > 1:
                    down.append(run)
                run = ""
        if len(run) > 1:
            down.append(run)
    return across, down


def validate_puzzle(puzzle, clues):
    """Replicate the app's CrosswordSeedPuzzle.validationErrors. Returns [errors]."""
    size, rows, name = puzzle["size"], puzzle["solutionRows"], puzzle["sourceName"]
    errors = []
    if len(rows) != size:
        return [f"{name}: {len(rows)} rows for size {size}"]
    for row in rows:
        if len(row) != size:
            errors.append(f"{name}: a row has {len(row)} columns")
        if any(ch != fill.BLACK and not ("A" <= ch <= "Z") for ch in row):
            errors.append(f"{name}: non A-Z/# character")

    across, down = extract_entries(rows)
    entry_answers = set(across) | set(down)
    for answer in entry_answers:
        if not clues.get(answer):
            errors.append(f"{name}: missing clue for {answer}")
    unused = set(puzzle["clueBank"].keys()) - entry_answers
    if unused:
        errors.append(f"{name}: unused clues: {', '.join(sorted(unused))}")
    both = set(across) & set(down)
    if both:
        errors.append(f"{name}: answer used across and down: {', '.join(sorted(both))}")
    return errors


def build_seed_puzzles(conn, sizes=(5, 10, 15),
                       difficulties=("easy", "medium", "hard")):
    clues = clue_map(conn)
    puzzles = []
    for size in sizes:
        for index, difficulty in enumerate(difficulties):
            puzzle = generate_puzzle(size, difficulty, index)
            if puzzle is None:
                print(f"  WARN: could not generate {difficulty} {size}x{size}")
                continue
            # Sorted keys -> byte-stable JSON output across runs.
            puzzle["clueBank"] = {w: clues[w] for w in sorted(puzzle["words"])}
            errors = validate_puzzle(puzzle, clues)
            if errors:
                for e in errors:
                    print(f"  INVALID {e}")
                continue
            puzzles.append({
                "size": puzzle["size"],
                "difficulty": puzzle["difficulty"],
                "sourceName": puzzle["sourceName"],
                "solutionRows": puzzle["solutionRows"],
                "clues": puzzle["clueBank"],
            })
    return puzzles


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def main(argv=None):
    ap = argparse.ArgumentParser(description="Export crossword.db to the app's JSON")
    ap.add_argument("--check", action="store_true",
                    help="validate and report counts without writing files")
    args = ap.parse_args(argv)

    conn = sqlite3.connect(DB_PATH)
    entries = build_entries(conn)
    puzzles = build_seed_puzzles(conn)
    conn.close()

    print(f"entries: {len(entries)}")
    from collections import Counter
    print("  by length:", dict(sorted(Counter(len(e['answer']) for e in entries).items())))
    print(f"seed puzzles: {len(puzzles)}  "
          f"({Counter((p['size'], p['difficulty']) for p in puzzles)})")

    if args.check:
        print("check only; no files written")
        return 0

    with open(ENTRIES_OUT, "w", encoding="utf-8") as f:
        json.dump(entries, f, indent=2, ensure_ascii=False)
        f.write("\n")
    with open(SEEDS_OUT, "w", encoding="utf-8") as f:
        json.dump(puzzles, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"wrote {os.path.relpath(ENTRIES_OUT, HERE)} and "
          f"{os.path.relpath(SEEDS_OUT, HERE)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
