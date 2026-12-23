# 0006 Separate quality and database checks

Accepted for Milestone 0.

## Context

A database outage should leave unit checks independently runnable.

## Decision

Run Ruff, strict mypy and pytest unit tests in one GitHub Actions job and integration tests with disposable PostgreSQL in another.

## Consequences

Each job installs locked dependencies and reports its own result.
