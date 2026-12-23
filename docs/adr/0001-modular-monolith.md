# 0001 Use a modular monolith

Accepted for Milestone 0.

## Context

The workflow will share validation and database behavior across stages.

## Decision

Keep one deployable FastAPI application served by Uvicorn. Add modules by responsibility as approved work requires them.

## Consequences

Stages can use direct Python calls. Independent deployment would require extraction.
