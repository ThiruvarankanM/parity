from shlex import quote
from urllib.parse import urlsplit


def _sqlite(r, url):
    db, snap = quote(r["file"]), quote(r["snapshot"])
    return f"rm -f {db}-wal {db}-shm && cp {snap} {db}"


def _postgres(r, url):
    return f"psql -q -v ON_ERROR_STOP=1 {quote(r['url'])} -f {quote(r['sql'])}"


def _mysql(r, url):
    u = urlsplit(r["url"])
    pw = f"MYSQL_PWD={quote(u.password)} " if u.password else ""
    return (f"{pw}mysql -h {quote(u.hostname or 'localhost')} -P {u.port or 3306} "
            f"-u {quote(u.username or 'root')} {quote(u.path.lstrip('/'))} < {quote(r['sql'])}")


def _mssql(r, url):
    u = urlsplit(r["url"])
    pw = f"SQLCMDPASSWORD={quote(u.password)} " if u.password else ""
    host = f"{u.hostname or 'localhost'},{u.port or 1433}"
    db = u.path.lstrip("/")
    db_flag = f"-d {quote(db)} " if db else ""
    return (f"{pw}sqlcmd -S {quote(host)} -U {quote(u.username or 'sa')} "
            f"{db_flag}-i {quote(r['sql'])} -b")


def _mongodb(r, url):
    cmd = f"mongosh {quote(r['url'])} --quiet --eval 'db.dropDatabase()'"
    if r.get("dump"):
        # mongodump writes dump/<db>/; mongorestore with a db in the url skips that folder silently
        dump, sub = quote(r["dump"]), quote(f"{r['dump']}/{urlsplit(r['url']).path.lstrip('/')}")
        cmd += (f" && mongorestore --uri {quote(r['url'])} --drop --quiet "
                f"\"$([ -d {sub} ] && echo {sub} || echo {dump})\"")
    return cmd


def _redis(r, url):
    return f"redis-cli -u {quote(r['url'])} FLUSHDB >/dev/null"


def _elasticsearch(r, url):
    base = r["url"].rstrip("/")
    index = quote(f"{base}/{r['index']}?ignore_unavailable=true")
    cmd = f"curl -fsS -o /dev/null -X DELETE {index}"
    if r.get("bulk"):
        cmd += (" && curl -fsS -o /dev/null -H 'Content-Type: application/x-ndjson' "
                f"--data-binary @{quote(r['bulk'])} {quote(f'{base}/_bulk?refresh=true')}")
    return cmd


def _docker(r, url):
    return f"docker restart {quote(r['container'])} >/dev/null && {wait(r.get('wait', url))}"


def _compose(r, url):
    svc = quote(r["service"])
    return (f"docker compose rm -sfv {svc} >/dev/null && docker compose up -d {svc} && "
            f"{wait(r.get('wait', url))}")


def _http(r, url):
    return f"curl -fsS -o /dev/null -X {r.get('method', 'POST')} {quote(r['url'])}"


def _cmd(r, url):
    return r["run"]


def wait(url: str, seconds: int = 60) -> str:
    # the last curl fails the reset if the service never came back
    return (f"{{ for i in $(seq {seconds * 5}); do curl -s -o /dev/null {quote(url)} && break; "
            f"sleep 0.2; done; curl -s -o /dev/null {quote(url)}; }}")


KINDS = {"sqlite": _sqlite, "postgres": _postgres, "mysql": _mysql, "mssql": _mssql,
         "mongodb": _mongodb, "redis": _redis, "elasticsearch": _elasticsearch,
         "docker": _docker, "compose": _compose, "http": _http, "cmd": _cmd}


# turns `reset:` (one step or a list) into one shell command, steps run in order
def command(spec, side_url: str) -> str:
    steps = spec if isinstance(spec, list) else [spec]
    out = []
    for step in steps:
        kind = step.get("kind")
        if kind not in KINDS:
            raise ValueError(f"unknown reset kind {kind!r}; use one of {', '.join(KINDS)}")
        out.append(KINDS[kind](step, side_url))
    return " && ".join(out)
