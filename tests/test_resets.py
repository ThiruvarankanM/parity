import sqlite3
import subprocess

import pytest

from parity import config, resets


def test_presets_build_commands():
    assert resets.command({"kind": "redis", "url": "redis://h:6379/2"}, "") == (
        "redis-cli -u redis://h:6379/2 FLUSHDB >/dev/null")
    my = resets.command({"kind": "mysql", "url": "mysql://u:p w@db:3307/app", "sql": "r.sql"}, "")
    assert my == "MYSQL_PWD='p w' mysql -h db -P 3307 -u u app < r.sql"
    ms = resets.command({"kind": "mssql", "url": "mssql://sa:p w@db:1433/app", "sql": "r.sql"}, "")
    assert ms == "SQLCMDPASSWORD='p w' sqlcmd -S db,1433 -U sa -d app -i r.sql -b"
    mongo = resets.command({"kind": "mongodb", "url": "mongodb://h/app", "dump": "seed"}, "")
    assert "db.dropDatabase()" in mongo and "mongorestore" in mongo
    es = resets.command({"kind": "elasticsearch", "url": "http://h:9200/", "index": "shop",
                         "bulk": "seed.ndjson"}, "")
    assert es == ("curl -fsS -o /dev/null -X DELETE 'http://h:9200/shop?ignore_unavailable=true'"
                  " && curl -fsS -o /dev/null -H 'Content-Type: application/x-ndjson' "
                  "--data-binary @seed.ndjson 'http://h:9200/_bulk?refresh=true'")
    both = resets.command([{"kind": "http", "url": "http://x/reset"},
                           {"kind": "docker", "container": "api"}], "http://x")
    assert both.startswith("curl -fsS -o /dev/null -X POST http://x/reset && docker restart api")


def test_unknown_kind():
    with pytest.raises(ValueError, match="unknown reset kind"):
        resets.command({"kind": "oracle"}, "")


def test_sqlite_restores_snapshot(tmp_path):
    db, snap = tmp_path / "app.db", tmp_path / "seed.db"
    sqlite3.connect(snap).executescript("CREATE TABLE t (x); INSERT INTO t VALUES (1);").close()
    subprocess.run(f"cp {snap} {db}", shell=True, check=True)
    c = sqlite3.connect(db)
    c.execute("INSERT INTO t VALUES (2)")
    c.commit()
    c.close()
    cmd = resets.command({"kind": "sqlite", "file": "app.db", "snapshot": "seed.db"}, "")
    subprocess.run(cmd, shell=True, check=True, cwd=tmp_path)
    assert sqlite3.connect(db).execute("SELECT count(*) FROM t").fetchone() == (1,)


def test_config_uses_reset(tmp_path):
    (tmp_path / "parity.yaml").write_text(
        """
target: demo
store: x
old: {url: u, src: o, reset: {kind: http, url: "http://o/reset"}}
new: {url: u, src: n, reset_cmd: ./r.sh}
"""
    )
    cfg = config.load(tmp_path / "parity.yaml")
    assert cfg.old_reset_cmd == "curl -fsS -o /dev/null -X POST http://o/reset"
    assert cfg.new_reset_cmd == "./r.sh"


def test_wait_fails_when_service_never_returns():
    r = subprocess.run(resets.wait("http://127.0.0.1:9", seconds=1), shell=True)
    assert r.returncode != 0


def test_failed_step_stops_the_chain():
    cmd = resets.command([{"kind": "cmd", "run": "false"}, {"kind": "cmd", "run": "true"}], "")
    docker = resets.command({"kind": "docker", "container": "none"}, "http://127.0.0.1:9")
    assert subprocess.run(cmd, shell=True).returncode != 0
    assert docker.endswith("; }")
