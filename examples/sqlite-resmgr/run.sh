#!/bin/bash
# Build SQLite for QNX 8.0 with qnx-porter, build the sqlite_rm resource manager and the rm_bench client against
# that port, and run both on a QNX target. Writes the transcript to stdout.
#
#   source ~/qnx800/qnxsdp-env.sh
#   examples/sqlite-resmgr/run.sh root@172.31.1.11 | tee results/runs/sqlite-resmgr.log
set -e
TARGET=${1:-root@172.31.1.11}
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=${SQLITE_RM_WORK:-$HOME/sqlite-resmgr-demo}
[ -n "$QNX_TARGET" ] || { echo "source the SDP's qnxsdp-env.sh first" >&2; exit 1; }
SSH="ssh -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR $TARGET"

echo "\$ qnx-porter port https://github.com/sqlite/sqlite.git --tag version-3.54.1 (build only, the campaign's flags)"
B=$WORK/ports/sqlite/work/build
if [ ! -f "$B/libsqlite3.a" ]; then
  qnx-porter port https://github.com/sqlite/sqlite.git --tag version-3.54.1 --arg=--disable-tcl \
    --arg=--disable-editline --arg=--disable-readline --no-model --out "$WORK/ports" | grep -E "^\[|round|fix "
fi
ls "$B/libsqlite3.a" "$B/sqlite3.h" >/dev/null
echo "\$ qcc -Vgcc_ntox86_64 ... sqlite_rm.c rm_bench.c, linked with that port's libsqlite3.a"
for p in sqlite_rm rm_bench; do
  qcc -Vgcc_ntox86_64 -O2 -Wall -Wextra -I"$B" -o "$WORK/$p" "$HERE/$p.c" "$B/libsqlite3.a" -lm
done
qcc -Vgcc_ntox86_64 -O2 -Wall -Wextra -o "$WORK/rm_prio" "$HERE/rm_prio.c"
tar -C "$WORK" -cf - sqlite_rm rm_bench rm_prio | $SSH "mkdir -p /data/var/sqlite-rm && tar -C /data/var/sqlite-rm -xf -"

$SSH 'cd /data/var/sqlite-rm
slay -f sqlite_rm 2>/dev/null; sleep 0.2
echo "\$ uname -a"; uname -a
echo "\$ ./sqlite_rm /dev/sqlite &"; ./sqlite_rm /dev/sqlite & sleep 1
echo "\$ ls -l /dev/sqlite"; ls -l /dev/sqlite
echo "\$ echo \"CREATE TABLE sensor(id INTEGER, name TEXT, value REAL); INSERT INTO sensor VALUES(1,'\''wheel_speed'\'',12.5),(2,'\''brake_temp'\'',81.0),(3,'\''battery_v'\'',12.6);\" > /dev/sqlite"
echo "CREATE TABLE sensor(id INTEGER, name TEXT, value REAL); INSERT INTO sensor VALUES(1,'\''wheel_speed'\'',12.5),(2,'\''brake_temp'\'',81.0),(3,'\''battery_v'\'',12.6);" > /dev/sqlite
echo "\$ echo \"SELECT name, value FROM sensor WHERE value > 12 ORDER BY value DESC;\" > /dev/sqlite; cat /dev/sqlite"
echo "SELECT name, value FROM sensor WHERE value > 12 ORDER BY value DESC;" > /dev/sqlite; cat /dev/sqlite
echo "\$ echo \"SELECT nosuchcolumn FROM sensor;\" > /dev/sqlite; cat /dev/sqlite"
echo "SELECT nosuchcolumn FROM sensor;" > /dev/sqlite; cat /dev/sqlite
echo "\$ pidin -p sqlite_rm -F \"%a %b %N %J %B\""; pidin -p sqlite_rm -F "%a %b %N %J %B"
echo "\$ ./rm_bench /dev/sqlite 2000"; ./rm_bench /dev/sqlite 2000
echo "\$ ./rm_prio /dev/sqlite 500"; ./rm_prio /dev/sqlite 500
slay -f sqlite_rm >/dev/null; true'
