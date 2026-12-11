# Using Parity on your own service

Parity only talks HTTP to your services, so the language doesn't matter. You need:
a `parity.yaml`, a way to reset each side, and some traffic.
[targets/gotify](../targets/gotify) is a full example with no Postgres.

## Install

You need Python 3.12+, Go 1.26+ and a Postgres for the store.

```sh
uv tool install git+https://github.com/ThiruvarankanM/parity   # or: pipx install git+...
```

The first command that needs the engine fetches it with `go install` into
`~/.cache/parity/bin`. To use binaries you built yourself, set `PARITY_BIN_DIR`.

## Config

```yaml
target: myapp
store: ${PG_URL}/parity            # Parity's own Postgres
old: {url: "http://127.0.0.1:8601", reset_cmd: ./reset.sh old, src: old}
new: {url: "http://127.0.0.1:8602", reset_cmd: ./reset.sh new, src: new}
endpoints: [GET /items, POST /items, GET /items/:id]
groups: {items: [GET /items, POST /items, GET /items/:id]}
```

Each session is replayed after a reset, so both sides start from the same state.
`reset_cmd` is any shell command run from the config's folder. Or use a preset with
`reset:` (one step or a list, run in order):

```yaml
reset: {kind: sqlite, file: data/app.db, snapshot: seed.db}         # copy a clean file back
reset: {kind: postgres, url: "postgresql://…/app", sql: reset.sql}
reset: {kind: mysql, url: "mysql://root:pw@localhost:3306/app", sql: reset.sql}
reset: {kind: mssql, url: "mssql://sa:pw@localhost:1433/app", sql: reset.sql}
reset: {kind: mongodb, url: "mongodb://localhost/app", dump: seed/}  # drop, then mongorestore
reset: {kind: redis, url: "redis://localhost:6379/0"}               # FLUSHDB
reset: {kind: elasticsearch, url: "http://localhost:9200", index: shop, bulk: seed.ndjson}  # delete, then _bulk
reset: {kind: docker, container: api}            # restart, wait for the side's url
reset: {kind: compose, service: api}             # recreate the service with fresh volumes
reset: {kind: http, url: "http://localhost:8080/test/reset"}        # app's own reset hook
reset: [{kind: postgres, …}, {kind: redis, …}]   # several stores
```

A Postgres side can also use `db: <url>` plus a shared `reset_sql: reset.sql`.

## Traffic

Three ways in:

| Source | Command |
|---|---|
| Live users through the recorder proxy | `parity record --name r1` (uses `traffic: gen.py` or the built-in simulator) |
| Browser DevTools / Charles / mitmproxy | `parity import trace.har --name r1` |
| GoReplay capture (`gor --output-file`) | `parity import requests.gor --name r1` |
| nginx / Apache access log (combined) | `parity import access.log --name r1` (GET/HEAD only: logs have no bodies) |
| OpenAPI 3 / Swagger 2 spec | `parity import openapi.yaml --name r1 --header "Authorization: Bearer x"` |
| Postman v2.1 collection | `parity import api.postman_collection.json --name r1 --env dev.postman_environment.json` |

Requests are grouped into sessions by client (IP, or the `X-Parity-Session` header) and
split after `--gap` seconds of quiet (default 1800). Recorded responses are optional: the
old side is replayed again anyway.

## Logins, cookies and CSRF

Recorded tokens and cookies are stale on replay: the service hands out new ones. Per
session, the replayer:
- keeps a cookie jar of what each side set and swaps those values into recorded `Cookie` headers;
- maps recorded → fresh values found in JSON fields with "token" in the name, in
  `Set-Cookie`, CSRF headers, `Location` ids, and HTML `<input name=csrf…>` / `<meta name=csrf-token>`.

So a recorded login → form → POST flow keeps working on both sides.

## Response formats

Bodies are turned into trees, so diffs point at the exact spot and noise is learned per spot:

| Body | Compared as | Example diff path |
|---|---|---|
| JSON | JSON (JWTs decoded to their claims) | `$.user.email` |
| HTML | element tree, whitespace collapsed | `$.html.#[0].body.#[1].p.#[0]` |
| XML / SOAP | element tree, namespace prefixes dropped | `$.Envelope.#[0].Body…` |
| Multi-line text | list of lines | `$.$text[3]` |
| Binary (images, PDF, gRPC…) | size + sha256 | `$.$binary.sha256` |

Request bodies (JSON, forms, multipart, binary) are replayed byte for byte, with mapped values swapped in.

## Private data

Add `redact:` to the config and every new recording or import is cleaned before it's stored
for good (or run `parity redact --recording r1` on an old one):

```yaml
redact:
  emails: true                     # default
  cards: true                      # Luhn-valid card numbers only (default)
  fields: [password, ssn, phone]   # JSON keys, form and query fields
  patterns: ['\d{3}-\d{2}-\d{4}']  # any regex
```

`redact: {}` uses the defaults. Each value gets the same fake everywhere in a recording
(`ann@corp.io` → `user-3f9a…@example.com` in the signup, the login and the responses), so
replays still work. The fakes are keyed HMACs: set `PARITY_REDACT_KEY` to keep them stable
across runs, otherwise a random key is used. `Authorization` and cookies are left alone.

## GraphQL

```yaml
graphql: [/graphql]
```

Requests to those paths are scored per operation (`GraphQL GetUser`, `GraphQL AddPost`), taken
from `operationName`, the named operation in the query, or its first field
(`GraphQL query viewer`). Batched requests become `GraphQL A+B`. Use these names in `groups:`
and `accept:`. GraphQL errors come back as 200 with `errors`, which the JSON diff already catches.

## gRPC

The recorder and replayer speak cleartext HTTP/2 (h2c) whenever `content-type` is
`application/grpc`, and keep trailers. Point any gRPC client at the recorder without TLS, e.g.
`grpcurl -plaintext -H 'x-parity-session: s1' -d '{"id":1}' localhost:3100 shop.Orders/Get`.

No `.proto` is needed: responses are decoded from the protobuf wire format into field
numbers (`$.$grpc.messages[0].2.1`), and `grpc-status` / `grpc-message` are compared too.
Endpoints are the method paths, e.g. `POST /shop.Orders/Get`. Limits: unary and
server-streaming calls are compared whole; ids inside protobuf request bodies are not
remapped (metadata such as `authorization` is); TLS-only servers need a plaintext port.

## WebSocket and Server-Sent Events

A WebSocket upgrade is recorded as two transcripts: what the client sent and what the server
sent back. On replay the client messages are sent again (ids mapped), and replies are read
until the recorded count arrives or the window passes (`-stream-window`, default 2s). Text
messages that hold JSON are compared field by field: `$.$ws[0].text.status`.

SSE (`text/event-stream`) is read until the recorded number of events arrives or the window
passes, then compared event by event: `$.$events[2].data.total`. Limits: client messages are
sent in one burst, not with their original timing; ping, pong and close frames are ignored.

## Outside services (mocks)

If the service calls other APIs (payments, email, rates), list them and point the service at
the `listen` address instead of the real URL:

```yaml
deps:
  - {name: payments, listen: "127.0.0.1:4010", url: "https://api.payments.example"}
```

`parity record` runs a proxy on each `listen` address that forwards to `url` and saves every
call. During `baseline` and `replay` the same addresses answer from those saved calls, so old
and new see the same outside world and nothing real is charged or sent. A call is matched by
method, URL and body first, then by method and path; repeats walk through the saved answers.
An unknown call gets `502` with `X-Parity-Mock: miss`, which shows up as a mismatch.

## Database state

Two services can answer the same and still save different data. Give each side a command that
prints its data, and `parity baseline` adds a `STATE /db` step to the end of every session:

```yaml
old:
  state: psql "$OLD_DB" -Atc "select json_agg(u order by id) from users u"
new:
  state: sqlite3 -json app.db "select * from users order by id"
```

The output is compared like a response body (JSON field by field, otherwise as text lines), and
noise such as timestamps is learned from the two old runs as usual. Other stores work the same
way: `mysql -e ... --batch`, `mongoexport --jsonArray`, `redis-cli --json`. Order rows in the
query, or list the table in `compare.unordered`. Re-run `parity baseline` after adding `state`.

## GitHub Action

Fail a pull request when parity drops. The store must already hold the recording and its
baseline, so point `store:` at a database CI can reach (e.g. `store: ${PARITY_STORE}`):

```yaml
- uses: ThiruvarankanM/parity@v0.1.0
  env:
    PARITY_STORE: ${{ secrets.PARITY_STORE }}
  with:
    recording: main
    min: "0.98"      # fail below 98%
    start: "true"    # start the new service with new.cmd first
```

The parity table is written to the job summary.

## Live shadow mode

Put Parity in front of the old service and send real traffic through it. Users get old's
answers; each request is also sent to the new service on the side, and the two are compared:

```sh
parity shadow --name live-dec11 --port 3100             # Ctrl-C to stop and print the table
parity shadow --name live-dec11 --old2 http://old-b:8080  # a second old copy learns noise
```

Only reads (`GET`, `HEAD`, `OPTIONS`) are mirrored by default, since old and new usually read
the same database and a mirrored write would happen twice. Add `--writes` when new has its
own data. Clients that send `X-Parity-Session` get per-session cookie and token mapping.
The traffic is saved as a normal recording, so you can later `baseline` and `replay` it.

## Docs for the agent

`parity agent` knows popular stacks, but not every language or library (a new Jac release,
an in-house framework). Give it docs to look things up in, and it gets a `search_docs` tool:

```yaml
docs: vendor/jaseci-docs              # a folder: markdown, text or code, searched by keyword
# or
docs: {cmd: "./scripts/ask-docs.sh"}  # any command; the query is passed as "$1"
```

A folder is split into sections at headings and the five best matches are returned. A command
can call a search API, `grep`, or a local docs index. Without `docs:` the tool is not offered.

## Several targets in one dashboard

Point every target's `store:` at the same database, then start the API with all configs:

```sh
PARITY_CONFIG=targets/gotify/parity.yaml,targets/shop/parity.yaml uv run uvicorn \
  --factory parity.api.app:default --port 8077
```

The dashboard home lists recordings grouped by target, each with the parity of its newest
replay. Replays started from the dashboard run with the config of that recording's target.
