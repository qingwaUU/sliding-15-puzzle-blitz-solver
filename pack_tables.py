"""Pack the pattern-database tables into tables.txt.

Run gen.c first (cc -O2 -o gen gen.c && ./gen tables.bin), then
this script: it takes the five unique group tables (the two
partitions main.py reads, as-is and transposed, sharing the
(11, 12, 13, 14, 15) table), lzma-compresses them and writes
base64 text as one line.  Lzma brings the five tables to about
0.41 MB (about 0.55 MB as base64), far under the competition's
1 MiB source cap; zlib on the same tables is about 0.92 MB
compressed, over 1.2 MB as base64, which would break the cap.
Base64 rather than the denser base85 because Python's base85
decoder is a Python-level loop while base64 decodes in C; the
extra text is free under the cap.  The output is deterministic:
same tables.bin, same tables.txt, byte for byte.
"""

import base64
import lzma

TABLE_SIZE = 1 << 20


def main():
    with open("tables.bin", "rb") as handle:
        blob = handle.read()
    if len(blob) != 5 * TABLE_SIZE:
        raise ValueError("tables.bin holds %d bytes, expected %d"
                         % (len(blob), 5 * TABLE_SIZE))
    packed = base64.b64encode(lzma.compress(blob, preset=6))
    with open("tables.txt", "wb") as handle:
        handle.write(packed + b"\n")
    print("tables.txt: %d base64 chars in one line" % len(packed))


if __name__ == "__main__":
    main()
