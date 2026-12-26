# QueryPilot

QueryPilot aims to investigate PostgreSQL query performance and validate proposed
optimizations with reproducible measurements. Milestone 0 provides the application
shell, isolated databases, tests and CI. The only custom route is `GET /health`.
Query submission, validation, optimization, Claude, React and TPC-H are future work.

See the [intent](docs/intent.md), [requirements](docs/requirements.md) and
[accepted architecture decisions](docs/adr/).

## Local setup

Use uv, Docker with Compose v2 or newer, and a running Docker engine. Run commands
from the repository root. uv selects Python 3.12 from `.python-version` and
installs dependencies into `.venv`. CI uses uv 0.14.0.

On macOS, if Docker Desktop was installed without CLI links, make its bundled
tools available for the current terminal session with
`export PATH="/Applications/Docker.app/Contents/Resources/bin:$HOME/.local/bin:$PATH"`.
Open Docker Desktop and wait for the engine to start.

```sh
uv sync --locked
cp -n .env.example .env
docker compose --profile test up -d --wait
docker compose --profile test ps
uv run --locked uvicorn querypilot.main:create_app --factory --reload
```

The example credentials are for disposable local use only. Keep both passwords
distinct and keep .env out of Git. PostgreSQL reads its bootstrap password when
initializing an empty data directory. Editing .env alone won't change an existing
role's password. Set QUERYPILOT_APP_NAME to override the default title.

In another terminal run `curl -i http://127.0.0.1:8000/health`. Expect HTTP 200
and `{"status":"ok"}`. This checks application liveness only. The API and unit
tests can run without Docker. Stop Uvicorn with Ctrl-C.

## Databases

| Compose service | Local address | Database and role | Storage |
| --- | --- | --- | --- |
| postgres | 127.0.0.1:5433 | querypilot_dev | Named volume |
| postgres-test | 127.0.0.1:5434 | querypilot_test | In memory |

Use `docker compose up -d --wait` for development alone. To stop both containers
run `docker compose --profile test down`. This keeps the development volume and
discards test data. These bootstrap roles are for local infrastructure only.

## Verification

```sh
uv lock --check
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src tests
uv run --locked pytest tests/unit
uv run --locked --env-file .env pytest tests/integration
uv run --locked --env-file .env pytest
```

The integration fixture requires QUERYPILOT_TEST_PASSWORD explicitly in the
process environment. The commands above load it from .env. The fixture fixes
the test address, role and database and never falls back to development settings.
CI runs independent quality and integration jobs on pull requests and pushes to main.

## Development

Application code lives in `src/querypilot`. Keep changes tied to approved
acceptance criteria. Use `uv add` or `uv add --dev` for dependencies and review
pyproject.toml and uv.lock together. See [AGENTS.md](AGENTS.md) for conventions.

## SQL validation and future database safeguards

FR-002 rejects embedded NUL characters before parsing. FR-003 checks the parsed
statement tree without connecting to PostgreSQL. It rejects standalone VALUES,
TABLESAMPLE at any depth and explicit operator schemas outside pg_catalog.
Nested VALUES and set operations remain eligible for the same safety checks.
Standard TRIM syntax maps to pg_catalog.btrim, ltrim or rtrim.

Standalone TABLE rejection is deferred. The parser represents TABLE and an
equivalent SELECT * with the same tree structure. A future check could use
pglast.scan on the original SQL and the root relation's source position to
identify TABLE syntax without matching keywords in comments or literals.

### FR-004 environment requirements (planned)

AST checks alone cannot guarantee read-only execution. Before executing either
submitted SQL or generated rewrites, require the following controls.

- Use an authorized isolated database and a restricted, non-owner role with
  only necessary read and execution privileges. Deny object creation, including
  temporary objects, and access to untrusted schemas and objects.
- Fix the search_path to trusted schemas with pg_catalog first. Review views,
  extensions and other objects reachable through approved relations.
- Verify resolved functions and operators, including overloads and argument
  types. Ordinary arithmetic and comparisons can resolve to custom operators.
  Check explicit and implicit casts, custom types and their conversion and I/O
  functions. A permitted name alone does not establish safe behavior.
- Enforce read-only transactions and bound statement time, lock waits, memory,
  temporary storage, concurrency and result sizes.

See PostgreSQL 17 documentation on [schemas](https://www.postgresql.org/docs/17/ddl-schemas.html),
[operator resolution](https://www.postgresql.org/docs/17/typeconv-oper.html),
[function resolution](https://www.postgresql.org/docs/17/typeconv-func.html)
and [transaction access modes](https://www.postgresql.org/docs/17/sql-set-transaction.html).
