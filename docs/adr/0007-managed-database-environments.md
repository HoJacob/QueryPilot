# 0007 Use managed database environments

Accepted for FR-004.

## Context

QueryPilot needs controlled PostgreSQL environments for safe, reproducible
optimization. An experiment that creates an index on a shared dataset could
change the baseline for every subsequent request.

## Decision

QueryPilot manages the datasets. Each submission identifies an environment
by ID, such as `auction`. The server checks authorization, rejects unknown or
unauthorized IDs, and resolves the ID through a server-controlled registry.
Connection settings and restricted credentials stay on the server.

Bind each request to its authorized environment. All inspection, execution
and benchmarking tools must use that binding. Preserve an immutable baseline
for each dataset. Run experiments in isolated, disposable environments that
start with the same data and schema as the baseline. Experimental changes
must never affect the baseline or other requests.

## Alternatives considered

- **Hardcode a single database.** This simplifies initial setup but couples
  application code to one dataset and makes switching test fixtures harder.
- **Accept external database connections.** Users could investigate their own
  workloads, but QueryPilot would need to manage external credentials and
  establish isolation and reproducibility for databases it does not control.

## Consequences

Known starting states simplify regression testing and performance comparisons.
New datasets can be registered without changing how tools select a database.
Isolated experiments protect other requests from changes under evaluation.

QueryPilot must maintain reproducible baselines and provision and clean up
experimental environments. The MVP accepts no external database connections,
connection strings or credentials from users or agents.
