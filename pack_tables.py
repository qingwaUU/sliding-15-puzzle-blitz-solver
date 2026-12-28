"""Pack the pattern-database tables into tables.txt.

Run gen.c first (cc -O2 -o gen gen.c && ./gen tables.bin), then
this script: it takes the first three group tables (the groups
of the partition main.py reads, as-is and transposed),
zlib-compresses them at level 9 and writes base64 text wrapped
at 8192 columns.  The output is deterministic: same tables.bin,
same tables.txt, byte for byte.
"""

import base64
import zlib

TABLE_SIZE = 1 << 20


def main():
    with open("tables.bin", "rb") as handle:
        blob = handle.read()
    if len(blob) != 5 * TABLE_SIZE:
        raise ValueError("tables.bin holds %d bytes, expected %d"
                         % (len(blob), 5 * TABLE_SIZE))
    packed = base64.b64encode(
        zlib.compress(blob[:3 * TABLE_SIZE], 9)).decode("ascii")
    lines = [packed[i:i + 8192] for i in range(0, len(packed), 8192)]
    with open("tables.txt", "w", encoding="ascii") as handle:
        handle.write("\n".join(lines) + "\n")
    print("tables.txt: %d base64 chars in %d lines"
          % (len(packed), len(lines)))


if __name__ == "__main__":
    main()
