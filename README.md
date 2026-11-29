# ResolveOps-Agent

ResolveOps-Agent is a portfolio project for investigating synthetic e-commerce
support tickets. The planned console will let visitors look up an order, check a
refund against a documented policy, and approve or reject a simulated refund
while inspecting the evidence and workflow trace.

## Current milestone

The foundation defines the policy and provides a PostgreSQL schema with 60
synthetic orders. The agent, approval workflow, console, evaluation scorecard,
and public demo are subsequent milestones.

## Start the foundation

With Docker and Compose available, run from the repository root:

```sh
docker compose up -d --wait
docker compose exec -T db psql -U resolveops -d resolveops -v ON_ERROR_STOP=1 -f /checks/verify.sql
```

Initialization runs when the database volume is first created. The database
stays inside the Compose network. Its built-in credentials are for disposable
local development only. Stop the service with `docker compose down`.

With an existing PostgreSQL installation, point `psql` at a fresh, disposable
database using its usual connection settings and run:

```sh
psql -X -v ON_ERROR_STOP=1 -f db/init/001_schema.sql -f db/init/002_seed.sql -f db/checks/verify.sql
```

See the [support policy and workflow](docs/refund-policy.md) for supported cases
and release expectations.
