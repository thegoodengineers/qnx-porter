from qnx_porter import agent, cli


def test_arg_value_starting_with_a_dash_is_accepted(monkeypatch, tmp_path):
    seen = {}

    def fake_port(url, tag, out, **kw):
        seen.update(kw)
        raise SystemExit(0)

    monkeypatch.setattr(agent, "port", fake_port)
    try:
        cli.main(["port", "https://example.invalid/x.git", "--arg", "-DENABLE_PROGRAMS=OFF",
                  "--arg=-DFOO=1", "--out", str(tmp_path), "--no-model"])
    except SystemExit:
        pass
    assert seen["extra_args"] == ("-DENABLE_PROGRAMS=OFF", "-DFOO=1")
