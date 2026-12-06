#!/bin/bash
# OPC UA on QNX 8.0 with qnx-porter's open62541 port: port open62541 with its examples, then run its own
# tutorial server and client on a QNX target, the client reading the server's clock over opc.tcp.
#
#   source ~/qnx800/qnxsdp-env.sh
#   examples/opcua-qnx/run.sh root@172.31.1.11 | tee results/runs/opcua-qnx.log
set -e
TARGET=${1:-root@172.31.1.11}
WORK=${OPCUA_WORK:-$HOME/opcua-demo}
[ -n "$QNX_TARGET" ] || { echo "source the SDP's qnxsdp-env.sh first" >&2; exit 1; }
SSH="ssh -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR $TARGET"

echo "\$ qnx-porter port https://github.com/open62541/open62541.git --tag v1.5.10 --arg=-DUA_ENABLE_ENCRYPTION=OFF --arg=-DUA_BUILD_EXAMPLES=ON"
B=$WORK/ports/open62541/work/build
if [ ! -x "$B/bin/examples/tutorial_server_firststeps" ]; then
  qnx-porter port https://github.com/open62541/open62541.git --tag v1.5.10 --arg=-DUA_ENABLE_ENCRYPTION=OFF \
    --arg=-DUA_BUILD_EXAMPLES=ON --no-model --out "$WORK/ports" | grep -E "^\[|round|fix "
fi
ls "$B/bin/examples/tutorial_server_firststeps" "$B/bin/examples/tutorial_client_firststeps" >/dev/null
echo "\$ file tutorial_server_firststeps tutorial_client_firststeps"
file -b "$B/bin/examples/tutorial_server_firststeps" | cut -d, -f1-2
tar -C "$B/bin/examples" -cf - tutorial_server_firststeps tutorial_client_firststeps | \
  $SSH "mkdir -p /data/var/opcua && tar -C /data/var/opcua -xf -"

$SSH 'cd /data/var/opcua
slay -f tutorial_server_firststeps >/dev/null 2>&1; sleep 0.2
echo "\$ uname -a"; uname -a
echo "\$ ./tutorial_server_firststeps &"; ./tutorial_server_firststeps > server.log 2>&1 & sleep 2
echo "\$ pidin -p tutorial_server_firststeps -F \"%a %b %N %J %B\""; pidin -p tutorial_server_firststeps -F "%a %b %N %J %B"
echo "\$ ./tutorial_client_firststeps"; ./tutorial_client_firststeps 2>&1 | grep -v "^\s*$" | tail -12
echo "\$ head -8 server.log"; head -8 server.log
slay -f tutorial_server_firststeps >/dev/null; true'
