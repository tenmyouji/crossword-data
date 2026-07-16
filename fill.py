#!/usr/bin/env python3
"""Crossword grid-fill engine: fill a grid template with words from crossword.db.

This is the CSP fill solver described in docs/construction-algorithms.md, made
real. Given a grid (black squares fixed, white squares to fill), it assigns a
real word to every Across and Down slot so that crossing cells agree, preferring
higher-scored fill. It uses the `answers` table of crossword.db as its word
oracle.

Pieces (mirroring the research doc):
  * Grid       -- parse a template, extract slots + crossings.
  * WordOracle -- words grouped by length + a (length, position, letter) index
                  for fast pattern matching (set intersection).
  * Filler     -- backtracking search with MRV variable ordering, score-biased
                  value ordering, forward checking, and randomized restarts.

Grid template format (plain text, one row per line):
    '#' = black square      '.' = empty white square      'A'-'Z' = pre-filled

Usage:
    python3 fill.py grids/mini5.txt
    python3 fill.py grids/mini7.txt --min-score 25 --seed 1 --max-seconds 20

Stdlib only. Exit status is non-zero if no fill is found within the time budget.
"""

import argparse
import os
import random
import sqlite3
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(HERE, "crossword.db")
MIN_LEN = 3  # standard minimum entry length; also the shortest word in our data

BLACK = "#"
EMPTY = "."


# --------------------------------------------------------------------------- #
# Grid / slot model
# --------------------------------------------------------------------------- #

class Slot:
    __slots__ = ("id", "direction", "cells", "length")

    def __init__(self, sid, direction, cells):
        self.id = sid
        self.direction = direction  # "A" (across) or "D" (down)
        self.cells = cells          # list of (row, col)
        self.length = len(cells)

    def __repr__(self):
        r, c = self.cells[0]
        return f"{self.id}({self.direction}{self.length}@{r},{c})"


class Grid:
    """A crossword grid: black/white cells, the Across/Down slots, and crossings."""

    def __init__(self, rows, min_slot_len=MIN_LEN, allow_unchecked=False):
        # rows: list of strings, all same width, chars in {#, ., A-Z}
        # min_slot_len: runs shorter than this are not treated as answers.
        # allow_unchecked: if True, single white cells that are only in a longer
        #   run in the *other* direction are permitted (the app's seed puzzles use
        #   these unchecked squares); if False, every white cell must be in an
        #   Across and a Down entry (fully-checked grids).
        self.source_rows = list(rows)  # pristine template, for clean restarts
        self.min_slot_len = min_slot_len
        self.allow_unchecked = allow_unchecked
        self.h = len(rows)
        self.w = len(rows[0]) if rows else 0
        if any(len(r) != self.w for r in rows):
            raise ValueError("all grid rows must have the same width")
        # letters[r][c] is '#' for black, a letter for filled, or None for empty.
        self.letters = []
        for r, row in enumerate(rows):
            out = []
            for c, ch in enumerate(row):
                if ch == BLACK:
                    out.append(BLACK)
                elif ch == EMPTY:
                    out.append(None)
                elif ch.isalpha():
                    out.append(ch.upper())
                else:
                    raise ValueError(f"bad char {ch!r} at row {r}, col {c}")
            self.letters.append(out)

        self.slots = []
        self._extract_slots()
        self._build_crossings()
        self._validate_coverage()

    def is_white(self, r, c):
        return self.letters[r][c] != BLACK

    def _runs(self, line_cells):
        """Yield maximal runs (lists of (r,c)) of white cells in a line."""
        run = []
        for rc in line_cells:
            r, c = rc
            if self.is_white(r, c):
                run.append(rc)
            elif run:
                yield run
                run = []
        if run:
            yield run

    def _extract_slots(self):
        sid = 0
        # Across: scan each row left to right.
        for r in range(self.h):
            for run in self._runs([(r, c) for c in range(self.w)]):
                sid = self._add_run(run, "A", sid, r)
        # Down: scan each column top to bottom.
        for c in range(self.w):
            for run in self._runs([(r, c) for r in range(self.h)]):
                sid = self._add_run(run, "D", sid, c)

    def _add_run(self, run, direction, sid, line_no):
        if len(run) < self.min_slot_len:
            # A run of exactly 1 cell is an "unchecked" square in this direction,
            # allowed only in allow_unchecked mode. Runs of 2..min-1 are never
            # valid answers here (would need clues the app can't get), so reject.
            if self.allow_unchecked and len(run) == 1:
                return sid  # not a slot; the perpendicular word fills this cell
            r, c = run[0]
            raise ValueError(
                f"{'row' if direction == 'A' else 'col'} {line_no}: white run of "
                f"length {len(run)} at {r},{c} is shorter than the minimum "
                f"{self.min_slot_len}"
            )
        self.slots.append(Slot(sid, direction, run))
        return sid + 1

    def _validate_coverage(self):
        """Every white cell must belong to at least one slot (no stray cell)."""
        covered = set()
        for slot in self.slots:
            covered.update(slot.cells)
        for r in range(self.h):
            for c in range(self.w):
                if self.is_white(r, c) and (r, c) not in covered:
                    raise ValueError(
                        f"white cell {r},{c} is not part of any entry"
                    )

    def _build_crossings(self):
        # cell -> position in its across slot and in its down slot
        cell_pos = {}  # (r,c) -> {"A": (slot_id, idx), "D": (slot_id, idx)}
        for slot in self.slots:
            for i, rc in enumerate(slot.cells):
                cell_pos.setdefault(rc, {})[slot.direction] = (slot.id, i)
        # For each slot, list crossings: (my_index, other_slot_id, other_index)
        self.crossings = {slot.id: [] for slot in self.slots}
        for slot in self.slots:
            other_dir = "D" if slot.direction == "A" else "A"
            for i, rc in enumerate(slot.cells):
                other = cell_pos[rc].get(other_dir)
                if other is not None:
                    self.crossings[slot.id].append((i, other[0], other[1]))

    def pattern(self, slot):
        """Current pattern of a slot from placed letters ('_' = empty)."""
        return "".join(self.letters[r][c] or "_" for (r, c) in slot.cells)

    def render(self):
        out = []
        for row in self.letters:
            out.append(" ".join(BLACK if ch == BLACK else (ch or ".") for ch in row))
        return "\n".join(out)


# --------------------------------------------------------------------------- #
# Word oracle
# --------------------------------------------------------------------------- #

class WordOracle:
    """Words from crossword.db, indexed for fast pattern matching.

    by_len[L]      -> list of words, pre-sorted best-first (score desc, then a
                      seeded tie-break so equal-score fill varies by run).
    score_of[word] -> score.
    index[L][(pos, letter)] -> set of positions into by_len[L].
    """

    def __init__(self, db_path=DB_PATH, min_score=0, rng=None, require_clue=False):
        if not os.path.exists(db_path):
            raise FileNotFoundError(f"{db_path} not found -- run `python3 build_db.py`")
        rng = rng or random.Random(0)
        # require_clue restricts the vocabulary to words that have a clue -- used
        # when generating seed puzzles so every filled entry has a clue.
        clue_filter = (
            "AND EXISTS (SELECT 1 FROM clues WHERE clues.answer_id = answers.id) "
            if require_clue else ""
        )
        conn = sqlite3.connect(db_path)
        rows = conn.execute(
            "SELECT answer, score, use_count FROM answers WHERE score >= ? "
            "AND length >= ? " + clue_filter,
            (min_score, MIN_LEN),
        ).fetchall()
        conn.close()

        self.score_of = {}
        by_len = {}
        for answer, score, use_count in rows:
            self.score_of[answer] = score
            by_len.setdefault(len(answer), []).append((answer, score, use_count))

        self.by_len = {}
        self.index = {}
        for length, entries in by_len.items():
            rng.shuffle(entries)  # randomize before the stable sort -> shuffled ties
            entries.sort(key=lambda e: (-e[1], -e[2]))  # score desc, then use_count
            words = [e[0] for e in entries]
            self.by_len[length] = words
            idx = {}
            for pos_i, word in enumerate(words):
                for j, letter in enumerate(word):
                    idx.setdefault((j, letter), set()).add(pos_i)
            self.index[length] = idx

    def _matching_positions(self, length, fixed):
        """Set of positions into by_len[length] matching all (pos, letter) in fixed."""
        idx = self.index.get(length)
        words = self.by_len.get(length)
        if not words:
            return set()
        if not fixed:
            return None  # sentinel: "all words of this length"
        sets = []
        for pos, letter in fixed:
            s = idx.get((pos, letter))
            if not s:
                return set()  # no word has this letter here
            sets.append(s)
        sets.sort(key=len)  # intersect smallest-first
        result = set(sets[0])
        for s in sets[1:]:
            result &= s
            if not result:
                break
        return result

    def count(self, length, fixed):
        positions = self._matching_positions(length, fixed)
        if positions is None:
            return len(self.by_len.get(length, ()))
        return len(positions)

    def candidates(self, length, fixed):
        """Words matching `fixed`, yielded best-first (by_len is pre-sorted)."""
        positions = self._matching_positions(length, fixed)
        words = self.by_len.get(length, [])
        if positions is None:
            yield from words
        else:
            # Iterate in by_len order (best-first) and keep matches.
            for pos_i in sorted(positions):
                yield words[pos_i]


def _fixed_letters(pattern):
    """[(pos, letter), ...] for the non-blank positions of a pattern."""
    return [(i, ch) for i, ch in enumerate(pattern) if ch != "_"]


# --------------------------------------------------------------------------- #
# Solver
# --------------------------------------------------------------------------- #

class NoFill(Exception):
    """Raised when the grid cannot be filled (exhausted or timed out)."""


class _Timeout(Exception):
    pass


class Filler:
    def __init__(self, grid, oracle, deadline=None, exclude=None):
        self.grid = grid
        self.oracle = oracle
        self.deadline = deadline
        self.assignment = {}   # slot_id -> word
        # words already "placed": pre-seeded with `exclude` so callers can keep
        # words globally unique across several fills (e.g. blocks of one puzzle).
        self._excluded = frozenset(exclude or ())
        self.used = set(self._excluded)
        self.nodes = 0

    # -- placing / unplacing a word in the grid -- #
    def _place(self, slot, word):
        newly_set = []
        for (r, c), ch in zip(slot.cells, word):
            if self.grid.letters[r][c] is None:
                self.grid.letters[r][c] = ch
                newly_set.append((r, c))
        self.assignment[slot.id] = word
        self.used.add(word)
        return newly_set

    def _unplace(self, slot, newly_set):
        for (r, c) in newly_set:
            self.grid.letters[r][c] = None
        self.used.discard(self.assignment.pop(slot.id))

    # -- heuristics -- #
    def _select_slot(self):
        """MRV: fewest current candidates; tie-break: most crossings."""
        best, best_key = None, None
        for slot in self.grid.slots:
            if slot.id in self.assignment:
                continue
            fixed = _fixed_letters(self.grid.pattern(slot))
            n = self.oracle.count(slot.length, fixed)
            key = (n, -len(self.grid.crossings[slot.id]))
            if best_key is None or key < best_key:
                best, best_key, best_n = slot, key, n
        return best, best_n

    def _forward_check(self, slot):
        """Every unassigned slot crossing `slot` must still have a candidate."""
        for (_i, other_id, _j) in self.grid.crossings[slot.id]:
            if other_id in self.assignment:
                continue
            other = self.grid.slots[other_id]
            fixed = _fixed_letters(self.grid.pattern(other))
            if self.oracle.count(other.length, fixed) == 0:
                return False
        return True

    def _tick(self):
        self.nodes += 1
        if self.deadline is not None and time.time() > self.deadline:
            raise _Timeout()

    def _solve(self):
        self._tick()
        if len(self.assignment) == len(self.grid.slots):
            return True
        slot, n = self._select_slot()
        if n == 0:
            return False
        fixed = _fixed_letters(self.grid.pattern(slot))
        for word in self.oracle.candidates(slot.length, fixed):
            if word in self.used:
                continue
            newly_set = self._place(slot, word)
            if self._forward_check(slot) and self._solve():
                return True
            self._unplace(slot, newly_set)
        return False


def fill(grid, db_path=DB_PATH, min_score=0, seed=0, max_seconds=30.0,
         max_restarts=8, require_clue=False, exclude=None):
    """Fill `grid` in place. Returns the assignment dict, or raises NoFill.

    Randomized restarts: each attempt reshuffles equal-score ties (via the
    oracle's seed) and runs a time-bounded backtracking search. A search that
    exhausts the space without a timeout proves the grid unsatisfiable and stops
    early; a timeout rolls over into the next attempt.
    """
    overall_deadline = time.time() + max_seconds
    for attempt in range(max_restarts):
        if time.time() >= overall_deadline:
            break
        oracle = WordOracle(db_path, min_score=min_score,
                            rng=random.Random(seed + attempt),
                            require_clue=require_clue)
        filler = Filler(grid, oracle, deadline=overall_deadline, exclude=exclude)
        try:
            if filler._solve():
                return dict(filler.assignment)
            # Complete search, no solution -> genuinely unsatisfiable.
            raise NoFill("no fill exists for this grid at the given min-score")
        except _Timeout:
            # Roll the partial assignment back and retry with new tie ordering.
            grid.__init__(grid.source_rows, min_slot_len=grid.min_slot_len,
                          allow_unchecked=grid.allow_unchecked)
            continue
    raise NoFill(f"no fill found within {max_seconds:g}s")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def _read_template(path):
    with open(path, encoding="utf-8") as f:
        rows = [line.rstrip("\n") for line in f]
    return [r for r in rows if r.strip() != ""]


def _entries(grid, assignment):
    across, down = [], []
    for slot in grid.slots:
        word = assignment[slot.id]
        (across if slot.direction == "A" else down).append((slot, word))
    return across, down


def main(argv=None):
    ap = argparse.ArgumentParser(description="Fill a crossword grid from crossword.db")
    ap.add_argument("grid", help="path to a grid template (see module docstring)")
    ap.add_argument("--db", default=DB_PATH, help="path to crossword.db")
    ap.add_argument("--min-score", type=int, default=0,
                    help="only use words scoring at least this (default: 0)")
    ap.add_argument("--seed", type=int, default=0, help="RNG seed (reproducible fills)")
    ap.add_argument("--max-seconds", type=float, default=30.0,
                    help="time budget before giving up (default: 30)")
    args = ap.parse_args(argv)

    rows = _read_template(args.grid)
    grid = Grid(rows)

    t0 = time.time()
    try:
        assignment = fill(grid, db_path=args.db, min_score=args.min_score,
                          seed=args.seed, max_seconds=args.max_seconds)
    except NoFill as e:
        print(f"FAILED: {e}", file=sys.stderr)
        return 1

    elapsed = time.time() - t0

    # Look up scores of the placed words for display.
    conn = sqlite3.connect(args.db)
    scores = dict(conn.execute(
        "SELECT answer, score FROM answers WHERE answer IN (%s)"
        % ",".join("?" * len(assignment)),
        list(assignment.values()),
    ).fetchall())
    conn.close()

    print(grid.render())
    print()
    across, down = _entries(grid, assignment)
    for label, entries in (("Across", across), ("Down", down)):
        print(label + ":")
        for slot, word in entries:
            r, c = slot.cells[0]
            print(f"  ({r},{c}) {word}  [score {scores.get(word, '?')}]")
        print()
    print(f"filled {len(assignment)} slots in {elapsed:.2f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
