#!/usr/bin/env python3
"""Tests for the crossword fill engine (fill.py).

Run with:
    python3 test_fill.py
    python3 -m unittest

Exercises grid parsing/validation, the word oracle's pattern matching, and an
end-to-end fill (validity + determinism + the unsatisfiable path) against the
committed crossword.db.
"""

import os
import sqlite3
import unittest

import fill
from fill import Grid, WordOracle, NoFill, _fixed_letters

DB = fill.DB_PATH


def _db_has(word):
    conn = sqlite3.connect(DB)
    n = conn.execute("SELECT COUNT(*) FROM answers WHERE answer = ?", (word,)).fetchone()[0]
    conn.close()
    return n == 1


class GridModelTests(unittest.TestCase):
    def test_open_4x4_slots_and_crossings(self):
        g = Grid(["....", "....", "....", "...."])
        self.assertEqual(len(g.slots), 8)  # 4 across + 4 down
        across = [s for s in g.slots if s.direction == "A"]
        down = [s for s in g.slots if s.direction == "D"]
        self.assertEqual(len(across), 4)
        self.assertEqual(len(down), 4)
        self.assertTrue(all(s.length == 4 for s in g.slots))
        # Every cell of the top across slot crosses a distinct down slot.
        top = across[0]
        self.assertEqual(len(g.crossings[top.id]), 4)
        crossed = {other_id for (_i, other_id, _j) in g.crossings[top.id]}
        self.assertEqual(len(crossed), 4)

    def test_pattern_reads_placed_letters(self):
        g = Grid(["CAT.", "....", "....", "...."])
        across0 = next(s for s in g.slots if s.direction == "A")
        self.assertEqual(g.pattern(across0), "CAT_")

    def test_short_run_is_rejected(self):
        # Row 1 has a length-2 white run (cols 0-1) -> invalid.
        with self.assertRaises(ValueError):
            Grid(["....", "..#.", "....", "...."])

    def test_uneven_width_is_rejected(self):
        with self.assertRaises(ValueError):
            Grid(["....", "..."])


class WordOracleTests(unittest.TestCase):
    def test_pattern_match_count_and_membership(self):
        oracle = WordOracle(DB, min_score=0)
        fixed = _fixed_letters("O__O")  # length-4 words starting and ending in O
        cands = list(oracle.candidates(4, fixed))
        # These are all in the committed seed data and match O__O.
        for w in ("OREO", "OLEO", "ONTO", "OTTO"):
            self.assertIn(w, cands)
        # Count agrees with the candidate list, and every candidate matches.
        self.assertEqual(oracle.count(4, fixed), len(cands))
        self.assertTrue(all(len(w) == 4 and w[0] == "O" and w[3] == "O" for w in cands))

    def test_candidates_are_best_first(self):
        oracle = WordOracle(DB, min_score=0)
        scores = [oracle.score_of[w] for w in oracle.candidates(4, _fixed_letters("O__O"))]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_min_score_filters(self):
        low = WordOracle(DB, min_score=0)
        high = WordOracle(DB, min_score=100)
        self.assertGreater(sum(len(v) for v in low.by_len.values()),
                           sum(len(v) for v in high.by_len.values()))


class FillEndToEndTests(unittest.TestCase):
    GRID = ["....", "....", "....", "...."]

    def _assert_valid_fill(self, grid, assignment):
        self.assertEqual(len(assignment), len(grid.slots))  # every slot filled
        words = list(assignment.values())
        self.assertEqual(len(words), len(set(words)))       # no repeated entries
        for slot in grid.slots:
            word = assignment[slot.id]
            self.assertTrue(_db_has(word), f"{word} not in answers")
            # Placed letters in the grid spell the assigned word.
            spelled = "".join(grid.letters[r][c] for (r, c) in slot.cells)
            self.assertEqual(spelled, word)

    def test_fills_open_4x4(self):
        g = Grid(self.GRID)
        assignment = fill.fill(g, db_path=DB, seed=1, max_seconds=15)
        self._assert_valid_fill(g, assignment)

    def test_deterministic_with_seed(self):
        g1 = Grid(self.GRID)
        a1 = fill.fill(g1, db_path=DB, seed=5, max_seconds=15)
        g2 = Grid(self.GRID)
        a2 = fill.fill(g2, db_path=DB, seed=5, max_seconds=15)
        self.assertEqual(a1, a2)

    def test_unsatisfiable_raises(self):
        g = Grid(self.GRID)
        with self.assertRaises(NoFill):
            fill.fill(g, db_path=DB, min_score=100, max_seconds=5)


if __name__ == "__main__":
    if not os.path.exists(DB):
        raise SystemExit("crossword.db missing -- run `python3 build_db.py` first")
    unittest.main()
