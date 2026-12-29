# QueryPilot

QueryPilot aims to investigate PostgreSQL query performance and validate proposed
optimizations with reproducible measurements. `GET /health` checks application
liveness without a database. `POST /queries` requires a registered environment
and the original SQL, for example:

```json
{"environment_id": "auction", "query": "SELECT name FROM items;"}
```

A successful response contains the request UUID, resolved environment ID,
unchanged query and status `received`. This confirms validation only. No
submitted query is executed and no performance measurements are collected.
Invalid submissions, unknown environments and semantic failures return 422.
Unauthorized objects return 403. Database availability or session verification
failures return 503. Do not send connection settings or credentials.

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

## Managed auction dataset

The [FR-004 auction baseline](datasets/auction/README.md) includes the schema,
deterministic seed, initialization safeguards and example queries. The integration
suite loads it twice on the dedicated test instance and rolls both loads back.
Starting Compose does not install the dataset into an existing database.

## Restricted auction reader

See [reader provisioning](database/roles/README.md) for the separate owner
operation, database-wide PUBLIC privilege changes and dedicated test procedure.
Automated tests provision only the isolated test service. They generate a
temporary reader password if QUERYPILOT_TEST_READER_PASSWORD is absent.

## Reader connection lifecycle

FR-004's `open_connection(environment, settings)` takes a registry-resolved
environment and uses QUERYPILOT_READER_PASSWORD for the restricted reader.
The password is required only when connecting. Before yielding the connection,
the helper checks the database, login and active roles, read-only transaction,
effective search path (pg_catalog, then the configured schema), 10-second
statement timeout and 2-second lock timeout. Leaving the context closes the
session even on errors. The query route checks syntax, safety and environment
registration before connecting, verifies relation permissions through catalog
lookups, then prepares the submitted SQL without executing it.
Integration tests explicitly supply the dedicated test endpoint and reader secret.
