"""qnx-porter as a tool server for coding agents (Model Context Protocol, stdio transport).

`qnx-porter mcp` reads JSON-RPC 2.0 messages, one per line, on stdin and answers on stdout. A coding agent that
speaks the protocol can then use qnx-porter's QNX 8.0 knowledge as tools instead of guessing:

  qnx_explain_error   which QNX rule answers a build error, why, and where QNX documents it (no SDP needed)
  qnx_advise_source   the Linux-only kernel interfaces a source tree uses and QNX's equivalent for each
  qnx_list_rules      every QNX porting rule, from docs/LINUX_ISMS.md
  qnx_replay_port     a recorded QNX port retold from its committed files (no SDP needed)
  qnx_doctor          check the QNX SDP 8.0 install and, optionally, a QNX target
  qnx_port_library    port a library for QNX 8.0 and run its own tests on a target (needs the SDP)

Every answer comes from the same code the porting loop uses; nothing is generated here.
Standard library only, like the rest of qnx-porter.
"""
import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

from . import __version__, advisor, qnx
from .explain import ISMS, explain, render

TOOLS = [
    {"name": "qnx_explain_error",
     "description": "Explain a compiler, linker or configure error from a QNX 8.0 build: the qnx-porter rule that "
                    "fixes it, the change it makes, and the QNX documentation behind it. No QNX SDP needed.",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string", "description": "error line(s) or "
                                                                "a whole build log"}}, "required": ["text"]}},
    {"name": "qnx_advise_source",
     "description": "Scan a C/C++ source tree for Linux-only kernel interfaces (SocketCAN, GPIO chardev, netlink, "
                    "I2C, spidev, epoll, signalfd, eventfd, timerfd) and name QNX 8.0's equivalent for each.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "qnx_list_rules",
     "description": "List qnx-porter's QNX 8.0 porting rules: the Linux-ism, what QNX does instead, the QNX source.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "qnx_replay_port",
     "description": "Retell a recorded QNX port (a qnx-porter port folder such as ports/mbedtls): errors, rules, "
                    "patches, tests on the QNX target, crash and hang findings. No QNX SDP needed.",
     "inputSchema": {"type": "object", "properties": {"folder": {"type": "string"}}, "required": ["folder"]}},
    {"name": "qnx_doctor",
     "description": "Check the QNX SDP 8.0 installation (qcc, targets, a test compile) and optionally a QNX target.",
     "inputSchema": {"type": "object", "properties": {"target": {"type": "string",
                                                                  "description": "user@host[:port]"}}}},
    {"name": "qnx_port_library",
     "description": "Port a C/C++ library from its git URL to QNX 8.0 with qcc, applying qnx-porter's rules, and "
                    "run its own tests on a QNX target. Needs the QNX SDP 8.0; can take many minutes.",
     "inputSchema": {"type": "object", "properties": {
         "url": {"type": "string"}, "tag": {"type": "string"}, "target": {"type": "string"},
         "arch": {"type": "string", "enum": sorted(qnx.ARCHES)}, "out": {"type": "string"}}, "required": ["url"]}},
]


def _rules() -> str:
    if not ISMS.exists():  # installed from the wheel: the table lives in the repository
        return "The rule table is docs/LINUX_ISMS.md in https://github.com/thegoodengineers/qnx-porter"
    rows = []
    for ln in ISMS.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) >= 5 and cells[0][:1].isdigit():
            rows.append(f"{cells[0]}. {cells[1]}: {cells[2]} ({cells[4]})")
    return "\n".join(rows)


def _advise(path: str) -> str:
    found = advisor.scan(Path(path))
    if not found:
        return "no Linux-only kernel interface found in the sources"
    return "\n".join(f"{f['interface']}: {f['files']} file(s), first {f['first']}\n  QNX 8.0: {f['qnx']}\n  {f['docs']}"
                     for f in found)


def call(name: str, args: dict) -> str:
    if name == "qnx_explain_error":
        return render(explain(args["text"]))
    if name == "qnx_advise_source":
        return _advise(args["path"])
    if name == "qnx_list_rules":
        return _rules()
    if name in ("qnx_replay_port", "qnx_doctor", "qnx_port_library"):
        buf = io.StringIO()
        with redirect_stdout(buf):  # stdout is the protocol channel: capture what these print
            if name == "qnx_replay_port":
                from .replay import replay
                replay(Path(args["folder"]), log=print)
            elif name == "qnx_doctor":
                from .target import Target
                t = Target.parse(args["target"], "/data/qnx-porter") if args.get("target") else None
                for item in qnx.doctor(target=t):
                    print(" ".join(str(x) for x in item))
            else:
                from . import agent
                from .target import Target
                t = Target.parse(args["target"], "/data/qnx-porter") if args.get("target") else None
                r = agent.port(args["url"], args.get("tag", ""), Path(args.get("out", "ports")),
                               arch=args.get("arch", "x86_64"), target=t, use_llm=False, log=print)
                print(f"build: {r['build_result']}; tests: {r['tests_passed']}/{r['tests_total']}; "
                      f"report: {Path(args.get('out', 'ports')) / r['library'] / 'REPORT.md'}")
        return buf.getvalue()
    raise KeyError(name)


def handle(msg: dict) -> dict | None:
    """One JSON-RPC request in, its response out (None for a notification)."""
    mid, method, params = msg.get("id"), msg.get("method", ""), msg.get("params") or {}
    if mid is None:
        return None  # notifications (notifications/initialized, cancelled) need no answer
    if method == "initialize":
        result = {"protocolVersion": params.get("protocolVersion", "2025-06-18"),
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "qnx-porter", "version": __version__}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        try:
            text, err = call(params.get("name", ""), params.get("arguments") or {}), False
        except KeyError as e:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown tool or argument: {e}"}}
        except Exception as e:  # a tool failure is reported to the agent, not a protocol error
            text, err = f"{type(e).__name__}: {e}", True
        result = {"content": [{"type": "text", "text": text}], "isError": err}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(stdin=sys.stdin, stdout=sys.stdout) -> int:
    for line in stdin:
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            out = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            out = handle(msg)
        if out is not None:
            stdout.write(json.dumps(out) + "\n")
            stdout.flush()
    return 0
