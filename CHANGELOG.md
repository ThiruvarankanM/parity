# Changelog

## Unreleased

### Added
- Example target `targets/django-todo`: a Django todo API ported to FastAPI, 9.6% → 100% (#24, #6).
- Postman imports now preserve enabled text fields from `formdata` request bodies as multipart
  data and warn when file fields are skipped.

## 0.2.0 — 2026-12-11

First release with community contributions.

### Added
- `parity report --format markdown|json`, for PR comments and scripts (#11).
- Postman v2.1 collections in `parity import`, with `--env` for environment files (#12).
- Reset presets for SQL Server (`mssql`) and Elasticsearch (#13, #14).
- [Tutorial](docs/TUTORIAL.md): port a Flask app to Express and reach 100%, every output real (#15).

## 0.1.0 — 2026-12-11

First public release.

### Core
- Go recorder proxy and replayer: sessions replayed in order after a reset, ids and tokens
  mapped from old to new, cookie jar and CSRF tokens carried along.
- Noise learned from an old-vs-old baseline per endpoint and JSON path, with a shape check.
- Verdicts per request (`match`, `mismatch`, `accepted`, `flaky`, `error`) and parity per
  endpoint and group.
- Claude agent that ports one endpoint group at a time, fenced so it can't copy recorded
  answers; `search_docs` for languages the model knows less well.
- Dashboard (Next.js) with runs, diffs and trends for several targets; read-only snapshot on
  GitHub Pages.

### Wider support
- Traffic: HAR, GoReplay, access logs, OpenAPI/Swagger, live shadow mode.
- Protocols: REST/JSON, GraphQL per operation, gRPC without `.proto`, WebSocket, SSE.
- Bodies: JSON, HTML, XML/SOAP, text, binary.
- State: reset presets for Postgres, MySQL, SQLite, MongoDB, Redis, Docker, Compose, HTTP;
  database state compared after each session.
- Outside APIs recorded once and mocked on replay; PII redaction with consistent fakes.
- Install with `uv tool install` / `pipx`; GitHub Action that fails a PR when parity drops.

### Fixed
- MongoDB reset restored nothing when the dump came from `mongodump` (database subfolder).
- Docker and Compose resets passed even when the service never came back.
- `src` is optional in `parity.yaml`; only the agent needs it.

### Tested against
- Real grpc-go, coder/websocket and SSE servers (`examples/`), and real Postgres, Redis,
  MongoDB, MySQL and Docker Compose in CI.
- RealWorld (Express → FastAPI): 100% parity. Gotify (Go → Jac): 67.4%, gaps listed by endpoint.
