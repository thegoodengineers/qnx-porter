"""Explain a QNX build error: which of qnx-porter's QNX 8.0 rules answers it, why, and where that is documented.

`qnx-porter explain "ld: cannot find -lrt"` (or a whole build log on stdin) parses the errors the same way a port
does and runs the same rules, without building anything: no QNX SDP, no source tree needed. A rule that has to
edit a source file needs that file, so without it the answer is the rule's QNX hint instead. Each answer names
the row of docs/LINUX_ISMS.md that documents the rule, with the QNX 8.0 documentation it cites.
"""
import re
import tempfile
from pathlib import Path

from . import advisor, errors, fixes
from .qnx import Flags

ISMS = Path(__file__).resolve().parents[1] / "docs" / "LINUX_ISMS.md"
# words in an error that point at one of the porting advisor's Linux-only interfaces (advisor.LINUX_ONLY order)
ADVISOR_WORDS = [("linux/can", "af_can", "pf_can", "sockaddr_can"), ("gpio",), ("netlink",), ("i2c",), ("spidev",),
                 ("epoll",), ("signalfd",), ("eventfd",), ("timerfd",)]


def _advice(text: str) -> tuple[str, str] | None:
    """The porting advisor's QNX equivalent for a Linux-only interface the error names, and its QNX docs page."""
    low = text.lower()
    for words, (iface, _, qnx_eq, doc) in zip(ADVISOR_WORDS, advisor.LINUX_ONLY):
        if any(w in low for w in words):
            return f"{iface} is Linux-only; on QNX 8.0 use {qnx_eq}", doc
    return None


def _doc_row(rule: str) -> str:
    """The docs/LINUX_ISMS.md row that names this rule, as 'row N: <Linux-ism> (<QNX source>)'."""
    if not ISMS.exists():
        return ""
    for ln in ISMS.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) >= 5 and re.fullmatch(r"\d+[a-z]?", cells[0]) and f"`{rule}`" in ln:
            return f"docs/LINUX_ISMS.md row {cells[0]}: {cells[1]} (QNX source: {cells[3]})"
    return ""


def explain(text: str) -> list[dict]:
    """One answer per distinct error in `text`: kind, the error, and the rule (or hint) qnx-porter applies."""
    out, seen = [], set()
    with tempfile.TemporaryDirectory() as tmp:
        for d in errors.parse(text):
            if d.key() in seen:
                continue
            seen.add(d.key())
            f = fixes._rule(d, Path(tmp), Flags())
            ans = {"error": d.raw or d.message, "kind": d.kind}
            if f:
                ans.update(rule=f.rule, reason=f.reason, doc=_doc_row(f.rule),
                           change={k: v for k, v in (("cflags", f.cflags), ("ldflags", f.ldflags), ("libs", f.libs),
                                                     ("stubs", f.stubs)) if v})
            elif adv := _advice(ans["error"]):
                ans.update(rule="", reason=adv[0], doc=adv[1])
            else:
                h = fixes.hint(d)
                ans.update(rule="", reason=h or "no deterministic rule: qnx-porter would try its language-model step, "
                                                "kept only if a rebuild proves it, or leave it for a person", doc="")
            out.append(ans)
    return out


def render(answers: list[dict]) -> str:
    if not answers:
        return "no compiler, linker or configure error recognised in the input"
    lines = []
    for a in answers:
        lines.append(f"error: {a['error']}"[:300])
        if a["rule"]:
            lines.append(f"  rule {a['rule']}: {a['reason']}")
            if a["change"]:
                lines.append(f"  change: {a['change']}")
        else:
            lines.append(f"  {a['reason']}")
        if a["doc"]:
            lines.append(f"  documented in {a['doc']}")
    return "\n".join(lines)
