/*
 * rm_prio: does a ported library served over QNX message passing keep its response time under load?
 *
 * One hog thread per CPU spins at SCHED_FIFO priority HOG_PRIO for 9 ms out of every 10. A client then sends the
 * same query to the sqlite_rm resource manager N times, once at a priority below the hogs and once above them.
 * sqlite_rm itself was started at the default priority: on QNX the thread that receives a message runs at the
 * sender's priority, so the database work is done at the client's priority, not the server's own.
 * Each request is timed with ClockCycles(). Prints p50, p99 and max without load and for both client priorities
 * under load.
 *
 *   rm_prio [path] [iterations]                e.g.  rm_prio /dev/sqlite 500
 */
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/neutrino.h>
#include <sys/syspage.h>

#define HOG_PRIO 30
#define LOW_PRIO 10
#define HIGH_PRIO 60
#define ROWS 1000
static const char *QUERY = "SELECT count(*), sum(x) FROM t WHERE x % 7 = 3;";
static volatile int stop;
static double per_us;

static void *hog(void *arg)
{
    (void)arg;
    uint64_t busy = (uint64_t)(9000 * per_us);
    struct timespec rest = {0, 1000000};
    while (!stop) {
        uint64_t t0 = ClockCycles();
        while (ClockCycles() - t0 < busy)
            ;
        nanosleep(&rest, NULL);
    }
    return NULL;
}

static int cmp(const void *a, const void *b)
{
    uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;
    return x < y ? -1 : x > y;
}

static int phase(const char *name, int fd, int prio, int n)
{
    struct sched_param sp = {.sched_priority = prio};
    if (pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp) != 0) {
        fprintf(stderr, "rm_prio: cannot set SCHED_FIFO %d: run as root\n", prio);
        return 1;
    }
    uint64_t *t = malloc(sizeof(uint64_t) * n);
    char buf[256];
    size_t q = strlen(QUERY);
    for (int i = 0; i < n; i++) {
        uint64_t t0 = ClockCycles();
        if (write(fd, QUERY, q) != (ssize_t)q || lseek(fd, 0, SEEK_SET) != 0 || read(fd, buf, sizeof(buf) - 1) <= 0) {
            fprintf(stderr, "rm_prio: request failed: %s\n", strerror(errno));
            return 1;
        }
        t[i] = ClockCycles() - t0;
    }
    qsort(t, n, sizeof(*t), cmp);
    printf("%-34s n=%d  p50 %9.1f us  p99 %9.1f us  max %9.1f us\n", name, n, t[n / 2] / per_us,
           t[(n * 99) / 100] / per_us, t[n - 1] / per_us);
    free(t);
    return 0;
}

int main(int argc, char **argv)
{
    const char *path = argc > 1 ? argv[1] : "/dev/sqlite";
    int n = argc > 2 ? atoi(argv[2]) : 500;
    per_us = SYSPAGE_ENTRY(qtime)->cycles_per_sec / 1e6;
    int cpus = _syspage_ptr->num_cpu;

    static char sql[64 * 1024];
    size_t len = (size_t)snprintf(sql, sizeof(sql), "DROP TABLE IF EXISTS t; CREATE TABLE t(x INTEGER); BEGIN;");
    for (int i = 0; i < ROWS; i++)
        len += (size_t)snprintf(sql + len, sizeof(sql) - len, "INSERT INTO t VALUES(%d);", i * 31 % 997);
    len += (size_t)snprintf(sql + len, sizeof(sql) - len, "COMMIT;");
    int fd = open(path, O_RDWR);
    if (fd < 0 || write(fd, sql, len) != (ssize_t)len) {
        fprintf(stderr, "rm_prio: cannot set up %s: %s\n", path, strerror(errno));
        return 1;
    }

    printf("query: %s\n%d CPUs; one hog per CPU at SCHED_FIFO %d, busy 9 ms of every 10\n", QUERY, cpus, HOG_PRIO);
    if (phase("no load, client at priority 60", fd, HIGH_PRIO, n))
        return 1;
    pthread_attr_t attr;
    struct sched_param hp = {.sched_priority = HOG_PRIO};
    pthread_attr_init(&attr);
    pthread_attr_setinheritsched(&attr, PTHREAD_EXPLICIT_SCHED);
    pthread_attr_setschedpolicy(&attr, SCHED_FIFO);
    pthread_attr_setschedparam(&attr, &hp);
    pthread_t th[64];
    for (int i = 0; i < cpus && i < 64; i++)
        if (pthread_create(&th[i], &attr, hog, NULL) != 0) {
            fprintf(stderr, "rm_prio: cannot start a hog thread: run as root\n");
            return 1;
        }
    int bad = phase("loaded, client at priority 10", fd, LOW_PRIO, n) ||
              phase("loaded, client at priority 60", fd, HIGH_PRIO, n);
    stop = 1;
    for (int i = 0; i < cpus && i < 64; i++)
        pthread_join(th[i], NULL);
    return bad;
}
