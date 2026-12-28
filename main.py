"""Sliding 15-puzzle: exact optimal solver, fourth version.

What changed and why
--------------------
The previous version expanded boards newest-first inside each
f = g + h bucket (a plain stack), carried a ten-element node with a
twelve-element index list, and stored its six pattern tables --
one of them twice -- as lzma text.  Measured on practice-shaped
boards (natural and walked boards filtered to the reference
search's work range), newest-first opens about 1.7x as many boards
as deepest-first at the same f, and the heavy node makes each
opening dearer.  This version keeps the same heuristic family and
fixes the search:

* A* ordered by (f, deepest first): the heap key is
  (f << 7) - g, so among boards of equal f the one with the most
  moves made -- the smallest remaining bound -- opens first.
* A lean node: board, blank/previous/g packed in one integer, the
  twelve group indices in one list, the twelve group values packed
  six bits each, and the four partition sums packed seven bits
  each.  Per (tile, blank) transition constants are precomputed,
  so a child update is four table reads and integer ops, unrolled.
* Five unique tables instead of six: the two base partitions share
  the bottom group (11, 12, 13, 14, 15), so it is stored once.

Method
------
Disjoint additive pattern databases.  The 15 tiles are split into
three groups of five in two ways,

    (2,3,4,7,8) (1,5,6,9,10) (11,12,13,14,15)
    (1,2,3,4,5) (6,7,8,9,10) (11,12,13,14,15)

and each split is also read transposed (rows and columns swapped),
giving four partition sums; the heuristic is their maximum.  For a
group, its table holds, for every placement of the group's tiles,
the fewest moves of that group's tiles that bring them home,
minimised over the blank position ("folded" over the blank; the
goal blank is not pinned, so the transposed reading of the same
tables stays admissible).  Sliding a group tile costs 1 in the
abstract space behind the table and sliding any other tile costs
0, so a real solution moves each group at least its table value
many times; the groups of a split are disjoint, so each partition
sum, and therefore their maximum, never overestimates the true
optimum.  Tables are built offline by gen.c (0-1 BFS per group)
and packed by pack_tables.py into tables.txt, lzma-compressed and
base64-encoded plain text; the solver only unpacks them.

The folded heuristic is admissible but not consistent -- a child's
f can be smaller than its parent's -- so the search is A* over a
heap (not f-buckets that assume monotone f), with a transposition
table mapping each board to the best g reached; a board reached
again with a smaller g is reopened.  The goal is returned the
first time it is generated from a board with the smallest f in the
heap: that board has h >= 1, so the returned g + 1 is at most its
f, and every queued board has f at least as large and can only
lead to solutions of at least its f, so no shorter solution
exists.  The answer is the proven optimum, every run: no time
cutoff, no randomness, no hash-order dependence (the dict is used
only for lookups, neighbour order is fixed).

Because the folded tables do not mention the blank, a move changes
only the moved tile's group index in each of the four readings;
every other index and value travels unchanged in the node.

Input/output: read the single file in /input (1-14 boards, four
lines of four integers each, no separators) and write
/output/<id>.out with the optimal move count of each board, one
per line, in order.  With no /input file, boards are read from
stdin and answers printed, for local checks.
"""

import base64
import heapq
import lzma
import os
import sys

# Neighbour cells of each of the 16 cells, row-major.
NEIGHBOURS = (
    (1, 4), (0, 2, 5), (1, 3, 6), (2, 7),
    (0, 5, 8), (1, 4, 6, 9), (2, 5, 7, 10), (3, 6, 11),
    (4, 9, 12), (5, 8, 10, 13), (6, 9, 11, 14), (7, 10, 15),
    (8, 13), (9, 12, 14), (10, 13, 15), (11, 14),
)
GOAL = sum((cell + 1) << (4 * cell) for cell in range(15))
IDENT = tuple(range(16))
TRANSPOSE = tuple((cell % 4) * 4 + cell // 4 for cell in range(16))

# Two base partitions.  Unique groups, in tables.txt order:
# prevA's three, then row's first two (the bottom group is shared).
BASE_PARTITIONS = (
    ((2, 3, 4, 7, 8), (1, 5, 6, 9, 10), (11, 12, 13, 14, 15)),
    ((1, 2, 3, 4, 5), (6, 7, 8, 9, 10), (11, 12, 13, 14, 15)),
)
GROUP_TABLE = {
    (2, 3, 4, 7, 8): 0,
    (1, 5, 6, 9, 10): 1,
    (11, 12, 13, 14, 15): 2,
    (1, 2, 3, 4, 5): 3,
    (6, 7, 8, 9, 10): 4,
}
TABLE_SIZE = 1 << 20


def transpose_tile(tile):
    row, col = (tile - 1) // 4, (tile - 1) % 4
    return col * 4 + row + 1


def build_specs(tables):
    """Four readings: each base partition and its transpose.

    A reading is a list of (table, group_tiles, cell_map): for the
    transposed reading the group tiles are transposed and tile
    positions are mapped through TRANSPOSE before indexing the
    same table the base group uses.
    """
    specs = []
    for partition in BASE_PARTITIONS:
        specs.append([(tables[GROUP_TABLE[group]], group, IDENT)
                      for group in partition])
        specs.append([(tables[GROUP_TABLE[group]],
                       tuple(transpose_tile(tile) for tile in group),
                       TRANSPOSE)
                      for group in partition])
    return specs


def build_transitions(specs):
    """trans[tile][blank]: one update tuple per reading.

    Each tuple is (slot, index_mask, index_const, table,
    value_shift, value_mask): slot is the group's position in the
    node's index list (reading * 3 + group), index_mask/const
    rewrite the moved tile's nibble of that slot's group index
    when the tile slides into blank, and value_shift/mask locate
    the group's value inside the packed value integer.
    """
    trans = [None] * 16
    for tile in range(1, 16):
        per_reading = []
        for r, spec in enumerate(specs):
            for gi, (table, group, cell_map) in enumerate(spec):
                if tile in group:
                    slot = r * 3 + gi
                    shift = 4 * group.index(tile)
                    per_reading.append((slot, shift, table, cell_map))
        per_blank = []
        for blank in range(16):
            entries = []
            for slot, shift, table, cell_map in per_reading:
                entries.append((slot, ~(15 << shift),
                                cell_map[blank] << shift, table,
                                6 * slot, ~(63 << (6 * slot))))
            per_blank.append(tuple(entries))
        trans[tile] = tuple(per_blank)
    return tuple(trans)


def load_tables():
    """Decode the five PDB tables from tables.txt next to main.py."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "tables.txt")
    with open(path, "rb") as handle:
        text = handle.read().split()
    blob = lzma.decompress(base64.b64decode(b"".join(text)))
    if len(blob) != 5 * TABLE_SIZE:
        raise ValueError("tables.txt holds %d raw bytes, expected %d"
                         % (len(blob), 5 * TABLE_SIZE))
    return [blob[i * TABLE_SIZE:(i + 1) * TABLE_SIZE]
            for i in range(5)]


def initial_state(board, specs):
    """Blank cell, group indices, group values, partition sums."""
    pos = [0] * 16
    for cell in range(16):
        pos[(board >> (4 * cell)) & 15] = cell
    idx, vals, sums = [], [], []
    for spec in specs:
        total = 0
        for table, group, cell_map in spec:
            index = 0
            for k, tile in enumerate(group):
                index |= cell_map[pos[tile]] << (4 * k)
            idx.append(index)
            value = table[index]
            vals.append(value)
            total += value
        sums.append(total)
    return pos[0], idx, vals, sums


def solve(board, specs, trans):
    """Proven optimal move count for one packed board."""
    if board == GOAL:
        return 0
    blank, idx, vals, sums = initial_state(board, specs)
    vpack = 0
    for i, value in enumerate(vals):
        vpack |= value << (6 * i)
    sumpack = (sums[0] | (sums[1] << 7) | (sums[2] << 14)
               | (sums[3] << 21))
    # Heap node: (key, board, blank|prev<<4|g<<8, idx, vpack,
    # sumpack) with key = (f << 7) - g: smallest f first, deepest
    # board first among equal f.
    # prev starts as blank itself: no neighbour equals blank, so
    # nothing is pruned on the first move (a sentinel of 15 would
    # wrongly prune a first move into cell 15).
    heap = [(max(sums) << 7, board, blank | (blank << 4),
             idx, vpack, sumpack)]
    best = {board: 0}
    best_get = best.get
    push, pop = heapq.heappush, heapq.heappop
    neighbours = NEIGHBOURS
    goal = GOAL
    while heap:
        key, board, bpg, idx, vpack, sumpack = pop(heap)
        blank = bpg & 15
        prev = (bpg >> 4) & 15
        g = bpg >> 8
        if best_get(board, -1) < g:
            continue
        ng = g + 1
        blank_shift = 4 * blank
        for nb in neighbours[blank]:
            if nb == prev:
                # Sliding the same tile straight back can never
                # be part of a shortest solution.
                continue
            nb_shift = 4 * nb
            tile = (board >> nb_shift) & 15
            nboard = board ^ (tile << blank_shift) ^ (tile << nb_shift)
            if best_get(nboard, 999) <= ng:
                continue
            if nboard == goal:
                return ng
            # Update the moved tile's group in each reading; all
            # other indices and values are unchanged because the
            # folded tables ignore the blank.
            e0, e1, e2, e3 = trans[tile][blank]
            nidx = idx.copy()
            slot, mask, const, table, vsh, vmask = e0
            ni = (idx[slot] & mask) | const
            nidx[slot] = ni
            nv = table[ni]
            ov = (vpack >> vsh) & 63
            nvpack = (vpack & vmask) | (nv << vsh)
            nsp = sumpack + (nv - ov)
            slot, mask, const, table, vsh, vmask = e1
            ni = (idx[slot] & mask) | const
            nidx[slot] = ni
            nv = table[ni]
            ov = (vpack >> vsh) & 63
            nvpack = (nvpack & vmask) | (nv << vsh)
            nsp += (nv - ov) << 7
            slot, mask, const, table, vsh, vmask = e2
            ni = (idx[slot] & mask) | const
            nidx[slot] = ni
            nv = table[ni]
            ov = (vpack >> vsh) & 63
            nvpack = (nvpack & vmask) | (nv << vsh)
            nsp += (nv - ov) << 14
            slot, mask, const, table, vsh, vmask = e3
            ni = (idx[slot] & mask) | const
            nidx[slot] = ni
            nv = table[ni]
            ov = (vpack >> vsh) & 63
            nvpack = (nvpack & vmask) | (nv << vsh)
            nsp += (nv - ov) << 21
            best[nboard] = ng
            a = nsp & 127
            b = (nsp >> 7) & 127
            c = (nsp >> 14) & 127
            d = nsp >> 21
            m = a
            if b > m:
                m = b
            if c > m:
                m = c
            if d > m:
                m = d
            push(heap, (((ng + m) << 7) - ng, nboard,
                        nb | (blank << 4) | (ng << 8),
                        nidx, nvpack, nsp))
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
