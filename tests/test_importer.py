import json

import pytest

from parity import db, importer

HAR = {"log": {"entries": [
    {"startedDateTime": "2024-01-01T00:00:00Z",
     "request": {"method": "POST", "url": "http://x/api/users?a=1",
                 "headers": [{"name": "Host", "value": "x"},
                             {"name": "Content-Type", "value": "application/json"}],
                 "postData": {"text": "{\"u\":1}"}},
     "response": {"status": 201, "headers": [], "content": {"text": "e30=", "encoding": "base64"}}},
    {"startedDateTime": "2024-01-01T01:00:00Z",
     "request": {"method": "GET", "url": "http://x/api/users", "headers": []},
     "response": {"status": 200, "headers": [], "content": {"text": "[]"}}},
]}}


def test_har_splits_sessions_on_gap():
    items = importer.sessions(importer.from_har(json.dumps(HAR)), gap=600)
    first, second = items
    assert first["url"] == "/api/users?a=1"
    assert first["headers"] == {"content-type": "application/json"}
    assert first["body"] == b'{"u":1}' and first["resp_body"] == b"{}"
    assert (first["session"], second["session"]) == ("har-0", "har-1")


def test_goreplay_pairs_responses():
    sep = importer.GOR_SEP
    data = (f"1 a1 1000000000 0\nPOST /msg HTTP/1.1\r\nHost: x\r\nX-Parity-Session: s1\r\n\r\nhi"
            f"{sep}2 a1 1000000001 0\nHTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n\r\nok{sep}")
    [ex] = importer.from_goreplay(data.encode())
    assert (ex["client"], ex["method"], ex["url"], ex["body"]) == ("s1", "POST", "/msg", b"hi")
    assert (ex["status"], ex["resp_headers"], ex["resp_body"]) == (
        200, {"content-type": "text/plain"}, b"ok")


def test_access_log_keeps_safe_methods():
    log = ('1.2.3.4 - - [10/Oct/2024:13:55:36 +0000] "GET /a?x=1 HTTP/1.1" 200 5 "-" "ua"\n'
           '1.2.3.4 - - [10/Oct/2024:13:55:37 +0000] "POST /a HTTP/1.1" 201 5 "-" "ua"\n'
           'junk\n')
    [ex] = importer.from_access_log(log)
    assert (ex["client"], ex["url"], ex["status"]) == ("1.2.3.4", "/a?x=1", 200)


SPEC = """
openapi: 3.0.0
components:
  schemas:
    User: {type: object, properties: {email: {type: string, format: email}, age: {type: integer}}}
paths:
  /users/{id}:
    parameters: [{name: id, in: path, required: true, schema: {type: integer, example: 7}}]
    get: {}
    delete: {}
  /users:
    post:
      requestBody:
        content:
          application/json: {schema: {$ref: '#/components/schemas/User'}}
    get:
      parameters: [{name: limit, in: query, required: true, schema: {type: integer}}]
"""


def test_openapi_creates_then_reads_then_deletes():
    items = importer.from_openapi(SPEC)
    assert [(i["method"], i["url"]) for i in items] == [
        ("POST", "/users"), ("GET", "/users?limit=1"), ("GET", "/users/7"), ("DELETE", "/users/7")]
    assert json.loads(items[0]["body"]) == {"email": "user@example.com", "age": 1}


def test_load_saves(conn, tmp_path):
    f = tmp_path / "t.har"
    f.write_text(json.dumps(HAR))
    rec = db.create_recording(conn, "imp", "demo")
    db.save_exchanges(conn, rec, importer.load(f))
    assert [r["url"] for r in db.requests(conn, rec)] == ["/api/users?a=1", "/api/users"]


POSTMAN = {
    "info": {"name": "demo",
             "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
    "variable": [{"key": "base", "value": "http://localhost:8080"},
                 {"key": "token", "value": "old"}],
    "item": [
        {
            "name": "auth",
            "item": [
                {
                    "name": "login",
                    "request": {
                        "method": "POST",
                        "url": {"raw": "{{base}}/login"},
                        "header": [{"key": "Content-Type", "value": "application/json"}],
                        "body": {"mode": "raw", "raw": '{"user":"{{user}}"}'},
                    },
                },
                {
                    "name": "me",
                    "request": {
                        "method": "GET",
                        "url": "{{base}}/me",
                        "header": [{"key": "Authorization", "value": "Bearer {{token}}"}],
                    },
                },
                {
                    "name": "profile",
                    "request": {
                        "method": "POST",
                        "url": "{{base}}/profile",
                        "header": [{"key": "Content-Type", "value": "multipart/form-data"}],
                        "body": {
                            "mode": "formdata",
                            "formdata": [
                                {"key": "user", "value": "{{user}}", "type": "text"},
                                {"key": "role", "value": "admin", "disabled": True},
                                {"key": "avatar", "type": "file", "src": "avatar.png"},
                            ],
                        },
                    },
                },
            ],
        }
    ],
}


def test_postman_imports_folders_and_variables():
    env = json.dumps({"values": [{"key": "token", "value": "new", "enabled": True},
                                 {"key": "user", "value": "alice", "enabled": True}]})
    with pytest.warns(UserWarning, match="file field 'avatar' was skipped"):
        items = importer.sessions(importer.from_postman(json.dumps(POSTMAN), env=env), gap=1800)
    assert [(i["session"], i["method"], i["url"]) for i in items] == [
        ("auth-0", "POST", "/login"),
        ("auth-0", "GET", "/me"),
        ("auth-0", "POST", "/profile"),
    ]
    assert items[0]["body"] == b'{"user":"alice"}'
    assert items[1]["headers"]["authorization"] == "Bearer new"
    assert items[2]["headers"]["content-type"] == (
        "multipart/form-data; boundary=----parity-postman"
    )
    assert items[2]["body"] == (
        b"------parity-postman\r\n"
        b'Content-Disposition: form-data; name="user"\r\n\r\n'
        b"alice\r\n"
        b"------parity-postman--\r\n"
    )


def test_postman_detected_and_env_loaded(tmp_path):
    f = tmp_path / "api.json"
    f.write_text(json.dumps(POSTMAN))
    assert importer.detect(f) == "postman"
    with pytest.warns(UserWarning, match="file field 'avatar' was skipped"):
        items = importer.load(f, env=json.dumps({"token": "t", "user": "bob"}))
    assert items[1]["headers"]["authorization"] == "Bearer t"
