# mbedtls v4.2.0 on QNX 8.0 (aarch64le)

| | |
|---|---|
| Upstream | https://github.com/Mbed-TLS/mbedtls.git at `v4.2.0` (`ece41aa84d78`) |
| Build system | cmake |
| Toolchain | QNX SDP 8.0, `qnx-toolchain.cmake` in this folder |
| Build | **built** after 2 round(s) |
| Library's own tests | 147/148 passed on `QNX qnx-porter-aarch64le 8.0.0 2026/06/05-16:21:14EDT QEMU_virt aarch64le` |
| Patches kept | 1 (1 by rule, 0 by model) |
| Time | 67.0 min |

## Every change, with its reason
| # | Rule | From | Status | Files | Reason |
|---|---|---|---|---|---|
| [0001](patches/0001-link-libsocket.patch) | link-libsocket | rule | kept | qnx-toolchain.cmake | `__inet_pton` is in QNX's libsocket, not in libc as on Linux: link with -lsocket. |



All kept source changes in one file: `qnx.patch` (apply to the upstream tag with `git apply qnx.patch`).
Build logs for every round: `logs/`.

## Still failing
- nothing

## Hang on QNX: psa_crypto.pbkdf2-suite
Killed at its time limit. Just before, on the target (`pidin`: state, blocked on, last kernel call):
```
     pid tid name               STATE          Blocked                      kernel call      
17178645   1 _psa_crypto.pbkdf2 RUNNING                                                      

killed on the target after 300 s
```
Kernel trace (`tracelogger`, read with `traceprinter`), per thread:
```
pid 17178645 tid 1: ran 938 time(s), 0 kernel call(s)
```
