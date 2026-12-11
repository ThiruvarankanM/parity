# Tutorial: Port a Small App Step by Step

This tutorial walks through porting a tiny 3-endpoint Flask todo API to Express by hand and using **Parity** to verify that the new service behaves like the old one.

By the end, you will have:
1. Configured `parity.yaml` with a reset strategy.
2. Recorded (or imported) real traffic against the old service.
3. Run `parity baseline` to learn expected noise (timestamps, IDs).
4. Replayed traffic against the new service with `parity replay`.
5. Inspected `parity mismatches` and added an `accept:` rule for an intentional difference.

---

## Prerequisites

- **Python 3.12+** and **Go 1.26+**
- **PostgreSQL** running locally for Parity's store
- **Parity** installed:
  ```sh
  uv tool install git+https://github.com/ThiruvarankanM/parity@v0.1.0
  ```
- **Flask** (`pip install flask`) for the old app, **Node.js** with `npm i express better-sqlite3` for the new one
- The `sqlite3` command-line tool

---

## 1. The Old Service (Flask)

Create `old_app.py` with three endpoints (`GET /todos`, `POST /todos`, `DELETE /todos/<id>`) backed by a SQLite database (`old_todos.db`):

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

Create a seed file `seed.sql` so both services can reset to the exact same initial state:

```sql
DROP TABLE IF EXISTS todos;
CREATE TABLE todos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL
);
INSERT INTO todos (title, created_at) VALUES ('Buy milk', '2026-01-01T00:00:00+00:00');
```

Build a clean snapshot from it, and give each service its own copy:

```sh
sqlite3 seed.db < seed.sql
cp seed.db old_todos.db && cp seed.db new_todos.db
```

Start the old service:

```sh
python old_app.py
```

---

## 2. Configure `parity.yaml`

Create `parity.yaml` in your project root:

```yaml
target: todo-tutorial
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

Before each session Parity copies `seed.db` back over the service's database, so every
replay starts from the same state.

Initialize Parity's Postgres store:

```sh
parity init
```

---

## 3. Record or Import Traffic

### Option A: Record with `parity record`

`parity record` starts a recording proxy in front of the old service and runs the
`traffic:` script through it. Create `traffic.py`; each session resets the data, then sends
a few requests tagged with an `X-Parity-Session` header:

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
parity record --name r1 --sessions 3
```

### Option B: Import an existing trace with `parity import`

If you already have a HAR file, GoReplay log, access log or OpenAPI spec:

```sh
parity import trace.har --name r1
```

---

## 4. Run `parity baseline`

Before testing the new service, replay the recording against the **old service twice** so Parity learns what naturally varies between identical runs (such as `created_at` timestamps):

```sh
parity baseline --recording r1
```

Parity resets `old_todos.db` before each session, replays the requests, and marks dynamic fields like `$.created_at` as noise while keeping their type/shape check.

---

## 5. Port the App to Express

Create `new_app.js` (using `express` and `better-sqlite3`). Two details make it match
Flask byte for byte: the `Content-Type` has no `charset`, and timestamps use Python's
`isoformat()` style (`…000+00:00`, not `…Z`). Leave either out and Parity flags it on the
first replay as a `header` or `shape` mismatch, which is exactly what it is for.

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

Start the new service:

```sh
node new_app.js
```

---

## 6. Run `parity replay` and Read `mismatches`

Replay the recording against the new service:

```sh
parity replay --recording r1 --min 0.99
```

`replay` prints the run id (e.g. `run 2`) and a score of 80%. Because `DELETE /todos/999` returned `{"error": "todo not found"}` instead of `{"error": "not found"}`, the replay will report a mismatch and exit non-zero.

Inspect the exact diff with:

```sh
parity mismatches --run 2
```

```
#5 DELETE /todos/999
  value    $.error: 'not found' -> 'todo not found'
```

---

## 7. Add an `accept:` Rule

If you intentionally want to keep the clearer `"todo not found"` message in the new service, document it in `parity.yaml` under `accept:`:

```yaml
accept:
  - endpoint: DELETE /todos/:id
    kind: value
    path: "$.error"
    reason: "new service says 'todo not found' instead of 'not found' (status is still 404)"
```

Re-run `parity replay`:

```sh
parity replay --recording r1 --min 0.99
```

The difference is now marked `accepted`, and your parity score reaches **100%**.
