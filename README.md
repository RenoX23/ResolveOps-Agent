# ResolveOps-Agent

ResolveOps-Agent is a portfolio project for investigating synthetic e-commerce
support tickets. The planned console will let visitors look up an order, check a
refund against a documented policy, and approve or reject a simulated refund
while inspecting the evidence and workflow trace.

## Current milestone

The support backend includes a deterministic refund policy, typed order reads,
and database constraints for a session-scoped mock ledger. The PostgreSQL
fixtures include 60 synthetic orders. The agent, approval workflow, console,
evaluation scorecard, and public demo are subsequent milestones.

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
psql -X -v ON_ERROR_STOP=1 -f db/init/001_schema.sql -f db/init/002_seed.sql -f db/init/003_session_ledger.sql -f db/checks/verify.sql
```

For an existing Phase 0 Compose volume, apply the new schema once:

```sh
docker compose exec -T db psql -X -U resolveops -d resolveops -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/003_session_ledger.sql
```

## Backend checks

With Python 3.11 in an active virtual environment:

```sh
python -m pip install -r requirements-dev.txt
python -m ruff check .
python -m ruff format --check .
python -m mypy src tests
python -m pytest -m "not postgres"
```

To run the full suite, set `RESOLVEOPS_TEST_DSN` to a disposable PostgreSQL
database initialized with the three SQL scripts and run `python -m pytest`.
PostgreSQL integration tests create unique session records and roll back their
writes. The Compose database has no published host port.

See the [support policy and workflow](docs/refund-policy.md) for supported cases
and release expectations.
