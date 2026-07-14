#!/usr/bin/env python3
"""Import a scored word list into crossword.db's `answers` table.

Accepts the de-facto standard construction-software format -- one entry per line,
either:

    WORD;SCORE      e.g.  CROSSWORD;60
    WORD            (score defaults to --default-score)

Whitespace and blank/comment (#) lines are ignored. Words are normalized to
uppercase A-Z; entries shorter than 3 letters or containing non-letters are
skipped (crossword fill has no 1-2 letter slots and answers are letters only).

Entries are UPSERTed: a new word is inserted, an existing word's score is updated
to the imported value. Clues are never touched. After import, `use_count` is
recomputed from the `clues` table (matching build_db.py).

Usage:
    python3 import_wordlist.py path/to/list.txt
    python3 import_wordlist.py list.txt --default-score 50 --min-score 25
    python3 import_wordlist.py https://example.com/list.txt   # http(s) URL ok

The core `import_file()` function is reused by build_db.py to bundle word lists
into a reproducible build. Uses only the Python standard library.
"""

import argparse
import os
import re
import sqlite3
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(HERE, "crossword.db")

ALPHA_RE = re.compile(r"^[A-Z]+$")


def _open_source(path_or_url):
    """Yield raw text lines from a local file or an http(s) URL."""
    if path_or_url.startswith(("http://", "https://")):
        with urllib.request.urlopen(path_or_url) as resp:  # noqa: S310
            for raw in resp:
                yield raw.decode("utf-8", errors="replace")
    else:
        with open(path_or_url, encoding="utf-8") as f:
            yield from f


def _parse(lines, default_score, min_score):
    """Parse raw lines into cleaned (WORD, score) rows plus skip counters.

    Returns (rows, skipped_invalid, skipped_lowscore).
    """
    rows = []
    skipped_invalid = skipped_lowscore = 0
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ";" in line:
            word, _, score_str = line.partition(";")
            word, score_str = word.strip(), score_str.strip()
            try:
                score = int(float(score_str)) if score_str else default_score
            except ValueError:
                score = default_score
        else:
            word, score = line, default_score

        word = word.upper()
        if len(word) < 3 or not ALPHA_RE.match(word):
            skipped_invalid += 1
            continue
        score = max(0, min(100, score))  # respect the schema's 0-100 CHECK
        if score < min_score:
            skipped_lowscore += 1
            continue
        rows.append((word, len(word), score))
    return rows, skipped_invalid, skipped_lowscore


def import_file(conn, source, default_score=50, min_score=0, update_existing=True):
    """Upsert one word-list source into an open connection's `answers` table.

    With update_existing=True (default, used by the CLI) an already-present word's
    score is overwritten by the imported value. With update_existing=False (used
    by build_db.py for bundled bulk lists) existing rows are left untouched, so
    curated seed scores are preserved and the list only fills gaps.

    Does not commit and does not recompute use_count -- the caller owns those so
    multiple imports can be batched. Returns a stats dict.
    """
    rows, skipped_invalid, skipped_lowscore = _parse(
        _open_source(source), default_score, min_score
    )
    conflict = (
        "DO UPDATE SET score = excluded.score, length = excluded.length"
        if update_existing else "DO NOTHING"
    )
    conn.executemany(
        f"INSERT INTO answers (answer, length, score) VALUES (?, ?, ?) "
        f"ON CONFLICT(answer) {conflict}",
        rows,
    )
    return {
        "upserted": len(rows),
        "skipped_invalid": skipped_invalid,
        "skipped_lowscore": skipped_lowscore,
    }


def recompute_use_count(conn):
    """Keep use_count consistent with the clues table (as build_db.py does)."""
    conn.execute(
        "UPDATE answers SET use_count = "
        "(SELECT COUNT(*) FROM clues WHERE clues.answer_id = answers.id)"
    )


def main(argv=None):
    ap = argparse.ArgumentParser(description="Import a scored word list into crossword.db")
    ap.add_argument("source", help="path or http(s) URL to a WORD;SCORE list")
    ap.add_argument("--default-score", type=int, default=50,
                    help="score for entries with no explicit score (default: 50)")
    ap.add_argument("--min-score", type=int, default=0,
                    help="skip entries scoring below this (default: 0)")
    ap.add_argument("--db", default=DB_PATH, help="path to the SQLite db")
    args = ap.parse_args(argv)

    if not os.path.exists(args.db):
        sys.exit(f"error: {args.db} not found -- run `python3 build_db.py` first")

    conn = sqlite3.connect(args.db)
    conn.execute("PRAGMA foreign_keys = ON")
    before = conn.execute("SELECT COUNT(*) FROM answers").fetchone()[0]

    stats = import_file(conn, args.source, args.default_score, args.min_score)
    recompute_use_count(conn)
    conn.commit()
    after = conn.execute("SELECT COUNT(*) FROM answers").fetchone()[0]
    conn.close()

    print(f"Imported from {args.source}")
    print(f"  processed (upserted) : {stats['upserted']}")
    print(f"  skipped (invalid)    : {stats['skipped_invalid']}")
    print(f"  skipped (< min-score): {stats['skipped_lowscore']}")
    print(f"  answers rows: {before} -> {after}  (+{after - before} new)")


if __name__ == "__main__":
    main()
