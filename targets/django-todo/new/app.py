import sqlite3
import sys
from datetime import UTC, datetime

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

app = FastAPI()
DB = sys.argv[2] if len(sys.argv) > 2 else "new.db"
FIELDS = "id, title, done, created_at"


class TodoIn(BaseModel):
    title: str = ""
    done: bool = False


class TodoPatch(BaseModel):
    title: str | None = None
    done: bool | None = None


@app.exception_handler(HTTPException)
def http_error(request: Request, exc: HTTPException):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
def bad_body(request: Request, exc: RequestValidationError):
    return JSONResponse({"error": "invalid JSON"}, status_code=400)


def clean_title(title):
    if not title.strip():
        raise HTTPException(400, "title is required")
    return title.strip()


def as_dict(row):
    return {**dict(row), "done": bool(row["done"])}


def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


def fetch(conn, todo_id):
    row = conn.execute(f"SELECT {FIELDS} FROM todos WHERE id = ?", (todo_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "not found")
    return as_dict(row)


@app.get("/api/todos/")
def list_todos(done: bool | None = None):
    sql, args = f"SELECT {FIELDS} FROM todos", ()
    if done is not None:
        sql, args = sql + " WHERE done = ?", (done,)
    with db() as conn:
        return [as_dict(r) for r in conn.execute(sql + " ORDER BY id", args)]


@app.post("/api/todos/", status_code=201)
def create_todo(body: TodoIn):
    title = clean_title(body.title)
    with db() as conn:
        cur = conn.execute("INSERT INTO todos (title, done, created_at) VALUES (?, ?, ?)",
                           (title, body.done, datetime.now(UTC).isoformat()))
        return fetch(conn, cur.lastrowid)


@app.get("/api/todos/{todo_id}/")
def get_todo(todo_id: int):
    with db() as conn:
        return fetch(conn, todo_id)


@app.patch("/api/todos/{todo_id}/")
def update_todo(todo_id: int, body: TodoPatch):
    with db() as conn:
        item = fetch(conn, todo_id)
        item.update(body.model_dump(exclude_none=True))
        item["title"] = clean_title(item["title"])
        conn.execute("UPDATE todos SET title = ?, done = ? WHERE id = ?",
                     (item["title"], item["done"], todo_id))
        return item


@app.delete("/api/todos/{todo_id}/", status_code=204)
def delete_todo(todo_id: int):
    with db() as conn:
        fetch(conn, todo_id)
        conn.execute("DELETE FROM todos WHERE id = ?", (todo_id,))
    return Response(status_code=204)


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
