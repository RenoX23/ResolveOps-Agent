BEGIN;

CREATE TABLE demo_sessions (
    id uuid PRIMARY KEY,
    customer_id integer NOT NULL REFERENCES customers (id),
    UNIQUE (id, customer_id)
);

-- Pin a ledger entry to the exact customer and full paid amount of its order.
ALTER TABLE orders ADD CONSTRAINT orders_refund_identity_key
    UNIQUE (id, customer_id, paid_amount_paise);

CREATE TABLE mock_refund_ledger (
    session_id uuid NOT NULL,
    order_id integer NOT NULL,
    customer_id integer NOT NULL,
    amount_paise integer NOT NULL CHECK (amount_paise > 0),
    policy_version integer NOT NULL REFERENCES refund_policies (version),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (session_id, order_id),
    FOREIGN KEY (session_id, customer_id) REFERENCES demo_sessions (id, customer_id),
    FOREIGN KEY (order_id, customer_id, amount_paise)
        REFERENCES orders (id, customer_id, paid_amount_paise)
);

COMMIT;
