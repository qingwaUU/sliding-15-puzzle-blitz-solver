/* Folded additive PDB table builder for one 5-tile group.
 *
 * Abstract state: positions of the 5 group tiles (nibbles) plus
 * the blank cell.  Sliding a group tile costs 1, sliding any
 * other tile costs 0 (it only repositions the blank).  0-1 BFS
 * from every goal abstract state (group tiles home, blank
 * anywhere else) gives, for each abstract state, the fewest
 * group-tile moves that bring the group home.  The stored table
 * folds over the blank: the entry for a tile placement is the
 * minimum over blank cells, so it never overestimates the group
 * moves of any real solution, whatever the blank does.  The goal
 * blank is not pinned to one cell, which is what keeps the same
 * table admissible when a partition is read transposed.
 *
 * Usage: gen t1 t2 t3 t4 t5 outfile
 * Output: 1<<20 bytes, index = sum pos[t_k] << (4k); placements
 * with repeated cells are never looked up and hold 0.
 * pack_tables.py runs this for the five unique groups and packs
 * the results into tables.txt.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

static const int NB[16][4] = {
    {1,4,-1,-1},{0,2,5,-1},{1,3,6,-1},{2,7,-1,-1},
    {0,5,8,-1},{1,4,6,9},{2,5,7,10},{3,6,11,-1},
    {4,9,12,-1},{5,8,10,13},{6,9,11,14},{7,10,15,-1},
    {8,13,-1,-1},{9,12,14,-1},{10,13,15,-1},{11,14,-1,-1}
};

int main(int argc, char **argv) {
    if (argc != 7) { fprintf(stderr, "usage: gen t1..t5 out\n"); return 1; }
    int tile[5];
    for (int k = 0; k < 5; k++) tile[k] = atoi(argv[1 + k]);
    const int NPOS = 1 << 20;
    const int NSTATE = 1 << 24; /* blank<<20 | positions */
    uint8_t *dist = malloc(NSTATE);
    memset(dist, 255, NSTATE);
    const int DQ = 1 << 26, DMASK = DQ - 1;
    int32_t *deque = malloc(sizeof(int32_t) * DQ);
    long head = 0, tail = 0;
    int goalpos = 0, occupied = 0;
    for (int k = 0; k < 5; k++) {
        goalpos |= (tile[k] - 1) << (4 * k);
        occupied |= 1 << (tile[k] - 1);
    }
    for (int b = 0; b < 16; b++) {
        if (occupied & (1 << b)) continue;
        int s = (b << 20) | goalpos;
        dist[s] = 0;
        deque[tail++ & DMASK] = s;
    }
    while (head < tail) {
        int s = deque[head++ & DMASK];
        int d = dist[s];
        int blank = s >> 20;
        int pos = s & (NPOS - 1);
        for (int i = 0; i < 4; i++) {
            int nb = NB[blank][i];
            if (nb < 0) break;
            int npos = pos, cost = 0;
            for (int k = 0; k < 5; k++) {
                if (((pos >> (4 * k)) & 15) == nb) {
                    npos = (pos & ~(15 << (4 * k)))
                         | (blank << (4 * k));
                    cost = 1;
                    break;
                }
            }
            int ns = (nb << 20) | npos;
            if (dist[ns] > d + cost) {
                dist[ns] = d + cost;
                if (cost == 0) deque[--head & DMASK] = ns;
                else deque[tail++ & DMASK] = ns;
            }
        }
    }
    uint8_t *table = calloc(NPOS, 1);
    int mx = 0;
    for (int pos = 0; pos < NPOS; pos++) {
        int seen = 0, ok = 1;
        for (int k = 0; k < 5; k++) {
            int c = (pos >> (4 * k)) & 15;
            if (seen & (1 << c)) { ok = 0; break; }
            seen |= 1 << c;
        }
        if (!ok) continue;
        int best = 255;
        for (int b = 0; b < 16; b++) {
            if (seen & (1 << b)) continue;
            int d = dist[(b << 20) | pos];
            if (d < best) best = d;
        }
        table[pos] = best;
        if (best > mx) mx = best;
    }
    FILE *f = fopen(argv[6], "wb");
    fwrite(table, 1, NPOS, f);
    fclose(f);
    printf("group %d %d %d %d %d max %d\n",
           tile[0], tile[1], tile[2], tile[3], tile[4], mx);
    return 0;
}
