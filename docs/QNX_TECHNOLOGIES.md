# QNX technologies qnx-porter uses

Every QNX 8.0 product, tool or interface qnx-porter relies on, what it does in the project, the code that uses it,
and a committed file that shows it running. All targets are QNX 8.0 in QEMU (x86_64 under KVM, aarch64 on QEMU
`virt`); no hardware.

## Build: QNX SDP 8.0 on the host

| QNX technology | What qnx-porter does with it | Code | Evidence |
|---|---|---|---|
| **QNX SDP 8.0** (`qnxsdp-env.sh`, `$QNX_HOST`, `$QNX_TARGET`) | finds and checks the SDP; `doctor` compiles a test program before saying ok | [`qnx.py`](../qnx_porter/qnx.py) `sdp_env()`, `doctor()` | `qnx-porter doctor` in the [demo video](https://youtu.be/6fb-Ysxi1lk) (0:27) |
| **qcc / q++** (`gcc_ntox86_64`, `gcc_ntoaarch64le`) | every library is cross-compiled with them through a generated CMake toolchain file, Meson cross file or autotools `--host` | [`qnx.py`](../qnx_porter/qnx.py) `cmake_toolchain()`, `meson_cross()`, `gnu_env()` | each port's `qnx-toolchain.cmake`, e.g. [`ports/mbedtls/`](../ports/mbedtls/) |
| **QNX 8.0 C library and its split into libsocket, libm, libregex** | rules that know where QNX keeps what glibc has in libc: `__inet_pton` in libsocket, `isinf` in libm, POSIX regex in libregex, the byte-order macros in `<net/netbyte.h>` | [`fixes.py`](../qnx_porter/fixes.py) | [`docs/LINUX_ISMS.md`](LINUX_ISMS.md); mbedtls's `link-libsocket` patch in [`ports/mbedtls/patches/`](../ports/mbedtls/patches/) |
| **SDP gdb** (`x86_64-nto-qnx8.0.0-gdb`, `aarch64-nto-qnx8.0.0-gdb`) | reads QNX core dumps against the QNX target libraries | [`crash.py`](../qnx_porter/crash.py) `backtrace()` | [`ports/json-c/logs/crashes.log`](../ports/json-c/logs/crashes.log) |
| **traceprinter** | turns a kernel trace from the target into text, summarised per thread | [`hang.py`](../qnx_porter/hang.py) `read_trace()`, `summary()` | [`results/evidence/nng-v2.1.0-unpatched/logs/hangs.log`](../results/evidence/nng-v2.1.0-unpatched/logs/hangs.log) |
| **Rust's QNX 8.0 targets** (`x86_64-pc-qnx`, `aarch64-unknown-qnx`) | builds `std` with `-Zbuild-std` and links with the SDP's `qcc` | [`crate.py`](../qnx_porter/crate.py) `cargo_env()` | [`ports-rust/`](../ports-rust/) |
| **SDP CPython 3.13** | runs on the target over our zlib port; CPython's own zlib and gzip tests pass | [`scripts/python_on_qnx.sh`](../scripts/python_on_qnx.sh) | [`results/runs/python-on-qnx.log`](../results/runs/python-on-qnx.log) |

## Run: the QNX 8.0 target

| QNX technology | What qnx-porter does with it | Code | Evidence |
|---|---|---|---|
| **mkqnximage** | builds the x86_64 and aarch64 QNX 8.0 QEMU images the tests run on (we add `sshd-auth`, which the SDP 8.0 image left out) | [`scripts/qemu_target.sh`](../scripts/qemu_target.sh) | every port's `report.json`, field `target` (`QNX qnx-porter 8.0.0 ... x86_64`) |
| **QNX path space: `ln -sP`** | makes the host's build tree appear on the target at the same absolute path, so generated test scripts run unchanged | [`target.py`](../qnx_porter/target.py) `link_command()` | 148/148 for mbedtls even when ported under `/tmp`: [`results/runs/mbedtls-tmp-path.log`](../results/runs/mbedtls-tmp-path.log) |
| **`on -u`** | runs suites that refuse root as another user | [`target.py`](../qnx_porter/target.py) `remote_command()`; `run_as` in [`campaign.yaml`](../campaign.yaml) | libuv's tests: [`ports-model/libuv/logs/tests.log`](../ports-model/libuv/logs/tests.log) |
| **QNX `timeout -s KILL`** | caps every test so a hang cannot stop the campaign | [`target.py`](../qnx_porter/target.py) `remote_command()` | the "killed on the target after 60 s" lines in [`results/evidence/nng-v2.1.0-unpatched/logs/hangs.log`](../results/evidence/nng-v2.1.0-unpatched/logs/hangs.log) |
| **dumper** | the image's `dumper` writes a core for each crashing test; qnx-porter copies it back | [`crash.py`](../qnx_porter/crash.py) `collect()` | [`ports/json-c/logs/crashes.log`](../ports/json-c/logs/crashes.log) |
| **pidin** (`-F "%a %b %N %J %B %K"`) | 8 s before a test's time limit: each thread's state, what it is blocked on, its last kernel call | [`hang.py`](../qnx_porter/hang.py) `watcher()` | "Hang on QNX" in [`results/evidence/nng-v2.1.0-unpatched/REPORT.md`](../results/evidence/nng-v2.1.0-unpatched/REPORT.md) |
| **tracelogger** on the instrumented kernel (`procnto-smp-instr`) | a 2 s kernel trace of the stuck test; for nng it showed one thread making 185,539 kernel calls in 2 s | [`hang.py`](../qnx_porter/hang.py) `watcher()` | [`results/evidence/nng-v2.1.0-unpatched/REPORT.md`](../results/evidence/nng-v2.1.0-unpatched/REPORT.md), [`docs/ON_TARGET_DIAGNOSIS.md`](ON_TARGET_DIAGNOSIS.md) |
| **SCHED_FIFO, `ThreadCtl(_NTO_TCTL_RUNMASK)`, `ClockCycles()`, `SYSPAGE_ENTRY(qtime)->cycles_per_sec`** | a `qcc`-built harness times one call of 14 libraries at priority 60: idle, under load, and with the measuring thread isolated on its own CPU | [`rt_bench.py`](../qnx_porter/rt_bench.py) `BENCH_C` | [`docs/RT_RESULTS.md`](RT_RESULTS.md) |
| **Resource manager framework and message passing** (`dispatch_create`, `resmgr_attach`, `iofunc_*`, `resmgr_msgget`) | serves our SQLite port as `/dev/sqlite` in QNX's path space; any program or the shell runs SQL with `write()`/`read()`, `echo` and `cat`; a `ClockCycles()` benchmark at SCHED_FIFO 60 measures what the message path costs | [`examples/sqlite-resmgr/`](../examples/sqlite-resmgr/) | [`results/runs/sqlite-resmgr.log`](../results/runs/sqlite-resmgr.log) |

## Ecosystem: QNX ports, drivers and docs

| QNX technology | What qnx-porter does with it | Code | Evidence |
|---|---|---|---|
| **qnx-ports/build-files** layout and QNX's recursive make | writes recipes in QNX's own layout for CMake ports QNX does not have, and builds each with QNX's make | [`scripts/emit_recipes.py`](../scripts/emit_recipes.py) | [`recipes/BUILD_CHECK.md`](../recipes/BUILD_CHECK.md); one sent as [qnx-ports/build-files PR #343](https://github.com/qnx-ports/build-files/pull/343) |
| **oss.qnx.com** | re-checked before every campaign; the results say which libraries QNX does not list yet | [`scripts/run_campaign.py`](../scripts/run_campaign.py) | `on_oss_qnx_com` column of [`results/ports.csv`](../results/ports.csv) |
| **QNX resource managers and devctl** (`dev-can-*` with `CAN_DEVCTL_*`, the GPIO framework, io-sock) | the porting advisor names the QNX equivalent of each Linux-only kernel interface a library uses, with its QNX docs page | [`advisor.py`](../qnx_porter/advisor.py) | [`ports/can-utils/REPORT.md`](../ports/can-utils/REPORT.md), [`ports/libgpiod/REPORT.md`](../ports/libgpiod/REPORT.md) |
| **QNX 8.0 documentation** | every rule and every advisor entry cites the QNX 8.0 page it is based on | [`fixes.py`](../qnx_porter/fixes.py), [`advisor.py`](../qnx_porter/advisor.py) | [`docs/LINUX_ISMS.md`](LINUX_ISMS.md) |

## QNX behaviour we found, with reproducers
Running real test suites on QNX 8.0 turned up differences from Linux, each reduced to a short program in
[`docs/qnx-reports/`](qnx-reports/): `poll()` reports no `POLLHUP` on a closed pipe, `strtod()` rounding,
`strftime()` with `%Ex`, and `fchdir()` needing `O_DIRECTORY`. The adaptive partitioning scheduler (APS) was
also on our list; QNX's own 8.0 documentation says QNX OS 8.0 does not support it, so we documented that rather
than faking it ([`docs/ON_TARGET_DIAGNOSIS.md`](ON_TARGET_DIAGNOSIS.md)).
