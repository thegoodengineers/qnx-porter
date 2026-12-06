import io
import json
from pathlib import Path

from qnx_porter import mcp
from qnx_porter.explain import explain

ROOT = Path(__file__).resolve().parents[1]


def test_explain_names_the_rule_and_its_documentation():
    [a] = explain("x509_crt.c:2846:(.text+0x7d1): undefined reference to `__inet_pton'\n")
    assert a["rule"] == "link-libsocket" and a["change"] == {"libs": ["-lsocket"]}
    assert "docs/LINUX_ISMS.md row 14" in a["doc"]


def test_explain_points_linux_only_interfaces_at_the_qnx_equivalent():
    [a] = explain("foo.c:12:5: error: implicit declaration of function 'epoll_create1'\n")
    assert a["rule"] == "" and "ionotify()" in a["reason"] and a["doc"].startswith("https://www.qnx.com/")


def test_mcp_session_over_stdio():
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "qnx_explain_error", "arguments": {"text": "ld: cannot find -lrt\n"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "qnx_replay_port", "arguments": {"folder": str(ROOT / "ports" / "mbedtls")}}},
            {"jsonrpc": "2.0", "id": 5, "method": "nope"}]
    out = io.StringIO()
    mcp.serve(io.StringIO("".join(json.dumps(m) + "\n" for m in msgs)), out)
    r = [json.loads(ln) for ln in out.getvalue().splitlines()]
    assert [x["id"] for x in r] == [1, 2, 3, 4, 5]  # the notification gets no answer
    assert r[0]["result"]["serverInfo"]["name"] == "qnx-porter"
    assert {t["name"] for t in r[1]["result"]["tools"]} >= {"qnx_explain_error", "qnx_advise_source", "qnx_port_library"}
    assert "stub-lib" in r[2]["result"]["content"][0]["text"] and not r[2]["result"]["isError"]
    assert "[link-libsocket]" in r[3]["result"]["content"][0]["text"]
    assert r[4]["error"]["code"] == -32601
