/* Offline builder for the pattern-database tables in tables.txt.
 *
 * For each of the six 5-tile groups (two base partitions, three
 * groups each, in the order main.py lists them) this runs a 0-1
 * BFS over the abstract state space: the cells of the group's
 * five tiles plus the blank cell, all distinct.  Sliding a group
 * tile into the blank costs 1; sliding any other tile costs 0
 * because it only repositions the blank.  The BFS starts from
 * the single state with the five tiles home and the blank on
 * its goal cell 15 at distance 0 -- every real solution ends
 * with the blank there, so requiring it keeps the table
 * admissible and makes it stronger than starting from every
 * blank cell.  The distance of a state is then the minimum
 * number of group-tile moves needed to bring the group home
 * and the blank to cell 15 from that state.  The stored table
 * folds over the starting blank: entry for a
 * tile placement is the minimum distance over all blank cells,
 * indexed by the five tile cells packed as nibbles in group
 * order.  Placements with a repeated cell are never looked up
 * and stay 0.
 *
 * Usage: cc -O2 -o gen gen.c && ./gen tables_raw.bin
 * then:  python3 pack_tables.py tables_raw.bin tables.txt
 * The raw file is a build intermediate and is not committed;
 * tables.txt (lzma + base85 text) is what main.py reads.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const int GROUPS[6][5] = {
    {2, 3, 4, 7, 8},    {1, 5, 6, 9, 10},   {11, 12, 13, 14, 15},
    {1, 2, 3, 4, 5},    {6, 7, 8, 9, 10},   {11, 12, 13, 14, 15},
};

/* Neighbour cells of each cell, -1 terminated, row-major board. */
static const int NEIGHBOURS[16][5] = {
    {1, 4, -1, -1, -1},       {0, 2, 5, -1, -1},
    {1, 3, 6, -1, -1},        {2, 7, -1, -1, -1},
    {0, 5, 8, -1, -1},        {1, 4, 6, 9, -1},
    {2, 5, 7, 10, -1},       {3, 6, 11, -1, -1},
    {4, 9, 12, -1, -1},       {5, 8, 10, 13, -1},
    {6, 9, 11, 14, -1},       {7, 10, 15, -1, -1},
    {8, 13, -1, -1, -1},      {9, 12, 14, -1, -1},
    {10, 13, 15, -1, -1},     {11, 14, -1, -1, -1},
};

#define TABLE_SIZE (1 << 20)
/* Abstract state: five tile cells and the blank, one nibble
 * each, so 2^24 slots; only distinct-cell states are reached. */
#define STATE_SPACE (1 << 24)

static signed char dist[STATE_SPACE];
static int deque_buf[STATE_SPACE + 16];
static unsigned char table[TABLE_SIZE];

static void build_group(const int group[5])
{
    memset(dist, -1, sizeof(dist));
    memset(table, 0, sizeof(table));

    /* Circular deque; head grows down for push-front. */
    long head = STATE_SPACE / 2, tail = STATE_SPACE / 2;
    int home = 0;
    for (int k = 0; k < 5; k++)
        home |= (group[k] - 1) << (4 * k);
    /* Blank on its goal cell; no group contains a tile whose
     * home is cell 15, so this state is always valid. */
    int start = home | (15 << 20);
    dist[start] = 0;
    deque_buf[--head] = start;

    while (head < tail) {
        int state = deque_buf[head++];
        int d = dist[state];
        int blank = (state >> 20) & 15;
        int pos[5];
        for (int k = 0; k < 5; k++)
            pos[k] = (state >> (4 * k)) & 15;
        for (int i = 0; NEIGHBOURS[blank][i] >= 0; i++) {
            int nb = NEIGHBOURS[blank][i];
            int moved = -1;
            for (int k = 0; k < 5; k++)
                if (pos[k] == nb)
                    moved = k;
            int next = state & ~(15 << 20);
            int cost = 0;
            if (moved >= 0) {
                next &= ~(15 << (4 * moved));
                next |= blank << (4 * moved);
                cost = 1;
            }
            next |= nb << 20;
            if (dist[next] < 0 || dist[next] > d + cost) {
                dist[next] = (signed char)(d + cost);
                if (cost == 0)
                    deque_buf[--head] = next;
                else
                    deque_buf[tail++] = next;
            }
        }
    }

    /* Fold over the blank. */
    int reached = 0, max_value = 0;
    for (int index = 0; index < TABLE_SIZE; index++) {
        int mask = 0, distinct = 1;
        for (int k = 0; k < 5; k++) {
            int cell = (index >> (4 * k)) & 15;
            if (mask & (1 << cell))
                distinct = 0;
            mask |= 1 << cell;
        }
        if (!distinct)
            continue;
        int best = 127;
        for (int blank = 0; blank < 16; blank++) {
            if (mask & (1 << blank))
                continue;
            int d = dist[index | (blank << 20)];
            if (d >= 0 && d < best)
                best = d;
        }
        if (best == 127) {
            fprintf(stderr, "unreached placement %d\n", index);
            exit(1);
        }
        table[index] = (unsigned char)best;
        reached++;
        if (best > max_value)
            max_value = best;
    }
    if (table[home] != 0) {
        fprintf(stderr, "goal placement is not 0\n");
        exit(1);
    }
    fprintf(stderr, "group %d %d %d %d %d: %d placements, max %d\n",
            group[0], group[1], group[2], group[3], group[4],
            reached, max_value);
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: %s tables_raw.bin\n", argv[0]);
        return 1;
    }
    FILE *out = fopen(argv[1], "wb");
    if (!out) {
        perror(argv[1]);
        return 1;
    }
    for (int g = 0; g < 6; g++) {
        build_group(GROUPS[g]);
        if (fwrite(table, 1, TABLE_SIZE, out) != TABLE_SIZE) {
            perror("fwrite");
            return 1;
        }
    }
    if (fclose(out) != 0) {
        perror("fclose");
        return 1;
    }
    return 0;
}
