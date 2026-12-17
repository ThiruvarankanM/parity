from parity import report
from parity.analyze import summarize


def test_table_and_bar():
    rows = [
        (1, "GET /a", "g", "match", []),
        (2, "GET /a", "g", "mismatch", []),
        (3, "GET /b", "g", "flaky", []),
        (4, "GET /a", "g", "accepted", []),
    ]
    out = report.table(summarize(rows))
    assert "GET /a     66.7%  #############.......      1    1     1" in out
    assert "GET /b      n/a" in out
    assert "overall  66.7%  (1 match, 1 accepted, 1 mismatch" in out
    assert report.bar(1.0, 4) == "####"


def test_mismatch_text_truncates():
    row = {"request_id": 7, "method": "GET", "url": "/x",
           "diffs": [{"kind": "value", "path": f"$.a{i}", "old": 1, "new": 2} for i in range(10)]}
    out = report.mismatch_text(row, limit=2)
    assert out.splitlines()[0] == "#7 GET /x"
    assert "... 8 more" in out


def test_markdown_table():
    rows = [
        (1, "GET /a", "g", "match", []),
        (2, "GET /a", "g", "mismatch", []),
        (3, "GET /b", "g", "flaky", []),
        (4, "GET /a", "g", "accepted", []),
    ]
    out = report.markdown_table(summarize(rows))
    assert "| name | parity | match | acc | miss | flaky | err |" in out
    assert "| `GET /a` | 66.7% | 1 | 1 | 1 | 0 | 0 |" in out
    assert "| `GET /b` | n/a | 0 | 0 | 0 | 1 | 0 |" in out
    assert "**overall** 66.7%" in out


def test_json_report():
    import json
    rows = [(1, "GET /a", "g", "match", [])]
    summary = summarize(rows)
    parsed = json.loads(report.json_report(summary))
    assert parsed["parity"] == 1.0
    assert parsed["endpoints"]["GET /a"]["match"] == 1


def test_mismatches_formats(monkeypatch, capsys):
    import json

    from parity import cli

    rows = [{"request_id": 7, "method": "GET", "url": "/example",
             "diffs": [{"kind": "value", "path": "$.a", "old": 1, "new": 2}]}]
    calls = []

    def mismatches(conn, run, endpoints, group, limit):
        calls.append((conn, run, endpoints, group, limit))
        return rows

    monkeypatch.setattr(cli.db, "mismatches", mismatches)
    conn = object()
    argv = ["mismatches", "--run", "4", "--endpoint", "GET /example",
            "--group", "g", "--limit", "2"]
    for options in ([], ["--format", "text"]):
        cli.cmd_mismatches(None, conn, cli.parser().parse_args(argv + options))
        assert capsys.readouterr().out == report.mismatch_text(rows[0]) + "\n"
    cli.cmd_mismatches(None, conn, cli.parser().parse_args(argv + ["--format", "json"]))
    assert json.loads(capsys.readouterr().out) == rows
    assert calls == [(conn, 4, ["GET /example"], "g", 2)] * 3


def test_mismatches_empty_formats(monkeypatch, capsys):
    import json

    from parity import cli

    monkeypatch.setattr(cli.db, "mismatches", lambda *args: [])
    argv = ["mismatches", "--run", "4"]
    cli.cmd_mismatches(None, None, cli.parser().parse_args(argv))
    assert capsys.readouterr().out == "no mismatches\n"
    cli.cmd_mismatches(None, None, cli.parser().parse_args(argv + ["--format", "json"]))
    assert json.loads(capsys.readouterr().out) == []
