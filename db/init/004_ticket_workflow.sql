BEGIN;

ALTER TABLE demo_sessions
    ADD COLUMN token_digest bytea UNIQUE CHECK (octet_length(token_digest) = 32),
    ADD COLUMN created_at timestamptz NOT NULL DEFAULT now();

CREATE TABLE support_tickets (
    id uuid PRIMARY KEY,
    session_id uuid NOT NULL REFERENCES demo_sessions (id),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX support_tickets_session_idx ON support_tickets (session_id);

COMMIT;
