# xz2 0.1.7 on QNX 8.0 (aarch64le)

| | |
|---|---|
| Crate | [xz2 0.1.7](https://crates.io/crates/xz2/0.1.7) |
| Rust target | `aarch64-unknown-qnx` (Tier 3; `std` built with `-Zbuild-std`, linked with qcc) |
| Build | **failed** |
| Crate's own tests | not run |
| Test binaries | 0 |
| Rounds | 2 |
| Patches | 1 |
| Time | 0.5 min |

## Every change, with its reason
| # | Rule | Dependency | Reason |
|---|---|---|---|
| [0001](patches/0001-nto-to-qnx-net2-0.2.39.patch) | nto-to-qnx | net2@0.2.39 | net2 0.2.39 supports QNX 7 (`target_os = "nto"`) but not QNX 8.0 (`target_os = "qnx"`); let QNX 8.0 take the QNX 7 code path. |

## First errors
- `error[E0432]: unresolved import `libc::TCP_KEEPALIVE``

Build logs: `logs/build-NN.log`. Test output: `logs/tests.log`. Doc tests are not run.
