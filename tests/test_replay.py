from pathlib import Path

from qnx_porter.replay import replay

ROOT = Path(__file__).resolve().parents[1]


def test_replay_retells_a_committed_port_without_the_sdp():
    lines = []
    assert replay(ROOT / "ports" / "mbedtls", log=lines.append) == 0
    text = "\n".join(lines)
    assert "[link-libsocket]" in text and "[3/5] build OK" in text
    r = __import__("json").loads((ROOT / "ports" / "mbedtls" / "report.json").read_text())
    assert f"{r['tests_passed']}/{r['tests_total']} passed" in text


def test_replay_of_a_missing_folder_fails(tmp_path):
    assert replay(tmp_path, log=lambda *_: None) == 1
