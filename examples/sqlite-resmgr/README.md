# SQLite as a QNX resource manager

A ported library is most useful on QNX when it becomes a QNX service. This example takes qnx-porter's QNX 8.0
port of SQLite (the upstream release, built in one round with no patch) and serves it as a **resource manager**:
it mounts `/dev/sqlite` in QNX's path space, and any program, or the shell, uses the database with ordinary
`open()`/`write()`/`read()`, `echo` and `cat`. Requests travel as QNX messages to the `sqlite_rm` process; the
clients contain no SQLite code.

```
$ ./sqlite_rm /dev/sqlite &
sqlite_rm: SQLite 3.54.1 serving :memory: at /dev/sqlite
$ echo "CREATE TABLE sensor(id INTEGER, name TEXT, value REAL); INSERT INTO sensor VALUES(1,'wheel_speed',12.5),(2,'brake_temp',81.0),(3,'battery_v',12.6);" > /dev/sqlite
$ echo "SELECT name, value FROM sensor WHERE value > 12 ORDER BY value DESC;" > /dev/sqlite; cat /dev/sqlite
brake_temp,81.0
battery_v,12.6
wheel_speed,12.5
$ echo "SELECT nosuchcolumn FROM sensor;" > /dev/sqlite; cat /dev/sqlite
error: no such column: nosuchcolumn
```
(from [`results/runs/sqlite-resmgr.log`](../../results/runs/sqlite-resmgr.log), QNX 8.0 x86_64 in QEMU)

## What it uses from QNX
- **Resource manager framework:** `dispatch_create()`, `resmgr_attach()`, the `iofunc_*` defaults for
  permissions, `stat` and `lseek`, and `io_read`/`io_write` handlers (`resmgr_msgget()`, `_IO_SET_*_NBYTES`) in
  [`sqlite_rm.c`](sqlite_rm.c).
- **Path space:** `/dev/sqlite` appears as a named special file (`ls -l` shows `n`); `pidin` shows the server
  `RECEIVE`-blocked, waiting for messages.
- **Real-time timing:** [`rm_bench.c`](rm_bench.c) runs at `SCHED_FIFO` priority 60 and times each request with
  `ClockCycles()`, converted with `SYSPAGE_ENTRY(qtime)->cycles_per_sec`. QNX message passing runs the server's
  work at the client's priority, so the database work is done at priority 60 too.

## What it costs, and what QNX gives back
`rm_bench` runs the same query 2,000 times through `/dev/sqlite` and 2,000 times in-process (SQLite linked in),
checks both return the same rows, and prints the latency of each path. Going through QNX messages costs a
little on every request, as expected for a call that crosses to another process and back.

[`rm_prio.c`](rm_prio.c) then shows what that cost buys. It starts one hog thread per CPU at `SCHED_FIFO`
priority 30, each busy 9 ms of every 10, and sends the same query 500 times from a client below the hogs
(priority 10) and from a client above them (priority 60). `sqlite_rm` itself was started at the default
priority and is never told about priorities.

What we observed on the x86_64 target: with every CPU saturated, the priority-60 client's response times stayed
where they were with no load at all, median and 99th percentile alike, while the priority-10 client's 99th
percentile grew to the length of a hog's busy period: it waits for the hogs. The server did the database work at
priority 60 only because the request came from a priority-60 client: on QNX, a thread that receives a message
runs at the sender's priority. An unmodified, ported SQLite became a service with priority-driven response times.

Both programs print their timing values when you run them. We do not publish ours: QNX's development licence
treats performance data as confidential ([docs/RT_RESULTS.md](../../docs/RT_RESULTS.md)), and they were taken in
QEMU, not on hardware.

## Run it
```bash
source ~/qnx800/qnxsdp-env.sh
examples/sqlite-resmgr/run.sh root@172.31.1.11
```
The script ports SQLite with `qnx-porter port` (build only; the same flags as `campaign.yaml`), builds both
programs with `qcc` against that port's `libsqlite3.a`, copies them to the target and runs the demo and both
benchmarks. One database and one result buffer are shared by every client: it is a demonstration, not a
multi-user server.
