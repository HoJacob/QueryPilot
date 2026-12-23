# 0004 Separate infrastructure and application behavior

Accepted for Milestone 0.

## Context

Tests must run without risking development data.

## Decision

Run Python locally and PostgreSQL in Compose. Use separate loopback ports, roles, credentials and storage for development and tests. Keep connectivity checks in integration tests and /health independent of PostgreSQL.

## Consequences

Integration tests need explicit configuration. Test storage is disposable. Liveness says nothing about database readiness.
