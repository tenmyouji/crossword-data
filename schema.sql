-- crossword-data: constructor's clue/answer word-list schema
-- SQLite. Build with: python3 build_db.py
--
-- Purpose: a reference database of answer words with their historical clues,
-- lengths, and usage frequency -- used for crossword construction and autofill.

PRAGMA foreign_keys = ON;

-- Clue publishers / sources (e.g. New York Times, LA Times).
CREATE TABLE sources (
    id      INTEGER PRIMARY KEY,
    name    TEXT NOT NULL,
    abbrev  TEXT NOT NULL UNIQUE
);

-- The word list: one row per unique fill word.
--   answer    uppercase, letters only (A-Z)
--   length    number of letters (derived at build time)
--   score     constructor quality rating, 0-100 (higher = better fill)
--   use_count number of clues on record (derived at build time)
CREATE TABLE answers (
    id         INTEGER PRIMARY KEY,
    answer     TEXT NOT NULL UNIQUE,
    length     INTEGER NOT NULL,
    score      INTEGER NOT NULL DEFAULT 50,
    use_count  INTEGER NOT NULL DEFAULT 0,
    CHECK (answer = upper(answer)),
    CHECK (score BETWEEN 0 AND 100)
);

-- Historical clues: many per answer, optionally attributed to a source/date.
--   day_of_week  NYT-style difficulty proxy (Mon easiest ... Sat hardest)
CREATE TABLE clues (
    id           INTEGER PRIMARY KEY,
    answer_id    INTEGER NOT NULL REFERENCES answers(id) ON DELETE CASCADE,
    source_id    INTEGER REFERENCES sources(id) ON DELETE SET NULL,
    clue         TEXT NOT NULL,
    pub_date     TEXT,   -- ISO 8601 date (YYYY-MM-DD), nullable
    day_of_week  TEXT    -- nullable
);

-- Indexes for the common query patterns.
CREATE INDEX idx_answers_length ON answers(length);
CREATE INDEX idx_answers_score  ON answers(score);
CREATE INDEX idx_clues_answer   ON clues(answer_id);
CREATE INDEX idx_clues_source   ON clues(source_id);
CREATE INDEX idx_clues_pub_date ON clues(pub_date);

-- Convenience view for browsing / autofill ranking.
CREATE VIEW answer_summary AS
SELECT
    a.answer,
    a.length,
    a.score,
    a.use_count,
    COUNT(c.id)                  AS clue_count,
    COUNT(DISTINCT c.source_id)  AS source_count
FROM answers a
LEFT JOIN clues c ON c.answer_id = a.id
GROUP BY a.id;
