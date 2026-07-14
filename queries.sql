-- Example constructor queries for crossword.db
-- Run one with, e.g.:
--   python3 -c "import sqlite3;[print(r) for r in sqlite3.connect('crossword.db').execute(open('/dev/stdin').read())]" < query.sql
-- or copy a statement into a python3 -c one-liner (see README).

-- 1. Pattern match a partially filled slot, best fills first.
--    _ is any single letter. Here: 5 letters, C in pos 1, O in pos 3.
SELECT answer, score
FROM answers
WHERE length = 5 AND answer LIKE 'C_O__'
ORDER BY score DESC, use_count DESC;

-- 2. Top-scored fills of a given length (great starting seeds).
SELECT answer, score
FROM answers
WHERE length = 5
ORDER BY score DESC
LIMIT 20;

-- 3. Most-clued answers (workhorse fill).
SELECT answer, length, use_count
FROM answers
ORDER BY use_count DESC, answer
LIMIT 20;

-- 4. All historical clues for a specific word.
SELECT s.abbrev, c.clue, c.pub_date, c.day_of_week
FROM clues c
LEFT JOIN sources s ON s.id = c.source_id
JOIN answers a ON a.id = c.answer_id
WHERE a.answer = 'OREO'
ORDER BY c.pub_date;

-- 5. Browse via the summary view (answer, score, how many clues/sources).
SELECT * FROM answer_summary
ORDER BY score DESC
LIMIT 20;

-- 6. Likely-hard entries: clues that ran late in the week (Fri/Sat).
SELECT a.answer, c.clue, c.day_of_week
FROM clues c
JOIN answers a ON a.id = c.answer_id
WHERE c.day_of_week IN ('Fri', 'Sat')
ORDER BY a.answer;
