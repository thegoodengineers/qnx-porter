# OPC UA on QNX 8.0 with our open62541 port

OPC UA is the standard protocol between industrial controllers and the systems above them.
[open62541](https://github.com/open62541/open62541) is its open-source C implementation, and qnx-porter ports the
upstream release to QNX 8.0 with rule patches only (`<sys/queue.h>`, `libsocket`, `<netinet/in.h>`); its unit
tests pass 130 of 146 programs on the x86_64 target ([`ports/open62541/`](../../ports/open62541/REPORT.md)).

This example goes one step further than the tests: it builds open62541's own tutorial server and client for QNX
and runs them on the target. The client connects over `opc.tcp`, opens a session and reads the server's clock:

```
$ ./tutorial_server_firststeps &
$ ./tutorial_client_firststeps
info/client	Client Status: ChannelState: Open, SessionState: Activated, ConnectStatus: Good
info/application	date is: 6-12-2026 14:12:14.624
```
(shortened from [`results/runs/opcua-qnx.log`](../../results/runs/opcua-qnx.log), QNX 8.0 x86_64 in QEMU; the
log has every line, including the fixes this build needed)

## Run it
```bash
source ~/qnx800/qnxsdp-env.sh
examples/opcua-qnx/run.sh root@172.31.1.11
```
The script ports open62541 v1.5.10 with `qnx-porter port` (examples on, encryption off, as in `campaign.yaml`),
copies the two tutorial programs to the target and runs them. Both run on the same target; QEMU, not hardware.
