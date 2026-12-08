"""Run the library's own tests on a QNX 8.0 target (the SDP's QEMU image, or a board) over ssh.

The build and source trees are copied to --target-dir on the target, and a QNX path-space link
(`ln -sP`) makes them appear at the same absolute path as on the host, so generated test scripts with
host paths baked in work unchanged. If that top-level path already exists on the target, host paths in
arguments are remapped under --target-dir instead.

CMake tests are run by `ctest_on_target()`: it reads ctest's own test list and runs every command on QNX.
That includes tests whose command is a script (json-c's `test1.test`), which CMake's cross-compiling
emulator never wraps. Meson and automake use the generated wrapper (`exe_wrapper`, `LOG_COMPILER`).
"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import hang

SSH_OPTS = ["-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
            "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=15"]


@dataclass
class Target:
    host: str  # user@host
    port: int = 22
    root: str = "/data/qnx-porter"  # where the trees are copied on the target
    # run the tests as this target user (QNX `on -u`), for suites that refuse root (libuv); "" = the ssh user
    run_as: str = ""
    # cap on each test command, seconds; a library can raise it (expat 2.10: 241 s, as QNX commits each 1 GiB malloc)
    test_timeout: int = 300

    @classmethod
    def parse(cls, spec: str, root: str = "/data/qnx-porter") -> "Target":
        host, _, port = spec.partition(":")
        return cls(host, int(port or 22), root)

    def ssh(self, command: str, **kw) -> subprocess.CompletedProcess:
        return subprocess.run(["ssh", *SSH_OPTS, "-p", str(self.port), self.host, command], **kw)

    def uname(self) -> str:
        """The target's `uname -a`, or "" if it does not answer within a minute."""
        try:
            r = self.ssh("uname -a", capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired:
            return ""
        return r.stdout.strip() if r.returncode == 0 else ""

    def sync(self, paths: list[Path]) -> bool:
        """Copy host directories to root+path on the target (tar over ssh). True if they are also visible
        at their host paths, through a QNX path-space link from /<top> to root/<top>."""
        rel = [str(p.resolve()).lstrip("/") for p in paths]
        root = shlex.quote(self.root)
        self.ssh("rm -rf " + " ".join(shlex.quote(self.root + "/" + r) for r in rel), timeout=600)
        tar = subprocess.Popen(["tar", "-C", "/", "-cf", "-", *rel], stdout=subprocess.PIPE)
        self.ssh(f"mkdir -p {root} && tar -C {root} -xf -", stdin=tar.stdout, check=True, timeout=1800)
        tar.wait()
        if self.run_as:  # the tests write into their trees, so that user must own them
            owner = shlex.quote(self.run_as)
            self.ssh(" && ".join(f"chown -R {owner} {shlex.quote(self.root + '/' + r)}" for r in rel), timeout=600)
        for attempt in (1, 2):  # seen to fail once with no cause found (7 Dec 2026): retry, and say why if it fails
            r = self.ssh("set -x; " + link_command(self.root, rel), capture_output=True, text=True, timeout=60)
            if r.returncode == 0:
                return True
            print(f"      same-path link failed (attempt {attempt}): {(r.stderr or '').strip()[-400:]}", file=sys.stderr)
            time.sleep(2)
        return False

    def remove(self, paths: list[Path]) -> None:
        """Delete copied trees from the target once their tests are done. The QEMU image's /data has a
        fixed number of inodes (mkqnximage --data-inodes), and source trees are many small files."""
        rel = [str(p.resolve()).lstrip("/") for p in paths]
        self.ssh(kill_leftovers_command(rel) + "; rm -rf " + " ".join(shlex.quote(self.root + "/" + r) for r in rel),
                 capture_output=True, timeout=600)


def kill_leftovers_command(rel: list[str]) -> str:
    """Shell that kills every target process whose executable lives under one of these trees. QNX's
    `timeout -s KILL` ends only the test process itself; children it spawned (libuv's test runner starts many)
    outlived it and slowed every library tested after it. /proc/<pid>/exefile names each process's binary."""
    pats = "|".join(f"*{shlex.quote(r)}*" for r in rel)
    return ('for d in /proc/[0-9]*; do e=$(cat "$d/exefile" 2>/dev/null) || continue; '
            f'case "$e" in {pats}) kill -9 "${{d#/proc/}}" 2>/dev/null;; esac; done')


def link_command(root: str, rel: list[str], depth: int = 3) -> str:
    """Shell that makes each tree visible on the target at its host path: /<top> shows root/<top> (QNX `ln -sP`).
    If /<top> is already something else on the target, the link goes one level deeper, up to `depth`: the QNX
    image has /tmp (a link to /data/var/tmp), so a port under /tmp/qnx-porter-demo is linked at
    /tmp/qnx-porter-demo. Before this, such a port fell back to moved paths and mbedtls 4.2.0 lost 12 of its 148
    tests on x86_64 (it opens its data files at their build-time paths). Fails if no level works."""
    checks = []
    for top in sorted({r.split("/", 1)[0] for r in rel}):
        parts = next(r for r in sorted(rel) if r.split("/", 1)[0] == top).split("/")
        tries = []
        for d in range(1, min(depth, len(parts)) + 1):
            sub = "/".join(parts[:d])
            src, dst = shlex.quote(f"{root}/{sub}"), shlex.quote(f"/{sub}")
            tries.append(f'{{ {{ [ -e {dst} ] || ln -sP {src} {dst}; }} && '
                         f'[ "$(cd {dst} && pwd -P)" = "$(cd {src} && pwd -P)" ]; }}')
        checks.append("{ " + " || ".join(tries) + "; }")
    return " && ".join(checks)


def remote_command(t: Target, work: str, cwd: str, argv: list[str], same_path: bool = False,
                   env: list[str] = (), limit: int = 0, diag: str = "") -> str:
    """The shell command that runs argv on the target. Unless the trees are visible at their host paths,
    host paths under `work` are moved under t.root. With a limit, QNX's own `timeout` kills the test on
    the target, so a hung test cannot outlive its ssh session."""
    def move(a: str) -> str:
        return a.replace(work, t.root + work) if (work in a and not same_path) else a
    prefix = f"timeout -s KILL {limit} " if limit else ""
    prefix += f"on -u {shlex.quote(t.run_as)} " if t.run_as else ""
    prefix += ("env " + " ".join(shlex.quote(move(e)) for e in env) + " ") if env else ""
    run = f"{prefix}{' '.join(shlex.quote(move(a)) for a in argv)}"
    if diag and limit >= hang.MIN_LIMIT:  # snapshot a test that is about to be killed (qnx_porter/hang.py)
        return (f"cd {shlex.quote(move(cwd))} || exit 127; {hang.watcher(diag, work, limit)}"
                f"{run}; rc=$?; {hang.epilogue(diag)}")
    return f"cd {shlex.quote(move(cwd))} && exec {run}"


SAME_PATH_MARK = ".qnx-same-path"  # written in the work folder when sync() linked the paths


def _regexes(v) -> list[str]:
    return [x for x in (v if isinstance(v, list) else [v]) if x] if v else []


def _on(v) -> bool:
    return v in (True, 1) or str(v).upper() in ("ON", "TRUE", "1", "YES")


def verdict(rc: int | None, out: str, props: dict) -> str:
    """ctest's pass/fail/skip rules for one finished test: 'pass', 'fail' or 'skip'."""
    if rc is None:
        return "fail"  # timed out
    if "SKIP_RETURN_CODE" in props and rc == int(props["SKIP_RETURN_CODE"]):
        return "skip"
    def found(key):  # CMake regexes let `.` match newlines; Python needs DOTALL for the same meaning
        return any(re.search(r, out, re.S) for r in _regexes(props.get(key)))
    if found("SKIP_REGULAR_EXPRESSION"):
        return "skip"
    if found("FAIL_REGULAR_EXPRESSION"):
        ok = False
    elif _regexes(props.get("PASS_REGULAR_EXPRESSION")):
        ok = found("PASS_REGULAR_EXPRESSION")
    else:
        ok = rc == 0
    if _on(props.get("WILL_FAIL")):
        ok = not ok
    return "pass" if ok else "fail"


MISSING_EXEC = re.compile(r"exec (\S+): No such file or directory")
# Host build tools a test may call (other than the `cmake -E` helpers below): the target has none of them.
HOST_ONLY = {"cmake", "ctest", "cpack"}

# `cmake -E <cmd>` steps in test suites (copying fixtures, comparing outputs). The target has no cmake, so these
# portable helpers run as the QNX shell commands that do the same; the log says so.
CMAKE_E = {"copy": ["cp", "-f"], "copy_if_different": ["cp", "-f"], "remove": ["rm", "-f"], "rm": ["rm", "-rf"],
           "make_directory": ["mkdir", "-p"], "compare_files": ["cmp", "-s"], "echo": ["echo"],
           "touch": ["touch"], "true": ["true"], "false": ["false"]}


def cmake_e(cmd: list[str]) -> list[str] | None:
    """The QNX equivalent of a `cmake -E <helper> args` test command, or None if it is not one we translate."""
    if len(cmd) >= 3 and Path(cmd[0]).name == "cmake" and cmd[1] == "-E" and cmd[2] in CMAKE_E:
        args = [a for a in cmd[3:] if not (cmd[2] == "rm" and a in ("-f", "-r", "-rf", "-fr"))]
        return CMAKE_E[cmd[2]] + args
    return None


def ctest_on_target(t: Target, build: Path, work: Path, emulator: str, same_path: bool, log_path: Path,
                    default_timeout: int = 300) -> dict:
    """Run every test ctest knows about on the QNX target."""
    listing = subprocess.run(["ctest", "--show-only=json-v1"], cwd=build, capture_output=True, text=True,
                             check=True).stdout
    tests = []
    for test in json.loads(listing).get("tests", []):
        props = {p["name"]: p["value"] for p in test.get("properties", [])}
        cmd = list(test.get("command") or [])
        if cmd and emulator and cmd[0] == emulator:
            cmd = cmd[1:]
        env = props.get("ENVIRONMENT") or []
        tests.append({"name": test["name"], "cmd": cmd, "cwd": props.get("WORKING_DIRECTORY", str(build)),
                      "env": env if isinstance(env, list) else [env], "props": props})
    return run_tests(t, tests, work, same_path, log_path,
                     f"$ ctest --show-only=json-v1 (in {build}); every test command runs on {t.host} over ssh\n",
                     default_timeout)


def meson_on_target(t: Target, build: Path, work: Path, same_path: bool, log_path: Path,
                    default_timeout: int = 300) -> dict:
    """Run every test meson knows about (meson introspect --tests) on the QNX target."""
    listing = subprocess.run(["meson", "introspect", "--tests", str(build)], capture_output=True, text=True,
                             check=True).stdout
    tests = [{"name": x["name"], "cmd": list(x.get("cmd") or []), "cwd": x.get("workdir") or str(build),
              "env": [f"{k}={v}" for k, v in (x.get("env") or {}).items()],
              "props": {"WILL_FAIL": bool(x.get("should_fail")), "TIMEOUT": x.get("timeout") or default_timeout}}
             for x in json.loads(listing)]
    return run_tests(t, tests, work, same_path, log_path,
                     f"$ meson introspect --tests {build}; every test command runs on {t.host} over ssh\n",
                     default_timeout)


def _run_one(t: Target, work: Path, cwd: str, cmd: list[str], same_path: bool, env: list[str], limit: int,
             diag: str = ""):
    try:
        r = t.ssh(remote_command(t, str(work), cwd, cmd, same_path, env, limit, diag), capture_output=True,
                  text=True, errors="replace", timeout=limit + 60)
        rc, out = r.returncode, r.stdout + r.stderr
        if rc == 137:
            rc, out = None, out + f"\nkilled on the target after {limit} s"
    except subprocess.TimeoutExpired:
        rc, out = None, f"timed out after {limit} s"
    return rc, out


TAP = re.compile(r"^\s*(not ok|ok) \d+(?: -)? ?([^#\n]*)(#\s*(?:SKIP|TODO)[^\n]*)?$", re.M | re.I)


def tap_summary(out: str) -> str:
    """For a test binary that reports its own subtests in TAP (libuv, ...): the counts, and every failing name.
    The log keeps only the end of a long output, so the full list of failures is written here."""
    marks = TAP.findall(out)
    if not marks:
        return ""
    skip = sum(1 for _, _, d in marks if d)
    bad = [name.strip() for kind, name, d in marks if kind.lower() == "not ok" and not d]
    ok = len(marks) - skip - len(bad)
    text = f"; its own subtests (TAP): {ok} ok, {len(bad)} not ok, {skip} skipped"
    return text + (f"\n      not ok: {', '.join(bad)}" if bad else "")


GTEST_PASSED = re.compile(r"^\[  PASSED  \] (\d+) tests?", re.M)          # googletest; cmocka: "test(s)"
GTEST_FAILED = re.compile(r"^\[  FAILED  \] (\d+) tests?(?:\(s\))?[,.]", re.M)
CASES = re.compile(r"test cases:\s*(\d+)\s*\|\s*(\d+) passed(?:\s*\|\s*(\d+) failed)?", re.I)  # Catch2, doctest
CATCH_ALL = re.compile(r"All tests passed \(\d+ assertions? in (\d+) test cases?\)")
UNITY = re.compile(r"^(\d+) Tests (\d+) Failures (\d+) Ignored", re.M)
MBEDTLS = re.compile(r"(?:PASSED|FAILED) \((\d+) / (\d+) tests \((\d+) skipped\)\)")
LIBCHECK = re.compile(r"\d+%: Checks: (\d+), Failures: (\d+), Errors: (\d+)")  # check (expat, open62541)
PUGI_OK = re.compile(r"Success: (\d+) tests? passed")
PUGI_BAD = re.compile(r"FAILURE: (\d+) out of (\d+)")


def own_cases(out: str) -> tuple[int, int] | None:
    """(passed, total) of the test cases a test program reports itself (googletest, cmocka, Catch2, doctest,
    Unity, TAP), read from its final summary; None if it prints none (or was killed before printing it)."""
    if m := CATCH_ALL.findall(out):
        return int(m[-1]), int(m[-1])
    if m := CASES.findall(out):
        tot, ok, _ = m[-1]
        return int(ok), int(tot)
    if m := MBEDTLS.findall(out):
        ok, n, skip = map(int, m[-1])
        return ok - skip, n - skip
    if m := LIBCHECK.findall(out):
        n, bad, err = map(int, m[-1])
        return n - bad - err, n
    if m := PUGI_BAD.findall(out):
        bad, n = map(int, m[-1])
        return n - bad, n
    if m := PUGI_OK.findall(out):
        return int(m[-1]), int(m[-1])
    if m := UNITY.findall(out):
        n, bad, ign = map(int, m[-1])
        return n - bad - ign, n - ign
    if m := GTEST_PASSED.findall(out):
        bad = GTEST_FAILED.findall(out)
        return int(m[-1]), int(m[-1]) + (int(bad[-1]) if bad else 0)
    if marks := TAP.findall(out):
        skip = sum(1 for _, _, d in marks if d)
        bad = sum(1 for kind, _, d in marks if kind.lower() == "not ok" and not d)
        return len(marks) - skip - bad, len(marks) - skip
    return None


def run_tests(t: Target, tests: list[dict], work: Path, same_path: bool, log_path: Path, header: str,
              default_timeout: int = 300) -> dict:
    """Run each test command on the target and judge it with ctest's rules.

    A test whose command starts with an interpreter the target does not have (the host's /usr/bin/python3,
    say) is not run on QNX at all: it is reported as "not runnable on the target", never as passed or failed.
    A bash script gets one retry with QNX's ksh, which is said in the log.
    """
    passed = total = cases_ok = cases = 0
    not_runnable, hangs = [], []
    lines = [header]
    for i, test in enumerate(tests):
        props, cmd = test["props"], test["cmd"]
        if _on(props.get("DISABLED")) or not cmd:
            lines.append(f"SKIP  {test['name']} (disabled or not built)\n")
            continue
        limit = int(min(float(props.get("TIMEOUT") or default_timeout), default_timeout))
        shim = cmake_e(cmd)
        if shim:
            cmd = shim
        elif Path(cmd[0]).name in HOST_ONLY:  # zlib's `cmake --build` / `ctest` steps, in a folder never made
            not_runnable.append({"name": test["name"], "needs": Path(cmd[0]).name})
            lines.append(f"N/A   {test['name']} (needs {Path(cmd[0]).name} on the target)\n")
            continue
        diag = f"{t.root}/hang-{i}"
        rc, out = _run_one(t, work, test["cwd"], cmd, same_path, test["env"], limit, diag)
        if rc is None and hang.MARK in out:
            h = diagnose_hang(t, diag, out, log_path.with_name(f"hang-{len(hangs) + 1}.kev"),
                              keep=len(hangs) < hang.KEEP_TRACES)
            hangs.append({"name": test["name"], **h})
            out += f"\n{hang.MARK.lstrip('# ')}: kernel trace, per thread (traceprinter):\n{h['trace']}\n"
        if shim:
            out = f"(cmake -E helper run on QNX as: {' '.join(shim[:2])})\n" + out
        m = MISSING_EXEC.search(out) if rc == 127 else None
        if m and m.group(1) == cmd[0]:
            interp = Path(cmd[0]).name
            if interp in ("bash", "sh"):
                rc, out = _run_one(t, work, test["cwd"], ["ksh", *cmd[1:]], same_path, test["env"], limit)
                out = f"(run with ksh: the target has no {interp})\n" + out
            else:
                not_runnable.append({"name": test["name"], "needs": interp})
                lines.append(f"N/A   {test['name']} (needs {interp} on the target)\n")
                continue
        v = verdict(rc, out, props)
        if v != "skip":
            total += 1
            passed += v == "pass"
            # a program that reports no cases of its own counts as one case, passed or not
            ok_n, n = own_cases(out) or (int(v == "pass"), 1)
            cases_ok, cases = cases_ok + (ok_n if v == "pass" or ok_n < n else min(ok_n, n - 1)), cases + n
        own = own_cases(out)
        cases_note = f"; its own cases: {own[0]}/{own[1]} passed" if own and not TAP.search(out) else ""
        lines.append(f"{v.upper():5s} {test['name']} (exit {rc}){tap_summary(out)}{cases_note}\n")
        if v == "fail" or out.startswith("(run with ksh"):
            lines.append("".join(f"    {ln}\n" for ln in out.strip().splitlines()[-150:]))
    lines.append(f"\n{passed}/{total} tests passed on the QNX target"
                 + (f"; {len(not_runnable)} not runnable there" if not_runnable else "") + "\n")
    log_path.write_text("".join(lines), encoding="utf-8")
    log_path.with_name("tests.junit.xml").write_text(junit_from_log(log_path.read_text(encoding="utf-8")),
                                                     encoding="utf-8")
    return {"passed": passed, "total": total, "cases_passed": cases_ok, "cases_total": cases,
            "not_runnable": not_runnable, "hangs": hangs}


def diagnose_hang(t: Target, diag: str, out: str, path: Path, keep: bool = True) -> dict:
    """Fetch the watcher's kernel trace of a test killed at its limit and summarise it (qnx_porter/hang.py)."""
    r = t.ssh(f"cat {shlex.quote(diag)}.kev; rm -f {shlex.quote(diag)}.kev {shlex.quote(diag)}.txt",
              capture_output=True, timeout=120)
    text = hang.read_trace(r.stdout, path, keep)
    pids = hang.snapshot_pids(out)
    snap = out.split(hang.MARK, 1)[1].strip().split("\n", 1)[-1] if hang.MARK in out else ""
    return {"pidin": snap, "trace": hang.summary(text, pids) if text else "no trace (traceprinter not found)",
            "kev": path.name if keep else ""}


RESULT_LINE = re.compile(r"^(PASS|FAIL|SKIP|N/A)\s+(\S+) \((.*)\)(.*)$")


def junit_from_log(log: str, suite: str = "qnx-target") -> str:
    """JUnit XML for the per-test lines run_tests() writes to tests.log, for CI dashboards and QNX's port
    pipelines. A failure carries the test's output from the log; "N/A" (not runnable on the target) is skipped."""
    import xml.etree.ElementTree as ET
    root = ET.Element("testsuite", name=suite)
    case = None
    log = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]", "", log)  # characters XML 1.0 cannot hold
    for ln in log.splitlines():
        m = RESULT_LINE.match(ln)
        if m:
            kind, name, why, rest = m.groups()
            case = ET.SubElement(root, "testcase", name=name, classname=suite)
            if kind == "FAIL":
                ET.SubElement(case, "failure", message=f"{why}{rest}".strip()).text = ""
            elif kind in ("SKIP", "N/A"):
                ET.SubElement(case, "skipped", message=why)
        elif case is not None and ln.startswith("    ") and case.find("failure") is not None:
            case.find("failure").text += ln[4:] + "\n"
    for k, tag in (("tests", "testcase"), ("failures", "testcase/failure"), ("skipped", "testcase/skipped")):
        root.set(k, str(len(root.findall(tag))))
    return ET.tostring(root, encoding="unicode", xml_declaration=True) + "\n"


def write_wrapper(path: Path, t: Target, work: Path) -> str:
    """A script usable as CMAKE_CROSSCOMPILING_EMULATOR, meson exe_wrapper and automake LOG_COMPILER."""
    py = shlex.quote(sys.executable)
    path.write_text("#!/bin/sh\n# Generated by qnx-porter: runs one test binary on the QNX target.\n"
                    f"PYTHONPATH={shlex.quote(str(Path(__file__).resolve().parents[1]))} exec {py} -m "
                    f"qnx_porter.target --target {shlex.quote(f'{t.host}:{t.port}')} "
                    f"--root {shlex.quote(t.root)} --work {shlex.quote(str(work.resolve()))} -- \"$@\"\n")
    path.chmod(0o755)
    return str(path)


def parse_results(system: str, log: str) -> tuple[int, int]:
    """(passed, total) from the test runner's own summary. Skipped tests are not counted in total."""
    if system == "cmake":
        m = re.search(r"(\d+)% tests passed, (\d+) tests? failed out of (\d+)", log)
        if m:
            total, failed = int(m[3]), int(m[2])
            skipped = len(re.findall(r"\*\*\*Skipped|\(Disabled\)", log))
            return total - failed - skipped, total - skipped
        return 0, 0
    if system == "meson":
        n = {k: int(v) for k, v in re.findall(r"^(Ok|Expected Fail|Fail|Unexpected Pass|Timeout):\s+(\d+)", log,
                                              re.M)}
        return n.get("Ok", 0) + n.get("Expected Fail", 0), sum(n.values())
    if system == "autotools":
        total = sum(int(x) for x in re.findall(r"^# TOTAL: +(\d+)", log, re.M))
        skip = sum(int(x) for x in re.findall(r"^# SKIP: +(\d+)", log, re.M))
        ok = sum(int(x) for x in re.findall(r"^# (?:PASS|XFAIL): +(\d+)", log, re.M))
        return ok, total - skip
    return 0, 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Run one binary on the QNX target (used by ctest/meson/make).")
    ap.add_argument("--target", required=True)
    ap.add_argument("--root", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("argv", nargs="+")
    a = ap.parse_args()
    t = Target.parse(a.target, a.root)
    same = (Path(a.work) / SAME_PATH_MARK).exists()
    return t.ssh(remote_command(t, a.work, os.getcwd(), a.argv, same)).returncode


if __name__ == "__main__":
    sys.exit(main())
