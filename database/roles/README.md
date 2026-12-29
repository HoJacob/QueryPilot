# FR-004 restricted auction reader

Step 4.4.1 implements the restricted login for the managed dataset in
[ADR-0007](../../docs/adr/0007-managed-database-environments.md). Provisioning
is a separate owner operation after [dataset installation](../../datasets/auction/README.md).
The application does not load credentials or connect in this step.

## When to provision

Use only an exclusively managed PostgreSQL 17 cluster matching the QueryPilot
Compose layout. Never use a shared instance. Confirm the local port mapping,
database owner, installed dataset and absence of unrelated users and applications.
Use an exclusive maintenance window. The administrative utility requires the
local bootstrap administrator, a SCRAM-authenticated TCP connection and the
locked Psycopg/libpq environment. Run from the repository root.

| Explicit target | Loopback port | Database and owner | Owner variable | Reader variable |
| --- | ---: | --- | --- | --- |
| dev | 5433 | querypilot_dev | POSTGRES_PASSWORD | QUERYPILOT_READER_PASSWORD |
| test | 5434 | querypilot_test | QUERYPILOT_TEST_PASSWORD | QUERYPILOT_TEST_READER_PASSWORD |

Use distinct, high-entropy secrets in a secret manager or a private, ignored
.env file with owner-only permissions. Never paste passwords into SQL, shell
arguments, issue reports or CI output. Keep shell tracing and verbose database
statement logging off. libpq generates a salted SCRAM verifier client-side.
Treat stored verifiers and administrative logs as sensitive.

Only when explicitly installing the role in a prepared development database:

```sh
uv run --locked --env-file .env python -m scripts.provision_reader dev
```

For a manually prepared dedicated test dataset use the same command with
`test` and explicit test credentials. Automated integration tests require an
initially clean test service, so do not manually provision their target first.
Never run the SQL file alone. The utility verifies the endpoint and identities,
performs the grants and password setup in one transaction, then verifies a
fresh reader login after commit. A login failure after commit leaves the
restricted configuration in place. Correct the supplied credential and retry.
Repeated runs check existing privileges without resetting passwords or
attempting repairs. Investigate drift as the owner. Rotation is a separate
administrative operation.

## Effective policy

- The non-owner login has CONNECT, USAGE on auction and SELECT on users,
  items, categories, bids and item_categories without grant options. No default
  grants on future tables. New objects require review.
- No administrative attributes, role memberships, schema creation or temporary
  tables. The reader defaults to read-only transactions and pg_catalog followed
  by auction. Sessions can override these defaults. Object permissions enforce
  table protection even when transactions are writable.
- On initial creation, PUBLIC loses CONNECT, CREATE and TEMPORARY on the
  selected database and USAGE and CREATE on its public schema. This affects
  **every role** relying on those grants. Such roles could lose the ability
  to reconnect, make temporary tables or use public objects. Existing sessions
  are not disconnected. Owner privileges and explicit reader connectivity
  remain. The utility refuses unrelated user roles, extra application schemas,
  nonstandard extensions, application routines and unexpected object grants.
- Ordinary metadata access remains available. Catalog visibility can reveal
  object names. The login is cluster-wide. This operation leaves privileges
  on postgres and template databases and pg_hba.conf unchanged. Restrict
  other database connections with host authentication rules before wider use.
  Never assume that a schema or search path provides isolation.
- Treat the server, administrator, system catalogs and built-in routines as
  trusted. SQL permissions alone do not prevent every side effect, including
  advisory locks, large-object operations or expensive queries. Changes to
  PUBLIC grants and privileged functions require ongoing review. Future
  application sessions still need validation, read-only controls and limits.

## Automated verification

```sh
docker compose --profile test up -d --wait postgres-test
uv run --locked --env-file .env pytest tests/integration
```

Tests require the test administrator password. If the test reader variable is
absent, the fixture generates a random credential for that run. An explicitly
blank or reused credential fails. Neither credential falls back to development.
CI generates and masks both independently and starts a loopback-only container.

Run serially on an exclusive, disposable test instance with stock PUBLIC
permissions. A separate login needs committed objects. The module fixture
checks the target, loads the reviewed scripts and commits the test setup.
Reader probes use rollback-only writable transactions and require SQLSTATE
42501. The suite verifies fingerprints and integrity, checks fixture identities,
removes fixture objects without CASCADE, restores the initial effective PUBLIC
grants and checks the clean state. If interrupted, inspect the dedicated test
instance before retrying. An unexpected role or schema blocks setup.
