"""Sliding 15-puzzle: exact optimal solver, fifth version.

What changed and why
--------------------
The fourth version searched with a heap ordered by (f, deepest
first), four readings of two 5-5-5 partitions, five pattern
tables unpacked from lzma text, and a node carrying a
twelve-element index list.  It was fast on typical files but
failed one of the seven scoring files outright, which points at
resource blowup on the hardest board rather than a wrong answer:
a heap retains every generated node, each push/pop costs
log(heap) tuple comparisons, the index list is copied per child,
and lzma unpacking of five 1 MiB tables is paid on every file.

This version keeps the same heuristic family and cuts the
per-node and per-file costs, measured on self-generated
practice boards (walked and random boards, optima up to 57,
cross-checked between variants):

* Two readings instead of four: one 5-5-5 partition,
  (2,3,4,7,8) (1,5,6,9,10) (11,12,13,14,15), read as-is and
  transposed.  Expansions grow about 1.4x, but each child
  update does half the table work, so total search time falls;
  on 56 hard boards the two-reading search took 5.9 s against
  10.4 s for four readings with the same queue.
* Three tables instead of five, zlib instead of lzma: the
  deflated, base64 text is about 0.74 MB (under the 1 MiB cap)
  and unpacks in about 20 ms instead of about 75 ms.
* A bucket queue instead of a heap.  The heuristic is
  consistent -- each partition sum changes by at most one per
  move, so their maximum does too -- hence a child's f is never
  below its parent's, and a same-f child sits exactly one
  bucket deeper.  Buckets keyed by (f, deepest first) with a
  pointer that can step back one slot therefore reproduce the
  heap's (f, -g) order with O(1) push/pop and no key compares.
* A lean node: (board, blank/previous/g packed in one integer,
  the six group indices packed 20 bits each in one integer, the
  two partition sums packed seven bits each).  No list copy per
  child and no packed-values field; a group's old value is one
  table read at its old index.  Per (tile, blank) transition
  constants are precomputed and the two reading updates are
  unrolled.

Method
------
Disjoint additive pattern databases.  For a group of five
tiles, its table holds, for every placement of the group's
tiles, the fewest moves of that group's tiles that bring them
home, minimised over the blank position ("folded" over the
blank; the goal blank is not pinned, so the transposed reading
of the same tables stays admissible).  Sliding a group tile
costs 1 in the abstract space behind the table and sliding any
other tile costs 0, so a real solution moves each group at
least its table value many times; the groups of a partition
are disjoint, so each partition sum, and therefore their
maximum, never overestimates the true optimum.  Tables are
built offline by gen.c (0-1 BFS per group) and packed by
pack_tables.py into tables.txt, zlib-compressed and
base64-encoded plain text; the solver only unpacks them.

The search is A* over the bucket queue with a transposition
table mapping each board to the best g reached; a board reached
again with a smaller g is reopened, and sliding the same tile
straight back is pruned (it can never belong to a shortest
solution).  The goal is returned the first time it is generated
from a board with the smallest f in the queue: that board has
h >= 1, so the returned g + 1 is at most its f, and every
queued board has f at least as large and can only lead to
solutions of at least its f, so no shorter solution exists.
The answer is the proven optimum, every run: no time cutoff,
no randomness, no hash-order dependence (the dicts are used
only for lookups, neighbour order is fixed).

Because the folded tables do not mention the blank, a move
changes only the moved tile's group index in each reading;
every other index travels unchanged in the packed node.

Input/output: read the single file in /input (1-14 boards, four
lines of four integers each, no separators) and write
/output/<id>.out with the optimal move count of each board, one
per line, in order.  With no /input file, boards are read from
stdin and answers printed, for local checks.
"""

import base64
import os
import sys
import zlib

# Neighbour cells of each of the 16 cells, row-major.
NEIGHBOURS = (
    (1, 4), (0, 2, 5), (1, 3, 6), (2, 7),
    (0, 5, 8), (1, 4, 6, 9), (2, 5, 7, 10), (3, 6, 11),
    (4, 9, 12), (5, 8, 10, 13), (6, 9, 11, 14), (7, 10, 15),
    (8, 13), (9, 12, 14), (10, 13, 15), (11, 14),
)
GOAL = sum((cell + 1) << (4 * cell) for cell in range(15))
# Neighbours with their nibble shifts, for the search inner loop.
NEIGHBOUR_SHIFTS = tuple(
    tuple((nb, 4 * nb) for nb in cells) for cells in NEIGHBOURS)
IDENT = tuple(range(16))
TRANSPOSE = tuple((cell % 4) * 4 + cell // 4 for cell in range(16))

# The one base partition; its three groups are the three tables
# in tables.txt, in this order.
GROUPS = ((2, 3, 4, 7, 8), (1, 5, 6, 9, 10), (11, 12, 13, 14, 15))
TABLE_SIZE = 1 << 20


def transpose_tile(tile):
    row, col = (tile - 1) // 4, (tile - 1) % 4
    return col * 4 + row + 1


def build_specs(tables):
    """Two readings: the partition and its transpose.

    A reading is a list of (table, group_tiles, cell_map): for
    the transposed reading the group tiles are transposed and
    tile positions are mapped through TRANSPOSE before indexing
    the same table the base group uses.
    """
    return [
        [(tables[i], GROUPS[i], IDENT) for i in range(3)],
        [(tables[i],
          tuple(transpose_tile(tile) for tile in GROUPS[i]),
          TRANSPOSE) for i in range(3)],
    ]


def build_transitions(specs):
    """trans[tile][blank]: one flat update tuple.

    (shift0, nibble_mask0, const0, table0,
     shift1, nibble_mask1, const1, table1,
     index_clear_mask, index_const)

    Reading r's group for this tile sits in slot r * 3 + group of
    the packed index integer (20 bits per slot).  shift/nibble
    locate the moved tile's nibble inside that slot's group
    index, const is the nibble value after the tile slides into
    blank, and index_clear_mask/index_const rewrite both slots
    of the packed index integer in one step.
    """
    trans = [None] * 16
    for tile in range(1, 16):
        per_reading = []
        for r, spec in enumerate(specs):
            for gi, (table, group, cell_map) in enumerate(spec):
                if tile in group:
                    slot = r * 3 + gi
                    per_reading.append(
                        (slot, 4 * group.index(tile), table, cell_map))
        per_blank = []
        for blank in range(16):
            fields = []
            clear = -1
            const_all = 0
            for slot, nibble_shift, table, cell_map in per_reading:
                const = cell_map[blank] << nibble_shift
                fields.extend((20 * slot, ~(15 << nibble_shift),
                               const, table))
                clear &= ~(15 << (20 * slot + nibble_shift))
                const_all |= const << (20 * slot)
            fields.extend((clear, const_all))
            per_blank.append(tuple(fields))
        trans[tile] = tuple(per_blank)
    return tuple(trans)


def load_tables():
    """Decode the three PDB tables from tables.txt by main.py."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "tables.txt")
    with open(path, "rb") as handle:
        text = handle.read().split()
    blob = zlib.decompress(base64.b64decode(b"".join(text)))
    if len(blob) != 3 * TABLE_SIZE:
        raise ValueError("tables.txt holds %d raw bytes, expected %d"
                         % (len(blob), 3 * TABLE_SIZE))
    return [blob[i * TABLE_SIZE:(i + 1) * TABLE_SIZE]
            for i in range(3)]


def initial_state(board, specs):
    """Blank cell, packed group indices, packed partition sums."""
    pos = [0] * 16
    for cell in range(16):
        pos[(board >> (4 * cell)) & 15] = cell
    idxpack = 0
    sumpack = 0
    slot = 0
    for r, spec in enumerate(specs):
        total = 0
        for table, group, cell_map in spec:
            index = 0
            for k, tile in enumerate(group):
                index |= cell_map[pos[tile]] << (4 * k)
            idxpack |= index << (20 * slot)
            slot += 1
            total += table[index]
        sumpack |= total << (7 * r)
    return pos[0], idxpack, sumpack


def solve(board, specs, trans):
    """Proven optimal move count for one packed board."""
    if board == GOAL:
        return 0
    blank, idxpack, sumpack = initial_state(board, specs)
    a, b = sumpack & 127, sumpack >> 7
    h = a if a > b else b
    # Bucket queue keyed by (f << 7) + 127 - g: smallest f
    # first, deepest board first among equal f.  prev starts as
    # blank itself: no neighbour equals blank, so nothing is
    # pruned on the first move (a sentinel of 15 would wrongly
    # prune a first move into cell 15).
    cur = (h << 7) + 127
    buckets = {cur: [(board, blank | (blank << 4),
                      idxpack, sumpack)]}
    best = {board: 0}
    best_get = best.get
    buckets_get = buckets.get
    neighbours = NEIGHBOUR_SHIFTS
    goal = GOAL
    while buckets:
        stack = buckets_get(cur)
        if not stack:
            if stack is not None:
                del buckets[cur]
            cur += 1
            continue
        board, bpg, idxpack, sumpack = stack.pop()
        blank = bpg & 15
        prev = (bpg >> 4) & 15
        g = bpg >> 8
        if best_get(board, -1) < g:
            continue
        ng = g + 1
        blank_shift = 4 * blank
        for nb, nb_shift in neighbours[blank]:
            if nb == prev:
                # Sliding the same tile straight back can never
                # be part of a shortest solution.
                continue
            tile = (board >> nb_shift) & 15
            nboard = board ^ (tile << blank_shift) \
                ^ (tile << nb_shift)
            if best_get(nboard, 999) <= ng:
                continue
            if nboard == goal:
                return ng
            # Update the moved tile's group in each reading; all
            # other indices are unchanged because the folded
            # tables ignore the blank.
            (shift0, mask0, const0, table0,
             shift1, mask1, const1, table1,
             clear, const_all) = trans[tile][blank]
            old = (idxpack >> shift0) & 1048575
            delta0 = table0[(old & mask0) | const0] - table0[old]
            old = (idxpack >> shift1) & 1048575
            delta1 = table1[(old & mask1) | const1] - table1[old]
            nidx = (idxpack & clear) | const_all
            nsp = sumpack + delta0 + (delta1 << 7)
            best[nboard] = ng
            a = nsp & 127
            b = nsp >> 7
            m = a if a > b else b
            key = ((ng + m) << 7) + 127 - ng
            node = (nboard, nb | (blank << 4) | (ng << 8),
                    nidx, nsp)
            stack2 = buckets_get(key)
            if stack2 is None:
                buckets[key] = [node]
            else:
                stack2.append(node)
            if key < cur:
                # A same-f child is one bucket deeper than its
                # parent; step the pointer back to it.
                cur = key
    raise ValueError("board is not solvable")


def parse_boards(data):
    """Split input bytes into packed boards, 16 integers each."""
    numbers = data.split()
    if len(numbers) % 16 != 0:
        raise ValueError("input holds %d integers, not a "
                         "multiple of 16" % len(numbers))
    boards = []
    for start in range(0, len(numbers), 16):
        board = 0
        for cell in range(16):
            board |= int(numbers[start + cell]) << (4 * cell)
        boards.append(board)
    return boards


def main():
    tables = load_tables()
    specs = build_specs(tables)
    trans = build_transitions(specs)
    names = sorted(os.listdir("/input")) \
        if os.path.isdir("/input") else []
    if names:
        if len(names) != 1:
            raise ValueError("expected one file in /input, "
                             "found %d" % len(names))
        name = names[0]
        with open(os.path.join("/input", name), "rb") as handle:
            boards = parse_boards(handle.read())
        cache = {}
        answers = []
        for board in boards:
            answer = cache.get(board)
            if answer is None:
                answer = str(solve(board, specs, trans))
                cache[board] = answer
            answers.append(answer)
        os.makedirs("/output", exist_ok=True)
        out_name = name[:-3] + ".out" if name.endswith(".in") \
            else name + ".out"
        with open(os.path.join("/output", out_name), "w",
                  encoding="ascii") as handle:
            handle.write("\n".join(answers) + "\n")
    else:
        # Local use only: boards on stdin, answers on stdout.
        boards = parse_boards(sys.stdin.buffer.read())
        for board in boards:
            print(solve(board, specs, trans))


if __name__ == "__main__":
    main()
