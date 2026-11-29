# ResolveOps-Agent

[Open the live Support Console](https://resolveops-agent.vercel.app/)

ResolveOps-Agent is a portfolio project for investigating synthetic e-commerce
support tickets. The planned console will let visitors look up an order, check a
refund against a documented policy, and approve or reject a simulated refund
while inspecting the evidence and workflow trace.

## Current milestone

The Support Console runs a bounded LangGraph workflow over 60 synthetic orders.
It shows the order, refund policy decision, and redacted trace from the API.
Pending approvals survive a reload or server restart. The app revalidates the
order and policy before an approved mock refund is recorded.

![ResolveOps console showing a pending simulated refund, order evidence, and workflow trace](docs/console-preview.webp)

Hosted intake passed 32 of 36 paired synthetic cases, versus 23 for the
deterministic baseline. The [scorecard](docs/evaluation.md#results) describes
the methodology, observed failures, and measured latency.

## Run the console

With Docker and Compose available:

```sh
docker compose up --build --wait
```

Open `http://localhost:8000`. Choose **Refund review**, run the ticket,
and inspect the receipt before approving or rejecting. Other presets cover
delivery status, policy denial, and escalation. The console handles synthetic
data and simulated refunds. Use **New demo** to try the other decision in a
fresh session. See the [deployment runbook](docs/deployment.md)
for volume upgrades, configuration, and public hosting.

## Database setup

With Docker and Compose available, run from the repository root:

```sh
docker compose up -d --wait db
docker compose exec -T db psql -U resolveops -d resolveops -v ON_ERROR_STOP=1 -f /checks/verify.sql
```

Initialization runs when the database volume is first created. The database
stays inside the Compose network. Its built-in credentials are for disposable
local development only. Stop the service with `docker compose down`.

With an existing PostgreSQL installation, point `psql` at a fresh, disposable
database using its usual connection settings and run:

```sh
psql -X -v ON_ERROR_STOP=1 -f db/init/001_schema.sql -f db/init/002_seed.sql -f db/init/003_session_ledger.sql -f db/init/004_ticket_workflow.sql -f db/init/005_public_demo.sql -f db/checks/verify.sql
```

For an existing Compose volume, start only the database with
`docker compose up -d --wait db`. Apply missing scripts once and in order:

```sh
docker compose exec -T db psql -X -U resolveops -d resolveops -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/003_session_ledger.sql
docker compose exec -T db psql -X -U resolveops -d resolveops -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/004_ticket_workflow.sql
docker compose exec -T db psql -X -U resolveops -d resolveops -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/005_public_demo.sql
```

## Run the API locally

Install `requirements.txt` in a Python 3.11 virtual environment. Set
`RESOLVEOPS_DSN` to a seeded PostgreSQL database reachable from your shell,
then run `python -m uvicorn --app-dir src resolveops.api:create_app --factory`.
Use a native PostgreSQL database for this host command. The Compose database
has no published host port. The API initializes its checkpoint tables on
startup, so the local database role needs schema creation privileges.

Open `http://127.0.0.1:8000/docs` to try the workflow:

1. Call `POST /sessions` and authorize with the returned bearer token.
2. Call `POST /tickets` with `{"text":"status #1001"}` for an order lookup,
   `{"text":"refund #1002"}` for an expired refund, or
   `{"text":"refund #1001"}` for a refund that requires approval.
3. Use the returned ticket ID to read the status with `GET /tickets/{ticket_id}`
   or send `{"decision":"approve"}` or `{"decision":"reject"}` to
   `POST /tickets/{ticket_id}/decision`.

Each bearer token grants access only to its own synthetic session for 24 hours.
An identical repeat decision returns the stored result. A conflicting decision
returns HTTP 409. To demonstrate restart recovery, stop and restart the API
before approving a pending refund, using the same database and session token.

The default intake mode is `preset`. To opt in to hosted inference, set
`RESOLVEOPS_INTAKE=groq` and provide `GROQ_API_KEY` as a process environment
variable. Use synthetic text in this mode because the ticket text is sent to
Groq. The application stores only the workflow outcome and redacted trace.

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
database initialized with all five SQL scripts and run `python -m pytest`.
API tests commit synthetic sessions, tickets, and checkpoint rows while testing
restart recovery, so use a disposable database.

With the Compose app running, run `npm ci`,
`npm exec -- playwright install chromium`, and `npm run test:e2e` from
`web/` to verify the browser workflow. Frontend checks are `npm run lint`
and `npm run build`.

See the [support policy and workflow](docs/refund-policy.md) for supported cases
and the [evaluation and scorecard](docs/evaluation.md) for evidence and
reproduction commands.
