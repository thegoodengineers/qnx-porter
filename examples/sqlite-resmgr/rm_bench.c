/*
 * rm_bench: the cost of using SQLite through the sqlite_rm resource manager instead of linking it in.
 *
 * The same query runs N times two ways, in a SCHED_FIFO thread at priority 60:
 *   via resmgr   write() the SQL to /dev/sqlite, lseek() to 0, read() the rows back (QNX message passing to
 *                the sqlite_rm process);
 *   in process   sqlite3_exec() on an identical in-memory database linked into this program.
 * Each call is timed with ClockCycles() and converted with SYSPAGE_ENTRY(qtime)->cycles_per_sec. Both paths
 * must return the same rows, or the program stops. Prints p50, p99 and max per path.
 *
 *   rm_bench [path] [iterations]               e.g.  rm_bench /dev/sqlite 2000
 */
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/neutrino.h>
#include <sys/syspage.h>
#include <sqlite3.h>

#define ROWS 1000
#define WARMUP 100
static const char *QUERY = "SELECT count(*), sum(x) FROM t WHERE x % 7 = 3;";

static char inproc[256];
static size_t inproc_len;

static int collect(void *unused, int n, char **v, char **names)
{
    (void)unused;
    (void)names;
    for (int i = 0; i < n; i++)
        inproc_len += snprintf(inproc + inproc_len, sizeof(inproc) - inproc_len, "%s%s", i ? "," : "",
                               v[i] ? v[i] : "NULL");
    inproc_len += snprintf(inproc + inproc_len, sizeof(inproc) - inproc_len, "\n");
    return 0;
}

static int cmp(const void *a, const void *b)
{
    uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;
    return x < y ? -1 : x > y;
}

static void report(const char *name, uint64_t *t, int n, double per_us)
{
    qsort(t, n, sizeof(*t), cmp);
    printf("%-12s n=%d  p50 %.1f us  p99 %.1f us  max %.1f us\n", name, n, t[n / 2] / per_us,
           t[(n * 99) / 100] / per_us, t[n - 1] / per_us);
}

static int setup_sql(char *buf, size_t cap)
{
    size_t len = (size_t)snprintf(buf, cap, "DROP TABLE IF EXISTS t; CREATE TABLE t(x INTEGER); BEGIN;");
    for (int i = 0; i < ROWS; i++)
        len += (size_t)snprintf(buf + len, cap - len, "INSERT INTO t VALUES(%d);", i * 31 % 997);
    len += (size_t)snprintf(buf + len, cap - len, "COMMIT;");
    return len < cap ? (int)len : -1;
}

int main(int argc, char **argv)
{
    const char *path = argc > 1 ? argv[1] : "/dev/sqlite";
    int n = argc > 2 ? atoi(argv[2]) : 2000;
    double per_us = SYSPAGE_ENTRY(qtime)->cycles_per_sec / 1e6;
    struct sched_param sp = {.sched_priority = 60};
    if (pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp) != 0)
        fprintf(stderr, "rm_bench: could not set SCHED_FIFO 60 (run as root); timing at the default priority\n");

    static char sql[64 * 1024];
    int len = setup_sql(sql, sizeof(sql));
    int fd = open(path, O_RDWR);
    if (len < 0 || fd < 0 || write(fd, sql, (size_t)len) != len) {
        fprintf(stderr, "rm_bench: cannot set up %s: %s\n", path, strerror(errno));
        return 1;
    }
    sqlite3 *db;
    if (sqlite3_open(":memory:", &db) != SQLITE_OK || sqlite3_exec(db, sql, NULL, NULL, NULL) != SQLITE_OK) {
        fprintf(stderr, "rm_bench: in-process database setup failed\n");
        return 1;
    }

    uint64_t *via = malloc(sizeof(uint64_t) * n), *in = malloc(sizeof(uint64_t) * n);
    char buf[256];
    ssize_t got = 0;
    size_t q = strlen(QUERY);
    for (int i = -WARMUP; i < n; i++) {
        uint64_t t0 = ClockCycles();
        if (write(fd, QUERY, q) != (ssize_t)q || lseek(fd, 0, SEEK_SET) != 0 ||
            (got = read(fd, buf, sizeof(buf) - 1)) <= 0) {
            fprintf(stderr, "rm_bench: request through %s failed: %s\n", path, strerror(errno));
            return 1;
        }
        uint64_t t1 = ClockCycles();
        inproc_len = 0;
        sqlite3_exec(db, QUERY, collect, NULL, NULL);
        uint64_t t2 = ClockCycles();
        if (i >= 0) {
            via[i] = t1 - t0;
            in[i] = t2 - t1;
        }
    }
    buf[got] = '\0';
    if (strcmp(buf, inproc) != 0) {
        fprintf(stderr, "rm_bench: results differ: resmgr \"%s\" in-process \"%s\"\n", buf, inproc);
        return 1;
    }
    printf("query: %s\nrows: %s", QUERY, buf);
    printf("SQLite %s, %d rows, SCHED_FIFO 60, ClockCycles() at %.0f MHz\n", sqlite3_libversion(), ROWS, per_us);
    report("via resmgr", via, n, per_us);
    report("in process", in, n, per_us);
    return 0;
}
