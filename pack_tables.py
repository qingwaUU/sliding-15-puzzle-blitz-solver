"""Build tables.txt from the five unique pattern-database groups.

Compiles gen.c, runs it once per group (the two base partitions
share the bottom group, so five tables cover four readings),
concatenates the raw tables in the order main.py expects,
lzma-compresses them and base64-encodes the result as one line of
plain text.  Run offline only; the solver never builds tables.
"""

import base64
import lzma
import os
import subprocess
import sys
import tempfile

GROUPS = [
    (2, 3, 4, 7, 8),
    (1, 5, 6, 9, 10),
    (11, 12, 13, 14, 15),
    (1, 2, 3, 4, 5),
    (6, 7, 8, 9, 10),
]


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    with tempfile.TemporaryDirectory() as tmp:
        gen = os.path.join(tmp, "gen")
        subprocess.run(["cc", "-O2", "-o", gen,
                        os.path.join(here, "gen.c")], check=True)
        blob = b""
        for group in GROUPS:
            out = os.path.join(tmp, "table.bin")
            subprocess.run([gen] + [str(t) for t in group] + [out],
                           check=True)
            with open(out, "rb") as handle:
                table = handle.read()
            if len(table) != 1 << 20:
                raise ValueError("group %r table is %d bytes"
                                 % (group, len(table)))
            blob += table
    packed = base64.b64encode(
        lzma.compress(blob, preset=9 | lzma.PRESET_EXTREME))
    with open(os.path.join(here, "tables.txt"), "wb") as handle:
        handle.write(packed + b"\n")
    print("tables.txt: %d raw bytes -> %d text bytes"
          % (len(blob), len(packed) + 1))


if __name__ == "__main__":
    sys.exit(main())
