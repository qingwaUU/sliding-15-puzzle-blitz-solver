/* Build folded 5-tile pattern-database tables for the 15-puzzle.
 *
 * For one group of five tiles, the abstract state is the cells of
 * the five group tiles plus the blank (six distinct cells, indexed
 * in base 16: 16^6 states).  Sliding a group tile into the blank
 * costs 1; sliding any other tile (blank moves, group tiles stay)
 * costs 0.  A 0-1 BFS from the single state with the group tiles
 * home and the blank on its goal cell 15 (every real solution
 * ends with the blank there, so requiring it keeps the table
 * admissible and makes it strictly stronger than seeding from
 * every blank cell) gives, for each abstract state, the fewest
 * group-tile moves that bring the group home with the blank
 * ending on cell 15.  The emitted table folds over the starting
 * blank: entry[p0..p4] (base 16, 16^5 entries) is the minimum
 * over blank cells distinct from the tile cells.  Entries with
 * colliding tile cells are never queried and are emitted as 0.
 * Transposition fixes cell 15, so the same tables serve the
 * transposed readings in main.py.
 *
 * Usage: gen <out.bin>   (writes the five unique group tables of
 * the two partitions used by main.py, concatenated, 5 * 16^5
 * bytes).  Build: cc -O2 -o gen gen.c
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

static const int GROUPS[5][5] = {
    {2, 3, 4, 7, 8},
    {1, 5, 6, 9, 10},
    {11, 12, 13, 14, 15},
    {1, 2, 3, 4, 5},
    {6, 7, 8, 9, 10},
};

/* Neighbour cells of each of the 16 cells, row-major. */
static const int NB[16][4] = {
    {1, 4, -1, -1}, {0, 2, 5, -1}, {1, 3, 6, -1}, {2, 7, -1, -1},
    {0, 5, 8, -1}, {1, 4, 6, 9}, {2, 5, 7, 10}, {3, 6, 11, -1},
    {4, 9, 12, -1}, {5, 8, 10, 13}, {6, 9, 11, 14}, {7, 10, 15, -1},
    {8, 13, -1, -1}, {9, 12, 14, -1}, {10, 13, 15, -1}, {11, 14, -1, -1},
};

#define NSTATES (1 << 24) /* 16^6, digits: tile0..tile4, blank */
#define TSIZE (1 << 20)   /* 16^5 */

static uint8_t dist[NSTATES];
static int32_t deque_buf[NSTATES + 16];

static void build_group(const int group[5], uint8_t *table)
{
    memset(dist, 0xFF, NSTATES);
    int head = NSTATES / 2, tail = NSTATES / 2;
    /* Goal state: group tiles home, blank on goal cell 15.
     * No group contains a tile whose home is cell 15, so this
     * state is always valid. */
    int home = 0;
    for (int k = 0; k < 5; k++)
        home |= (group[k] - 1) << (4 * k);
    int start = home | (15 << 20);
    dist[start] = 0;
    deque_buf[tail++] = start;
    while (head < tail) {
        int state = deque_buf[head++];
        int d = dist[state];
        int blank = (state >> 20) & 15;
        for (int i = 0; i < 4; i++) {
            int nb = NB[blank][i];
            if (nb < 0)
                continue;
            /* Which group tile, if any, sits on nb? */
            int hit = -1;
            for (int k = 0; k < 5; k++) {
                if (((state >> (4 * k)) & 15) == nb) {
                    hit = k;
                    break;
                }
            }
            int next, nd;
            if (hit >= 0) {
                /* Group tile slides into the blank: cost 1, and
                 * the blank ends on the tile's old cell. */
                next = (state & ~(15 << (4 * hit)) & ~(15 << 20))
                     | (blank << (4 * hit)) | (nb << 20);
                nd = d + 1;
            } else {
                /* Other tile slides: cost 0, blank moves. */
                next = (state & ~(15 << 20)) | (nb << 20);
                nd = d;
            }
            if (nd < dist[next]) {
                dist[next] = (uint8_t)nd;
                if (nd == d)
                    deque_buf[--head] = next; /* push front */
                else
                    deque_buf[tail++] = next; /* push back */
            }
        }
    }
    /* Fold over the blank. */
    for (int index = 0; index < TSIZE; index++) {
        int occ = 0, ok = 1;
        for (int k = 0; k < 5; k++) {
            int cell = (index >> (4 * k)) & 15;
            if (occ & (1 << cell)) {
                ok = 0;
                break;
            }
            occ |= 1 << cell;
        }
        if (!ok) {
            table[index] = 0;
            continue;
        }
        int best = 255;
        for (int blank = 0; blank < 16; blank++) {
            if (occ & (1 << blank))
                continue;
            int v = dist[index | (blank << 20)];
            if (v < best)
                best = v;
        }
        table[index] = (uint8_t)best;
    }
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: gen <out.bin>\n");
        return 1;
    }
    FILE *out = fopen(argv[1], "wb");
    if (!out) {
        perror("fopen");
        return 1;
    }
    static uint8_t table[TSIZE];
    for (int g = 0; g < 5; g++) {
        build_group(GROUPS[g], table);
        int mx = 0;
        for (int i = 0; i < TSIZE; i++)
            if (table[i] > mx)
                mx = table[i];
        fprintf(stderr, "group %d max %d\n", g, mx);
        if (fwrite(table, 1, TSIZE, out) != TSIZE) {
            perror("fwrite");
            return 1;
        }
    }
    fclose(out);
    return 0;
}
