# Contributing

Thanks for helping. Small PRs are the easiest to review, and issues labelled
[good first issue](https://github.com/ThiruvarankanM/parity/labels/good%20first%20issue)
are a good place to start.

## Set up

Needs Go 1.26, Python 3.12+ with [uv](https://docs.astral.sh/uv/), Postgres, and Node 22 for the dashboard.

```
git clone https://github.com/ThiruvarankanM/parity && cd parity
uv sync --all-extras
make test PG_URL=postgresql://postgres@localhost:5432    # Python + Go
make lint
```

Python tests create and drop a `parity_test` database on the Postgres in `PG_URL`.
The engine rebuilds itself into `.parity/bin` when Go files change.

Dashboard: `cd dashboard && npm ci && npm run typecheck && npx playwright test`.

## Where things live

| you want to | look at |
|---|---|
| add a reset preset | `parity/resets.py`, `tests/test_resets.py` |
| import a new traffic format | `parity/importer.py` |
| compare a new body type | `parity/normalize.py`, `parity/differ.py` |
| change recording or replay | `engine/internal/recorder`, `engine/internal/replayer` |
| add an agent tool | `parity/agent/tools.py` |
| add an example target | `targets/<name>/parity.yaml` (see `targets/gotify`) |

How the pieces fit: [docs/DESIGN.md](docs/DESIGN.md). Config reference: [docs/USING.md](docs/USING.md).

## Pull requests

**Comment on the issue first** ("I'd like to take this"), so two people don't do the same
work. Wait for a reply before starting anything that isn't labelled good first issue.

- One change per PR, with a test that fails without it.
- `make lint` and `make test` pass.
- Keep code plain: short functions, no comments unless the logic needs one.
- Update `docs/USING.md` when you add config, and `CHANGELOG.md` under "Unreleased".
- Never commit recordings with real user data, API keys or `.env` files.

AI tools are welcome, but you own the PR: run the tests yourself, check every command you
put in docs actually works, and be ready to explain the change. PRs that don't pass CI,
duplicate an open PR, or were clearly never run get closed with a short note.

Agent runs spend API credits. Tests never call the Claude API; keep it that way.

## Reporting bugs

Open an issue with the config (secrets removed), the command, and what `parity report`
or `parity mismatches` printed. Security problems: see [SECURITY.md](SECURITY.md).

By contributing you agree your work is released under the [MIT license](LICENSE) and that
you follow the [code of conduct](CODE_OF_CONDUCT.md).
