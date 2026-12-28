"""Sliding 15-puzzle: exact optimal solver, sixth version.

What changed and why
--------------------
The third version was timed and ranked (cpu_us 4,790,000) with
four readings of two 5-5-5 partitions and lzma tables, but its
search carried a twelve-element index list per node.  The fifth
version cut that cost with a bucket queue and a lean packed
node, yet it also weakened the heuristic in two ways: it read
only two partitions instead of four, and its tables were built
with the blank's goal cell unpinned, which is a strictly weaker
table (the pinned table is everywhere at least as large, and
strictly larger on hundreds of thousands of entries).  It
passed all seven cases but was never timed, which points at
the timing stage's budget being blown on the hardest boards by
the extra expansions, the same failure shape as the fourth
version's one failed file.

This version combines the parts that each proved themselves:

* The third version's heuristic exactly: two base partitions,
  (2,3,4,7,8) (1,5,6,9,10) (11,12,13,14,15) and
  (1,2,3,4,5) (6,7,8,9,10) (11,12,13,14,15), each also read
  transposed, five unique folded tables with the blank pinned
  to its goal cell in the table construction, packed lzma +
  base64 as one line of text (about 0.55 MB, under the 1 MiB
  source cap; zlib on the same tables would be over 1.2 MB).
* The fifth version's search: a bucket queue keyed by
  (f = g + h, deepest first) with O(1) push/pop, and a lean
  node -- board, blank/previous/g packed in one integer, the
  twelve group indices packed 20 bits each in one integer, the
  four partition sums packed seven bits each -- generalised
  from two readings to four, with per-(tile, blank) transition
  constants precomputed for all four readings and no index
  list copied per child.

Method
------
Disjoint additive pattern databases.  For a group of five
tiles, its table holds, for every placement of the group's
tiles, the fewest moves of that group's tiles that bring them
home with the blank ending on its goal cell 15, minimised over
the starting blank position ("folded" over the blank).  In the
abstract space behind the table, sliding a group tile costs 1
and sliding any other tile costs 0, so a real solution moves
each group at least its table value many times; the groups of
a partition are disjoint, so each partition sum, and therefore
their maximum, never overestimates the true optimum.  The
transposed reading reuses the same tables at transposed tile
positions; transposition fixes cell 15, so the blank pinning
stays valid.  Tables are built offline by gen.c (0-1 BFS per
group) and packed by pack_tables.py into tables.txt; the
solver only unpacks them.

Folding has one subtlety: the folded heuristic is admissible
but not consistent -- one move can lower a folded group value
by more than 1, because the minimising blank position can
change.  So a child's f can be smaller than its parent's f.
The bucket queue handles this explicitly: whenever a child
lands in a bucket below the current pointer, the pointer steps
back to that bucket, so boards are always expanded in
nondecreasing f order (deepest first within one f).  A
transposition table maps each board to the best g reached and
reopens a board reached again with a smaller g; sliding the
same tile straight back is pruned, as it can never belong to a
shortest solution.  The goal is returned the first time it is
generated from a board with the smallest f in the queue: that
board has h >= 1, so the returned g + 1 is at most its f, and
every queued board has f at least as large and can only lead
to solutions of at least its f, so no shorter solution exists.
The answer is the proven optimum, every run: no time cutoff,
no randomness, no hash-order dependence (dicts are used only
for lookups, neighbour order is fixed).

Because the folded tables do not mention the blank, a move
changes only the moved tile's group index in each reading;
every other index travels unchanged in the packed node.

Input/output: read the single file in /input (1-14 boards,
four lines of four integers each, no separators) and write
/output/<id>.out with the optimal move count of each board,
one per line, in order.  With no /input file, boards are read
from stdin and answers printed, for local checks.
"""

import base64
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
# Neighbours with their nibble shifts, for the search inner loop.
NEIGHBOUR_SHIFTS = tuple(
    tuple((nb, 4 * nb) for nb in cells) for cells in NEIGHBOURS)
IDENT = tuple(range(16))
TRANSPOSE = tuple((cell % 4) * 4 + cell // 4 for cell in range(16))

# The five unique groups, in tables.txt order.  The two base
# partitions are groups (0, 1, 2) and (3, 4, 2): the
# (11, 12, 13, 14, 15) group is shared, so its table is stored
# once and read by both partitions and both transposes.
GROUPS = (
    (2, 3, 4, 7, 8),
    (1, 5, 6, 9, 10),
    (11, 12, 13, 14, 15),
    (1, 2, 3, 4, 5),
    (6, 7, 8, 9, 10),
)
BASE_PARTITIONS = ((0, 1, 2), (3, 4, 2))
TABLE_SIZE = 1 << 20


def transpose_tile(tile):
    row, col = (tile - 1) // 4, (tile - 1) % 4
    return col * 4 + row + 1


def build_specs(tables):
    """Four readings: each base partition and its transpose.

    A reading is a list of (table, group_tiles, cell_map): for
    the transposed reading the group tiles are transposed and
    tile positions are mapped through TRANSPOSE before indexing
    the same table the base group uses.
    """
    specs = []
    for partition in BASE_PARTITIONS:
        specs.append([(tables[gi], GROUPS[gi], IDENT)
                      for gi in partition])
        specs.append([(tables[gi],
                       tuple(transpose_tile(tile)
                             for tile in GROUPS[gi]),
                       TRANSPOSE)
                      for gi in partition])
    return specs


def build_transitions(specs):
    """trans[tile][blank]: one flat update tuple for 4 readings.

    (shift0, nibble_mask0, const0, table0, ..., shift3,
     nibble_mask3, const3, table3, index_clear_mask, index_const)

    Reading r's group for this tile sits in slot r * 3 + group
    of the packed index integer (20 bits per slot, 12 slots).
    shift/nibble locate the moved tile's nibble inside that
    slot's group index, const is the nibble value after the
    tile slides into blank, and index_clear_mask/index_const
    rewrite all four slots of the packed index integer in one
    step.  Every tile belongs to exactly one group in each
    reading, so each transition updates exactly four slots.
    """
    trans = [None] * 16
    for tile in range(1, 16):
        per_reading = []
        for r, spec in enumerate(specs):
            for gi, (table, group, cell_map) in enumerate(spec):
                if tile in group:
                    slot = r * 3 + gi
                    per_reading.append(
                        (slot, 4 * group.index(tile), table,
                         cell_map))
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
    """Decode the five PDB tables from tables.txt by main.py.

    The file holds one line of base64 text: the
    lzma-compressed concatenation of the five unique tables in
    GROUPS order, each indexed directly by the packed tile
    positions.  Entries whose nibbles are not distinct cells
    are never looked up.
    """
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


def heuristic(sumpack):
    """Largest of the four packed partition sums."""
    return max(sumpack & 127, (sumpack >> 7) & 127,
               (sumpack >> 14) & 127, sumpack >> 21)


def solve(board, specs, trans):
    """Proven optimal move count for one packed board."""
    if board == GOAL:
        return 0
    blank, idxpack, sumpack = initial_state(board, specs)
    # Bucket queue keyed by (f << 8) + 255 - g: smallest f
    # first, deepest board first among equal f.  g never
    # reaches 256 (expanded boards have g <= f <= optimum
    # <= 80), so the key fields never collide.  prev starts
    # as blank itself: no neighbour equals blank, so nothing
    # is pruned on the first move (a sentinel of 15 would
    # wrongly prune a first move into cell 15).
    cur = (heuristic(sumpack) << 8) + 255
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
            # Update the moved tile's group in each of the four
            # readings; all other indices are unchanged because
            # the folded tables ignore the blank.
            (shift0, mask0, const0, table0,
             shift1, mask1, const1, table1,
             shift2, mask2, const2, table2,
             shift3, mask3, const3, table3,
             clear, const_all) = trans[tile][blank]
            old = (idxpack >> shift0) & 1048575
            delta = table0[(old & mask0) | const0] - table0[old]
            old = (idxpack >> shift1) & 1048575
            delta += (table1[(old & mask1) | const1]
                      - table1[old]) << 7
            old = (idxpack >> shift2) & 1048575
            delta += (table2[(old & mask2) | const2]
                      - table2[old]) << 14
            old = (idxpack >> shift3) & 1048575
            delta += (table3[(old & mask3) | const3]
                      - table3[old]) << 21
            nidx = (idxpack & clear) | const_all
            nsp = sumpack + delta
            best[nboard] = ng
            # Inline heuristic(nsp): this is the inner loop.
            h = max(nsp & 127, (nsp >> 7) & 127,
                    (nsp >> 14) & 127, nsp >> 21)
            key = ((ng + h) << 8) + 255 - ng
            node = (nboard, nb | (blank << 4) | (ng << 8),
                    nidx, nsp)
            stack2 = buckets_get(key)
            if stack2 is None:
                buckets[key] = [node]
            else:
                stack2.append(node)
            if key < cur:
                # The folded heuristic is not consistent, so a
                # child's f can drop below the current bucket;
                # step the pointer back so expansion stays in
                # nondecreasing f order.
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
        # A file may repeat a board; solve each distinct board
        # once.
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
