# Django → FastAPI: a todo API

A small Django todo API (`old/app.py`) ported to FastAPI (`new/app.py`). Both use SQLite and
start every session from `seed.db`. Five endpoints: list (with `?done=`), create, get, update, delete.

## Result

199 recorded requests across 20 sessions.

| Step | Parity |
|---|---|
| First try (the port as most people would write it) | **9.6%** (19 of 199 match) |
| After fixing 4 bugs | **94.0%** |
| After accepting 1 intended difference | **100%** (187 match, 12 accepted) |

The first try and the fixes are separate commits: `git log -p -- new/app.py`.

## The 4 bugs Parity found

1. **`done` came back as `0`/`1`, not `true`/`false`.** SQLite stores booleans as integers; Django's
   code turned them back into bools, the port returned raw rows.
2. **Missing title: 422 instead of 400.** FastAPI's default validation error has a different status
   and body (`{"detail": [...]}`), so clients checking for `400` and `error` would break.
3. **Not found: `{"detail": "Todo not found"}` instead of `{"error": "not found"}`.** Same idea:
   FastAPI's default error shape.
4. **A blank title (`"  "`) was accepted.** Django strips the title and rejects it if empty; the
   port saved blank todos. Every id created after that was off by one, which is why this one bug
   showed up as several mismatches.

## The 1 accepted difference

`DELETE` returns `204` with no body. Django still labels the empty body `text/html`; FastAPI sends
no `content-type`. Nothing reads a body that isn't there, so it is accepted in `parity.yaml` with
that reason.

## Run it

```sh
pip install "django>=5.2,<6" fastapi uvicorn
sqlite3 seed.db < seed.sql && cp seed.db old.db && cp seed.db new.db
python old/app.py 8611 old.db &
python new/app.py 8612 new.db &

createdb parity_django
export PG_URL=postgresql://localhost:5432   # your Postgres, for Parity's own store
parity init
parity record --name dj1 --sessions 20
parity baseline --recording dj1
parity replay --recording dj1
```
