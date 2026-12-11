<div align="center">

<img src="docs/img/logo.png" alt="Parity logo" width="120">

# Parity

### Port a backend to a new language. Prove it behaves the same.

Record real traffic from the old service, replay it against the new one,<br>
and see every response that changed, down to the JSON field.

[![ci](https://github.com/ThiruvarankanM/parity/actions/workflows/ci.yml/badge.svg)](https://github.com/ThiruvarankanM/parity/actions/workflows/ci.yml)
[![release](https://img.shields.io/github/v/release/ThiruvarankanM/parity)](https://github.com/ThiruvarankanM/parity/releases)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Go 1.26](https://img.shields.io/badge/go-1.26-00ADD8.svg)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB.svg)

[**▶ Demo video**](https://youtu.be/6obhjHkeyqI) ·
[**Live results**](https://thiruvarankanm.github.io/parity/) ·
[**Tutorial**](docs/TUTORIAL.md) ·
[**Docs**](docs/USING.md)

<img src="docs/img/demo.gif" alt="Parity scoring a FastAPI port of an Express app: 24.8% before the agent, 100% after" width="820">

</div>

## Why Parity?

AI can rewrite a service in another language in minutes. Nobody can trust the result.
Code review misses small changes: a price that becomes a string, a 404 that becomes a 200,
a total that loses its rounding. Your users won't miss them.

Parity treats the **old service as the spec**. It replays what real users did and scores the
new service per endpoint, so "the port looks right" becomes **"the port is 100% the same, on 1,986 real requests."**

## Watch the demo

<div align="center">

<a href="https://youtu.be/6obhjHkeyqI"><img src="docs/img/video-thumbnail.png" alt="Watch the Parity demo on YouTube" width="720"></a>

**[▶ Watch on YouTube](https://youtu.be/6obhjHkeyqI)** · 90 seconds · a rewrite scores 38.9%, Parity shows the 3 bugs, the fix reaches 100%

</div>

## Try it in one minute

Needs Go 1.26+ and a running Postgres. No config needed.

```sh
uv tool install git+https://github.com/ThiruvarankanM/parity
parity demo
```

It starts a small shop API and a rewrite of it with 3 hidden bugs, records 36 requests and
replays them against both. The rewrite scores **38.9%**, and Parity shows each bug:

```text
GET /products/1
  type     $.price: 49.99 -> '49.99'
GET /products/99
  status   $: 404 -> 200
POST /carts
  value    $.total: 239.89 -> 239.89000000000001
```

Fix the bugs in `parity-demo/new_app.py`, run the replay command it prints, and watch it reach **100%**.

<sub>Postgres not on `localhost:5432`? Pass `--store postgresql://...` or set `PARITY_STORE`.</sub>

## How it works

| | Step | What happens |
|:-:|---|---|
| 1 | **Record** | A Go proxy in front of the old service saves every request and response, grouped into user sessions. |
| 2 | **Baseline** | Replay against the old service twice. What differs (timestamps, tokens) is noise, learned per field. |
| 3 | **Replay** | Reset both databases, replay each session in order, map ids and tokens from old to new. |
| 4 | **Diff** | Compare status, headers and body. Each request gets `match`, `mismatch`, `accepted`, `flaky` or `error`. |
| 5 | **Port** *(optional)* | A Claude agent fixes one endpoint group at a time until it matches. It can't fake a match: writes containing recorded data are rejected. |

## Use it on your own service

Your services can be in any language. Parity only talks to them over the network.

```sh
uv tool install git+https://github.com/ThiruvarankanM/parity@v0.2.0
```

Tell it where the old and new services run and how to reset them, in `parity.yaml`:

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

New here? The [15-minute tutorial](docs/TUTORIAL.md) walks through it. Full examples: [targets/django-todo](targets/django-todo) (Django → FastAPI, small) and [targets/gotify](targets/gotify) (Go → Jac).

## What it handles

| | |
|---|---|
| **Protocols** | REST/JSON, GraphQL (scored per operation), gRPC (no `.proto` needed), WebSocket, SSE |
| **Bodies** | JSON, HTML, XML/SOAP, text, binary (by hash) |
| **Traffic** | live recording proxy, HAR, GoReplay, access logs, OpenAPI/Swagger, live shadow mode |
| **State** | resets for Postgres, MySQL, SQLite, MongoDB, Redis, Docker, Compose, HTTP or any command |
| **Sessions** | cookies, CSRF tokens, issued ids and tokens mapped from old to new |
| **Outside APIs** | recorded once, mocked on replay |
| **Privacy** | emails, card numbers and chosen fields replaced with consistent fakes |
| **CI** | `uses: ThiruvarankanM/parity@v0.2.0` fails a PR when parity drops |

## Results

Porting the RealWorld "Conduit" API from **Express + Prisma (Node.js)** to **FastAPI (Python)**:

| | |
|---|---|
| Final parity | **100%** on 1,986 recorded requests (65 reviewed, accepted differences) |
| Unseen recording | **99.8%** on 638 requests the agent never saw |
| False alarms, old vs itself | **0** of 1,986 |
| Deliberately broken copy | **4 of 4** mutated endpoints caught |
| Agent cost (Claude Opus 5.5) | **$1.34** total, ~6 minutes |
| Replay speed | ~300 requests/s |
| Local 8B model | claimed 100%; Parity measured **0%** |

It also found bugs in the **old** service, like responses leaking other users' **password hashes**.
See [FINDINGS.md](FINDINGS.md) and [docs/RESULTS.md](docs/RESULTS.md).

A smaller **Django → FastAPI** port went from **9.6%** to **100%** on 199 requests: Parity caught
4 bugs, including blank titles being saved. See [targets/django-todo](targets/django-todo).

<details>
<summary><b>Why not just write tests?</b></summary>

- **Tests check what you thought of.** Recorded traffic checks what users actually do,
  including the odd requests nobody wrote a test for.
- **The old service is the spec.** Tests written with the port can be wrong in the same way
  as the port. Replay compares against behaviour that already works in production.
- **Shape is not behaviour.** An OpenAPI schema passes when the sort order, an error
  message or a status code changes. Parity compares every value, and learns which values
  (timestamps, tokens) are allowed to differ.

</details>

## Contributing

Thanks to [@kartikbhai23](https://github.com/kartikbhai23) (report formats, SQL Server and
Elasticsearch resets, Postman import) and [@5UM-4N](https://github.com/5UM-4N) (tutorial).

Want to join? Pick a [good first issue](https://github.com/ThiruvarankanM/parity/labels/good%20first%20issue),
read [CONTRIBUTING.md](CONTRIBUTING.md), and see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) to run it from source.

**Built with** Go · Python · Postgres · Claude API · FastAPI · Next.js · Docker · GitHub Actions

<div align="center">

MIT licensed · If Parity saved you a bad deploy, a ⭐ helps others find it.

</div>
