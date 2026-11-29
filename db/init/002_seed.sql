BEGIN;

INSERT INTO customers (id, display_name)
SELECT id, 'Demo Customer ' || id
FROM generate_series(1, 12) AS ids(id);

INSERT INTO refund_policies (version, window_days) VALUES (1, 14);

-- Fixed seed timestamps keep fixtures reproducible. Evaluations use a fixed clock;
-- the hosted demo will create session fixtures relative to the server clock.
WITH seed AS (
    SELECT id, ((id - 1001) / 5) + 1 AS customer_id, (id - 1001) % 5 AS example
    FROM generate_series(1001, 1060) AS ids(id)
)
INSERT INTO orders (id, customer_id, status, paid_amount_paise, placed_at, delivered_at)
SELECT id,
       customer_id,
       (ARRAY['delivered', 'delivered', 'shipped', 'processing', 'cancelled'])[example + 1],
       CASE WHEN example IN (3, 4) THEN 0 ELSE 49900 + 2500 * (id - 1001) END,
       TIMESTAMPTZ '2026-01-01 00:00:00+00',
       CASE example
           WHEN 0 THEN TIMESTAMPTZ '2026-01-20 00:00:00+00'
           WHEN 1 THEN TIMESTAMPTZ '2026-01-03 00:00:00+00'
       END
FROM seed;

COMMIT;
