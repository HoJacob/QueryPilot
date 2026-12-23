# 0003 Use PostgreSQL 17 and Psycopg 3 directly

Accepted for Milestone 0.

## Context

Future investigations need PostgreSQL-specific metadata and execution plans.

## Decision

Use synchronous Psycopg 3 and pair PostgreSQL 17 with pglast 7. Verify the embedded parser major before upgrades.

## Consequences

Parser and server patch versions may differ. Keep blocking calls off async event loops and revisit concurrency when workloads are known.
