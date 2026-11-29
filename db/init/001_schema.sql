BEGIN;

CREATE TABLE customers (
    id integer PRIMARY KEY,
    display_name text NOT NULL CHECK (length(trim(display_name)) > 0)
);

CREATE TABLE orders (
    id integer PRIMARY KEY,
    customer_id integer NOT NULL REFERENCES customers (id),
    status text NOT NULL CHECK (status IN ('processing', 'shipped', 'delivered', 'cancelled')),
    paid_amount_paise integer NOT NULL CHECK (paid_amount_paise >= 0),
    placed_at timestamptz NOT NULL,
    delivered_at timestamptz,
    CHECK ((status = 'delivered') = (delivered_at IS NOT NULL)),
    CHECK (delivered_at IS NULL OR delivered_at >= placed_at)
);

CREATE INDEX orders_customer_id_idx ON orders (customer_id);

CREATE TABLE refund_policies (
    version integer PRIMARY KEY CHECK (version > 0),
    window_days integer NOT NULL CHECK (window_days > 0)
);

COMMIT;
