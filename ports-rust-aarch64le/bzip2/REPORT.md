# bzip2 0.6.1 on QNX 8.0 (aarch64le)

| | |
|---|---|
| Crate | [bzip2 0.6.1](https://crates.io/crates/bzip2/0.6.1) |
| Rust target | `aarch64-unknown-qnx` (Tier 3; `std` built with `-Zbuild-std`, linked with qcc) |
| Build | **built** |
| Crate's own tests | 22/22 passed (0 ignored) on `QNX qnx-porter-aarch64le 8.0.0 2026/06/05-16:21:14EDT QEMU_virt aarch64le` |
| Test binaries | 1 |
| Rounds | 4 |
| Patches | 3 |
| Time | 2.4 min |

## Every change, with its reason
| # | Rule | Dependency | Reason |
|---|---|---|---|
| [0001](patches/0001-libc-update-libc-0.2.169.patch) | libc-update | libc@0.2.169 | Cargo.lock pins libc 0.2.169, which does not build for QNX 8.0; newer libc releases in the same semver range do, so update it there. |
| [0002](patches/0002-nto-to-qnx-getrandom-0.2.15.patch) | nto-to-qnx | getrandom@0.2.15 | getrandom 0.2.15 supports QNX 7 (`target_os = "nto"`) but not QNX 8.0 (`target_os = "qnx"`); let QNX 8.0 take the QNX 7 code path. |
| [0003](patches/0003-nto-to-qnx-getrandom-0.3.1.patch) | nto-to-qnx | getrandom@0.3.1 | getrandom 0.3.1 supports QNX 7 (`target_os = "nto"`) but not QNX 8.0 (`target_os = "qnx"`); let QNX 8.0 take the QNX 7 code path. |

Build logs: `logs/build-NN.log`. Test output: `logs/tests.log`. Doc tests are not run.
