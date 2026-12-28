"""Offline builder for the pattern-database tables in tables.txt.

This script is not run by the solver; it was run once, before
submission, to precompute the tables that main.py loads at startup.

For each group of tiles it runs a 0-1 BFS over the abstract state
space: the positions of the group's tiles plus the blank, packed as
nibbles (tile positions first, in group order, then the blank).  The
start state is the goal placement of the group with the blank on its
goal cell.  A move slides a neighbouring cell's tile into the blank:
cost 1 if that tile belongs to the group, cost 0 otherwise (only the
blank moves in the abstraction).  The resulting distance of a state
is the minimum number of moves of group tiles needed to bring the
group home, which is exactly the additive PDB value main.py sums
over a partition.

The twelve finished tables (three partitions of four groups, in
main.PARTITIONS order) are concatenated, lzma-compressed as a single
stream and base64-encoded into tables.txt.  One stream compresses
better than twelve and decompresses faster at solver startup.
Entries whose nibbles are not distinct cells are unreachable and are
stored as zero.
"""

import base64
import lzma
from collections import deque

from main import NEIGHBOURS, PARTITIONS

NEIGHBOUR_CELLS = tuple(
    tuple(nb for nb, _shift in NEIGHBOURS[cell]) for cell in range(16)
)


def build_table(group):
    """0-1 BFS distances for one tile group, indexed by packed nibbles."""
    size = len(group)
    dist = bytearray(b"\xff" * (1 << (4 * (size + 1))))
    start = 15 << (4 * size)
    for k, tile in enumerate(group):
        start |= (tile - 1) << (4 * k)
    dist[start] = 0
    queue = deque([start])
    tile_mask = (1 << (4 * size)) - 1
    while queue:
        state = queue.popleft()
        d = dist[state]
        blank = state >> (4 * size)
        base = state & tile_mask
        for nb in NEIGHBOUR_CELLS[blank]:
            slot = -1
            rest = base
            for k in range(size):
                if (rest & 15) == nb:
                    slot = k
                    break
                rest >>= 4
            if slot >= 0:
                # A group tile slides into the blank: cost 1.
                nxt = ((base & ~(15 << (4 * slot))) | (blank << (4 * slot))
                       | (nb << (4 * size)))
                if d + 1 < dist[nxt]:
                    dist[nxt] = d + 1
                    queue.append(nxt)
            else:
                # Some other tile slides in: only the blank moves in
                # the abstraction, cost 0.
                nxt = base | (nb << (4 * size))
                if d < dist[nxt]:
                    dist[nxt] = d
                    queue.appendleft(nxt)
    return bytes(dist).replace(b"\xff", b"\x00")


def main():
    tables = []
    for partition in PARTITIONS:
        for group in partition:
            table = build_table(group)
            tables.append(table)
            print("group", group, "table", len(table), "bytes")
    blob = b"".join(tables)
    encoded = base64.b64encode(lzma.compress(blob, preset=9))
    print("raw", len(blob), "bytes, base64", len(encoded), "bytes")
    with open("tables.txt", "wb") as handle:
        handle.write(encoded + b"\n")


if __name__ == "__main__":
    main()
