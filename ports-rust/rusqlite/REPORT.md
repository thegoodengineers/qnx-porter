# rusqlite 0.43.0 on QNX 8.0 (x86_64)

| | |
|---|---|
| Crate | [rusqlite 0.43.0](https://crates.io/crates/rusqlite/0.43.0) |
| Rust target | `x86_64-pc-qnx` (Tier 3; `std` built with `-Zbuild-std`, linked with qcc) |
| Build | **built** |
| Crate's own tests | 172/173 passed (0 ignored) on `QNX qnx-porter 8.0.0 2026/06/05-16:26:03EDT x86pc x86_64` |
| Test binaries | 6 |
| Rounds | 3 |
| Patches | 3 |
| Time | 1.7 min |

## Every change, with its reason
| # | Rule | Dependency | Reason |
|---|---|---|---|
| [0001](patches/0001-nto-to-qnx-getrandom-0.4.3.patch) | nto-to-qnx | getrandom@0.4.3 | getrandom 0.4.3 supports QNX 7 (`target_os = "nto"`) but not QNX 8.0 (`target_os = "qnx"`); let QNX 8.0 take the QNX 7 code path. |
| [0002](patches/0002-nto-to-qnx-rustix-1.1.6.patch) | nto-to-qnx | rustix@1.1.6 | rustix 1.1.6 supports QNX 7 (`target_os = "nto"`) but not QNX 8.0 (`target_os = "qnx"`); let QNX 8.0 take the QNX 7 code path. |
| [0003](patches/0003-libc-update-libc-0.2.191.patch) | libc-update | libc@0.2.191 | Cargo.lock pins libc 0.2.191, which does not build for QNX 8.0; newer libc releases in the same semver range do, so update it there. |

Build logs: `logs/build-NN.log`. Test output: `logs/tests.log`. Doc tests are not run.
