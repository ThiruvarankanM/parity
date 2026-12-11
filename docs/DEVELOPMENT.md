# Development

How to run Parity from source on the RealWorld example, plus the dashboard, the agent and the tests.

## Run it

Needs Postgres, Redis, Go 1.26, Node 22+, [uv](https://docs.astral.sh/uv/).

```sh
make setup                      # deps, fetch target, create DBs, store tables
make old                        # old service on :3101 (separate terminal)
uv run parity record --name rw1  # proxy on :3100, simulated users
uv run parity baseline --recording rw1
uv run parity replay --recording rw1 --start      # starts new on :3102
uv run parity report --run <id> --by groups
uv run parity mismatches --run <id> --group tags
uv run parity findings --recording rw1 --out FINDINGS.md
```

Your own service, any language: see [USING.md](USING.md).

## Dashboard

```sh
make api       # :8077
make worker
cd dashboard && npm install && npm run dev        # :3200
```

Read-only site (what GitHub Pages serves): `uv run --all-extras python scripts/export_static.py`
writes `dashboard/snapshot/`; pushing it rebuilds the site.

## Agent

Spends API credits; `--local qwen3:8b` runs free on Ollama.

```sh
ant auth login   # or set ANTHROPIC_API_KEY
uv run parity agent --recording rw1 --group tags --max-usd 5
```

## Docker and cloud

`docker compose up` runs the whole stack. A CI job builds the old service with it and runs the
official RealWorld API tests against it (the 2024 app fails the current spec; see [RESULTS.md](RESULTS.md)).
`infra/aws` puts it on one EC2 host; not applied yet.

## Tests

- `make test`: Python + Go
- `make cov`: coverage (Python 86%, Go recorder 87.5%, replayer 90.7%)
- `PARITY_E2E=1 uv run pytest tests/e2e`: milestones against the real old service

## Layout

| path | what |
|---|---|
| `engine/` | Go recorder, replayer and outside-API mock |
| `parity/` | Python: diff, noise, analysis, CLI, agent, API |
| `parity/demo/` | the shop and buggy rewrite behind `parity demo` |
| `dashboard/` | Next.js: runs, parity per endpoint, trend, diff viewer |
| `targets/realworld/` | old app (fetched), new port, reset script |
| `docs/decisions/` | why noise is learned, how state is reset, how the agent is fenced, why traces are JSONL |
| `docs/DESIGN.md` | problem, definitions, architecture, trust model |

## Architecture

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
