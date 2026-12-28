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
  partitions of the 15 tiles into three groups of five, each also used
  transposed (four partition sums, heuristic is their maximum). Each
  group's table gives, for every placement of its tiles, the minimum
  number of moves of that group's tiles needed to bring them home,
  minimised over the blank position ("folded" over the blank), which
  never overestimates the optimum.
- **Tables:** precomputed offline by `gen.c` (0-1 BFS over each group's
  abstract state space, then folded over the blank) and packed by
  `pack_tables.py` into `tables.txt`: the six 2^20-byte tables
  lzma-compressed and base64-encoded as plain text, about 0.55 MB, so
  the whole repository stays well under the competition's 1 MiB
  source-text cap. The solver only decodes it at startup; it never
  builds tables at runtime.
- **Search:** A* with f = g + h, one stack per f value, and a
  transposition table. The folded heuristic is admissible but not
  consistent, so the current f is allowed to drop back when a child
  has a smaller f, keeping expansion in nondecreasing f order. Boards
  are packed into 64-bit integers (one nibble per cell); because the
  folded tables ignore the blank, a move only updates the moved tile's
  group index in each partition. The first time the goal is generated
  from a smallest-f board, its g is the proven optimum: no early
  stopping, no guessed bound, no time cutoff, fully deterministic.

This version keeps the previous version's heuristic and search and
only re-encodes its tables: the earlier binary zlib blob (about
1.1 MB) broke both the 1 MiB repository cap and the source-text
rule, while lzma compresses the same tables to about 0.41 MB, so
base64 text fits with room to spare and still decodes in a few tens
of milliseconds (base64 over the denser base85 because Python's
base85 decoder is a slow Python-level loop).

Pure Python standard library, no network.

## Local check

```sh
printf '2 3 7 4\n1 5 0 8\n9 6 10 12\n13 14 11 15\n' | python3 -P -s main.py
# 9
```
