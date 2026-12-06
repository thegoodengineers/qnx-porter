/*
 * sqlite_rm: SQLite as a QNX resource manager.
 *
 * Mounts a path (default /dev/sqlite) in QNX's path space. Writing SQL to it runs the statements in one SQLite
 * database (in memory by default); reading it returns the rows of the last statement as comma-separated lines,
 * or "error: ..." if it failed. Any QNX program can use the database with open()/write()/read(), and the shell
 * with echo and cat, with no SQLite code of its own: the requests travel as QNX messages to this process.
 *
 *   sqlite_rm [path] [database file]          e.g.  sqlite_rm /dev/sqlite /data/var/app.db &
 *   echo "CREATE TABLE t(x); INSERT INTO t VALUES(42);" > /dev/sqlite
 *   echo "SELECT x FROM t;" > /dev/sqlite; cat /dev/sqlite
 *
 * SQLite itself is qnx-porter's QNX 8.0 port of the upstream release (examples/sqlite-resmgr/run.sh builds it).
 * One database and one result buffer are shared by every client: a demonstration, not a multi-user server.
 * QNX APIs used: dispatch_create, resmgr_attach, iofunc_* defaults, resmgr_msgget, _IO_SET_*_NBYTES.
 */
/* Handlers get the default iofunc types (attribute and open-control block) instead of void pointers. */
struct _iofunc_attr;
#define RESMGR_HANDLE_T struct _iofunc_attr
struct _iofunc_ocb;
#define RESMGR_OCB_T struct _iofunc_ocb
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/dispatch.h>
#include <sys/iofunc.h>
#include <sys/neutrino.h>
#include <sqlite3.h>

static resmgr_connect_funcs_t connect_funcs;
static resmgr_io_funcs_t io_funcs;
static iofunc_attr_t attr;
static sqlite3 *db;
static char *result;
static size_t result_len, result_cap;

static int out(const char *s)
{
    size_t n = strlen(s);
    if (result_len + n + 1 > result_cap) {
        size_t cap = (result_len + n + 1) * 2;
        char *p = realloc(result, cap);
        if (!p)
            return -1;
        result = p;
        result_cap = cap;
    }
    memcpy(result + result_len, s, n + 1);
    result_len += n;
    return 0;
}

static int row(void *unused, int n, char **values, char **names)
{
    (void)unused;
    (void)names;
    for (int i = 0; i < n; i++) {
        if ((i && out(",")) || out(values[i] ? values[i] : "NULL"))
            return 1;
    }
    return out("\n") ? 1 : 0;
}

static int io_write(resmgr_context_t *ctp, io_write_t *msg, RESMGR_OCB_T *ocb)
{
    int status = iofunc_write_verify(ctp, msg, ocb, NULL);
    if (status != EOK)
        return status;
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE)
        return ENOSYS;
    size_t nbytes = _IO_WRITE_GET_NBYTES(msg);
    char *sql = malloc(nbytes + 1);
    if (!sql)
        return ENOMEM;
    if (resmgr_msgget(ctp, sql, nbytes, sizeof(msg->i)) == -1) {
        free(sql);
        return errno;
    }
    sql[nbytes] = '\0';
    result_len = 0;
    if (out(""))
        return ENOMEM;
    char *err = NULL;
    if (sqlite3_exec(db, sql, row, NULL, &err) != SQLITE_OK) {
        out("error: ");
        out(err ? err : "unknown");
        out("\n");
        sqlite3_free(err);
    }
    free(sql);
    attr.nbytes = result_len;
    attr.flags |= IOFUNC_ATTR_MTIME | IOFUNC_ATTR_CTIME;
    _IO_SET_WRITE_NBYTES(ctp, nbytes);
    return EOK;
}

static int io_read(resmgr_context_t *ctp, io_read_t *msg, RESMGR_OCB_T *ocb)
{
    int status = iofunc_read_verify(ctp, msg, ocb, NULL);
    if (status != EOK)
        return status;
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE)
        return ENOSYS;
    size_t left = (size_t)ocb->offset < result_len ? result_len - (size_t)ocb->offset : 0;
    size_t n = _IO_READ_GET_NBYTES(msg) < left ? _IO_READ_GET_NBYTES(msg) : left;
    attr.flags |= IOFUNC_ATTR_ATIME;
    _IO_SET_READ_NBYTES(ctp, n);
    if (n == 0)
        return _RESMGR_NPARTS(0);
    SETIOV(ctp->iov, result + ocb->offset, n);
    ocb->offset += n;
    return _RESMGR_NPARTS(1);
}

int main(int argc, char **argv)
{
    const char *path = argc > 1 ? argv[1] : "/dev/sqlite";
    const char *file = argc > 2 ? argv[2] : ":memory:";
    if (sqlite3_open(file, &db) != SQLITE_OK) {
        fprintf(stderr, "sqlite_rm: cannot open %s: %s\n", file, sqlite3_errmsg(db));
        return 1;
    }
    dispatch_t *dpp = dispatch_create();
    if (!dpp) {
        perror("sqlite_rm: dispatch_create");
        return 1;
    }
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect_funcs, _RESMGR_IO_NFUNCS, &io_funcs);
    io_funcs.read = io_read;
    io_funcs.write = io_write;
    iofunc_attr_init(&attr, S_IFNAM | 0666, NULL, NULL);
    resmgr_attr_t rattr;
    memset(&rattr, 0, sizeof(rattr));
    rattr.nparts_max = 1;
    rattr.msg_max_size = 65536;
    if (resmgr_attach(dpp, &rattr, path, _FTYPE_ANY, 0, &connect_funcs, &io_funcs, &attr) == -1) {
        perror("sqlite_rm: resmgr_attach");
        return 1;
    }
    printf("sqlite_rm: SQLite %s serving %s at %s\n", sqlite3_libversion(), file, path);
    fflush(stdout);
    dispatch_context_t *ctp = dispatch_context_alloc(dpp);
    for (;;) {
        if ((ctp = dispatch_block(ctp)) == NULL) {
            perror("sqlite_rm: dispatch_block");
            return 1;
        }
        dispatch_handler(ctp);
    }
}
