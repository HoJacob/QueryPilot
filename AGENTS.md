# QueryPilot development

Read [intent](docs/intent.md), [requirements](docs/requirements.md) and the
[ADRs](docs/adr/) before changing behavior. Identify the approved milestone,
requirement IDs and acceptance criteria. Clarify ambiguities that affect safety
or externally visible behavior. Link implementation and tests to the criteria.

Milestone 0 covers infrastructure and GET /health only. FR-001 through FR-004
and later features remain deferred until approved. Preserve the source specs
unless explicitly asked to revise them.

Keep one typed Python 3.12 package under src/querypilot. Add focused modules
as needed. Keep HTTP concerns separate from future optimization decisions.
Use uv and update the lockfile with dependency changes. Document changed
setup or architecture in README.md or a new ADR.

Never execute submitted or agent-generated SQL without deterministic validation
and an authorized isolated execution environment. Preserve original SQL. Require
equivalent safety checks for rewrites and empirical evidence for performance
claims. Keep secrets out of Git. Use only the dedicated test instance for tests.

Run the README verification commands. Add tests for changed behavior and
report actual results, skipped checks and blockers. Avoid unrelated edits.
Obtain approval before machine-level installations, system configuration
changes, commits, pushes or merges.
