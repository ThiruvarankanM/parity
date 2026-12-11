# Tutorial: port a small app and prove it behaves the same

You will port a 3-endpoint todo API from Flask to Express and use Parity to check, request
by request, that the new service answers exactly like the old one. It takes about 15 minutes
and every command and output below is real.

The flow:

1. **Record** traffic against the old service.
2. **Baseline**: replay it on the old service twice, so Parity learns what changes on its own (timestamps).
3. **Replay** on the new service and read the mismatches.
4. **Fix** real bugs, **accept** intended changes, reach 100%.

## Prerequisites

- Python 3.12+, Go 1.26+, and a Postgres for Parity's own store
- Parity: `uv tool install git+https://github.com/ThiruvarankanM/parity@v0.2.0`
- `pip install flask`, `npm i express better-sqlite3`, and the `sqlite3` CLI

## 1. The old service (Flask)

`seed.sql`, the state both services start from:

```sql
DROP TABLE IF EXISTS todos;
CREATE TABLE todos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL
);
INSERT INTO todos (title, created_at) VALUES ('Buy milk', '2026-01-01T00:00:00+00:00');
```

`old_app.py`:

```python
import sqlite3
from datetime import datetime, timezone
from flask import Flask, jsonify, request

app = Flask(__name__)
DB_PATH = "old_todos.db"

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

@app.get("/todos")
def list_todos():
    rows = get_db().execute("SELECT id, title, created_at FROM todos ORDER BY id").fetchall()
    return jsonify([dict(r) for r in rows])

@app.post("/todos")
def create_todo():
    data = request.get_json() or {}
    title = data.get("title")
    if not title:
        return jsonify({"error": "title is required"}), 400
    created_at = datetime.now(timezone.utc).isoformat()
    conn = get_db()
    cur = conn.execute("INSERT INTO todos (title, created_at) VALUES (?, ?)", (title, created_at))
    conn.commit()
    return jsonify({"id": cur.lastrowid, "title": title, "created_at": created_at}), 201

@app.delete("/todos/<int:todo_id>")
def delete_todo(todo_id):
    conn = get_db()
    cur = conn.execute("DELETE FROM todos WHERE id = ?", (todo_id,))
    conn.commit()
    if cur.rowcount == 0:
        return jsonify({"error": "not found"}), 404
    return "", 204

if __name__ == "__main__":
    app.run(port=8601)
```

Build a clean snapshot, give each service its own copy, and start the old one:

```sh
sqlite3 seed.db < seed.sql
cp seed.db old_todos.db && cp seed.db new_todos.db
python old_app.py
```

## 2. `parity.yaml`

```yaml
target: todo
store: postgresql://postgres@localhost:5432/parity
traffic: traffic.py

old:
  url: http://127.0.0.1:8601
  reset: {kind: sqlite, file: old_todos.db, snapshot: seed.db}

new:
  url: http://127.0.0.1:8602
  reset: {kind: sqlite, file: new_todos.db, snapshot: seed.db}

endpoints: [GET /todos, POST /todos, DELETE /todos/:id]
```

Before every session Parity copies `seed.db` back, so both sides always start equal.

## 3. Record traffic

`parity record` puts a recording proxy in front of the old service and runs your `traffic:`
script through it. `traffic.py` sends a few sessions; the `X-Parity-Session` header keeps
each session's requests together:

```python
import httpx

STEPS = [("GET", "/todos", None), ("POST", "/todos", {"title": "Write tests"}),
         ("GET", "/todos", None), ("DELETE", "/todos/1", None), ("DELETE", "/todos/999", None)]


def run(base_url, reset, seed=7, sessions=3, on_session=None):
    with httpx.Client(base_url=base_url) as http:
        for i in range(sessions):
            reset()
            for method, path, body in STEPS:
                http.request(method, path, json=body, headers={"X-Parity-Session": f"s{i}"})
            if on_session:
                on_session(f"s{i}", len(STEPS))
    return sessions * len(STEPS)
```

```sh
parity init                            # create the store tables
parity record --name r1 --sessions 3   # sent 15 requests
```

Already have real traffic? Use `parity import trace.har --name r1` instead (HAR, GoReplay,
access logs, OpenAPI and Postman work too).

## 4. Baseline: old vs old

```sh
parity baseline --recording r1
```

```
overall 100.0%  (15 match, 0 accepted, 0 mismatch, 0 flaky, 0 error)
```

Each `created_at` differed between the two old runs, so Parity marks it as noise. It still
checks that the value keeps the same *format*.

## 5. The new service (Express), first try

`new_app.js`, written the way most people would:

```js
const express = require("express");
const Database = require("better-sqlite3");

const app = express();
app.use(express.json());
const db = new Database("new_todos.db");

const json = (res, status, body) => res.status(status).json(body);
const now = () => new Date().toISOString();

app.get("/todos", (req, res) => {
  const rows = db.prepare("SELECT id, title, created_at FROM todos ORDER BY id").all();
  json(res, 200, rows);
});

app.post("/todos", (req, res) => {
  const { title } = req.body || {};
  if (!title) return json(res, 400, { error: "title is required" });
  const created_at = now();
  const info = db.prepare("INSERT INTO todos (title, created_at) VALUES (?, ?)").run(title, created_at);
  json(res, 201, { id: Number(info.lastInsertRowid), title, created_at });
});

app.delete("/todos/:id", (req, res) => {
  const info = db.prepare("DELETE FROM todos WHERE id = ?").run(req.params.id);
  // intentional difference: a clearer error message
  if (info.changes === 0) return json(res, 404, { error: "todo not found" });
  res.status(204).end();
});

app.listen(8602, () => console.log("Express app listening on 8602"));
```

```sh
node new_app.js
parity replay --recording r1 --min 0.99   # prints "run 2", exits 1
parity mismatches --run 2 --limit 5
```

```
#1 GET /todos
  header   $.content-type: 'application/json' -> 'application/json; charset=utf-8'
#2 POST /todos
  header   $.content-type: 'application/json' -> 'application/json; charset=utf-8'
  shape    $.created_at: '2026-12-11T10:42:31.982275+00:00' -> '2026-12-11T10:42:32.525Z'
#4 DELETE /todos/1
  header   $.content-type: 'text/html; charset=utf-8' -> None
#5 DELETE /todos/999
  header   $.content-type: 'application/json' -> 'application/json; charset=utf-8'
  value    $.error: 'not found' -> 'todo not found'
```

(`#3` is the same as `#2`.) The score is 0%. The code looks right, but it differs from the old service in four places:

| Diff | Why | Problem? |
|---|---|---|
| `header` content-type | Express adds `; charset=utf-8` | yes, strict clients may break |
| `shape` created_at | JS writes `…525Z`, Python `…982275+00:00` | yes, parsers can break |
| `header` on 204 | Flask sends `text/html`, Express sends none | match it |
| `value` error | we chose a clearer message | **no, it's intended** |

## 6. Fix the real bugs

Swap the two helpers in `new_app.js` for versions that match Flask, and send the same
header on 204. The full file:

```js
const express = require("express");
const Database = require("better-sqlite3");

const app = express();
app.use(express.json());
const db = new Database("new_todos.db");

// same Content-Type and timestamp format as Flask
const json = (res, status, body) =>
  res.status(status).setHeader("Content-Type", "application/json").end(JSON.stringify(body));
const now = () => new Date().toISOString().replace("Z", "000+00:00");

app.get("/todos", (req, res) => {
  const rows = db.prepare("SELECT id, title, created_at FROM todos ORDER BY id").all();
  json(res, 200, rows);
});

app.post("/todos", (req, res) => {
  const { title } = req.body || {};
  if (!title) return json(res, 400, { error: "title is required" });
  const created_at = now();
  const info = db.prepare("INSERT INTO todos (title, created_at) VALUES (?, ?)").run(title, created_at);
  json(res, 201, { id: Number(info.lastInsertRowid), title, created_at });
});

app.delete("/todos/:id", (req, res) => {
  const info = db.prepare("DELETE FROM todos WHERE id = ?").run(req.params.id);
  // intentional difference: a clearer error message
  if (info.changes === 0) return json(res, 404, { error: "todo not found" });
  res.status(204).type("text/html; charset=utf-8").end();
});

app.listen(8602, () => console.log("Express app listening on 8602"));
```

Restart it and replay again:

```sh
parity replay --recording r1 --min 0.99   # run 3
```

```
DELETE /todos/:id   50.0%  ##########..........      3    0     3      0    0
GET /todos         100.0%  ####################      6    0     0      0    0
POST /todos        100.0%  ####################      3    0     0      0    0

overall  80.0%  (12 match, 0 accepted, 3 mismatch, 0 flaky, 0 error)
```

Only the intended error message is left.

## 7. Accept the intended change

Add it to `parity.yaml` with a reason, so the difference is written down, not hidden:

```yaml
accept:
  - endpoint: DELETE /todos/:id
    kind: value
    path: "$.error"
    reason: "new service says 'todo not found' instead of 'not found' (status is still 404)"
```

```sh
parity replay --recording r1 --min 0.99   # exits 0
```

```
overall 100.0%  (12 match, 3 accepted, 0 mismatch, 0 flaky, 0 error)
```

The port is done. Put the last command in CI (see the GitHub Action in [USING.md](USING.md))
so every later change is checked against the same recording.

## Next

- Real traffic: `parity import` a HAR or access log from production.
- Other databases: Postgres, MySQL, SQL Server, MongoDB, Redis and Elasticsearch resets in [USING.md](USING.md).
- Group endpoints and let an agent do the porting: `parity agent`.
