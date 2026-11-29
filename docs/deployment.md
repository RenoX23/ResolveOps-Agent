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

The [public console](https://resolveops-agent.vercel.app/) runs audited
revision `513e695`. On 29 November 2026, `/health` returned `ok` and the
six browser checks passed against the production URL.

1. Create a dedicated, empty PostgreSQL database with a direct TLS connection.
   Use PostgreSQL 17 or 18. Neon is one option. Copy the direct connection
   string from the database dashboard and disable pooling for this string.
   Keep TLS enabled, such as with `sslmode=require`.
   Startup migration locks are scoped to a database session.
2. Set `RESOLVEOPS_DSN` in your local process and initialize the empty
   PostgreSQL database from the repo root. The migration command is idempotent.

   ```sh
   PYTHONPATH=src python -m resolveops.bootstrap db/init
   ```

3. Import the audited revision of `RenoX23/ResolveOps-Agent` into Vercel.
   Use the repository root, Node.js 24, and the FastAPI preset. In Vercel
   project settings add `RESOLVEOPS_DSN` as a sensitive environment variable
   for the target deployment. The configured build compiles the console and
   packages it alongside `src/app.py`. Keep Preview disconnected from the
   production database or provision a separate database for it.
   [Vercel FastAPI deployment](https://vercel.com/docs/frameworks/backend/fastapi)
4. After deployment, check `/health` and open the assigned URL. Run a status
   lookup, approve a refund, use **New demo** to try rejection, inspect the trace,
   verify reload recovery, and confirm the public route rejects off-preset
   submissions. Record the deployed commit and verified URL with the release.

Vercel runs the application on its Python runtime. PostgreSQL remains the
source of truth for pending approvals, session limits, and ledger entries.

Public writes are limited to 12 new sessions per database minute and 20
ticket submissions plus 20 decision attempts per demo session. A demo
session expires after 24 hours. Monitor database storage as usage grows.

For rollback, restore the previous known-good Vercel deployment. This release's
schema upgrade is additive. Leave the schema in place to preserve pending
decisions and ledger records. If the app fails readiness, check the deploy log
and verify that the database role can initialize the isolated schema.
