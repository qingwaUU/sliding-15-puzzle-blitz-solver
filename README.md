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

- **Heuristic:** disjoint additive pattern databases over one
  partition of the 15 tiles into three groups of five,
  `(2,3,4,7,8) (1,5,6,9,10) (11,12,13,14,15)`, read as-is and
  transposed (two partition sums; the heuristic is their maximum).
  Each group's table gives, for every placement of its tiles, the
  minimum number of moves of that group's tiles needed to bring them
  home, minimised over the blank position ("folded" over the blank,
  goal blank not pinned), which never overestimates the optimum and
  is consistent: each partition sum changes by at most one per move.
- **Tables:** precomputed offline by `gen.c` (0-1 BFS over each
  group's abstract state space, then folded over the blank) and
  packed by `pack_tables.py` into `tables.txt`: the three
  2^20-byte tables zlib-compressed and base64-encoded as plain
  text, about 0.74 MB, so the whole repository stays under the
  competition's 1 MiB source-text cap and unpacking costs about
  20 ms. The solver only decodes it at startup; it never builds
  tables at runtime.
- **Search:** A* over a bucket queue keyed by (f = g + h, deepest
  first) -- consistency makes a child's f never drop below its
  parent's, so buckets reproduce the heap order with O(1) push/pop
  -- with a transposition table. Nodes are lean: board, packed
  blank/previous/g, the six group indices packed into one integer,
  and the two partition sums packed into one integer; per-(tile,
  blank) transition constants are precomputed and the two reading
  updates are unrolled. Two readings expand about 1.4x as many
  boards as four but do half the table work per child, which
  measured faster overall on hard practice boards. The first time
  the goal is generated from a smallest-f board, its g is the
  proven optimum: no early stopping, no guessed bound, no time
  cutoff, fully deterministic.

Pure Python standard library, no network.

## Local check

```sh
printf '2 3 7 4\n1 5 0 8\n9 6 10 12\n13 14 11 15\n' | python3 -P -s main.py
# 9
```
