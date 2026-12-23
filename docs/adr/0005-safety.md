# 0005 Keep safety decisions deterministic

Accepted for Milestone 0.

## Context

Both user SQL and future agent candidates can have unintended effects.

## Decision

Require the same deterministic safety gates for both sources before controlled execution. Require correctness checks and measured evidence before accepting optimizations.

## Consequences

Agent output cannot authorize execution. These gates are future requirements outside the foundation.
