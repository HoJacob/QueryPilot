# 0002 Use a locked Python source layout

Accepted for Milestone 0.

## Context

Local systems may have multiple Python installations.

## Decision

Use Python 3.12, uv, pyproject.toml, uv.lock and an installed src/querypilot package. Load settings with pydantic-settings.

## Consequences

Local and CI checks use the same dependency resolution. Dependency changes require lockfile review.
