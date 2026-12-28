"""Sliding 15-puzzle: exact optimal solver.

Why this version exists
-----------------------
Version 2 was judged nondeterministic and passed only 3 of 7 cases.
Its algorithm had no randomness, no time cutoff and no hash-order
dependence, so the disagreement between runs must have come from
timing: it decompressed a base64+lzma table blob at startup (slow,
and variable under load) and its weak 4+4+4+3-tile heuristic made
hard boards expand so many nodes that runs crossed the limit
unevenly.  Version 3 attacked both causes with larger 5-tile
groups and leaner search nodes, but stored its tables as a binary
zlib blob that put the repository over the competition's 1 MiB
source-text cap, so it could not be entered.  This version keeps
the version 3 heuristic and search exactly, and only changes the
table encoding: the same six tables are lzma-compressed and
base64-encoded into tables.txt, plain source text of about
0.55 MB, so the whole repository fits the cap with room to
spare.  Base64 rather than the denser base85 because Python's
base85 decoder is a Python-level loop that took about 55 ms on
this file, while base64 decodes in C in about 1 ms; the extra
34 KB of text is free under the cap.  Lzma decompresses these
tables in a few tens of milliseconds, close to zlib, because
the raw tables are only 6 MiB; the slow startup of version 2
came from its much larger raw blob.  The solver is fully deterministic: fixed neighbour
order, list stacks, a dict used only for lookups, no clocks, no
randomness, no early stopping.

Method
------
Disjoint additive pattern databases (PDBs), precomputed offline by
gen.c and packed by pack_tables.py into tables.txt.  The 15 tiles
are partitioned into three groups of five; for each group a table
holds, for every placement of that group's tiles, the minimum
number of moves of tiles of that group needed to bring them to
their goal cells, minimised over the blank position ("folded"
over the blank).  In the abstract space behind the table, sliding
a group tile into the blank costs 1 and sliding any other tile
costs 0 (it only repositions the blank), so every real solution
moves a group's tiles at least as many times as its table value
for the actual blank position, and therefore at least the folded
minimum.  The groups of a partition are disjoint, so the sum of
the three group values never overestimates the true optimum: it
is an admissible heuristic.

Two base partitions are precomputed,

    (2,3,4,7,8) (1,5,6,9,10) (11,12,13,14,15)
    (1,2,3,4,5) (6,7,8,9,10) (11,12,13,14,15)

and each is also used transposed (rows and columns swapped), which
needs no extra tables: the transposed partition's group values
are read from the same tables at transposed tile positions,
because transposition fixes the blank's goal cell.  The heuristic
is the maximum of the four partition sums, still admissible.
Six 5-tile tables of 2**20 bytes each are stored; lzma plus
base64 brings the text file to about 0.55 MB.

Folding has one subtlety: the folded heuristic is admissible but
not consistent -- one move can lower a folded group value by more
than 1, because the minimising blank position can change.  So a
child's f = g + h can be smaller than its parent's f.  The search
is A* with one stack per f value and explicitly lets the current
f drop back to a child's f when that happens, so nodes are always
expanded in nondecreasing f order; a transposition table maps
each board to the best g reached and reopens a board reached
again with a smaller g.  The goal is returned the first time it
is generated from a board with the smallest f in the queue: that
board has h >= 1, so the returned g + 1 is at most its f, and
every queued board has f at least as large, so no shorter
solution exists.  The answer is the proven optimum, every run,
with no time-based cutoff anywhere.

Because the folded tables do not mention the blank, a move
changes only the moved tile's group index in each partition; the
other group indices and values travel unchanged in the node.  A
board is a 64-bit integer with one nibble per cell, a group index
packs its five tile positions as nibbles, and the twelve group
values are packed six bits each into one integer.

Input/output contract: read the single file in /input, which
holds 1-14 boards of 4 lines each (4 space-separated integers
0-15 per line, no separators, no count), and write
/output/<id>.out with the optimal move count of each board, one
per line, in order.  With no /input file, boards are read from
stdin and answers printed, for local checks.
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
IDENT = tuple(range(16))
TRANSPOSE = tuple((cell % 4) * 4 + cell // 4 for cell in range(16))

# The two base partitions, three groups of five tiles each.  The
# order of tiles inside a group fixes the nibble order of its
# table index; gen.c builds the tables in exactly this order,
# base partitions in the order below, groups left to right.
BASE_PARTITIONS = (
    ((2, 3, 4, 7, 8), (1, 5, 6, 9, 10), (11, 12, 13, 14, 15)),
    ((1, 2, 3, 4, 5), (6, 7, 8, 9, 10), (11, 12, 13, 14, 15)),
)
TABLE_SIZE = 1 << 20


def transpose_tile(tile):
    row, col = (tile - 1) // 4, (tile - 1) % 4
    return col * 4 + row + 1


def build_specs(tables):
    """Four partitions: each base partition and its transpose.

    A partition is a list of (table, group, cell_map); for the
    transposed partition the group tiles are transposed and tile
    positions are mapped through TRANSPOSE before indexing the
    same table the base group uses.
    """
    specs = []
    for base_index, partition in enumerate(BASE_PARTITIONS):
        base_tables = tables[3 * base_index:3 * base_index + 3]
        specs.append([(base_tables[gi], group, IDENT)
                      for gi, group in enumerate(partition)])
        specs.append([(base_tables[gi],
                       tuple(transpose_tile(tile) for tile in group),
                       TRANSPOSE)
                      for gi, group in enumerate(partition)])
    return specs


def build_tile_info(specs):
    """Per tile, per partition: how to update that partition.

    Each entry is (slot, slot_shift, slot_mask, table, cell_map,
    value_shift, value_mask): slot is the group's position in the
    node's index list (partition * 3 + group), slot_shift/mask
    locate the tile's nibble inside the group index, and
    value_shift/mask locate the group's value inside the packed
    value integer.
    """
    tile_info = [None] * 16
    for tile in range(1, 16):
        info = []
        for p, partition in enumerate(specs):
            for gi, (table, group, cell_map) in enumerate(partition):
                if tile in group:
                    slot = p * 3 + gi
                    slot_shift = 4 * group.index(tile)
                    info.append((slot, slot_shift, ~(15 << slot_shift),
                                 table, cell_map, 6 * slot,
                                 ~(63 << (6 * slot))))
        tile_info[tile] = tuple(info)
    return tuple(tile_info)


def load_tables():
    """Decode the six PDB tables from tables.txt.

    The file sits next to this script (the working directory is
    not the repository) and holds one line of base64 text: the
    lzma-compressed concatenation of the six tables in
    base-partition and group order, each indexed directly by the
    packed tile positions.  Entries whose nibbles are not
    distinct cells are never looked up.
    """
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "tables.txt")
    with open(path, "rb") as handle:
        text = handle.read().split()
    blob = lzma.decompress(base64.b64decode(b"".join(text)))
    if len(blob) != 6 * TABLE_SIZE:
        raise ValueError("tables.txt holds %d raw bytes, expected %d"
                         % (len(blob), 6 * TABLE_SIZE))
    return [blob[i * TABLE_SIZE:(i + 1) * TABLE_SIZE]
            for i in range(6)]


def initial_state(board, specs):
    """Blank cell, group indices, group values, partition sums."""
    pos = [0] * 16
    for cell in range(16):
        pos[(board >> SHIFT[cell]) & 15] = cell
    idx = []
    vals = []
    sums = []
    for partition in specs:
        total = 0
        for table, group, cell_map in partition:
            index = 0
            for k, tile in enumerate(group):
                index |= cell_map[pos[tile]] << (4 * k)
            idx.append(index)
            value = table[index]
            vals.append(value)
            total += value
        sums.append(total)
    return pos[0], idx, vals, sums


def solve(board, specs, tile_info):
    """Proven optimal move count for one packed board."""
    if board == GOAL:
        return 0
    blank, idx, vals, sums = initial_state(board, specs)
    vpack = 0
    for i, value in enumerate(vals):
        vpack |= value << (6 * i)
    s0, s1, s2, s3 = sums
    h = s0
    if s1 > h:
        h = s1
    if s2 > h:
        h = s2
    if s3 > h:
        h = s3

    # One stack per f value.  Children are pushed in generation
    # order, so the stack pops the most recently generated board
    # of the smallest f first, which tends to dive along a
    # promising path instead of spreading over the whole f level.
    buckets = [[] for _ in range(160)]
    buckets[h].append((board, blank, -1, 0, idx, vpack,
                       s0, s1, s2, s3))
    best = {board: 0}
    best_get = best.get
    neighbours = NEIGHBOURS
    goal = GOAL
    f = h
    while f < 160:
        stack = buckets[f]
        if not stack:
            f += 1
            continue
        board, blank, prev, g, idx, vpack, s0, s1, s2, s3 = \
            stack.pop()
        if best_get(board, -1) < g:
            continue
        ng = g + 1
        blank_shift = SHIFT[blank]
        for nb, nb_shift in neighbours[blank]:
            if nb == prev:
                # Sliding the same tile straight back can never
                # be part of a shortest solution.
                continue
            tile = (board >> nb_shift) & 15
            nboard = board ^ (tile << blank_shift) ^ \
                (tile << nb_shift)
            if best_get(nboard, 999) <= ng:
                continue
            if nboard == goal:
                return ng
            # Update the moved tile's group in each of the four
            # partitions; every other group index and value is
            # unchanged because the folded tables ignore the
            # blank.
            info = tile_info[tile]
            nidx = idx.copy()
            nvpack = vpack
            slot, tsh, mask, table, cmap, vsh, vmask = info[0]
            ni = (idx[slot] & mask) | (cmap[blank] << tsh)
            nidx[slot] = ni
            nv = table[ni]
            ov = (vpack >> vsh) & 63
            ns0 = s0 + nv - ov
            if nv != ov:
                nvpack = (nvpack & vmask) | (nv << vsh)
            slot, tsh, mask, table, cmap, vsh, vmask = info[1]
            ni = (idx[slot] & mask) | (cmap[blank] << tsh)
            nidx[slot] = ni
            nv = table[ni]
            ov = (vpack >> vsh) & 63
            ns1 = s1 + nv - ov
            if nv != ov:
                nvpack = (nvpack & vmask) | (nv << vsh)
            slot, tsh, mask, table, cmap, vsh, vmask = info[2]
            ni = (idx[slot] & mask) | (cmap[blank] << tsh)
            nidx[slot] = ni
            nv = table[ni]
            ov = (vpack >> vsh) & 63
            ns2 = s2 + nv - ov
            if nv != ov:
                nvpack = (nvpack & vmask) | (nv << vsh)
            slot, tsh, mask, table, cmap, vsh, vmask = info[3]
            ni = (idx[slot] & mask) | (cmap[blank] << tsh)
            nidx[slot] = ni
            nv = table[ni]
            ov = (vpack >> vsh) & 63
            ns3 = s3 + nv - ov
            if nv != ov:
                nvpack = (nvpack & vmask) | (nv << vsh)
            best[nboard] = ng
            m = ns0
            if ns1 > m:
                m = ns1
            if ns2 > m:
                m = ns2
            if ns3 > m:
                m = ns3
            nf = ng + m
            buckets[nf].append((nboard, nb, blank, ng, nidx,
                                nvpack, ns0, ns1, ns2, ns3))
            if nf < f:
                # The folded heuristic is not consistent, so a
                # child's f can drop below the current f; go
                # back so expansion stays in nondecreasing f
                # order.
                f = nf
    raise ValueError("board is not solvable")


def parse_boards(data):
    """Split the input bytes into packed boards, 16 ints each."""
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
    tile_info = build_tile_info(specs)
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
                answer = str(solve(board, specs, tile_info))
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
            print(solve(board, specs, tile_info))


if __name__ == "__main__":
    main()
