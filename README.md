# Sliding 15-Puzzle Blitz: Fastest Solver

[![make.fun · u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012](https://make.fun/badge/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012.svg)](https://make.fun/bounty/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012)
[![rank](https://make.fun/badge/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012/qingwaUU/sliding-15-puzzle-blitz-solver/rank.svg)](https://make.fun/bounty/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012)
[![reward](https://make.fun/badge/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012/qingwaUU/sliding-15-puzzle-blitz-solver/reward.svg)](https://make.fun/bounty/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012)

Entry for the make.fun bounty
[u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012](https://make.fun/bounty/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012).

`main.py` reads the single file in `/input` (1-14 boards, 4 lines of 4
space-separated integers 0-15 each, no separators) and writes
`/output/<id>.out` with the proven optimal move count of each board,
one per line, in order.

## How it works

- **Heuristic:** disjoint additive pattern databases over two base
  partitions of the 15 tiles into three groups of five,
  `(2,3,4,7,8) (1,5,6,9,10) (11,12,13,14,15)` and
  `(1,2,3,4,5) (6,7,8,9,10) (11,12,13,14,15)`, each also read
  transposed (four partition sums, heuristic is their maximum). Each
  group's table gives, for every placement of its tiles, the minimum
  number of moves of that group's tiles needed to bring them home,
  minimised over the blank position ("folded" over the blank, goal
  blank not pinned), which never overestimates the optimum.
- **Tables:** precomputed offline by `gen.c` (0-1 BFS over each
  group's abstract state space, then folded over the blank) and
  packed by `pack_tables.py` into `tables.txt`: the five unique
  2^20-byte tables (the partitions share the bottom group)
  lzma-compressed and base64-encoded as plain text, about 0.54 MB,
  so the whole repository stays well under the competition's 1 MiB
  source-text cap. The solver only decodes it at startup; it never
  builds tables at runtime.
- **Search:** A* ordered by (f = g + h, deepest first) over a heap,
  with a transposition table. Deepest-first among equal f opens
  roughly 1.7x fewer boards than the previous version's
  newest-first bucket stack on practice-shaped boards. The folded
  heuristic is admissible but not consistent, so a heap (not
  f-buckets) keeps expansion in nondecreasing f order and boards
  reopen when reached with a smaller g. Nodes are lean: packed
  blank/previous/g, one index list, values and partition sums
  packed into integers, per-(tile, blank) transition constants
  precomputed and the four reading updates unrolled. The first
  time the goal is generated from a smallest-f board, its g is the
  proven optimum: no early stopping, no guessed bound, no time
  cutoff, fully deterministic.

Pure Python standard library, no network.

## Local check

```sh
printf '2 3 7 4\n1 5 0 8\n9 6 10 12\n13 14 11 15\n' | python3 -P -s main.py
# 9
```
