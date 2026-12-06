"""Replay a recorded QNX port from its committed files, with no QNX SDP or target needed.

`qnx-porter replay ports/mbedtls` reads the port folder that a real run wrote (report.json, the round logs, the
test log, the patches) and retells that run step by step: what failed to build, which rule fixed it and why,
what the tests did on the QNX target, and what crash or hang diagnosis found. Nothing is rebuilt or re-run; every
line comes from those files, so a reviewer without a QNX licence can follow exactly what happened.
"""
import json
import re
from pathlib import Path

from . import errors

FAIL = re.compile(r"^FAIL\s+(\S+)", re.M)
AFTER_TESTS = {"printf-null", "main-stack"}  # rules that answer a crash on the target, applied after the tests


def _fix(p: dict, log) -> None:
    state = "kept" if p["kept"] else "reverted"
    log(f"      fix {p['number']:04d} [{p['rule']}] ({p['source']}, {state}) {p['reason']}"[:240])
    log(f"           answers: {p['error']}"[:240])


def replay(folder: Path, log=print) -> int:
    rep = folder / "report.json"
    if not rep.exists():
        log(f"{folder}: no report.json (expected a port folder such as ports/mbedtls)")
        return 1
    r = json.loads(rep.read_text(encoding="utf-8"))
    logs = folder / "logs"
    where = f"QNX 8.0 ({r['arch']})" if r["arch"] != "host" else "the host compiler (self-test)"
    log(f"replay of a recorded run: {r['library']} {r['version']} on {where}, finished {r.get('finished', '?')}")
    log(f"[1/5] fetch {r['url']} @ {r['version']} ({r['commit'][:12]})"
        + (f"; upstream patches applied first: {', '.join(r['upstream_patches'])}" if r.get("upstream_patches") else ""))
    log(f"[2/5] build system: {r['build_system']}; {r['sdp']}")
    by_rule = {p["number"]: p for p in r["patches"]}
    for i in range(1, int(r["rounds"]) + 1):
        f = logs / f"round-{i:02d}.log"
        if not f.exists():
            continue
        # the first error only: a count re-derived today could differ from what the run itself printed
        diags = errors.parse(f.read_text(encoding="utf-8", errors="replace"))
        if diags:
            log(f"      round {i} failed; first error: {diags[0].raw or diags[0].message}"[:200])
    for n in sorted(by_rule):
        if by_rule[n]["rule"] not in AFTER_TESTS:
            _fix(by_rule[n], log)
    if r["build_result"] == "built":
        log(f"[3/5] build OK after {r['rounds']} round(s)")
    else:
        log(f"[3/5] build result: {r['build_result']} after {r['rounds']} round(s)")
        for b in r.get("blocked_on") or []:
            log(f"      stopped on: {b['error']}"[:240])
        advice = r.get("linux_interfaces")
        if advice:
            log(f"      porting advisor: stopped on {advice['stopped_on']}; Linux-only interfaces used: "
                + ", ".join(f"{i['interface']} ({i['files']} files)" for i in advice["interfaces"]))
    if r.get("tests_ran"):
        cases = ""
        if r.get("cases_total") not in (None, r["tests_total"]):
            cases = f" ({r['cases_passed']}/{r['cases_total']} individual test cases)"
        log(f"[4/5] tests on {r['target']}: {r['tests_passed']}/{r['tests_total']} passed{cases}")
        t = logs / "tests.log"
        failed = FAIL.findall(t.read_text(encoding="utf-8", errors="replace")) if t.exists() else []
        if failed:
            log(f"      failed: {', '.join(failed[:10])}" + (f" and {len(failed) - 10} more" if len(failed) > 10 else ""))
        for n in sorted(by_rule):
            if by_rule[n]["rule"] in AFTER_TESTS:
                _fix(by_rule[n], log)
        for c in r.get("crashes") or []:
            frame = (c.get("backtrace") or "").strip().splitlines()[:2]
            log(f"      crash on QNX: {c['binary']}: {' / '.join(frame)}"[:240])
        hangs = r.get("hangs") or []
        if hangs:
            log(f"      {len(hangs)} test(s) hung; pidin and a kernel trace were taken before each was killed "
                f"(first: {hangs[0]['name']}); see REPORT.md and logs/hangs.log")
    else:
        log("[4/5] tests: not run on a QNX target" + (f" ({r['note']})" if r.get("note") else ""))
    log(f"[5/5] report: {folder / 'REPORT.md'}")
    return 0
