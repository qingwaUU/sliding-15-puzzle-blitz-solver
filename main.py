"""Sliding 15-puzzle: exact optimal solver, second version.

Method
------
Disjoint additive pattern databases (PDBs), precomputed offline by
gen_tables.py and stored in tables.txt as one lzma-compressed,
base64-encoded blob.  The 15 tiles are partitioned into groups; for
each group a table holds, for every placement of that group's tiles
plus the blank on the 4x4 board (the other tiles are don't-cares),
the minimum number of moves of tiles of that group needed to bring
them to their goal cells.  In the abstract space, sliding a group
tile into the blank costs 1 and sliding any other tile into the
blank costs 0 (it only repositions the blank).  Every real solution
moves the tiles of a group at least as many times as the abstract
distance, and the groups of a partition are disjoint, so the sum of
the group distances of one partition never overestimates the true
optimum: it is an admissible heuristic.

Three partitions that cut the board along different seams are
precomputed -- 2x2 goal blocks, goal columns and goal rows, each
three groups of four tiles plus one group of three -- and the
heuristic is the maximum of the three partition sums, which is
still admissible.  The first version used only the block and column
partitions, allocated a 128x128 bucket grid per board, and
decompressed eight separate lzma streams at startup; its timing
runs disagreed with each other, so it was never ranked.  This
version adds the row partition (fewer expansions on hard boards),
keeps one stack per f value, carries the twelve table indices as
plain integers in the node tuple, inlines the heuristic, and
decompresses a single blob.

Search is A* with f = g + h.  The heuristic is consistent (one move
changes exactly one group distance of a partition by at most 1 and
leaves the others unchanged, because for them the move is a 0-cost
blank repositioning), so f never decreases along a path and a stack
per f value expands boards in an order a priority queue would
allow.  A transposition table maps each board to the best g
reached; a board reached again with a worse or equal g is
discarded.  A board is a 64-bit integer with one nibble per cell.
Each group's table index packs its tile positions as nibbles with
the blank position in the next nibble, and is updated incrementally
per move: every group's blank nibble changes, and the moved tile's
nibble changes in its own group of each partition.

Optimality: the goal board is returned the first time it is
generated from a board with the smallest f in the queue.  Because h
never overestimates, every board still queued has f at least as
large, so no solution shorter than the returned g can exist.  There
is no early stopping, no guessed bound and no time-based cutoff
anywhere: the answer is the proven optimum.

Input/output contract: read the single file in /input, which holds
1-14 boards of 4 lines each (4 space-separated integers 0-15 per
line, no separators, no count), and write /output/<id>.out with the
optimal move count of each board, one per line, in order.  With no
/input file, boards are read from stdin and answers printed, for
local checks.
"""

import base64
import lzma
import os
import sys

# Neighbour cells of each of the 16 cells (row-major), with the
# nibble shift of the neighbour cell in the packed board integer.
NEIGHBOURS = (
    ((1, 4), (4, 16)),
    ((0, 0), (2, 8), (5, 20)),
    ((1, 4), (3, 12), (6, 24)),
    ((2, 8), (7, 28)),
    ((0, 0), (5, 20), (8, 32)),
    ((1, 4), (4, 16), (6, 24), (9, 36)),
    ((2, 8), (5, 20), (7, 28), (10, 40)),
    ((3, 12), (6, 24), (11, 44)),
    ((4, 16), (9, 36), (12, 48)),
    ((5, 20), (8, 32), (10, 40), (13, 52)),
    ((6, 24), (9, 36), (11, 44), (14, 56)),
    ((7, 28), (10, 40), (15, 60)),
    ((8, 32), (13, 52)),
    ((9, 36), (12, 48), (14, 56)),
    ((10, 40), (13, 52), (15, 60)),
    ((11, 44), (14, 56)),
)

SHIFT = tuple(4 * cell for cell in range(16))
GOAL = sum((cell + 1) << (4 * cell) for cell in range(15))

# The three partitions: 2x2 goal blocks, goal columns, goal rows.
# The order of tiles inside a group fixes the nibble order of its
# table index; gen_tables.py builds the tables in exactly this
# order.  Each partition has three groups of four tiles and one
# group of three, so a table index is 20 bits (four tile nibbles
# plus the blank nibble) or 16 bits for the three-tile group.
PARTITIONS = (
    ((1, 2, 5, 6), (3, 4, 7, 8), (9, 10, 13, 14), (11, 12, 15)),
    ((1, 5, 9, 13), (2, 6, 10, 14), (3, 7, 11, 15), (4, 8, 12)),
    ((1, 2, 3, 4), (5, 6, 7, 8), (9, 10, 11, 12), (13, 14, 15)),
)

# For each partition and tile: which group of the partition the tile
# belongs to, and the nibble shift of the tile inside that group's
# table index.
GROUP_OF = []
SLOT_SHIFT = []
for _partition in PARTITIONS:
    _group_of = [0] * 16
    _slot_shift = [0] * 16
    for _group_index, _group in enumerate(_partition):
        for _k, _tile in enumerate(_group):
            _group_of[_tile] = _group_index
            _slot_shift[_tile] = 4 * _k
    GROUP_OF.append(tuple(_group_of))
    SLOT_SHIFT.append(tuple(_slot_shift))
GROUP_OF = tuple(GROUP_OF)
SLOT_SHIFT = tuple(SLOT_SHIFT)

# Raw size of each table in tables.txt order: nine 4-tile tables
# (2**20 entries) and three 3-tile tables (2**16), interleaved as
# three partitions of (4, 4, 4, 3) groups.
TABLE_SIZES = (1048576, 1048576, 1048576, 65536) * 3


def load_tables():
    """Decompress the twelve PDB tables from tables.txt.

    The file sits next to this script (the working directory is not
    the repository) and holds one base64 blob: the lzma-compressed
    concatenation of the twelve tables in partition and group
    order, each table indexed directly by the packed tile/blank
    positions.  Entries whose nibbles are not distinct cells are
    never looked up.
    """
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "tables.txt")
    with open(path, "rb") as handle:
        blob = lzma.decompress(base64.b64decode(handle.read()))
    tables = []
    offset = 0
    for size in TABLE_SIZES:
        tables.append(blob[offset:offset + size])
        offset += size
    if offset != len(blob):
        raise ValueError("tables.txt holds %d raw bytes, expected %d"
                         % (len(blob), offset))
    return tables


def initial_indices(board):
    """Table indices of all partitions for a starting board.

    Returns (blank_cell, i0..i11): four indices per partition, each
    packing the group's tile positions as nibbles with the blank
    position in the following nibble.
    """
    pos = [0] * 16
    for cell in range(16):
        pos[(board >> SHIFT[cell]) & 15] = cell
    blank = pos[0]
    indices = []
    for partition in PARTITIONS:
        for group in partition:
            index = blank << (4 * len(group))
            for k, tile in enumerate(group):
                index |= pos[tile] << (4 * k)
            indices.append(index)
    return (blank,) + tuple(indices)


def solve(board, tables):
    """Proven optimal move count for one packed board."""
    if board == GOAL:
        return 0
    (t0, t1, t2, t3, t4, t5, t6, t7, t8, t9, t10, t11) = tables
    group0, group1, group2 = GROUP_OF
    slot0, slot1, slot2 = SLOT_SHIFT
    (blank, i0, i1, i2, i3, i4, i5, i6, i7, i8, i9, i10, i11) = \
        initial_indices(board)
    h = t0[i0] + t1[i1] + t2[i2] + t3[i3]
    s = t4[i4] + t5[i5] + t6[i6] + t7[i7]
    if s > h:
        h = s
    s = t8[i8] + t9[i9] + t10[i10] + t11[i11]
    if s > h:
        h = s

    # One stack per f value.  Children are pushed in generation
    # order, so the stack pops the most recently generated board of
    # the smallest f first, which tends to dive along a promising
    # path instead of spreading over the whole f level.
    buckets = [[] for _ in range(128)]
    buckets[h].append((board, blank, -1, 0,
                       i0, i1, i2, i3, i4, i5, i6, i7, i8, i9, i10, i11))
    best = {board: 0}
    best_get = best.get
    neighbours = NEIGHBOURS
    goal = GOAL
    f = h
    while f < 128:
        stack = buckets[f]
        if not stack:
            f += 1
            continue
        (board, blank, prev, g,
         i0, i1, i2, i3, i4, i5, i6, i7, i8, i9, i10, i11) = stack.pop()
        if best_get(board, -1) < g:
            continue
        ng = g + 1
        blank_shift = SHIFT[blank]
        for nb, nb_shift in neighbours[blank]:
            if nb == prev:
                # Sliding the same tile straight back can never be
                # part of a shortest solution.
                continue
            tile = (board >> nb_shift) & 15
            nboard = board ^ (tile << blank_shift) ^ (tile << nb_shift)
            if best_get(nboard, 999) <= ng:
                continue
            # Every group's blank nibble moves to nb; the moved
            # tile's nibble moves to the old blank cell in its
            # group of each partition.  Four-tile groups keep the
            # blank at shift 16 (mask 65535 keeps the tile
            # nibbles), three-tile groups at shift 12 (mask 4095).
            nb16 = nb << 16
            nb12 = nb << 12
            ni0 = (i0 & 65535) | nb16
            ni1 = (i1 & 65535) | nb16
            ni2 = (i2 & 65535) | nb16
            ni3 = (i3 & 4095) | nb12
            gi = group0[tile]
            tsh = slot0[tile]
            if gi == 0:
                ni0 = (ni0 & ~(15 << tsh)) | (blank << tsh)
            elif gi == 1:
                ni1 = (ni1 & ~(15 << tsh)) | (blank << tsh)
            elif gi == 2:
                ni2 = (ni2 & ~(15 << tsh)) | (blank << tsh)
            else:
                ni3 = (ni3 & ~(15 << tsh)) | (blank << tsh)
            ni4 = (i4 & 65535) | nb16
            ni5 = (i5 & 65535) | nb16
            ni6 = (i6 & 65535) | nb16
            ni7 = (i7 & 4095) | nb12
            gi = group1[tile]
            tsh = slot1[tile]
            if gi == 0:
                ni4 = (ni4 & ~(15 << tsh)) | (blank << tsh)
            elif gi == 1:
                ni5 = (ni5 & ~(15 << tsh)) | (blank << tsh)
            elif gi == 2:
                ni6 = (ni6 & ~(15 << tsh)) | (blank << tsh)
            else:
                ni7 = (ni7 & ~(15 << tsh)) | (blank << tsh)
            ni8 = (i8 & 65535) | nb16
            ni9 = (i9 & 65535) | nb16
            ni10 = (i10 & 65535) | nb16
            ni11 = (i11 & 4095) | nb12
            gi = group2[tile]
            tsh = slot2[tile]
            if gi == 0:
                ni8 = (ni8 & ~(15 << tsh)) | (blank << tsh)
            elif gi == 1:
                ni9 = (ni9 & ~(15 << tsh)) | (blank << tsh)
            elif gi == 2:
                ni10 = (ni10 & ~(15 << tsh)) | (blank << tsh)
            else:
                ni11 = (ni11 & ~(15 << tsh)) | (blank << tsh)
            if nboard == goal:
                return ng
            best[nboard] = ng
            nf = ng + t0[ni0] + t1[ni1] + t2[ni2] + t3[ni3]
            s = ng + t4[ni4] + t5[ni5] + t6[ni6] + t7[ni7]
            if s > nf:
                nf = s
            s = ng + t8[ni8] + t9[ni9] + t10[ni10] + t11[ni11]
            if s > nf:
                nf = s
            buckets[nf].append((nboard, nb, blank, ng,
                                ni0, ni1, ni2, ni3, ni4, ni5, ni6, ni7,
                                ni8, ni9, ni10, ni11))
    raise ValueError("board is not solvable")


def parse_boards(data):
    """Split the input bytes into packed boards, 16 integers each."""
    numbers = data.split()
    if len(numbers) % 16 != 0:
        raise ValueError("input holds %d integers, not a multiple of 16"
                         % len(numbers))
    boards = []
    for start in range(0, len(numbers), 16):
        board = 0
        for cell in range(16):
            board |= int(numbers[start + cell]) << (4 * cell)
        boards.append(board)
    return boards


def main():
    tables = load_tables()
    names = sorted(os.listdir("/input")) if os.path.isdir("/input") else []
    if names:
        if len(names) != 1:
            raise ValueError("expected one file in /input, found %d"
                             % len(names))
        name = names[0]
        with open(os.path.join("/input", name), "rb") as handle:
            boards = parse_boards(handle.read())
        # A file may repeat a board; solve each distinct board once.
        cache = {}
        answers = []
        for board in boards:
            answer = cache.get(board)
            if answer is None:
                answer = str(solve(board, tables))
                cache[board] = answer
            answers.append(answer)
        os.makedirs("/output", exist_ok=True)
        out_name = name[:-3] + ".out" if name.endswith(".in") else name + ".out"
        with open(os.path.join("/output", out_name), "w",
                  encoding="ascii") as handle:
            handle.write("\n".join(answers) + "\n")
    else:
        # Local use only: boards on stdin, answers on stdout.
        boards = parse_boards(sys.stdin.buffer.read())
        for board in boards:
            print(solve(board, tables))


if __name__ == "__main__":
    main()
