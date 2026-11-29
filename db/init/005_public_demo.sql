BEGIN;

ALTER TABLE demo_sessions
    ADD COLUMN tickets_used integer NOT NULL DEFAULT 0 CHECK (tickets_used >= 0),
    ADD COLUMN decisions_used integer NOT NULL DEFAULT 0 CHECK (decisions_used >= 0);

CREATE TABLE public_demo_limits (
    scope text PRIMARY KEY,
    minute_started timestamptz NOT NULL,
    used integer NOT NULL CHECK (used > 0)
);

COMMIT;
