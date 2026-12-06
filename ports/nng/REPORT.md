# nng v2.1.0 on QNX 8.0 (x86_64)

| | |
|---|---|
| Upstream | https://github.com/nanomsg/nng.git at `v2.1.0` (`0912dcbd63f2`); upstream patches applied first: `0001-posix-pollq-stop-the-poll-thread-on-a-flag-not-only-on-POLLHUP.patch` |
| Build system | cmake |
| Toolchain | QNX SDP 8.0, `qnx-toolchain.cmake` in this folder |
| Build | **built** after 2 round(s) |
| Library's own tests | 59/64 passed on `QNX qnx-porter 8.0.0 2026/06/05-16:26:03EDT x86pc x86_64` |
| Patches kept | 1 (1 by rule, 0 by model) |
| Time | 8.7 min |

## Every change, with its reason
| # | Rule | From | Status | Files | Reason |
|---|---|---|---|---|---|
| [0001](patches/0001-header-alias-posix-udp-c.patch) | header-alias | rule | kept | src/platform/posix/posix_udp.c | <sys/errno.h> is a glibc alias QNX 8.0 does not ship; POSIX's <errno.h> declares the same things, and QNX has it. |

Note: with our upstream fix nanomsg/nng PR #2420 applied (approved upstream, not yet in a release)

All kept source changes in one file: `qnx.patch` (apply to the upstream tag with `git apply qnx.patch`).
Build logs for every round: `logs/`.

## Still failing
- nothing

## Hang on QNX: nng.sp.transport.inproc.inproc_test
Killed at its time limit. Just before, on the target (`pidin`: state, blocked on, last kernel call):
```
     pid tid name               STATE          Blocked                      kernel call      
94126112   1 inproc_test        REPLY          1                            msg_sendv
     pid tid name               STATE          Blocked                      kernel call      
94167075   1 inproc_test        READY          131081                       msg_sendv
94167075   2 inproc_test        SIGWAITINFO                                 signal_waitinfo
94167075   3 inproc_test        SIGWAITINFO                                 signal_waitinfo
94167075   4 inproc_test        SIGWAITINFO                                 signal_waitinfo
94167075   5 inproc_test        SIGWAITINFO                                 signal_waitinfo
94167075   6 inproc_test        CONDVAR        (0x334af9c830)               sync_condvar_wa
94167075   7 inproc_test        CONDVAR        (0x334af9c830)               sync_condvar_wa
94167075   8 inproc_test        CONDVAR        (0x334af9c830)               sync_condvar_wa
94167075   9 inproc_test        CONDVAR        (0x334af9c830)               sync_condvar_wa
94167075  10 inproc_test        CONDVAR        (0x1114cb4970)               sync_condvar_wa
94167075  11 inproc_test        CONDVAR        (0x1114cb4970)               sync_condvar_wa
94167075  12 inproc_test        CONDVAR        (0x1114cb4970)               sync_condvar_wa
94167075  13 inproc_test        CONDVAR        (0x1114cb4970)               sync_condvar_wa
94167075  14 inproc_test        CONDVAR        (0x1114cb4970)               sync_condvar_wa
94167075  15 inproc_test        CONDVAR        (0x1114cb4970)               sync_condvar_wa
94167075  16 inproc_test        CONDVAR        (0x1114cb4970)               sync_condvar_wa
94167075  17 inproc_test        CONDVAR        (0x1114cb4970)               sync_condvar_wa
94167075  18 inproc_test        CONDVAR        (0x334af9c710)               sync_condvar_wa
94167075  19 inproc_test        CONDVAR        (0x1114cb4cb8)               sync_condvar_wa
94167075  20 inproc_test        CONDVAR        (0x1114cb4d58)               sync_condvar_wa
94167075  21 inproc_test        CONDVAR        (0x1114cb4df8)               sync_condvar_wa
94167075  22 inproc_test        CONDVAR        (0x1114cb4e98)               sync_condvar_wa

killed on the target after 60 s
```
Kernel trace (`tracelogger`, read with `traceprinter`), per thread:
```
pid 94167075 tid 1: ran 78276 time(s), 77493 kernel call(s) (MSG_SENDV x77493)
pid(s) 94126112: no thread ran during the trace
```

## Hang on QNX: nng.sp.transport.tcp.tcp_test
Killed at its time limit. Just before, on the target (`pidin`: state, blocked on, last kernel call):
```
     pid tid name               STATE          Blocked                      kernel call      
94740504   1 tcp_test           REPLY          1                            msg_sendv
     pid tid name               STATE          Blocked                      kernel call      
94781466   1 tcp_test           READY          131081                       msg_sendv
94781466   2 tcp_test           SIGWAITINFO                                 signal_waitinfo
94781466   3 tcp_test           SIGWAITINFO                                 signal_waitinfo
94781466   4 tcp_test           SIGWAITINFO                                 signal_waitinfo
94781466   5 tcp_test           SIGWAITINFO                                 signal_waitinfo
94781466   6 tcp_test           CONDVAR        (0x5fa40e7a30)               sync_condvar_wa
94781466   7 tcp_test           CONDVAR        (0x5fa40e7a30)               sync_condvar_wa
94781466   8 tcp_test           CONDVAR        (0x5fa40e7a30)               sync_condvar_wa
94781466   9 tcp_test           CONDVAR        (0x5fa40e7a30)               sync_condvar_wa
94781466  10 tcp_test           CONDVAR        (0x2cc0e86ad0)               sync_condvar_wa
94781466  11 tcp_test           CONDVAR        (0x2cc0e86ad0)               sync_condvar_wa
94781466  12 tcp_test           CONDVAR        (0x2cc0e86ad0)               sync_condvar_wa
94781466  13 tcp_test           CONDVAR        (0x2cc0e86ad0)               sync_condvar_wa
94781466  14 tcp_test           CONDVAR        (0x2cc0e86ad0)               sync_condvar_wa
94781466  15 tcp_test           CONDVAR        (0x2cc0e86ad0)               sync_condvar_wa
94781466  16 tcp_test           CONDVAR        (0x2cc0e86ad0)               sync_condvar_wa
94781466  17 tcp_test           CONDVAR        (0x2cc0e86ad0)               sync_condvar_wa
94781466  18 tcp_test           CONDVAR        (0x5fa40e7910)               sync_condvar_wa
94781466  19 tcp_test           CONDVAR        (0x2cc0e86e18)               sync_condvar_wa
94781466  20 tcp_test           CONDVAR        (0x2cc0e86eb8)               sync_condvar_wa
94781466  21 tcp_test           CONDVAR        (0x2cc0e86f58)               sync_condvar_wa
94781466  22 tcp_test           CONDVAR        (0x2cc0e86ff8)               sync_condvar_wa

killed on the target after 60 s
```
Kernel trace (`tracelogger`, read with `traceprinter`), per thread:
```
pid 94781466 tid 1: ran 66576 time(s), 65975 kernel call(s) (MSG_SENDV x65975)
pid 94781466 tid 21: ran 1 time(s), 2 kernel call(s) (SYNC_CONDVAR_SIGNAL x1, SYNC_CONDVAR_WAIT x1)
pid 94781466 tid 22: ran 1 time(s), 2 kernel call(s) (SYNC_CONDVAR_SIGNAL x1, SYNC_CONDVAR_WAIT x1)
pid(s) 94740504: no thread ran during the trace
```

## Hang on QNX: nng.sp.transport.ws.ws_test
Killed at its time limit. Just before, on the target (`pidin`: state, blocked on, last kernel call):
```
     pid tid name               STATE          Blocked                      kernel call      
95363098   1 ws_test            REPLY          1                            msg_sendv
     pid tid name               STATE          Blocked                      kernel call      
95440924   1 ws_test            READY          131081                       msg_sendv
95440924   2 ws_test            SIGWAITINFO                                 signal_waitinfo
95440924   3 ws_test            SIGWAITINFO                                 signal_waitinfo
95440924   4 ws_test            SIGWAITINFO                                 signal_waitinfo
95440924   5 ws_test            SIGWAITINFO                                 signal_waitinfo
95440924   6 ws_test            CONDVAR        (0x40c47268b0)               sync_condvar_wa
95440924   7 ws_test            CONDVAR        (0x40c47268b0)               sync_condvar_wa
95440924   8 ws_test            CONDVAR        (0x40c47268b0)               sync_condvar_wa
95440924   9 ws_test            CONDVAR        (0x40c47268b0)               sync_condvar_wa
95440924  10 ws_test            CONDVAR        (0x33e0f67ac0)               sync_condvar_wa
95440924  11 ws_test            CONDVAR        (0x33e0f67ac0)               sync_condvar_wa
95440924  12 ws_test            CONDVAR        (0x33e0f67ac0)               sync_condvar_wa
95440924  13 ws_test            CONDVAR        (0x33e0f67ac0)               sync_condvar_wa
95440924  14 ws_test            CONDVAR        (0x33e0f67ac0)               sync_condvar_wa
95440924  15 ws_test            CONDVAR        (0x33e0f67ac0)               sync_condvar_wa
95440924  16 ws_test            CONDVAR        (0x33e0f67ac0)               sync_condvar_wa
95440924  17 ws_test            CONDVAR        (0x33e0f67ac0)               sync_condvar_wa
95440924  18 ws_test            CONDVAR        (0x40c4726790)               sync_condvar_wa
95440924  19 ws_test            CONDVAR        (0x33e0f67e08)               sync_condvar_wa
95440924  20 ws_test            CONDVAR        (0x33e0f67ea8)               sync_condvar_wa
95440924  21 ws_test            CONDVAR        (0x33e0f67f48)               sync_condvar_wa
95440924  22 ws_test            CONDVAR        (0x33e0f67fe8)               sync_condvar_wa

killed on the target after 60 s
```
Kernel trace (`tracelogger`, read with `traceprinter`), per thread:
```
pid 95440924 tid 1: ran 78387 time(s), 77700 kernel call(s) (MSG_SENDV x77700)
pid(s) 95363098: no thread ran during the trace
```
