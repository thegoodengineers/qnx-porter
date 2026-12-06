from pathlib import Path

from qnx_porter.sarif import sarif

ROOT = Path(__file__).resolve().parents[1]


def test_sarif_of_a_port_that_needs_a_qnx_equivalent():
    d = sarif(ROOT / "ports" / "can-utils")
    assert d["version"] == "2.1.0"
    run = d["runs"][0]
    levels = {r["level"] for r in run["results"]}
    assert levels == {"note", "error", "warning"}
    ids = {r["id"] for r in run["tool"]["driver"]["rules"]}
    assert all(r["ruleId"] in ids for r in run["results"])
    can = [r for r in run["results"] if r["ruleId"] == "qnx/linux-only/socketcan"]
    assert can and "CAN_DEVCTL" in can[0]["message"]["text"]
    loc = run["results"][0]["locations"][0]["physicalLocation"]
    assert not loc["artifactLocation"]["uri"].startswith("/") and loc["region"]["startLine"] > 0
