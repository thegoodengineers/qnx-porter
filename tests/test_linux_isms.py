"""The Linux-ism corpus (docs/LINUX_ISMS.md) as tests: real code shapes, real GCC 12 / GNU ld messages.

Each case: a source file as Linux-first projects write it, the error QNX's toolchain prints for it, and
the rule that must fire with what it must produce. Where the rule rewrites code, the result is also
compiled with the host compiler and -D__QNX__ (Linux CI) to prove it is still valid C.
"""
import os
import shutil
import subprocess

import pytest

from qnx_porter import fixes
from qnx_porter.errors import parse
from qnx_porter.qnx import Flags

CC = shutil.which("cc") if os.name != "nt" else None


def run(tmp_path, files: dict, log: str, flags=None):
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    return fixes.plan(parse(log), tmp_path, flags or Flags(), set())


def compiles(tmp_path, text: str, *defs: str) -> bool:
    (tmp_path / "check.c").write_text(text)
    r = subprocess.run([CC, "-fsyntax-only", "-D_GNU_SOURCE", *defs, str(tmp_path / "check.c")],
                       capture_output=True, text=True)
    return r.returncode == 0 or print(r.stderr)


EPOLL_UNUSED = "#include <stdio.h>\n#include <sys/epoll.h>\nint f(void) { return 1; }\n"
EPOLL_USED = "#include <sys/epoll.h>\nint f(void) { return epoll_create1(0); }\n"


def test_unused_linux_only_header_is_guarded(tmp_path):
    [f] = run(tmp_path, {"a.c": EPOLL_UNUSED}, "a.c:2:10: fatal error: sys/epoll.h: No such file or directory\n")
    assert f.rule == "guard-linux-header" and not f.verify
    assert "#ifndef __QNX__" in f.edits["a.c"] and "#include <sys/epoll.h>\n#endif" in f.edits["a.c"]
    if CC:
        assert compiles(tmp_path, f.edits["a.c"], "-D__QNX__") and compiles(tmp_path, f.edits["a.c"])


def test_used_epoll_is_left_for_the_model_with_a_qnx_hint(tmp_path):
    log = "a.c:1:10: fatal error: sys/epoll.h: No such file or directory\n"
    assert run(tmp_path, {"a.c": EPOLL_USED}, log) == []
    assert "poll()" in fixes.hint(parse(log)[0]) and "ionotify" in fixes.hint(parse(log)[0])


@pytest.mark.parametrize("header", ["sys/sendfile.h", "sys/sysinfo.h", "sys/eventfd.h", "sys/timerfd.h",
                                    "sys/signalfd.h", "sys/random.h", "execinfo.h", "features.h", "mcheck.h"])
def test_every_listed_linux_header_is_guarded_when_unused(tmp_path, header):
    [f] = run(tmp_path, {"a.c": f"#include <{header}>\nint x;\n"},
              f"a.c:1:10: fatal error: {header}: No such file or directory\n")
    assert f.rule == "guard-linux-header"


def test_sendfile_use_gets_a_hint_not_a_rewrite(tmp_path):
    log = "s.c:1:10: fatal error: sys/sendfile.h: No such file or directory\n"
    src = "#include <sys/sendfile.h>\nlong f(int o, int i) { return sendfile(o, i, 0, 10); }\n"
    assert run(tmp_path, {"s.c": src}, log) == []
    assert "read()/write()" in fixes.hint(parse(log)[0])


def test_linux_kernel_headers_get_a_hint(tmp_path):
    d = parse("n.c:3:10: fatal error: linux/if_packet.h: No such file or directory\n")[0]
    assert run(tmp_path, {"n.c": "#include <stdio.h>\n\n#include <linux/if_packet.h>\n"}, d.raw + "\n") == []
    assert "Linux kernel header" in fixes.hint(d)


def test_byteswap_maps_to_gcc_builtins(tmp_path):
    src = "#include <stdint.h>\n#include <byteswap.h>\nuint32_t f(uint32_t x) { return bswap_32(x); }\n"
    [f] = run(tmp_path, {"b.c": src}, "b.c:2:10: fatal error: byteswap.h: No such file or directory\n")
    assert f.rule == "byteswap-builtins"
    assert "#define bswap_32(x) __builtin_bswap32(x)" in f.edits["b.c"]
    if CC:
        assert compiles(tmp_path, f.edits["b.c"], "-D__QNX__")


def test_prctl_set_name_becomes_pthread_setname_np(tmp_path):
    src = ('#include <sys/prctl.h>\nvoid name_me(const char *n) {\n'
           '    prctl(PR_SET_NAME, (unsigned long)n, 0, 0, 0);\n}\n')
    [f] = run(tmp_path, {"t.c": src}, "t.c:1:10: fatal error: sys/prctl.h: No such file or directory\n")
    assert f.rule == "prctl-set-name" and f.verify
    assert "pthread_setname_np(pthread_self(), n);" in f.edits["t.c"]
    assert "#else\n#include <pthread.h>\n#endif" in f.edits["t.c"]
    if CC:
        assert compiles(tmp_path, f.edits["t.c"], "-D__QNX__")


def test_prctl_with_other_options_is_not_rewritten(tmp_path):
    src = "#include <sys/prctl.h>\nvoid f(void) { prctl(PR_SET_NAME, \"x\"); prctl(PR_SET_DUMPABLE, 0); }\n"
    assert run(tmp_path, {"t.c": src}, "t.c:1:10: fatal error: sys/prctl.h: No such file or directory\n") == []


def test_freebsd_pthread_set_name_np_is_renamed(tmp_path):
    src = "#include <pthread.h>\nvoid f(void) { pthread_set_name_np(pthread_self(), \"io\"); }\n"
    log = "t.c:2:16: error: implicit declaration of function 'pthread_set_name_np' [-Wimplicit-function-declaration]\n"
    [f] = run(tmp_path, {"t.c": src}, log)
    assert f.rule == "pthread-setname" and "pthread_setname_np(pthread_self()" in f.edits["t.c"]


def test_macos_one_argument_setname_gets_the_thread(tmp_path):
    src = "#include <pthread.h>\nvoid f(void) { pthread_setname_np(\"w\"); }\n"
    log = "b.c:2:16: error: too few arguments to function 'pthread_setname_np'\n"  # real GCC wording
    [f] = run(tmp_path, {"b.c": src}, log)
    assert f.rule == "pthread-setname-args"
    assert 'pthread_setname_np(pthread_self(), "w")' in f.edits["b.c"]
    if CC:
        assert compiles(tmp_path, f.edits["b.c"])


PLATFORM = ('#include <stdio.h>\n#if defined(__linux__)\n#define POLLER "epoll"\n'
            '#elif defined(__FreeBSD__) || defined(__APPLE__)\n#define POLLER "kqueue"\n'
            '#else\n#error "Unsupported platform"\n#endif\n')


def test_unsupported_platform_error_lets_qnx_join_the_bsd_branch(tmp_path):
    [f] = run(tmp_path, {"p.c": PLATFORM}, 'p.c:7:2: error: #error "Unsupported platform"\n')
    assert f.rule == "qnx-platform-guard" and f.verify
    assert "#elif (defined(__FreeBSD__) || defined(__APPLE__)) || defined(__QNX__)" in f.edits["p.c"]
    assert "#if defined(__linux__)\n" in f.edits["p.c"]
    if CC:
        assert compiles(tmp_path, f.edits["p.c"], "-U__linux__", "-D__QNX__")


def test_ifdef_linux_only_chain(tmp_path):
    src = "#ifdef __linux__\nint ok;\n#else\n#error Linux only\n#endif\n"
    [f] = run(tmp_path, {"l.c": src}, "l.c:4:2: error: #error Linux only\n")
    assert f.edits["l.c"].startswith("#if defined(__linux__) || defined(__QNX__)\n")


def test_error_outside_an_os_chain_is_not_touched(tmp_path):
    src = "#if __STDC_VERSION__ < 199901L\n#error need C99\n#endif\n"
    assert run(tmp_path, {"c.c": src}, "c.c:2:2: error: #error need C99\n") == []
    src2 = "#if defined(__linux__) || defined(__QNX__)\nint a;\n#else\n#error no\n#endif\n"
    assert run(tmp_path, {"d.c": src2}, "d.c:4:2: error: #error no\n") == []


def test_map_anonymous_becomes_map_anon(tmp_path):
    src = "#include <sys/mman.h>\nvoid *f(void) { return mmap(0, 4096, 3, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0); }\n"
    [f] = run(tmp_path, {"m.c": src}, "m.c:2:52: error: 'MAP_ANONYMOUS' undeclared (first use in this function)\n")
    assert f.rule == "map-anon" and f.cflags == ["-DMAP_ANONYMOUS=MAP_ANON"]


def test_msg_nosignal_only_when_the_library_already_ignores_sigpipe(tmp_path):
    log = "n.c:3:30: error: 'MSG_NOSIGNAL' undeclared (first use in this function)\n"
    src = "#include <sys/socket.h>\nlong f(int s, const void *b) {\n  return send(s, b, 1, MSG_NOSIGNAL); }\n"
    assert run(tmp_path, {"n.c": src}, log) == []
    assert "SO_NOSIGPIPE" in fixes.hint(parse(log)[0])
    (tmp_path / "init.c").write_text("#include <signal.h>\nvoid init(void) { signal(SIGPIPE, SIG_IGN); }\n")
    [f] = run(tmp_path, {}, log)
    assert f.rule == "msg-nosignal" and f.cflags == ["-DMSG_NOSIGNAL=0"]


def test_inotify_links_libfsnotify(tmp_path):
    [f] = run(tmp_path, {}, "w.c:(.text+0x12): undefined reference to `inotify_add_watch'\n")
    assert f.rule == "link-libfsnotify" and f.libs == ["-lfsnotify"]


def test_gcc10_no_common_link_error_gets_fcommon(tmp_path):
    log = ("/usr/bin/ld: /tmp/ccd0z8tK.o:(.bss+0x0): multiple definition of `counter'; "
           "/tmp/cco9f0jk.o:(.bss+0x0): first defined here\ncollect2: error: ld returned 1 exit status\n")
    [f] = run(tmp_path, {}, log)
    assert f.rule == "fcommon" and f.cflags == ["-fcommon"]


@pytest.mark.parametrize("lib", ["dl", "rt", "pthread"])
def test_libraries_that_are_libc_on_qnx(tmp_path, lib):
    [f] = run(tmp_path, {}, f"ld: cannot find -l{lib}: No such file or directory\n")
    assert f.rule == "stub-lib" and f.stubs == [lib]


def test_optional_library_the_qnx_build_was_made_without(tmp_path):
    # the exact line from open62541 v1.5.10's test build on QNX 8.0 (ports/open62541/logs/round-02.log)
    log = ("/home/chirag/qnx800/host/linux/x86_64/usr/bin/x86_64-pc-nto-qnx8.0.0-ld: cannot find -lsubunit: "
           "No such file or directory\n")
    [f] = run(tmp_path, {}, log)
    assert f.rule == "stub-optional-lib" and f.stubs == ["subunit"]


@pytest.mark.parametrize("sym,header", [("gettid", "process.h"), ("dl_iterate_phdr", "sys/link.h"),
                                        ("getopt_long", "getopt.h"), ("memalign", "malloc.h"),
                                        ("strsep", "string.h"), ("pipe2", "unistd.h")])
def test_qnx_header_locations(tmp_path, sym, header):
    log = f"a.c:2:12: error: implicit declaration of function '{sym}' [-Wimplicit-function-declaration]\n"
    [f] = run(tmp_path, {"a.c": "#include <stdio.h>\nint f(void) { return 0; }\n"}, log)
    assert f"#include <{header}>" in f.edits["a.c"]


def test_removed_itoa_gets_the_snprintf_hint():
    d = parse("a.c:1:1: error: implicit declaration of function 'itoa' [-Wimplicit-function-declaration]\n")[0]
    assert "snprintf" in fixes.hint(d)


def test_math_classification_macros_need_libm_on_qnx(tmp_path):
    # Real ld output from porting yyjson 0.10.0 with qcc (SDP 8.0 build 141).
    log = ("/home/u/qnx800/host/linux/x86_64/usr/bin/x86_64-pc-nto-qnx8.0.0-ld: "
           "test_number.c:(.text+0x33ca): undefined reference to `__isfinite'\n"
           "test_json_writer.c:(.text+0xd5): undefined reference to `__isinf'\n")
    [f] = run(tmp_path, {}, log)
    assert f.rule == "link-libm" and f.libs == ["-lm"]
    assert run(tmp_path, {}, log, Flags(libs=["-lm"])) == []


def test_inet_pton_is_renamed_by_qnx_headers_and_lives_in_libsocket(tmp_path):
    # Real ld output from porting mbedtls v3.6.2: QNX's <arpa/inet.h> does `#define inet_pton __inet_pton`.
    [f] = run(tmp_path, {}, "x509_crt.c:(.text+0x843): undefined reference to `__inet_pton'\n")
    assert f.rule == "link-libsocket"


@pytest.mark.parametrize("h", ["errno", "signal", "syslog", "unistd", "fcntl", "termios", "dirent"])
def test_sys_header_aliases_qnx_does_not_ship(tmp_path, h):
    # Real error from porting nng v1.9.0: posix_udp.c:14:10: fatal error: sys/errno.h: No such file or directory
    src = f"#include <stdio.h>\n#include <sys/{h}.h>\nint x;\n"
    [f] = run(tmp_path, {"u.c": src}, f"u.c:2:10: fatal error: sys/{h}.h: No such file or directory\n")
    assert f.rule == "header-alias" and f"#include <{h}.h>" in f.edits["u.c"]


def test_own_bool_typedef_after_qnx_sys_socket(tmp_path):
    # Real error from porting paho.mqtt.c v1.3.14: QNX's <sys/socket.h> includes <stdbool.h>.
    src = "#include <stdbool.h>\n#include <stdio.h>\ntypedef unsigned int bool;\nbool f(void) { return 1; }\n"
    log = "MQTTPacket.h:3:22: error: two or more data types in declaration specifiers\n"
    [f] = run(tmp_path, {"MQTTPacket.h": src}, log)
    assert f.rule == "bool-typedef" and f.verify
    assert "#ifndef __bool_true_false_are_defined" in f.edits["MQTTPacket.h"]
    if CC:
        assert compiles(tmp_path, f.edits["MQTTPacket.h"])


def test_unused_endian_h_is_guarded(tmp_path):
    [f] = run(tmp_path, {"e.c": "#include <endian.h>\nint x;\n"},
              "e.c:1:10: fatal error: endian.h: No such file or directory\n")
    assert f.rule == "guard-linux-header"


def test_used_endian_h_gets_compat_rule_and_header(tmp_path):
    log = "g.c:1:10: fatal error: endian.h: No such file or directory\n"
    [f] = run(tmp_path, {"g.c": "#include <endian.h>\nunsigned f(unsigned x) { return htobe32(x); }\n"}, log)
    assert f.rule == "endian-compat"
    assert f.cflags == ["-D_QNX_PORTER_ENDIAN"]
    assert "endian.h" in f.compat
    header = f.compat["endian.h"]
    assert "<net/netbyte.h>" in header
    assert "htobe32(x) __NET_BE32((x))" in header
    assert "be64toh(x) __NET_BE64((x))" in header
    assert "le16toh(x) __NET_LE16((x))" in header
    assert "betoh32(x) __NET_BE32((x))" in header
    assert "BYTE_ORDER __BYTE_ORDER" in header
    assert "LITTLE_ENDIAN __LITTLE_ENDIAN" in header
    assert "BIG_ENDIAN __BIG_ENDIAN" in header
    # Idempotency: when -D_QNX_PORTER_ENDIAN is already present, rule does not re-fire
    assert run(tmp_path, {"g.c": "#include <endian.h>\nunsigned f(unsigned x) { return htobe32(x); }\n"},
               log, flags=Flags(cflags=["-D_QNX_PORTER_ENDIAN"])) == []




def test_glibc_endian_functions_come_from_qnx_netbyte(tmp_path):
    # Real ld output from porting paho.mqtt.c v1.3.14 (QNX 8.0 has no <endian.h>; it has <net/netbyte.h>).
    [f] = run(tmp_path, {}, "../src/libpaho-mqtt3a.so.1.3.14: undefined reference to `htobe32'\n")
    assert f.rule == "endian-netbyte" and not any("(" in c for c in f.cflags)  # no shell-hostile flags
    h = f.compat["qnx-endian.h"]
    assert "#include <net/netbyte.h>" in h
    assert "#define htobe32(x) __NET_BE32((x))" in h and "#define le64toh(x) __NET_LE64((x))" in h


def test_bool_typedef_also_matches_newer_gcc_wording(tmp_path):
    src = "#include <stdbool.h>\ntypedef unsigned int bool;\n"
    log = "b.h:2:22: error: 'bool' cannot be defined via 'typedef'\n"  # GCC 13+
    [f] = run(tmp_path, {"b.h": src}, log)
    assert f.rule == "bool-typedef"


def test_bare_werror_warning_without_its_own_switch(tmp_path):
    # Real GCC output from porting libwebsockets v4.3.3 (its QNX branch redefines BYTE_ORDER).
    log = 'lib/plat/unix/private-lib-plat-unix.h:67: error: "BYTE_ORDER" redefined [-Werror]\n'
    [f] = run(tmp_path, {}, log)
    assert f.rule == "no-werror" and f.late == ["-Wno-error"]  # after the project's own -Werror


def test_sa_restart_is_not_supported_on_qnx_8(tmp_path):
    # Real error from porting libevent 2.1.12; QNX 8.0 <signal.h>: "SA_RESTART ... (not supported yet)".
    log = "signal.c:257:24: error: 'SA_RESTART' undeclared (first use in this function)\n"
    [f] = run(tmp_path, {"signal.c": "#include <signal.h>\n"}, log)
    assert f.rule == "sa-restart" and f.cflags == ["-DSA_RESTART=0"] and "EINTR" in f.reason


def test_posix_regex_is_in_libregex_on_qnx(tmp_path):
    # Real ld output from porting fmt 11.0.2's tests (gmock uses POSIX regex).
    log = "gmock-gtest-all.cc:11045:(.text+0xbb65): undefined reference to `regcomp'\n"
    [f] = run(tmp_path, {}, log)
    assert f.rule == "link-libregex" and f.libs == ["-lregex"]


def test_strict_cxx_mode_hides_posix_stat(tmp_path):
    # Real g++ error from porting spdlog v1.15.0 (-std=c++11): only struct stat is visible.
    log = ("os-inl.h:188:45: error: no matching function for call to "
           "'stat::stat(const std::__2::basic_string<char>::value_type*, stat*)'\n")
    [f] = run(tmp_path, {"os-inl.h": "#include <sys/stat.h>\n"}, log)
    assert f.rule == "qnx-source" and f.cflags == ["-D_QNX_SOURCE"]


def test_wcswidth_is_missing_from_qnx_libc(tmp_path):
    # Real ld output from porting flac 1.4.3 (QNX 8.0 libc exports wcwidth, not wcswidth).
    [f] = run(tmp_path, {}, "utils.c:223:(.text+0x166): undefined reference to `wcswidth'\n")
    assert f.rule == "wcswidth-compat" and "#define wcswidth qnx_porter_wcswidth" in f.compat["qnx-wcswidth.h"]
    if CC:
        (tmp_path / "h.h").write_text(f.compat["qnx-wcswidth.h"])
        (tmp_path / "w.c").write_text('#include <stdio.h>\nint main(void) { return wcswidth(L"abc", 3) != 3; }\n')
        exe = tmp_path / "w"
        # QNX's <wchar.h> declares wcwidth() by default; glibc's only for X/Open, which newer GCCs require
        cmd = [CC, "-D_XOPEN_SOURCE=700", "-include", str(tmp_path / "h.h"), str(tmp_path / "w.c"), "-o", str(exe)]
        assert subprocess.run(cmd).returncode == 0
        assert subprocess.run([str(exe)]).returncode == 0


def test_qcc_rejects_sysroot_from_a_project_script(tmp_path):
    # Real output from porting libpng 1.6.44: its genout.cmake passes --sysroot to the compiler.
    log = "cc: unknown option: '--sysroot=/home/u/qnx800/target/qnx'\nCMake Error at scripts/cmake/genout.cmake:87 (message):\n  Failed to generate\n"
    planned = run(tmp_path, {}, log)
    assert planned[0].rule == "qcc-sysroot" and planned[0].settings == {"omit_sysroot": True}


def test_library_guessing_a_32_bit_word_size_on_aarch64(tmp_path):
    # Real qcc error from porting cmocka 1.1.7 for aarch64le: cmocka.h assumes 32 bits unless __WORDSIZE or __x86_64__.
    log = ("cmocka.h:137:28: error: conflicting types for 'uintptr_t'; have 'unsigned int'\n"
           "stdint.h:38:33: note: previous declaration of 'uintptr_t' with type 'uintptr_t' {aka 'long unsigned int'}\n")
    [f] = run(tmp_path, {"cmocka.h": "typedef unsigned int uintptr_t;\n"}, log)
    assert f.rule == "wordsize-64" and f.cflags == ["-D__WORDSIZE=64"]


def test_negative_constant_in_plain_char_on_aarch64(tmp_path):
    # Real g++ error from yaml-cpp 0.8.0's tests for aarch64le, where plain char is unsigned.
    log = ("binary_test.cpp:11:38: error: narrowing conversion of '-58' from 'int' to 'char' [-Wnarrowing]\n")
    [f] = run(tmp_path, {"binary_test.cpp": "char c[] = {-58};\n"}, log)
    assert f.rule == "signed-char" and f.cflags == ["-fsigned-char"]


def test_path_max_hidden_by_strict_xopen_gets_qnx_source(tmp_path):
    # Real error from cmocka 2.0.2 (built with _XOPEN_SOURCE=700): QNX's <limits.h> defines PATH_MAX only
    # under __EXT_UNIX_MISC.
    log = "cmocka.c:4346:30: error: 'PATH_MAX' undeclared (first use in this function)\n"
    [f] = run(tmp_path, {"cmocka.c": "#include <limits.h>\nint f(int n) { return n < PATH_MAX; }\n"}, log)
    assert f.rule == "qnx-source" and f.cflags == ["-D_QNX_SOURCE"]
