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

- **Heuristic:** three disjoint additive pattern-database partitions of
  the 15 tiles (2x2 goal blocks, goal columns, and goal rows; three
  groups of four tiles plus one group of three each). Each group's
  table gives, for every placement of its tiles plus the blank, the
  minimum number of moves of that group's tiles needed to bring them
  home. The heuristic is the maximum of the three partition sums,
  which never overestimates the optimum.
- **Tables:** precomputed offline by `gen_tables.py` (0-1 BFS over each
  group's abstract state space) and stored in `tables.txt` as one
  lzma-compressed, base64-encoded blob. The solver only decompresses
  it at startup; it never builds tables at runtime.
- **Search:** A* with f = g + h, one stack per f value, and a
  transposition table. Boards are packed into 64-bit integers (one
  nibble per cell), the twelve table indices travel in the node tuple,
  and every group's index is updated incrementally per move. The first
  time the goal is generated, its g is the proven optimum: no early
  stopping, no guessed bound, no time cutoff.

Version 2 adds the row partition, replaces the first version's
128x128 bucket grid with one stack per f, and decompresses a single
table blob instead of eight separate streams. The first version
passed every case but its timing runs disagreed, so it was never
ranked; this version is built to finish the hardest file well inside
the limit every run.

Pure Python standard library, no network.

## Local check

```sh
printf '2 3 7 4\n1 5 0 8\n9 6 10 12\n13 14 11 15\n' | python3 -P -s main.py
# 9
```
