# nng v2.1.0 on QNX 8.0 (aarch64le)

| | |
|---|---|
| Upstream | https://github.com/nanomsg/nng.git at `v2.1.0` (`0912dcbd63f2`); upstream patches applied first: `0001-posix-pollq-stop-the-poll-thread-on-a-flag-not-only-on-POLLHUP.patch` |
| Build system | cmake |
| Toolchain | QNX SDP 8.0, `qnx-toolchain.cmake` in this folder |
| Build | **built** after 2 round(s) |
| Library's own tests | 56/64 passed on `QNX qnx-porter-aarch64le 8.0.0 2026/06/05-16:21:14EDT QEMU_virt aarch64le` |
| Patches kept | 1 (1 by rule, 0 by model) |
| Time | 16.0 min |

## Every change, with its reason
| # | Rule | From | Status | Files | Reason |
|---|---|---|---|---|---|
| [0001](patches/0001-header-alias-posix-udp-c.patch) | header-alias | rule | kept | src/platform/posix/posix_udp.c | <sys/errno.h> is a glibc alias QNX 8.0 does not ship; POSIX's <errno.h> declares the same things, and QNX has it. |

Note: with our upstream fix nanomsg/nng PR #2420 applied (approved upstream, not yet in a release)

All kept source changes in one file: `qnx.patch` (apply to the upstream tag with `git apply qnx.patch`).
Build logs for every round: `logs/`.

## Still failing
- nothing

## Hang on QNX: nng.sp.reconnect_stress_test
Killed at its time limit. Just before, on the target (`pidin`: state, blocked on, last kernel call):
```
     pid tid name               STATE          Blocked                      kernel call      
25534489   1 onnect_stress_test REPLY          1                            msg_sendv
     pid tid name               STATE          Blocked                      kernel call      
25538587   1 onnect_stress_test NANOSLEEP                                   timer_timeout
25538587   2 onnect_stress_test SIGWAITINFO                                 signal_waitinfo
25538587   3 onnect_stress_test SIGWAITINFO                                 signal_waitinfo
25538587   4 onnect_stress_test SIGWAITINFO                                 signal_waitinfo
25538587   5 onnect_stress_test SIGWAITINFO                                 signal_waitinfo
25538587   6 onnect_stress_test CONDVAR        (0x5476babb20)               sync_condvar_wa
25538587   7 onnect_stress_test CONDVAR        (0x5476babb20)               sync_condvar_wa
25538587   8 onnect_stress_test CONDVAR        (0x5476babb20)               sync_condvar_wa
25538587   9 onnect_stress_test CONDVAR        (0x5476babb20)               sync_condvar_wa
25538587  10 onnect_stress_test MUTEX          (0x2b351496b8) 25538587-10 # sync_mutex_lock
25538587  11 onnect_stress_test MUTEX          (0x2b351496b8) 25538587-16 #                  
25538587  12 onnect_stress_test RUNNING        (0x2b351496b8) 25538587-16 # sync_mutex_lock
25538587  13 onnect_stress_test MUTEX          (0x2b351496b8) 25538587-11 #                  
25538587  14 onnect_stress_test MUTEX          (0x2b351496b8) 25538587-15 #                  
25538587  15 onnect_stress_test MUTEX          (0x2b351496b8) 25538587-19 # sync_mutex_lock
25538587  16 onnect_stress_test RUNNING        (0x2b351496b8) 25538587-11 # sync_mutex_lock
25538587  17 onnect_stress_test MUTEX          (0x2b351496b8) 25538587-15 # sync_mutex_lock
25538587  18 onnect_stress_test CONDVAR        (0x5476baba10)               sync_condvar_wa
25538587  19 onnect_stress_test CONDVAR        (0x2b35149a08)               sync_condvar_wa
25538587  20 onnect_stress_test CONDVAR        (0x2b35149aa8)               sync_condvar_wa
25538587  21 onnect_stress_test READY          (0x2b35149b48)               sync_condvar_wa
25538587  22 onnect_stress_test CONDVAR        (0x2b35149be8)                                

killed on the target after 60 s
```
Kernel trace (`tracelogger`, read with `traceprinter`), per thread:
```
pid 25538587 tid 1: ran 1034 time(s), 977 kernel call(s) (TIMER_TIMEOUT x977)
pid 25538587 tid 10: ran 1918 time(s), 3660 kernel call(s) (SYNC_MUTEX_UNLOCK x1438, SYNC_MUTEX_LOCK x1319, SYNC_CONDVAR_SIGNAL x903)
pid 25538587 tid 11: ran 1927 time(s), 3672 kernel call(s) (SYNC_MUTEX_UNLOCK x1442, SYNC_MUTEX_LOCK x1323, SYNC_CONDVAR_SIGNAL x907)
pid 25538587 tid 12: ran 1897 time(s), 3632 kernel call(s) (SYNC_MUTEX_UNLOCK x1432, SYNC_MUTEX_LOCK x1305, SYNC_CONDVAR_SIGNAL x895)
pid 25538587 tid 13: ran 1910 time(s), 3645 kernel call(s) (SYNC_MUTEX_UNLOCK x1426, SYNC_MUTEX_LOCK x1326, SYNC_CONDVAR_SIGNAL x893)
pid 25538587 tid 14: ran 1896 time(s), 3632 kernel call(s) (SYNC_MUTEX_UNLOCK x1434, SYNC_MUTEX_LOCK x1306, SYNC_CONDVAR_SIGNAL x891, TIMER_TIMEOUT x1)
pid 25538587 tid 15: ran 1900 time(s), 3622 kernel call(s) (SYNC_MUTEX_UNLOCK x1419, SYNC_MUTEX_LOCK x1315, SYNC_CONDVAR_SIGNAL x888)
pid 25538587 tid 16: ran 1924 time(s), 3630 kernel call(s) (SYNC_MUTEX_UNLOCK x1421, SYNC_MUTEX_LOCK x1316, SYNC_CONDVAR_SIGNAL x893)
pid 25538587 tid 17: ran 1937 time(s), 3645 kernel call(s) (SYNC_MUTEX_UNLOCK x1434, SYNC_MUTEX_LOCK x1319, SYNC_CONDVAR_SIGNAL x891, TIMER_TIMEOUT x1)
pid 25538587 tid 19: ran 846 time(s), 1690 kernel call(s) (SYNC_CONDVAR_SIGNAL x427, TIMER_TIMEOUT x409, SYNC_CONDVAR_WAIT x409, SYNC_MUTEX_UNLOCK x224)
pid 25538587 tid 20: ran 945 time(s), 1909 kernel call(s) (TIMER_TIMEOUT x486, SYNC_CONDVAR_WAIT x486, SYNC_CONDVAR_SIGNAL x456, SYNC_MUTEX_UNLOCK x242)
pid 25538587 tid 21: ran 1518 time(s), 2959 kernel call(s) (SYNC_CONDVAR_SIGNAL x738, TIMER_TIMEOUT x687, SYNC_CONDVAR_WAIT x687, SYNC_MUTEX_UNLOCK x432)
pid 25538587 tid 22: ran 1119 time(s), 2358 kernel call(s) (SYNC_CONDVAR_SIGNAL x633, TIMER_TIMEOUT x526, SYNC_CONDVAR_WAIT x526, SYNC_MUTEX_UNLOCK x339)
pid(s) 25534489: no thread ran during the trace
```

## Hang on QNX: nng.sp.transport.inproc.inproc_test
Killed at its time limit. Just before, on the target (`pidin`: state, blocked on, last kernel call):
```
     pid tid name               STATE          Blocked                      kernel call      
28405789   1 inproc_test        REPLY          1                            msg_sendv
     pid tid name               STATE          Blocked                      kernel call      
28446753   1 inproc_test        REPLY          110600                       msg_sendv
28446753   2 inproc_test        SIGWAITINFO                                 signal_waitinfo
28446753   3 inproc_test        SIGWAITINFO                                 signal_waitinfo
28446753   4 inproc_test        SIGWAITINFO                                 signal_waitinfo
28446753   5 inproc_test        SIGWAITINFO                                 signal_waitinfo
28446753   6 inproc_test        CONDVAR        (0x5f9c7835c0)               sync_condvar_wa
28446753   7 inproc_test        CONDVAR        (0x5f9c7835c0)               sync_condvar_wa
28446753   8 inproc_test        CONDVAR        (0x5f9c7835c0)               sync_condvar_wa
28446753   9 inproc_test        CONDVAR        (0x5f9c7835c0)               sync_condvar_wa
28446753  10 inproc_test        CONDVAR        (0x2d06263730)               sync_condvar_wa
28446753  11 inproc_test        CONDVAR        (0x2d06263730)               sync_condvar_wa
28446753  12 inproc_test        CONDVAR        (0x2d06263730)               sync_condvar_wa
28446753  13 inproc_test        CONDVAR        (0x2d06263730)               sync_condvar_wa
28446753  14 inproc_test        CONDVAR        (0x2d06263730)               sync_condvar_wa
28446753  15 inproc_test        CONDVAR        (0x2d06263730)               sync_condvar_wa
28446753  16 inproc_test        CONDVAR        (0x2d06263730)               sync_condvar_wa
28446753  17 inproc_test        CONDVAR        (0x2d06263730)               sync_condvar_wa
28446753  18 inproc_test        CONDVAR        (0x5f9c7834b0)               sync_condvar_wa
28446753  19 inproc_test        CONDVAR        (0x2d06263a78)               sync_condvar_wa
28446753  20 inproc_test        CONDVAR        (0x2d06263b18)               sync_condvar_wa
28446753  21 inproc_test        CONDVAR        (0x2d06263bb8)               sync_condvar_wa
28446753  22 inproc_test        CONDVAR        (0x2d06263c58)               sync_condvar_wa

killed on the target after 60 s
```
Kernel trace (`tracelogger`, read with `traceprinter`), per thread:
```
pid 28446753 tid 1: ran 7703 time(s), 7291 kernel call(s) (MSG_SENDV x7291)
pid(s) 28405789: no thread ran during the trace
```

## Hang on QNX: nng.sp.transport.tcp.tcp_test
Killed at its time limit. Just before, on the target (`pidin`: state, blocked on, last kernel call):
```
     pid tid name               STATE          Blocked                      kernel call      
28979223   1 tcp_test           REPLY          1                            msg_sendv
     pid tid name               STATE          Blocked                      kernel call      
29020185   1 tcp_test           RUNNING        110600                                        
29020185   2 tcp_test           SIGWAITINFO                                 signal_waitinfo
29020185   3 tcp_test           SIGWAITINFO                                 signal_waitinfo
29020185   4 tcp_test           SIGWAITINFO                                 signal_waitinfo
29020185   5 tcp_test           SIGWAITINFO                                 signal_waitinfo
29020185   6 tcp_test           CONDVAR        (0x43d4b0d7c0)               sync_condvar_wa
29020185   7 tcp_test           CONDVAR        (0x43d4b0d7c0)               sync_condvar_wa
29020185   8 tcp_test           CONDVAR        (0x43d4b0d7c0)               sync_condvar_wa
29020185   9 tcp_test           CONDVAR        (0x43d4b0d7c0)               sync_condvar_wa
29020185  10 tcp_test           CONDVAR        (0x1b363a4890)               sync_condvar_wa
29020185  11 tcp_test           CONDVAR        (0x1b363a4890)               sync_condvar_wa
29020185  12 tcp_test           CONDVAR        (0x1b363a4890)               sync_condvar_wa
29020185  13 tcp_test           CONDVAR        (0x1b363a4890)               sync_condvar_wa
29020185  14 tcp_test           CONDVAR        (0x1b363a4890)               sync_condvar_wa
29020185  15 tcp_test           CONDVAR        (0x1b363a4890)               sync_condvar_wa
29020185  16 tcp_test           CONDVAR        (0x1b363a4890)               sync_condvar_wa
29020185  17 tcp_test           CONDVAR        (0x1b363a4890)               sync_condvar_wa
29020185  18 tcp_test           CONDVAR        (0x43d4b0d6b0)               sync_condvar_wa
29020185  19 tcp_test           CONDVAR        (0x1b363a4bd8)               sync_condvar_wa
29020185  20 tcp_test           CONDVAR        (0x1b363a4c78)               sync_condvar_wa
29020185  21 tcp_test           CONDVAR        (0x1b363a4d18)               sync_condvar_wa
29020185  22 tcp_test           CONDVAR        (0x1b363a4db8)               sync_condvar_wa

killed on the target after 60 s
```
Kernel trace (`tracelogger`, read with `traceprinter`), per thread:
```
pid 29020185 tid 1: ran 7653 time(s), 7234 kernel call(s) (MSG_SENDV x7234)
pid(s) 28979223: no thread ran during the trace
```

3 more tests hung the same way: `logs/hangs.log`.
