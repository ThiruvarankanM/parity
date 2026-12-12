import base64
import json
import re
import warnings
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import yaml

DROP = {"host", "content-length", "connection", "keep-alive", "transfer-encoding",
        "accept-encoding", "x-parity-session"}
GOR_SEP = "\n\U0001f435\U0001f648\U0001f649\n"
LOG_LINE = re.compile(r'(\S+) \S+ \S+ \[([^\]]+)\] "(\S+) (\S+)[^"]*" (\d{3})')
SAFE = {"GET", "HEAD", "OPTIONS"}
POSTMAN_MULTIPART_BOUNDARY = "----parity-postman"


def _path(url: str) -> str:
    s = urlsplit(url)
    return (s.path or "/") + (f"?{s.query}" if s.query else "")


def _headers(pairs) -> dict[str, str]:
    out = {}
    for k, v in pairs:
        k = k.lower()
        if k not in DROP and not k.startswith(":"):
            out[k] = f"{out[k]}, {v}" if k in out else v
    return out


def _ex(client, t, method, url, headers=None, body=b"", status=0, resp_headers=None,
        resp_body=b""):
    return {"client": client, "t": t, "method": method.upper(), "url": _path(url),
            "headers": headers or {}, "body": body, "status": status,
            "resp_headers": resp_headers or {}, "resp_body": resp_body}


def sessions(items: list[dict], gap: float) -> list[dict]:
    by_client = defaultdict(list)
    for it in items:
        by_client[it["client"]].append(it)
    out = []
    for client, its in by_client.items():
        its.sort(key=lambda x: x["t"])
        n, seq, last = 0, 0, None
        for it in its:
            if last is not None and it["t"] - last > gap:
                n, seq = n + 1, 0
            it["session"], it["seq"], last = f"{client}-{n}", seq, it["t"]
            seq += 1
            out.append(it)
    return out


def _ts(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def from_har(text: str) -> list[dict]:
    out = []
    for e in json.loads(text)["log"]["entries"]:
        rq, rs = e["request"], e.get("response") or {}
        body = (rq.get("postData") or {}).get("text", "").encode()
        content = rs.get("content") or {}
        rbody = content.get("text", "") or ""
        rbody = base64.b64decode(rbody) if content.get("encoding") == "base64" else rbody.encode()
        out.append(_ex("har", _ts(e["startedDateTime"]), rq["method"], rq["url"],
                       _headers((h["name"], h["value"]) for h in rq.get("headers", [])), body,
                       rs.get("status", 0),
                       _headers((h["name"], h["value"]) for h in rs.get("headers", [])), rbody))
    return out


def _raw_http(raw: bytes):
    head, _, body = raw.partition(b"\r\n\r\n")
    if not _:
        head, _, body = raw.partition(b"\n\n")
    lines = head.decode("latin-1").splitlines()
    pairs = [ln.split(":", 1) for ln in lines[1:] if ":" in ln]
    return lines[0].split(" "), [(k.strip(), v.strip()) for k, v in pairs], body


def from_goreplay(data: bytes) -> list[dict]:
    reqs, resps = {}, {}
    for chunk in data.decode("utf-8", "surrogateescape").split(GOR_SEP):
        if not chunk.strip():
            continue
        meta, _, raw = chunk.lstrip("\n").partition("\n")
        kind, pid, ts = meta.split(" ")[:3]
        first, pairs, body = _raw_http(raw.encode("utf-8", "surrogateescape"))
        if kind == "1":
            reqs[pid] = (int(ts) / 1e9, first, pairs, body)
        elif kind == "2":
            resps[pid] = (int(first[1]), _headers(pairs), body)
    out = []
    for pid, (t, first, pairs, body) in reqs.items():
        h = {k.lower(): v for k, v in pairs}
        status, rh, rb = resps.get(pid, (0, {}, b""))
        out.append(_ex(h.get("x-parity-session", "gor"), t, first[0], first[1], _headers(pairs),
                       body, status, rh, rb))
    return out


def from_access_log(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        m = LOG_LINE.match(line)
        if not m or m[3].upper() not in SAFE:
            continue
        t = datetime.strptime(m[2], "%d/%b/%Y:%H:%M:%S %z").timestamp()
        out.append(_ex(m[1], t, m[3], m[4], status=int(m[5])))
    return out


def _ref(spec, obj):
    while isinstance(obj, dict) and "$ref" in obj:
        node = spec
        for part in obj["$ref"].lstrip("#/").split("/"):
            node = node[part]
        obj = node
    return obj


def sample(spec, schema, depth=0):
    s = _ref(spec, schema or {})
    if "example" in s:
        return s["example"]
    if "default" in s:
        return s["default"]
    if s.get("enum"):
        return s["enum"][0]
    for key in ("allOf", "oneOf", "anyOf"):
        if s.get(key):
            parts = [sample(spec, p, depth) for p in s[key]]
            if key == "allOf" and all(isinstance(p, dict) for p in parts):
                return {k: v for p in parts for k, v in p.items()}
            return parts[0]
    kind = s.get("type", "object" if "properties" in s else "string")
    if kind == "object":
        if depth > 4:
            return {}
        return {k: sample(spec, v, depth + 1) for k, v in (s.get("properties") or {}).items()}
    if kind == "array":
        return [sample(spec, s.get("items"), depth + 1)] if depth <= 4 else []
    if kind in ("integer", "number"):
        return s.get("minimum", 1)
    if kind == "boolean":
        return True
    fmt = s.get("format", "")
    return {"email": "user@example.com", "date": "2024-01-01", "uuid":
            "00000000-0000-0000-0000-000000000001", "date-time": "2024-01-01T00:00:00Z"}.get(
        fmt, "string")


ORDER = {"post": 0, "put": 1, "patch": 2, "get": 3, "head": 4, "delete": 5}


def from_openapi(text: str) -> list[dict]:
    spec = yaml.safe_load(text)
    ops = []
    for path, item in (spec.get("paths") or {}).items():
        shared = item.get("parameters", [])
        for method, op in item.items():
            if method not in ORDER:
                continue
            params = [_ref(spec, p) for p in shared + op.get("parameters", [])]
            url, query, value = path, [], None
            for p in params:
                val = p.get("example", sample(spec, p.get("schema") or p))
                if p["in"] == "path":
                    url = url.replace("{" + p["name"] + "}", str(val))
                elif p["in"] == "query" and p.get("required"):
                    query.append(f"{p['name']}={val}")
                elif p["in"] == "body":
                    value = val
            content = (_ref(spec, op.get("requestBody")) or {}).get("content") or {}
            if "application/json" in content:
                media = content["application/json"]
                value = media.get("example", sample(spec, media.get("schema")))
            headers, body = {}, b""
            if value is not None:
                headers, body = {"content-type": "application/json"}, json.dumps(value).encode()
            ops.append((ORDER[method], url, method, query, headers, body))
    ops.sort(key=lambda o: (o[0], o[1]))
    return [_ex("openapi", i, m, u + ("?" + "&".join(q) if q else ""), h, b)
            for i, (_, u, m, q, h, b) in enumerate(ops)]


def _postman_env(text: str | None) -> dict[str, str]:
    data = json.loads(text) if text else {}
    if isinstance(data.get("values"), list):
        return {v["key"]: str(v.get("value", "")) for v in data["values"]
                if v.get("enabled", True) and "key" in v}
    return {str(k): str(v) for k, v in data.items()}


def _postman_formdata(parts: list[dict], sub) -> tuple[bytes, str]:
    fields = []
    for part in parts:
        if part.get("disabled") or "key" not in part:
            continue
        name = sub(str(part["key"]))
        if part.get("type") == "file":
            warnings.warn(f"Postman formdata file field {name!r} was skipped", stacklevel=2)
            continue
        fields.append((name, sub(str(part.get("value", "")))))

    boundary = POSTMAN_MULTIPART_BOUNDARY
    field_text = "\n".join(value for field in fields for value in field)
    while boundary in field_text:
        boundary += "-"

    chunks = []
    for name, value in fields:
        name = name.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "").replace("\n", "")
        chunks.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n"
        )
    chunks.append(f"--{boundary}--\r\n")
    return "".join(chunks).encode(), boundary


def from_postman(text: str, env: str | None = None) -> list[dict]:
    col = json.loads(text)
    vars_ = {
        v["key"]: str(v.get("value", ""))
        for v in col.get("variable", [])
        if "key" in v
    }
    vars_.update(_postman_env(env))

    def sub(s: str) -> str:
        return re.sub(r"\{\{([^}]+)\}\}", lambda m: vars_.get(m.group(1).strip(), m.group(0)), s)

    out = []

    def walk(items: list[dict], folder: str) -> None:
        for it in items:
            if "item" in it:
                walk(it["item"], it.get("name") or folder)
                continue
            req = it.get("request")
            if not req:
                continue
            if isinstance(req, str):
                method, raw_url, hdrs, body = "GET", sub(req), [], b""
            else:
                method = req.get("method", "GET")
                u = req.get("url", "")
                raw_url = sub(u.get("raw", "") if isinstance(u, dict) else str(u))
                hdrs = [
                    (h["key"], sub(str(h.get("value", ""))))
                    for h in req.get("header", [])
                    if not h.get("disabled") and "key" in h
                ]
                b = req.get("body") or {}
                mode = b.get("mode")
                if mode == "raw":
                    body = sub(b.get("raw", "")).encode()
                elif mode == "urlencoded":
                    pairs = [
                        f"{sub(p['key'])}={sub(str(p.get('value', '')))}"
                        for p in b.get("urlencoded", [])
                        if not p.get("disabled") and "key" in p
                    ]
                    body = "&".join(pairs).encode()
                elif mode == "formdata":
                    body, boundary = _postman_formdata(b.get("formdata", []), sub)
                    hdrs = [(key, value) for key, value in hdrs if key.lower() != "content-type"]
                    hdrs.append(("Content-Type", f"multipart/form-data; boundary={boundary}"))
                else:
                    body = b""
            out.append(_ex(folder, len(out), method, raw_url, _headers(hdrs), body))

    walk(col.get("item", []), "postman")
    return out


def detect(path: Path) -> str:
    name = path.name.lower()
    if name.endswith(".har"):
        return "har"
    if name.endswith(".gor"):
        return "goreplay"
    if name.endswith(".json") and "schema.getpostman.com" in path.read_text(errors="replace"):
        return "postman"
    if name.endswith((".yaml", ".yml", ".json")):
        return "openapi"
    return "log"


def load(path: Path, fmt: str | None = None, gap: float = 1800,
         headers: dict[str, str] | None = None,
         env: str | None = None) -> list[dict]:
    fmt = fmt or detect(path)
    data = path.read_bytes()
    items = {"har": lambda: from_har(data.decode()),
             "goreplay": lambda: from_goreplay(data),
             "log": lambda: from_access_log(data.decode("utf-8", "replace")),
             "openapi": lambda: from_openapi(data.decode()),
             "postman": lambda: from_postman(data.decode(), env=env)}[fmt]()
    for it in items:
        it["headers"].update(headers or {})
    return sessions(items, gap)
