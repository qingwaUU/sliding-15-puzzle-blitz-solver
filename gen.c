// Offline PDB builder: exact 0-1 BFS for one tile group, then fold
// over blank position (min), writing a byte table indexed by the
// packed nibble positions of the group's tiles (group order).
// Usage: gen <outfile> <tile1> <tile2> ...
//
// tables.bin is the zlib compression of the six 5-tile tables for
// the groups of main.py's BASE_PARTITIONS, in order:
//   2 3 4 7 8 | 1 5 6 9 10 | 11 12 13 14 15 |
//   1 2 3 4 5 | 6 7 8 9 10 | 11 12 13 14 15
// concatenated raw and compressed as one zlib stream.  This program
// is only run offline; the solver never builds tables at runtime.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

static int nb_cells[16][4];
static int nb_count[16];

int main(int argc, char **argv) {
    if (argc < 3) { fprintf(stderr, "usage\n"); return 1; }
    const char *outpath = argv[1];
    int size = argc - 2;
    int tiles[8];
    for (int i = 0; i < size; i++) tiles[i] = atoi(argv[2 + i]);

    for (int c = 0; c < 16; c++) {
        int r = c / 4, col = c % 4, n = 0;
        if (r > 0) nb_cells[c][n++] = c - 4;
        if (r < 3) nb_cells[c][n++] = c + 4;
        if (col > 0) nb_cells[c][n++] = c - 1;
        if (col < 3) nb_cells[c][n++] = c + 1;
        nb_count[c] = n;
    }

    int shift_blank = 4 * size;
    size_t total = (size_t)1 << (4 * (size + 1));
    uint8_t *dist = malloc(total);
    memset(dist, 0xFF, total);
    // circular deque of int32 states
    size_t cap = (size >= 6) ? ((size_t)1 << 26) : ((size_t)1 << 25);
    int32_t *queue = malloc(cap * sizeof(int32_t));
    size_t head = cap / 2, tail = cap / 2;
    size_t qmask = cap - 1;

    int start = 15 << shift_blank;
    for (int k = 0; k < size; k++) start |= (tiles[k] - 1) << (4 * k);
    dist[start] = 0;
    queue[tail++ & qmask] = start;
    int tile_mask = (1 << shift_blank) - 1;
    long long visited = 0;
    while (head < tail) {
        if (tail - head >= cap - 4) { fprintf(stderr, "queue overflow\n"); return 2; }
        int state = queue[head++ & qmask];
        visited++;
        int d = dist[state];
        int blank = state >> shift_blank;
        int base = state & tile_mask;
        for (int i = 0; i < nb_count[blank]; i++) {
            int nb = nb_cells[blank][i];
            int slot = -1;
            for (int k = 0; k < size; k++) {
                if (((base >> (4 * k)) & 15) == nb) { slot = k; break; }
            }
            if (slot >= 0) {
                int nxt = (base & ~(15 << (4 * slot))) |
                          (blank << (4 * slot)) | (nb << shift_blank);
                if (d + 1 < dist[nxt]) {
                    dist[nxt] = d + 1;
                    queue[tail++ & qmask] = nxt;
                }
            } else {
                int nxt = base | (nb << shift_blank);
                if (d < dist[nxt]) {
                    dist[nxt] = d;
                    queue[--head & qmask] = nxt;
                }
            }
        }
    }
    fprintf(stderr, "group size %d visited %lld\n", size, visited);

    size_t folded_size = (size_t)1 << shift_blank;
    uint8_t *folded = malloc(folded_size);
    int maxv = 0;
    for (size_t idx = 0; idx < folded_size; idx++) {
        int best = 255;
        for (int b = 0; b < 16; b++) {
            int v = dist[idx | ((size_t)b << shift_blank)];
            if (v < best) best = v;
        }
        if (best == 255) best = 0;
        folded[idx] = (uint8_t)best;
        if (best > maxv) maxv = best;
    }
    fprintf(stderr, "folded %zu bytes max %d\n", folded_size, maxv);
    if (size == 6 && strstr(outpath, ".rank")) {
        static const int W[6] = {360360, 24024, 1716, 132, 11, 1};
        size_t rsize = 5765760;
        uint8_t *ranked = calloc(rsize, 1);
        for (size_t idx = 0; idx < folded_size; idx++) {
            int p[6], seen = 0, ok = 1;
            for (int k = 0; k < 6; k++) {
                p[k] = (idx >> (4 * k)) & 15;
                if (seen & (1 << p[k])) { ok = 0; break; }
                seen |= 1 << p[k];
            }
            if (!ok) continue;
            int rank = 0;
            for (int k = 0; k < 6; k++) {
                int c = p[k];
                for (int j = 0; j < k; j++) if (p[j] < p[k]) c--;
                rank += c * W[k];
            }
            ranked[rank] = folded[idx];
        }
        FILE *f = fopen(outpath, "wb");
        fwrite(ranked, 1, rsize, f);
        fclose(f);
        return 0;
    }
    FILE *f = fopen(outpath, "wb");
    fwrite(folded, 1, folded_size, f);
    fclose(f);
    return 0;
}
