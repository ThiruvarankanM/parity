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
- **Node.js** (for the Express port) and **Flask** (`pip install flask`) for the old app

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

old:
  url: http://127.0.0.1:8601
  reset:
    kind: sqlite
    path: old_todos.db
    sql: seed.sql

new:
  url: http://127.0.0.1:8602
  reset:
    kind: sqlite
    path: new_todos.db
    sql: seed.sql

endpoints:
  - GET /todos
  - POST /todos
  - DELETE /todos/:id
```

Initialize Parity's Postgres store:

```sh
parity init
```

---

## 3. Record or Import Traffic

### Option A: Live recording with `parity record`

Start Parity's recording proxy in front of the old service:

```sh
parity record --name r1 --listen 127.0.0.1:8600
```

Send a few requests through the proxy (`:8600`):

```sh
curl -s http://127.0.0.1:8600/todos
curl -s -X POST http://127.0.0.1:8600/todos -H "Content-Type: application/json" -d '{"title":"Write tests"}'
curl -s -X DELETE http://127.0.0.1:8600/todos/1
curl -s -X DELETE http://127.0.0.1:8600/todos/999
```

Stop `parity record` with `Ctrl+C` when done.

### Option B: Import an existing trace with `parity import`

If you already have a HAR file, GoReplay log, or access log:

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

Create `new_app.js` (using `express` and `better-sqlite3`):

```js
const express = require("express");
const Database = require("better-sqlite3");

const app = express();
app.use(express.json());
const db = new Database("new_todos.db");

app.get("/todos", (req, res) => {
  const rows = db.prepare("SELECT id, title, created_at FROM todos ORDER BY id").all();
  res.json(rows);
});

app.post("/todos", (req, res) => {
  const { title } = req.body || {};
  if (!title) return res.status(400).json({ error: "title is required" });
  const created_at = new Date().toISOString();
  const info = db.prepare("INSERT INTO todos (title, created_at) VALUES (?, ?)").run(title, created_at);
  res.status(201).json({ id: info.lastInsertRowid, title, created_at });
});

app.delete("/todos/:id", (req, res) => {
  const info = db.prepare("DELETE FROM todos WHERE id = ?").run(req.params.id);
  if (info.changes === 0) {
    // Intentional difference: slightly more descriptive error message
    return res.status(404).json({ error: "todo not found" });
  }
  res.status(204).send();
});

app.listen(8602, () => console.log("Express app listening on 8602"));
```

Start the new service:

```sh
node new_app.js
```

---

## 6. Run `parity replay` and Read `mismatches`

Replay the recording against both services:

```sh
parity replay --recording r1 --min 0.99
```

Because `DELETE /todos/999` returned `{"error": "todo not found"}` instead of `{"error": "not found"}`, the replay will report a mismatch and exit non-zero.

Inspect the exact diff with:

```sh
parity mismatches
```

You will see the request ID, endpoint (`DELETE /todos/:id`), JSON path (`$.error`), and both the old and new values.

---

## 7. Add an `accept:` Rule

If you intentionally want to keep the clearer `"todo not found"` message in the new service, document it in `parity.yaml` under `accept:`:

```yaml
accept:
  - endpoint: DELETE /todos/:id
    kind: value
    path: "$.error"
    reason: "new service returns 'todo not found' instead of 'not found' (status is still 404)"
```

Re-run `parity replay`:

```sh
parity replay --recording r1 --min 0.99
```

The difference is now marked `accepted`, and your parity score reaches **100%**.
