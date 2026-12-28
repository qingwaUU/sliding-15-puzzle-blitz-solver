"""Pack the raw pattern-database tables into tables.txt.

gen.c writes six 2**20-byte tables back to back (6 MiB raw).
Stored raw or zlib-compressed they put the repository over the
competition's 1 MiB cap, and as a binary file they are not the
source text the entry must run as.  Lzma compresses the six
tables to about 0.41 MB -- far better than zlib's 1.10 MB on
this data, because the tables are smooth -- and base64 turns
that into about 0.55 MB of plain ASCII text.  Base64 rather
than the denser base85: Python's base85 decoder is a
Python-level loop (about 55 ms on this file) while base64
decodes in C (about 1 ms), and the extra text is free under
the cap.  Decompressing at startup takes a few tens of
milliseconds, close to zlib.

Usage: python3 pack_tables.py tables_raw.bin tables.txt
"""

import base64
import lzma
import sys


def main():
    raw_path, text_path = sys.argv[1], sys.argv[2]
    with open(raw_path, "rb") as handle:
        raw = handle.read()
    if len(raw) != 6 * (1 << 20):
        raise ValueError("expected %d raw bytes, got %d"
                         % (6 * (1 << 20), len(raw)))
    packed = lzma.compress(raw, preset=6)
    text = base64.b64encode(packed)
    with open(text_path, "wb") as handle:
        handle.write(text + b"\n")
    print("raw %d, lzma %d, base64 text %d bytes"
          % (len(raw), len(packed), len(text) + 1))


if __name__ == "__main__":
    main()
