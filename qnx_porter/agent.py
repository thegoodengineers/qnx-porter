"""The porting loop: clone, configure and build for QNX, read the errors, fix, rebuild, then test on target."""
import json
import os
import platform
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from . import advisor, build, crash, errors, fixes, llm, patches, qnx
from .target import SAME_PATH_MARK, Target, ctest_on_target, meson_on_target, parse_results, write_wrapper

STACK_FLAG = "-N8M"  # qcc: main-thread stack size, written into the QNX ELF note (see crash.deep_recursion)
MODEL_TRIES = 2  # model attempts per error before the agent reports it as blocked
LLM_KINDS = ("error", "implicit_decl", "undeclared", "missing_header", "cmake_error", "werror", "hash_error")


def loose(d: errors.Diagnostic):
    """A diagnostic's identity across rebuilds (line numbers move when a patch adds lines)."""
    return (d.kind, d.file, d.symbol, d.header, d.message)


NETWORK_DOWN = re.compile(r"Could not resolve host|Failed to connect|Connection timed out|Connection reset|"
                          r"unable to access|early EOF|RPC failed")


def clone(url: str, tag: str, src: Path, log=print, waits=(60, 300, 900)) -> None:
    """git clone, retried when the network is down (a DNS outage stopped 60 of 61 clones on 12 Nov 2026).
    Any other failure, such as a tag that does not exist, is raised at once."""
    branch = ["--branch", tag] if tag else []  # no tag: the repository's default branch (or a local HEAD)
    cmd = ["git", "-c", "advice.detachedHead=false", "clone", "-q", "--depth", "1", *branch,
           "--recurse-submodules", "--shallow-submodules",
           ("file://" + str(Path(url).resolve())) if Path(url).is_dir() else url, str(src)]
    for wait in (*waits, None):
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
        if r.returncode == 0:
            return
        shutil.rmtree(src, ignore_errors=True)
        if wait is None or not NETWORK_DOWN.search(r.stderr):
            raise subprocess.CalledProcessError(r.returncode, cmd, r.stdout, r.stderr)
        log(f"      clone failed, network down? ({r.stderr.strip().splitlines()[-1][:120]}); retry in {wait} s")
        time.sleep(wait)


def port(url: str, tag: str, out_root: Path, arch: str | None = "x86_64", target: Target | None = None,
         max_rounds: int = 15, use_llm: bool = True, extra_args: tuple[str, ...] = (), name: str = "",
         log=print, note: str = "", subdir: str = "", deps: list[Path] = (),
         upstream_patches: list[Path] = ()) -> dict:
    t0 = time.time()
    for k in llm.USAGE:
        llm.USAGE[k] = 0
    name = name or url.rstrip("/").removesuffix(".git").rsplit("/", 1)[-1]
    out = (out_root / name).resolve()
    work, logs = out / "work", out / "logs"
    for d in (out / "patches", logs, work):
        d.mkdir(parents=True, exist_ok=True)
    for old in [*(out / "patches").glob("*.patch"), *logs.glob("*.log")]:
        old.unlink()
    src, bdir = work / "src", work / "build"

    log(f"[1/5] fetch {url} @ {tag or 'default branch'}")
    if (src / ".git").exists() and not patches.git(src, "tag", "-l", "qnx-porter-upstream", check=False).strip():
        shutil.rmtree(src)  # cloned by an older qnx-porter, without the tag that marks the published release
    if (src / ".git").exists():
        patches.git(src, "reset", "-q", "--hard", "qnx-porter-base")
        patches.git(src, "clean", "-qfdx")
    else:
        clone(url, tag, src, log)
        patches.git(src, "tag", "qnx-porter-upstream")  # the release as published, before any upstream patch
        # Fixes already sent upstream but not yet in this release (e.g. our own PR): applied before the port and
        # named in the report, so they are part of the source being ported, not patches qnx-porter made.
        for up in upstream_patches:
            patches.git(src, "apply", str(Path(up).resolve()))
            patches.git(src, "-c", "user.name=qnx-porter", "-c", "user.email=qnx-porter@localhost", "commit",
                        "-qam", f"upstream patch: {Path(up).name}")
            log(f"      upstream patch applied: {Path(up).name}")
        patches.git(src, "tag", "qnx-porter-base")
    base = patches.git(src, "rev-parse", "HEAD").strip()
    upstream_commit = patches.git(src, "rev-parse", "qnx-porter-upstream^{commit}").strip()
    shutil.rmtree(bdir, ignore_errors=True)
    bdir.mkdir()

    build_src = src / subdir if subdir else src  # some projects keep their build files in a subfolder
    system = build.detect(build_src)
    env = qnx.sdp_env() if arch else dict(os.environ)
    a = qnx.ARCHES[arch] if arch else None
    flags = qnx.Flags()
    if a:  # QNX keeps pthread, rt and dl in libc: empty stand-ins let `-ldl` and CMake's library checks succeed
        (work / "stubs").mkdir(exist_ok=True)
        for lib in fixes.IN_LIBC:
            (work / "stubs" / f"lib{lib}.a").write_bytes(b"!<arch>\n")
        flags.stub_dir = str(work / "stubs")
    if deps:  # earlier ports this one uses (a test framework, say), installed from their own build trees
        shutil.rmtree(work / "deps", ignore_errors=True)
        for d in deps:
            if not (d / "CMakeCache.txt").exists():
                raise ValueError(f"{d.parents[1].name} must be ported (with CMake) before {name} can use it")
            # DESTDIR, not --prefix: some projects fix absolute install paths at configure time (cJSON)
            ok, _ = build.run([["cmake", "--install", str(d)]], work, {**env, "DESTDIR": str(work / "deps")},
                              logs / f"deps-{d.parents[1].name}.log")
            if not ok:
                raise RuntimeError(f"installing {d.parents[1].name} for {name} failed: see logs/deps-*.log")
            log(f"      uses {d.parents[1].name}: installed from its QNX build into work/deps")
        flags.deps_dir = str(work / "deps")
        flags.deps_prefixes = sorted({_install_prefix(d) for d in deps})
    job = build.Job(build_src, bdir, system, a, env, flags, extra_args=tuple(extra_args))
    if target:
        job.emulator = write_wrapper(work / "qnx-run", target, work)
    log(f"[2/5] build system: {system}; target: {a.triplet if a else 'host compiler (self-test)'}")

    applied: list[patches.Patch] = []
    tried: set = set()
    pending = None  # (patch, diagnostic it should clear, diagnostics before): a patch on probation
    blocked: list[dict] = []
    ok, rounds = False, 0
    for rounds in range(1, max_rounds + 1):
        _fresh_toolchain(job, bdir)
        ok, text = build.run(job.steps(tests=True), work, env, logs / f"round-{rounds:02d}.log")
        diags = [] if ok else errors.parse(text) or [errors.Diagnostic("error", _tail(text))]
        if pending:
            p, want_gone, before = pending
            pending = None
            now = {loose(d) for d in diags}
            # New errors elsewhere are progress (a compile fix lets the linker run); new errors in the
            # files the patch touched, or the same error again, mean the patch did not work.
            touched = {loose(d) for d in diags if loose(d) not in before and d.file
                       and fixes.in_tree(src, d.file) in set(p.files)}
            if not ok and (want_gone in now or touched):
                patches.revert_last(src)
                p.kept = False
                log(f"      patch {p.number:04d} ({p.source}) did not clear the error: reverted")
                ok, text = build.run(job.steps(tests=True), work, env, logs / f"round-{rounds:02d}b.log")
                diags = [] if ok else errors.parse(text) or [errors.Diagnostic("error", _tail(text))]
        if ok:
            log(f"[3/5] build OK after {rounds} round(s)")
            break
        log(f"      round {rounds}: {len(diags)} error(s); first: {diags[0].raw or diags[0].message}"[:200])

        planned = fixes.plan(diags, src, flags, tried)
        safe = [f for f in planned if not f.verify]
        for f in safe or planned[:1]:  # a fix that needs proof goes alone, so its rebuild judges only it
            tried.add(f.key())
            n = len(applied) + 1
            applied.append(_apply(f, n, src, out, job, work))
            log(f"      fix {n:04d} [{f.rule}] {f.reason}"[:200])
            if f.verify:
                pending = (applied[-1], loose(f.diag), {loose(d) for d in diags})
        if planned:
            continue
        if use_llm and llm.configured():
            p = _ask_model(diags, src, out, len(applied) + 1, text, tried, log)
            if p:
                applied.append(p)
                pending = (p, p._diag, {loose(d) for d in diags})
                continue
        blocked = [{"kind": d.kind, "error": d.raw or d.message, "hint": fixes.hint(d)}
                   for d in diags[:8]]
        log("      no rule or model fix left for: " + (diags[0].raw or diags[0].message)[:160])
        break

    tests_passed = tests_total = 0
    uname = ""
    crashes: list[dict] = []
    not_runnable: list[dict] = []
    hangs: list[dict] = []
    cases = (0, 0)
    if ok and target and job.test_cmd():
        uname = target.uname()
        log(f"[4/5] tests on target {target.host}:{target.port} ({uname or 'uname failed'})")
        tests_passed, tests_total, crashes, not_runnable, hangs, cases = _run_tests(job, target, src, bdir, work, env, logs)
        log(f"      {tests_passed}/{tests_total} tests passed")
        # A crash the backtrace explains mechanically gets a patch; it stays only if the re-run is better.
        crash_fixes = []
        for c in crashes:
            if (r := crash.printf_null(c["backtrace"], src, fixes.in_tree)) and r[0] not in {f[0] for f in crash_fixes}:
                crash_fixes.append(r)
        deep = next((fn for c in crashes if (fn := crash.deep_recursion(c["backtrace"]))), None)
        stack_fix = None
        if deep and STACK_FLAG not in job.flags.ldflags:
            stack_fix = fixes.Fix(
                "main-stack", f"Crash on QNX: {deep}() calls itself until the stack runs out (the backtrace is "
                f"{deep} <- {deep} <- ...). A QNX main thread gets about 464 KiB of stack unless the program is "
                "linked with qcc -N; a Linux one usually has 8 MiB. Every program is now linked with "
                f"{STACK_FLAG}, which writes an 8 MiB stack size into its QNX ELF note.",
                errors.Diagnostic("crash", f"Memory fault (SIGSEGV) in {deep}, deep recursion"),
                ldflags=[STACK_FLAG])
        if crash_fixes or stack_fix:
            before = (tests_passed, tests_total, crashes, not_runnable, hangs, cases)
            first = len(applied)
            for rel, reason, text in crash_fixes:
                patches.write_source(src / rel, text)
                applied.append(patches.commit_source(src, out, len(applied) + 1, "printf-null", "rule", reason,
                                                     "Memory fault (SIGSEGV) in strlen <- printf on QNX", [rel]))
                log(f"      fix {len(applied):04d} [printf-null] {reason}"[:200])
            if stack_fix:
                applied.append(_apply(stack_fix, len(applied) + 1, src, out, job, work))
                _fresh_toolchain(job, bdir)
                log(f"      fix {len(applied):04d} [main-stack] {stack_fix.reason}"[:200])
            rebuilt, _ = build.run(job.steps(tests=True), work, env, logs / "rebuild-after-crash-fix.log")
            if rebuilt:
                tests_passed, tests_total, crashes, not_runnable, hangs, cases = _run_tests(job, target, src, bdir, work, env, logs)
                log(f"      after crash fixes: {tests_passed}/{tests_total} tests passed")
            if not rebuilt or tests_passed <= before[0]:
                for p in applied[first:]:
                    if p.rule == "main-stack":  # a flag, not a commit in the source tree
                        job.flags.ldflags.remove(STACK_FLAG)
                        _fresh_toolchain(job, bdir)
                    else:
                        patches.revert_last(src)
                    p.kept = False
                tests_passed, tests_total, crashes, not_runnable, hangs, cases = before
                log("      crash fixes did not help: reverted")
    elif ok:
        log("[4/5] tests skipped: " + (note or ("no --target given" if not target
                                                 else "no test runner for " + system)))

    kept = [p for p in applied if p.kept]
    advice = None if ok else advisor.advise(blocked, src)
    patches.export_series(src, base, out)
    report = {
        "library": name, "url": url, "version": tag or upstream_commit[:12], "commit": upstream_commit,
        "upstream_patches": [Path(u).name for u in upstream_patches], "build_system": system,
        "arch": arch or "host", "sdp": "QNX SDP 8.0" if arch else "none (host self-test)",
        "host": f"{platform.system()} {platform.release()}", "target": uname,
        "build_result": "built" if ok else advisor.NEEDS if advice else "failed", "rounds": rounds,
        "tests_passed": tests_passed, "tests_total": tests_total,
        "cases_passed": cases[0], "cases_total": cases[1], "tests_ran": bool(ok and target and uname),
        "patches_kept": len(kept), "patches_by_rule": sum(p.source == "rule" for p in kept),
        "patches_by_model": sum(p.source == "model" for p in kept),
        "patches": [p.to_dict() for p in applied], "blocked_on": blocked, "linux_interfaces": advice,
        "minutes": round((time.time() - t0) / 60, 1), "note": note,
        "model_usage": {**llm.USAGE, "seconds": round(llm.USAGE["seconds"], 1)} if use_llm and llm.configured() else None,
        "tests_not_runnable": not_runnable,
        "crashes": [{"binary": Path(c["binary"]).name, "backtrace": c["backtrace"]} for c in crashes],
        "hangs": hangs,
        "finished": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (out / job.toolchain_path().name).write_text(job.toolchain_text(), encoding="utf-8")
    if (work / "qnx-compat").is_dir():  # headers the toolchain -includes, kept with the port
        shutil.copytree(work / "qnx-compat", out / "qnx-compat", dirs_exist_ok=True)
    (out / "REPORT.md").write_text(render(report, job), encoding="utf-8")
    log(f"[5/5] report: {out / 'REPORT.md'}")
    return report


def _run_tests(job: build.Job, target: Target, src: Path, bdir: Path, work: Path, env: dict,
               logs: Path) -> tuple[int, int, list[dict], list[dict], list[dict], tuple[int, int]]:
    """Copy the trees to the target, run the library's tests there, and collect any core dumps."""
    if job.pretest_cmd():  # automake builds its test programs only in `make check`: build them first
        build.run([job.pretest_cmd()], work, env, logs / "tests-build.log")
    trees = [src, bdir, *(p for p in (work / "stubs", work / "deps") if p.exists())]
    same = target.sync(trees)
    (work / SAME_PATH_MARK).unlink(missing_ok=True)
    if same:
        (work / SAME_PATH_MARK).write_text("")
    crash.clear_cores(target)
    not_runnable, hangs = [], []
    if job.system in ("cmake", "meson"):
        r = (ctest_on_target(target, bdir, work, job.emulator, same, logs / "tests.log", target.test_timeout)
             if job.system == "cmake" else meson_on_target(target, bdir, work, same, logs / "tests.log", target.test_timeout))
        passed, total, not_runnable, hangs = r["passed"], r["total"], r["not_runnable"], r["hangs"]
        cases = (r.get("cases_passed", passed), r.get("cases_total", total))
    else:
        _, ttext = build.run([job.test_cmd()], work, env, logs / "tests.log")
        if job.system == "autotools":  # each test's own log has the QNX output
            ttext += "".join(f"\n--- {p.relative_to(bdir)}\n" + p.read_text(errors="replace")[-3000:]
                             for p in sorted(bdir.rglob("*.log")) if p.name not in ("config.log", "test-suite.log"))
            (logs / "tests.log").write_text(ttext, encoding="utf-8")
        passed, total = parse_results(job.system, ttext)
        cases = (passed, total)
    crashes = crash.collect(target, bdir, env, job.arch.triplet, work / "cores") if job.arch else []
    target.remove(trees)
    if crashes:
        (logs / "crashes.log").write_text("".join(
            f"=== {c['binary']}\n{c['backtrace'] or '(no backtrace: binary not found on the host)'}\n\n"
            for c in crashes), encoding="utf-8")
    if hangs:  # tests killed at their limit, with the QNX snapshot taken just before (qnx_porter/hang.py)
        (logs / "hangs.log").write_text("".join(
            f"=== {h['name']}\npidin:\n{h['pidin']}\nkernel trace, per thread:\n{h['trace']}\n\n"
            for h in hangs), encoding="utf-8")
    return passed, total, crashes, not_runnable, hangs, cases


def _fresh_toolchain(job: build.Job, bdir: Path) -> None:
    """Write the toolchain file; if a flag changed, wipe CMake's cache, which reads CMAKE_*_INIT only when fresh."""
    tc = job.toolchain_path()
    if tc.exists() and tc.read_text(encoding="utf-8") != job.toolchain_text():
        (bdir / "CMakeCache.txt").unlink(missing_ok=True)
        shutil.rmtree(bdir / "CMakeFiles", ignore_errors=True)
    tc.write_text(job.toolchain_text(), encoding="utf-8")


def _install_prefix(build_dir: Path) -> str:
    """CMAKE_INSTALL_PREFIX of a configured CMake build (where DESTDIR puts its files, below DESTDIR)."""
    cache = (build_dir / "CMakeCache.txt").read_text(errors="replace")
    m = re.search(r"^CMAKE_INSTALL_PREFIX:\w+=(.*)$", cache, re.M)
    return m[1].strip() if m else "/usr/local"


def _tail(text: str) -> str:
    return "\n".join(text.strip().splitlines()[-15:])


def _apply(f: fixes.Fix, n: int, src: Path, out: Path, job: build.Job, work: Path) -> patches.Patch:
    error = f.diag.raw or f.diag.message
    if f.edits:
        for rel, text in f.edits.items():
            patches.write_source(src / rel, text)
        return patches.commit_source(src, out, n, f.rule, "rule", f.reason, error, list(f.edits))
    before = job.toolchain_text()
    extra = ""
    for name, text in f.compat.items():
        d = work / "qnx-compat"
        d.mkdir(exist_ok=True)
        target_path = d / name
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(text, encoding="utf-8")
        inc = f"-I{d}"
        if inc not in job.flags.cflags:
            job.flags.cflags.append(inc)
        job.flags.cflags += ["-include", str(target_path)]
        extra += "".join(["--- /dev/null\n", f"+++ b/qnx-compat/{name}\n",
                          f"@@ -0,0 +1,{len(text.splitlines())} @@\n",
                          *[f"+{ln}\n" for ln in text.splitlines()]])
    job.flags.cflags += f.cflags
    for k, v in f.settings.items():
        setattr(job.flags, k, v)
    if f.late:
        job.flags.late += f.late
        if job.arch:  # cross builds: wrappers put these flags after the project's own
            qnx.write_wrappers(job.env, job.flags, work / "wrap", job.arch)
        else:  # host self-test: the host compiler takes them through CFLAGS
            job.flags.cflags += f.late
    job.flags.ldflags += f.ldflags
    job.flags.libs += f.libs
    for lib in f.stubs:
        stub = work / "stubs"
        stub.mkdir(exist_ok=True)
        (stub / f"lib{lib}.a").write_bytes(b"!<arch>\n")  # an empty ar archive
        job.flags.stub_dir = str(stub)
    return patches.record_flags(out, n, f.rule, f.reason, error, job.toolchain_path().name, before,
                                job.toolchain_text(), extra)


def _ask_model(diags, src: Path, out: Path, n: int, log_text: str, tried: set, log):
    for d in diags:
        rel = fixes.in_tree(src, d.file) if d.file else None
        attempt = sum(1 for k in tried if k[:2] == ("model", loose(d)))
        if d.kind not in LLM_KINDS or not rel or attempt >= MODEL_TRIES:
            continue
        tried.add(("model", loose(d), attempt))
        log(f"      asking the model about: {d.raw or d.message}"[:200])
        try:
            reply = llm.ask(llm.context(src, d, rel, fixes.hint(d), log_text))
        except Exception as e:  # network, quota, bad JSON: report it and fall through to "blocked"
            log(f"      model call failed: {e}")
            return None
        if not reply["diff"].strip():
            log(f"      model declined: {reply['reason']}")
            continue
        ok, why = patches.apply_diff(src, reply["diff"])
        if not ok:
            log(f"      model diff did not apply: {why[:160]}")
            continue
        files = patches.changed_files(reply["diff"])
        p = patches.commit_source(src, out, n, "model-fix", "model", reply["reason"], d.raw or d.message, files)
        p._diag = loose(d)
        log(f"      fix {n:04d} [model] {reply['reason']}"[:200])
        return p
    return None


def render(r: dict, job: build.Job) -> str:
    rows = "\n".join(f"| [{p['number']:04d}]({p['path']}) | {p['rule']} | {p['source']} | "
                     f"{'kept' if p['kept'] else 'reverted'} | {', '.join(p['files'])} | {p['reason']} |"
                     for p in r["patches"]) or "| - | - | - | - | - | no changes needed |"
    blocked = "\n".join(f"- `{b['error'][:200]}`" + (f"  \n  QNX note: {b['hint']}" if b["hint"] else "")
                        for b in r["blocked_on"]) or "- nothing"
    crashes = "".join(f"\n## Crash on QNX: {c['binary']}\nBacktrace from the core dump (SDP gdb):\n```\n"
                      f"{c['backtrace'] or 'no backtrace'}\n```\n" for c in r.get("crashes", []))
    hangs = r.get("hangs") or []
    crashes += "".join(f"\n## Hang on QNX: {h['name']}\nKilled at its time limit. Just before, on the target "
                       f"(`pidin`: state, blocked on, last kernel call):\n```\n{h['pidin']}\n```\n"
                       f"Kernel trace (`tracelogger`, read with `traceprinter`), per thread:\n```\n{h['trace']}\n```\n"
                       for h in hangs[:3])
    if len(hangs) > 3:
        crashes += f"\n{len(hangs) - 3} more tests hung the same way: `logs/hangs.log`.\n"
    tests =(f"{r['tests_passed']}/{r['tests_total']} passed on `{r['target']}`" if r["tests_ran"]
             else "not run")
    where = f"on QNX 8.0 ({r['arch']})" if r["arch"] != "host" else "(self-test with the host compiler, not QNX)"
    return f"""# {r['library']} {r['version']} {where}

| | |
|---|---|
| Upstream | {r['url']} at `{r['version']}` (`{r['commit'][:12]}`){'; upstream patches applied first: ' + ', '.join(f'`{u}`' for u in r.get('upstream_patches') or []) if r.get('upstream_patches') else ''} |
| Build system | {r['build_system']} |
| Toolchain | {r['sdp']}, `{job.toolchain_path().name}` in this folder |
| Build | **{r['build_result']}** after {r['rounds']} round(s) |
| Library's own tests | {tests} |
| Patches kept | {r['patches_kept']} ({r['patches_by_rule']} by rule, {r['patches_by_model']} by model) |
| Time | {r['minutes']} min |

## Every change, with its reason
| # | Rule | From | Status | Files | Reason |
|---|---|---|---|---|---|
{rows}

{('Note: ' + r['note']) if r.get('note') else ''}

All kept source changes in one file: `qnx.patch` (apply to the upstream tag with `git apply qnx.patch`).
Build logs for every round: `logs/`.

## Still failing
{blocked if r['build_result'] != 'built' else '- nothing'}
{crashes}""" + ("\n" + advisor.render(r['linux_interfaces']) if r.get('linux_interfaces') else "")
