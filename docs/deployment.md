# Deploy the ResolveOps console

The container serves the Vite build and FastAPI from one origin. PostgreSQL
holds sessions, tickets, workflow checkpoints, and the simulated ledger.
The public configuration runs the four curated scenarios with preset intake.
It requires no hosted-model key and makes no hosted model calls.

## Local run

```sh
docker compose up --build --wait
```

Open `http://localhost:8000`. The application port is bound to loopback.
PostgreSQL stays on the internal Compose network. The credentials in the
Compose file are disposable local defaults. When upgrading an existing
Phase 3 volume, apply migration 005 before starting the app:

```sh
docker compose up -d --wait db
docker compose exec -T db psql -X -U resolveops -d resolveops -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/005_public_demo.sql
docker compose up --build --wait
```

For native development, build the web app with `npm ci` and `npm run build`
under `web/`, set `RESOLVEOPS_WEB_ROOT` to its `dist` directory, and use
the FastAPI launch command in the README. Set `RESOLVEOPS_PUBLIC_DEMO=1`
to exercise the same request boundaries as the release.

## Public deployment

1. Create a dedicated, empty PostgreSQL database with a direct TLS connection.
   Use PostgreSQL 17 or 18. Neon is one option. Copy the direct connection
   string from the database dashboard and disable pooling for this string.
   Keep TLS enabled, such as with `sslmode=require`.
   Startup migration locks are scoped to a database session.
2. Verify that `main` points at the audited candidate. In Render, create a
   Blueprint from `RenoX23/ResolveOps-Agent` and set `RESOLVEOPS_DSN` in the
   secret field.
   Use the Docker runtime defined in `render.yaml`. The startup step applies
   each migration once, then starts the console and API. Automatic deploys are
   disabled. For later releases, use **Manual Deploy → Deploy a specific
   commit** and select the audited revision. [Render deploy controls](https://render.com/docs/deploys#deploying-a-specific-commit)
3. After deployment, check `/health` and open the assigned URL. Run a status
   lookup, approve and reject in separate browser sessions, inspect the trace,
   verify reload recovery, and confirm the public route rejects off-preset
   submissions. Record the deployed commit and verified URL with the release.

The configured free web service sleeps after periods of inactivity, so the
first visit can take longer. Use a dedicated durable database for the demo.
Render's free PostgreSQL database expires after 30 days. [Render free service limits](https://render.com/docs/free)

Public writes are limited to 12 new sessions per database minute and 20
ticket submissions plus 20 decision attempts per demo session. A demo
session expires after 24 hours. Monitor database storage as usage grows.

For rollback, redeploy the previous known-good image revision. This release's
schema upgrade is additive. Leave the schema in place to preserve pending
decisions and ledger records. If the app fails readiness, check the deploy log
and verify that the database role can initialize the isolated schema.
