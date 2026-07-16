#!/usr/bin/env python3
"""Tests for the app-data exporter (export_app_data.py).

Run with:
    python3 test_export.py
    python3 -m unittest test_export

Verifies the exported entries and seed puzzles conform to what the crossword4ipad
app decodes and validates.
"""

import sqlite3
import unittest

import export_app_data as X
import fill


class EntriesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        conn = sqlite3.connect(X.DB_PATH)
        cls.entries = X.build_entries(conn)
        conn.close()

    def test_nonempty(self):
        self.assertGreater(len(self.entries), 100)

    def test_shape(self):
        for e in self.entries:
            self.assertEqual(set(e), {"answer", "clue", "score"})
            self.assertIsInstance(e["answer"], str)
            self.assertTrue(e["clue"].strip(), f"empty clue for {e['answer']}")
            self.assertIsInstance(e["score"], int)
            self.assertEqual(e["answer"], e["answer"].upper())

    def test_unique_answers(self):
        answers = [e["answer"] for e in self.entries]
        self.assertEqual(len(answers), len(set(answers)))


class SeedPuzzleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = sqlite3.connect(X.DB_PATH)
        cls.clues = X.clue_map(cls.conn)
        cls.puzzles = X.build_seed_puzzles(cls.conn)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def test_generated_all_nine(self):
        # 3 sizes x 3 difficulties, all fillable from the clued vocabulary.
        self.assertEqual(len(self.puzzles), 9)

    def test_each_passes_app_validation(self):
        for p in self.puzzles:
            puzzle = dict(p, clueBank=p["clues"])
            errors = X.validate_puzzle(puzzle, self.clues)
            self.assertEqual(errors, [], f"{p['sourceName']}: {errors}")

    def test_dimensions_and_alphabet(self):
        for p in self.puzzles:
            self.assertEqual(len(p["solutionRows"]), p["size"])
            for row in p["solutionRows"]:
                self.assertEqual(len(row), p["size"])
                self.assertTrue(all(ch == "#" or "A" <= ch <= "Z" for ch in row))

    def test_difficulty_values(self):
        for p in self.puzzles:
            self.assertIn(p["difficulty"], ("easy", "medium", "hard"))

    def test_every_answer_is_a_real_clued_word(self):
        for p in self.puzzles:
            across, down = X.extract_entries(p["solutionRows"])
            for answer in set(across) | set(down):
                self.assertIn(answer, self.clues, f"{answer} has no clue")
                self.assertEqual(p["clues"].get(answer), self.clues[answer])

    def test_no_answer_both_across_and_down(self):
        for p in self.puzzles:
            across, down = X.extract_entries(p["solutionRows"])
            self.assertEqual(set(across) & set(down), set(), p["sourceName"])


class ExtractEntriesTests(unittest.TestCase):
    def test_runs_over_length_one(self):
        rows = ["HEART#####", "O#N#H#####", "TIGER#####", "E#E#E#####",
                "LARGE#####", "#####TABLE", "#####R#R#V", "#####ALIVE",
                "#####I#N#N", "#####NIGHT"]
        across, down = X.extract_entries(rows)
        self.assertIn("HEART", across)
        self.assertIn("HOTEL", down)
        self.assertIn("TABLE", across)
        # Single unchecked cells (length 1) are not entries.
        self.assertNotIn("O", across + down)


if __name__ == "__main__":
    unittest.main()
