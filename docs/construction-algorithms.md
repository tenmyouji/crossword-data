# How crosswords are constructed (and how it maps to this database)

Research notes on crossword construction algorithms, written to inform any future
puzzle-generation work in this repo. No fill engine is built yet — this document
is the "understand it well first" step. Where it matters, it points at the
existing `crossword.db` schema (see [`../schema.sql`](../schema.sql)).

## Two separate problems

Constructing a crossword is really two problems, and only the second is
algorithmically hard:

1. **Grid design** — where the black squares go. This is mostly *convention*, not
   computation. Standard American rules:
   - 180° rotational symmetry (the grid looks the same upside down).
   - Every white cell belongs to **both** an Across and a Down word.
   - Minimum word length 3 (no two-letter words).
   - All white cells form a single connected region.
   - Word-count caps (e.g. ≤ 78 for a themed 15×15 New York Times grid).

   Grids are usually human-designed or drawn from templates; a theme (the long
   marquee answers) is placed first.

2. **Grid fill** — given a fixed pattern of white/black cells, assign a letter to
   every white cell so that *every* Across and Down run of cells spells a real,
   acceptable word. This is the hard part, and the rest of this document is about
   it.

## Grid fill is a Constraint Satisfaction Problem (CSP)

The seminal treatment is **Ginsberg, Frank, Halpin & Torrance, *Search Lessons
Learned from Crossword Puzzles*, AAAI 1990** — crossword fill has been a standard
CSP benchmark ever since.

Model it as:

- **Variables** = the *slots* (maximal runs of white cells, one per Across word
  and one per Down word).
- **Domains** = the words that could go in a slot. The only *unary* constraint is
  length: a 5-cell slot can hold only 5-letter words. Filtering the domain to the
  right length is called enforcing **node (unary) consistency**.
- **Constraints** = wherever an Across slot and a Down slot cross, they share one
  cell, so they must agree on the letter at that position. These are *binary*
  constraints; enforcing them is **arc consistency**.

### A tiny worked example

```
 # . . . #        Across slots:  A1 = row0 cols1-3 (len 3)
 . . . . .                       A2 = row1 cols0-4 (len 5)
 # . . . #        Down slots:    D1 = col1 rows0-1 (len 2)  ← too short in a real grid
```

If we place `CAT` in A1, then the crossing Down slots are constrained: whatever
word fills the Down slot through A1's `C` must start with `C`, the one through `A`
must have `A` at that row, and so on. Placing a word immediately shrinks the
domains of every slot it crosses.

## The search algorithm

The workhorse is **backtracking search**: pick a slot, choose a word for it,
recurse; if you get stuck, undo and try another word. Naive backtracking is far
too slow — the heuristics below are what make it practical, and each maps onto a
lesson from the CSP literature.

### Variable ordering — MRV (most-constrained slot first)

At each step, fill the slot with the **fewest remaining candidate words**
("Minimum Remaining Values"). Intuition: tackle the hardest slot while you still
have freedom elsewhere, so you discover dead ends early instead of after a lot of
wasted work. Ties are often broken by "most crossings" (the slot that constrains
the most others).

### Value ordering — score first, then least-constraining

Among the candidate words for the chosen slot, try them **best-quality first**
(highest score — see the scoring section) and, secondarily, **least-constraining-
value (LCV)**: prefer the word that leaves its crossing slots with the most
options open. Score-first gives *good* fill; LCV reduces the chance of painting
yourself into a corner.

### Constraint propagation — forward checking / AC-3

After placing a word, don't just hope — **propagate**. Forward checking removes,
from each crossing slot's domain, every word that no longer fits the newly placed
letters. Full **arc consistency (AC-3)** goes further and cascades: if pruning
slot X's domain changes it, re-check X's neighbors, and so on. If any slot's
domain becomes **empty**, this partial fill cannot succeed — backtrack now rather
than descending further. Ginsberg's experiments found directional arc consistency
more effective than heavier lookahead here.

### Smarter backtracking — backjumping

When a slot has no viable word, plain (chronological) backtracking undoes the
*most recent* choice, which is often irrelevant. **Backjumping** instead jumps
back to the choice that actually caused the conflict, skipping pointless retries.
Ginsberg reports backjumping clearly beats chronological backtracking on
crosswords.

### Escaping dead ends — randomization & restarts

Hard grids (dense corners, lots of long crossings) can trap even a good search.
Practical fillers add **randomized restarts** — abandon a stuck search and retry
with a different word order — and some frame the whole thing as optimization
(simulated annealing / min-conflicts) rather than pure backtracking.

## The inner loop is a pattern lookup — and it's exactly this database

Every one of the steps above leans on one primitive operation:

> Given a partially filled slot, find all acceptable words that match it.

A partial slot is a **pattern** like `C_O__` (`_` = any letter). So the core query
is "length-5 words matching `C_O__`, best first" — which in this repo is literally:

```sql
SELECT answer, score
FROM answers
WHERE length = 5 AND answer LIKE 'C_O__'
ORDER BY score DESC, use_count DESC;
```

Dedicated construction software makes this lookup fast by **indexing words by
`(length, position, letter)`** — e.g. a bitset of "all 5-letter words with `O` in
position 3" — and intersecting those bitsets across the known letters. Our
`answers(length)` index plus `LIKE` is the SQL equivalent; for a large word list
one would precompute position/letter indexes (or bit-parallel masks) to match the
speed the backtracking loop needs.

## What makes a fill *good*, not merely valid

A grid can be 100% valid words and still be a bad puzzle if it's full of obscure
"crosswordese." Quality is handled with **scores**.

- Every word carries a **quality score**. Common conventions: a **0–100** scale,
  or discrete tiers like **60 / 50 / 25 / 5**. Roughly: **50 ≈ "I wouldn't
  hesitate to use this,"** 25 ≈ "acceptable," and low scores mark tired or obscure
  entries you'd rather avoid.
- Setting a **minimum word score** bans obscure fill outright — the filler simply
  never considers words below the threshold.
- Because value ordering tries high scores first, the search naturally prefers
  lively fill and only reaches for weaker words when a corner forces it.
- **Word-list size and curation dominate outcomes.** A tiny list makes many grids
  unfillable; serious constructors maintain **100k–400k+ scored entries** and
  keep curating them. (This repo ships only a ~60-word illustrative seed — see
  [`wordlists.md`](wordlists.md) for importing a real list.)

In this repo the score lives on `answers.score`, and `use_count` (how often a word
has been clued) is a secondary popularity signal for tie-breaking.

## How this maps to `crossword.db`

| CSP concept | In this database |
|-------------|------------------|
| Domain of a slot | rows of `answers` filtered by `length` |
| Node/length consistency | `WHERE length = ?` |
| Pattern match of a partial slot | `AND answer LIKE ?` (`_` wildcards) |
| Value ordering weight | `ORDER BY score DESC, use_count DESC` |
| Minimum-score gate | `AND score >= ?` |

So the database already provides the **domains, the pattern-matching primitive,
and the value-ordering signal**. What it does *not* contain — and what a fill
engine would add — is below.

## The fill engine — implemented in `fill.py`

The engine described above is built in [`../fill.py`](../fill.py). Each concept
maps to a specific piece of code:

| Concept in this doc | Where it lives in `fill.py` |
|---------------------|-----------------------------|
| Grid / slot model, crossing graph | `Grid` (`_extract_slots`, `_build_crossings`) |
| Domain oracle, `(length, position, letter)` index | `WordOracle` (`index`, `_matching_positions`) |
| Pattern of a partial slot (`C_O__`) | `Grid.pattern` |
| Backtracking search | `Filler._solve` |
| MRV variable ordering | `Filler._select_slot` (fewest candidates; tie-break most crossings) |
| Score-biased value ordering | `WordOracle` pre-sorts each length best-first; ties shuffled by seed |
| Forward checking | `Filler._forward_check` |
| Randomized restarts + time budget | `fill()` (reshuffles ties per attempt, bounded by `--max-seconds`) |
| No repeated entries | `Filler.used` |

Backjumping is **not** implemented — MRV + forward checking is enough for the
grids this word list supports; it's the natural next optimization for harder
grids.

Run it:

```sh
python3 fill.py grids/square4.txt --seed 1
python3 fill.py grids/rect45.txt --seed 7 --min-score 25
```

### Word-list size is the binding constraint (as predicted)

The scoring section above claims word-list size dominates fill feasibility — and
the engine demonstrates it concretely. With the bundled ~5k-word list (only 11
three-letter words), the solver fills small open grids (4×4, 4×5 word squares)
but **proves no fill exists** for a 5×5 or a denser 7×7: the mutual interlock of
many equal-length words exceeds what 5,000 common words can satisfy. This is not
an engine limitation — the search is complete — it's the word list. Importing a
larger scored list (see [`wordlists.md`](wordlists.md)) is what unlocks bigger,
black-squared grids; the fill engine is ready for it.

## References

- Ginsberg, Frank, Halpin & Torrance. *Search Lessons Learned from Crossword
  Puzzles.* AAAI 1990. https://cdn.aaai.org/AAAI/1990/AAAI90-032.pdf
- Anbulagan & Botea. *Crossword Puzzles as a Constraint Problem.* CP 2008.
  https://users.cecs.anu.edu.au/~anbu/papers/CP08.pdf
- Crossword Compiler — *Filling Words in a Grid* (autofill, scores, minimum
  score). https://www.crossword-compiler.com/en/help/html/gridfilling.htm
- Harvard CS50 AI — crossword generation as a CSP (backtracking + arc
  consistency). https://cs50.harvard.edu/ai/projects/3/crossword/
- Scored word lists: Spread the Wordlist (https://www.spreadthewordlist.com/),
  Peter Broda's word list, gregpoulos/crossword-owl, christophsjones/crossword-wordlist.
  See [`wordlists.md`](wordlists.md) for details and licensing.
