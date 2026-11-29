DO $verify$
BEGIN
    IF (SELECT count(*) FROM customers) <> 12
       OR (SELECT count(*) FROM orders) <> 60 THEN
        RAISE EXCEPTION 'Unexpected seed counts';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM refund_policies WHERE version = 1 AND window_days = 14
    ) THEN
        RAISE EXCEPTION 'Policy v1 is missing or differs from the documented window';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM customers
        LEFT JOIN orders ON orders.customer_id = customers.id
        GROUP BY customers.id
        HAVING count(*) FILTER (
            WHERE status = 'delivered' AND paid_amount_paise > 0
              AND delivered_at BETWEEN TIMESTAMPTZ '2026-01-21 00:00:00+00' - INTERVAL '336 hours'
                                   AND TIMESTAMPTZ '2026-01-21 00:00:00+00'
        ) <> 1
        OR count(*) FILTER (
            WHERE status = 'delivered' AND paid_amount_paise > 0
              AND delivered_at < TIMESTAMPTZ '2026-01-21 00:00:00+00' - INTERVAL '336 hours'
        ) <> 1
        OR count(*) FILTER (WHERE status = 'shipped' AND paid_amount_paise > 0) <> 1
        OR count(*) FILTER (WHERE status = 'processing' AND paid_amount_paise = 0) <> 1
        OR count(*) FILTER (WHERE status = 'cancelled' AND paid_amount_paise = 0) <> 1
    ) THEN
        RAISE EXCEPTION 'A demo customer is missing a required order example';
    END IF;
END
$verify$;

SELECT 'Foundation seed verified' AS result;
