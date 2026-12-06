"""A port's findings as SARIF 2.1.0, for GitHub code scanning and editors that read SARIF (VS Code's SARIF viewer).

`qnx-porter sarif ports/can-utils > qnx.sarif` writes one result per finding in the port's report.json:
  * each QNX rule qnx-porter applied (level "note"), at the line of the error it answered;
  * each error the build stopped on (level "error");
  * each Linux-only kernel interface the porting advisor found (level "warning"), with QNX's equivalent.
Locations are relative to the library's source tree, so they resolve in a checkout of the upstream project.
"""
import json
import re
from pathlib import Path

from . import __version__

LOC = re.compile(r"(?:^|/)work/src/(?P<path>[^:\s]+?):(?P<line>\d+)(?::(?P<col>\d+))?")
FIRST = re.compile(r"^(?P<path>[^:\s]+):(?P<line>\d+)$")


def _location(text: str) -> list[dict]:
    m = LOC.search(text or "")
    if not m:
        return []
    path = re.sub(r"(^|/)\./", r"\1", m["path"])
    region = {"startLine": int(m["line"])}
    if m["col"]:
        region["startColumn"] = int(m["col"])
    return [{"physicalLocation": {"artifactLocation": {"uri": path}, "region": region}}]


def sarif(folder: Path) -> dict:
    r = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    rules, results = {}, []

    def rule(rid: str, text: str, help_uri: str = "") -> None:
        if rid not in rules:
            rules[rid] = {"id": rid, "shortDescription": {"text": text[:200]}}
            if help_uri:
                rules[rid]["helpUri"] = help_uri

    for p in r.get("patches") or []:
        rid = f"qnx/{p['rule']}"
        rule(rid, f"qnx-porter rule {p['rule']}")
        state = "applied and kept" if p["kept"] else "tried and reverted"
        results.append({"ruleId": rid, "level": "note", "locations": _location(p["error"]),
                        "message": {"text": f"QNX 8.0: {p['reason']} ({state}; {p['path']})"}})
    for b in r.get("blocked_on") or []:
        rid = f"qnx/stopped/{b['kind']}"
        rule(rid, f"the QNX 8.0 build stopped on a {b['kind'].replace('_', ' ')}")
        results.append({"ruleId": rid, "level": "error", "locations": _location(b["error"]),
                         "message": {"text": b["error"].split(": ", 1)[-1] + (f" QNX: {b['hint']}" if b.get("hint") else "")}})
    advice = r.get("linux_interfaces") or {}
    for i in advice.get("interfaces") or []:
        rid = "qnx/linux-only/" + re.sub(r"[^a-z0-9]+", "-", i["interface"].split(" (")[0].lower()).strip("-")
        rule(rid, f"Linux-only interface: {i['interface']}", i["docs"])
        m = FIRST.match(i.get("first", ""))
        loc = ([{"physicalLocation": {"artifactLocation": {"uri": m["path"]}, "region": {"startLine": int(m["line"])}}}]
               if m else [])
        results.append({"ruleId": rid, "level": "warning", "locations": loc,
                         "message": {"text": f"{i['interface']} is Linux-only ({i['files']} files use it). "
                                             f"On QNX 8.0 use {i['qnx']}. {i['docs']}"}})
    return {"$schema": "https://json.schemastore.org/sarif-2.1.0.json", "version": "2.1.0",
            "runs": [{"tool": {"driver": {"name": "qnx-porter", "version": __version__,
                                          "informationUri": "https://github.com/thegoodengineers/qnx-porter",
                                          "rules": list(rules.values())}},
                      "properties": {"library": r["library"], "version": r["version"], "arch": r["arch"],
                                     "build_result": r["build_result"]},
                      "results": results}]}
