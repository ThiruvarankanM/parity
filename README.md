# Parity

[![ci](https://github.com/ThiruvarankanM/parity/actions/workflows/ci.yml/badge.svg)](https://github.com/ThiruvarankanM/parity/actions/workflows/ci.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Go 1.26](https://img.shields.io/badge/go-1.26-00ADD8.svg)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB.svg)

**Port a backend to a new language and prove it behaves the same.**

AI can rewrite a service in another language in minutes. Nobody can trust the result.
Parity records real traffic from the old service, lets an agent write the new one,
replays the same traffic against both, and loops until every response matches.

![Parity scoring a FastAPI port of an Express app: 24.8% before the agent, 100% after](docs/img/demo.gif)

**Live results:** [thiruvarankanm.github.io/parity](https://thiruvarankanm.github.io/parity/) (read-only snapshot of the real runs)

**▶ Watch the 90-second demo:**

[![Parity demo video: a rewrite scores 38.9%, Parity shows the 3 bugs, the fixed rewrite scores 100%](docs/img/video-thumbnail.png)](https://youtu.be/6obhjHkeyqI)

## Try it in one minute

Needs Go 1.26+ and a running Postgres. No config needed.

```sh
uv tool install git+https://github.com/ThiruvarankanM/parity
parity demo
```

It starts a small shop API and an "AI rewrite" of it with 3 hidden bugs, records 36 requests,
and replays them against both. The rewrite scores 38.9%, and Parity shows each bug:

```text
GET /products/1
  type     $.price: 49.99 -> '49.99'
GET /products/99
  status   $: 404 -> 200
POST /carts
  value    $.total: 239.89 -> 239.89000000000001
```

Fix the bugs in `parity-demo/new_app.py`, run the replay command it prints, and watch the score reach 100%.
Postgres not on `localhost:5432`? Pass `--store postgresql://...` or set `PARITY_STORE`.

## Quick start

Needs Python 3.12+, Go 1.26+ and a Postgres for Parity's own store. Your services can be in any language.

```sh
uv tool install git+https://github.com/ThiruvarankanM/parity@v0.2.0
```

Tell it where the old and new services run, and how to reset them, in `parity.yaml`:

```yaml
target: shop
store: postgresql://postgres@localhost:5432/parity
old: {url: "http://127.0.0.1:8601", reset: {kind: postgres, url: "postgresql://localhost/shop_old", sql: seed.sql}}
new: {url: "http://127.0.0.1:8602", reset: {kind: postgres, url: "postgresql://localhost/shop_new", sql: seed.sql}}
```

```sh
parity init                                # create the store tables
parity import trace.har --name r1          # or GoReplay, access logs, OpenAPI, a live proxy
parity baseline --recording r1             # old vs old: learn what is noise
parity replay --recording r1 --min 0.99    # old vs new: fail below 99%
```

New here? Follow the [15-minute tutorial](docs/TUTORIAL.md). All options: [docs/USING.md](docs/USING.md). [targets/gotify](targets/gotify) is a full
example (Go → Jac).

## Why not just write tests?

- **Tests check what you thought of.** Recorded traffic checks what users actually do,
  including the odd requests nobody wrote a test for.
- **The old service is the spec.** Tests written with the port can be wrong in the same way
  as the port. Replay compares against behaviour that already works in production.
- **Shape is not behaviour.** An OpenAPI schema passes when the sort order, an error
  message or a status code changes. Parity compares every value, and learns which values
  (timestamps, tokens) are allowed to differ.
- **It finds old bugs too.** Recording the RealWorld app showed it leaking other users'
  password hashes. A port that "fixes" that shows up as a reviewed, accepted difference.

```mermaid
flowchart LR
  U[simulated users] --> R[Go recorder proxy]
  R --> O[old service<br/>Express + Prisma]
  R --> S[(Postgres<br/>recordings + results)]
  S --> P[Go replayer]
  P -->|reset DB, replay sessions| O
  P -->|reset DB, replay sessions| N[new service<br/>FastAPI]
  P --> D[Python diff + learned noise]
  D --> V{verdict per request}
  V -->|mismatches| A[Claude agent]
  A -->|writes code| N
  V --> W[dashboard]
```

**First target:** RealWorld "Conduit" API, Express + Prisma (Node.js) → FastAPI (Python).

## How it works

1. **Record.** A Go reverse proxy sits in front of the old service and stores every
   request and response in Postgres, grouped into ordered sessions.
2. **Baseline.** Replay the recording against the old service twice. Whatever differs
   between old and old is noise (timestamps, tokens). Parity learns it per endpoint and
   JSON path, and keeps a shape check: a noisy date must still be a date.
3. **Replay.** Before each session both databases are reset to the same seed, then the
   session is replayed in order. Ids and tokens produced along the way are mapped between
   old and new.
4. **Diff.** Each response is normalized and compared: status, headers, body. Every
   request gets a verdict: `match`, `mismatch`, `accepted` (a known, documented
   difference), `flaky` or `error`.
5. **Port.** A Claude agent works one endpoint group at a time. It can read old code,
   write new code, run the replay and read diffs. Writes that contain recorded test data
   are rejected, so it can't fake a match.

## What it handles

Parity only speaks to your services over the network, so any language works.

| area | supported |
|---|---|
| protocols | REST/JSON, GraphQL (scored per operation), gRPC (no `.proto` needed), WebSocket, SSE |
| bodies | JSON, HTML, XML/SOAP, text, binary (by hash) |
| traffic | live recording proxy, HAR, GoReplay, access logs, OpenAPI/Swagger specs, live shadow mode |
| state | resets for Postgres, MySQL, SQLite, MongoDB, Redis, Docker, Compose, HTTP, any command; database state compared after each session |
| sessions | cookie jar, CSRF tokens, issued ids and tokens mapped from old to new |
| outside APIs | recorded once, mocked on replay |
| privacy | emails, card numbers and chosen fields replaced with consistent fakes |
| CI | `uses: ThiruvarankanM/parity@v0.2.0` fails a PR when parity drops |

Details and config for each: [docs/USING.md](docs/USING.md).

## Results

| Metric | Result |
|---|---|
| Recording | 90 seeded user sessions, 1,986 requests, 19 endpoints |
| Final parity | **100%**: 1,921 exact matches + 65 reviewed, accepted differences (old-service leaks and undefined order) |
| Before accept rules | 96.7%, no mismatches caused by porting bugs |
| New recording, never seen by the agent | 99.8% (1 tie-order mismatch in 638 requests) |
| False alarms, old vs itself (Milestone A) | **0** of 1,986 |
| Deliberately broken copy (Milestone B) | 4 of 4 mutated endpoints caught, nothing else flagged |
| Agent cost, 4 groups (Claude Opus 5.5) | **$1.34** total, 37 steps, ~6 min |
| Per group: tags / articles / favorites / comments | $0.20 / $0.61 / $0.26 / $0.27 |
| Replay + diff speed | ~300 requests/s (1,986 in ~6.5 s, DB reset per session 12 ms) |
| Local 8B model (free) | 0%, and it claimed 100%; Parity measured 0% anyway |

Full numbers: [docs/RESULTS.md](docs/RESULTS.md).

What the recording revealed about the **old** service ([FINDINGS.md](FINDINGS.md),
[docs/OLD-SERVICE-NOTES.md](docs/OLD-SERVICE-NOTES.md)):
- favorite/unfavorite responses include other users' **password hashes** (78 responses)
- Prisma errors with server file paths returned to clients as 500s
- raw JavaScript error messages echoed for bad request bodies

## Run it

Needs Postgres, Redis, Go 1.26, Node 22+, [uv](https://docs.astral.sh/uv/).

```
make setup                      # deps, fetch target, create DBs, store tables
make old                        # old service on :3101 (separate terminal)
uv run parity record --name rw1  # proxy on :3100, simulated users
uv run parity baseline --recording rw1
uv run parity replay --recording rw1 --start      # starts new on :3102
uv run parity report --run <id> --by groups
uv run parity mismatches --run <id> --group tags
uv run parity findings --recording rw1 --out FINDINGS.md
```

Your own service, any language: see [docs/USING.md](docs/USING.md).

Dashboard:

```
make api       # :8077
make worker
cd dashboard && npm install && npm run dev        # :3200
```

Read-only site (what GitHub Pages serves): `uv run --all-extras python scripts/export_static.py`
writes `dashboard/snapshot/`; pushing it rebuilds the site.

Agent (spends API credits; `--local qwen3:8b` runs free on Ollama):

```
ant auth login   # or set ANTHROPIC_API_KEY
uv run parity agent --recording rw1 --group tags --max-usd 5
```

`docker compose up` runs the whole stack. A CI job builds the old service with it and runs the
official RealWorld API tests against it (the 2024 app fails the current spec; see RESULTS). `infra/aws` puts it on
one EC2 host; not applied yet.

Tests: `make test` (Python + Go), `make cov` (coverage: Python 86%, Go recorder 87.5%,
replayer 90.7%), `PARITY_E2E=1 uv run pytest tests/e2e` (milestones against the real old
service).

## Layout

| path | what |
|---|---|
| `engine/` | Go recorder, replayer and outside-API mock |
| `parity/` | Python: diff, noise, analysis, CLI, agent, API |
| `dashboard/` | Next.js: runs, parity per endpoint, trend, diff viewer |
| `targets/realworld/` | old app (fetched), new port, reset script |
| `docs/decisions/` | why noise is learned, how state is reset, how the agent is fenced, why traces are JSONL |
| `docs/DESIGN.md` | problem, definitions, architecture, trust model |

## Stack

Go · Python · Claude API (tool use) · Postgres · Redis + RQ · FastAPI · Next.js ·
Docker · GitHub Actions · Terraform (AWS)

## Contributors

Thanks to everyone who has sent a fix or a feature:
[@kartikbhai23](https://github.com/kartikbhai23) (report formats, SQL Server and
Elasticsearch resets, Postman import) and [@5UM-4N](https://github.com/5UM-4N) (tutorial).
Want to join? Pick a [good first issue](https://github.com/ThiruvarankanM/parity/labels/good%20first%20issue)
and read [CONTRIBUTING.md](CONTRIBUTING.md).
