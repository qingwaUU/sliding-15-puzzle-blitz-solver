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

- **Heuristic:** two disjoint additive pattern-database partitions of
  the 15 tiles (2x2 goal blocks, and goal columns; three groups of four
  tiles plus one group of three each). Each group's table gives, for
  every placement of its tiles plus the blank, the minimum number of
  moves of that group's tiles needed to bring them home. The heuristic
  is the maximum of the two partition sums, which never overestimates
  the optimum.
- **Tables:** precomputed offline by `gen_tables.py` (0-1 BFS over each
  group's abstract state space) and stored in `tables.txt` as
  lzma-compressed, base64-encoded text, one line per table. The solver
  only decompresses them at startup; it never builds tables at runtime.
- **Search:** A* with f = g + h, a bucket queue indexed by f (deepest
  g first within a level), and a transposition table. Boards are packed
  into 64-bit integers (one nibble per cell) and every group's table
  index is updated incrementally per move. The first time the goal is
  generated, its g is the proven optimum: no early stopping, no guessed
  bound, no time cutoff.

Pure Python standard library, no network.

## Local check

```sh
printf '2 3 7 4\n1 5 0 8\n9 6 10 12\n13 14 11 15\n' | python3 -P -s main.py
# 9
```
