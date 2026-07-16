#!/usr/bin/env python3
"""Build crossword.db from schema.sql and the CSV seed files in data/.

Reproducible and idempotent: deletes any existing crossword.db and rebuilds it
from scratch from the CSV seeds in data/ plus any bundled word lists in
wordlists/. Uses only the Python standard library (sqlite3 + csv), so no
external dependencies and no sqlite3 CLI are required.

Usage:
    python3 build_db.py
"""

import csv
import glob
import os
import sqlite3
import sys

import import_wordlist

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(HERE, "crossword.db")
SCHEMA_PATH = os.path.join(HERE, "schema.sql")
DATA_DIR = os.path.join(HERE, "data")
WORDLISTS_DIR = os.path.join(HERE, "wordlists")


def read_csv(name):
    with open(os.path.join(DATA_DIR, name), newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def build():
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")

    with open(SCHEMA_PATH, encoding="utf-8") as f:
        conn.executescript(f.read())

    # Sources
    sources = read_csv("sources.csv")
    conn.executemany(
        "INSERT INTO sources (abbrev, name) VALUES (:abbrev, :name)", sources
    )
    source_id = {
        abbrev: sid
        for sid, abbrev in conn.execute("SELECT id, abbrev FROM sources")
    }

    # Answers (length is derived from the answer text)
    answers = read_csv("answers.csv")
    conn.executemany(
        "INSERT INTO answers (answer, length, score) VALUES (?, ?, ?)",
        [
            (row["answer"].strip().upper(),
             len(row["answer"].strip()),
             int(row["score"]))
            for row in answers
        ],
    )
    answer_id = {
        answer: aid
        for aid, answer in conn.execute("SELECT id, answer FROM answers")
    }

    # Clues
    clues = read_csv("clues.csv")
    clue_rows = []
    for row in clues:
        ans = row["answer"].strip().upper()
        if ans not in answer_id:
            print(f"WARNING: clue references unknown answer {ans!r}; skipped",
                  file=sys.stderr)
            continue
        clue_rows.append((
            answer_id[ans],
            source_id.get(row["source"].strip()),
            row["clue"].strip(),
            (row.get("pub_date") or "").strip() or None,
            (row.get("day_of_week") or "").strip() or None,
        ))
    conn.executemany(
        "INSERT INTO clues (answer_id, source_id, clue, pub_date, day_of_week) "
        "VALUES (?, ?, ?, ?, ?)",
        clue_rows,
    )

    # Merge any bundled word lists (wordlists/*.owl, *.txt) into `answers`.
    # These are plain/scored word lists that enlarge the fill vocabulary; they
    # upsert, so the curated CSV seed's scores win only where they don't overlap.
    wordlist_files = sorted(
        glob.glob(os.path.join(WORDLISTS_DIR, "*.owl"))
        + glob.glob(os.path.join(WORDLISTS_DIR, "*.txt"))
    )
    for path in wordlist_files:
        stats = import_wordlist.import_file(
            conn, path, default_score=50, update_existing=False)
        print(f"  wordlist {os.path.basename(path)}: "
              f"+{stats['upserted']} upserted, "
              f"{stats['skipped_invalid']} skipped")

    # Curated entries: answer,score,clue. These are the app-quality words with
    # real clues. Their scores WIN over the bulk word list (update on conflict),
    # and each contributes a clue so the app-data export has clue coverage.
    curated = read_csv("curated_entries.csv")
    conn.executemany(
        "INSERT INTO answers (answer, length, score) VALUES (?, ?, ?) "
        "ON CONFLICT(answer) DO UPDATE SET score = excluded.score, "
        "length = excluded.length",
        [(r["answer"].strip().upper(), len(r["answer"].strip()), int(r["score"]))
         for r in curated],
    )
    curated_answer_id = {
        answer: aid
        for aid, answer in conn.execute("SELECT id, answer FROM answers")
    }
    conn.executemany(
        "INSERT INTO clues (answer_id, source_id, clue) VALUES (?, NULL, ?)",
        [(curated_answer_id[r["answer"].strip().upper()], r["clue"].strip())
         for r in curated],
    )
    print(f"  curated_entries.csv: {len(curated)} entries (scores + clues)")

    # Derive use_count from the number of clues on record per answer.
    import_wordlist.recompute_use_count(conn)

    conn.commit()

    # Summary
    counts = {
        t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        for t in ("sources", "answers", "clues")
    }
    conn.close()

    print(f"Built {os.path.relpath(DB_PATH, HERE)}")
    for table, n in counts.items():
        print(f"  {table:8} {n:5d} rows")


if __name__ == "__main__":
    build()
