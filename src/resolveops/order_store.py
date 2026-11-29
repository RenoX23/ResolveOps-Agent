from uuid import UUID

from psycopg import Connection
from psycopg.rows import DictRow, TupleRow, class_row

from resolveops.policy import OrderEvidence, RefundPolicy


def read_order(
    connection: Connection[TupleRow] | Connection[DictRow],
    *,
    session_id: UUID,
    order_id: int,
    lock: bool = False,
) -> OrderEvidence | None:
    """Read evidence for an order using a session ID established by the server."""
    if not 1 <= order_id <= 2_147_483_647:
        return None
    with connection.cursor(row_factory=class_row(OrderEvidence)) as cursor:
        query = """
            SELECT orders.id AS order_id, orders.status, orders.paid_amount_paise,
                   orders.placed_at, orders.delivered_at,
                   ledger.order_id IS NOT NULL AS refund_recorded
            FROM demo_sessions AS session
            JOIN orders ON orders.customer_id = session.customer_id
            LEFT JOIN mock_refund_ledger AS ledger
              ON ledger.session_id = session.id AND ledger.order_id = orders.id
            WHERE session.id = %s AND orders.id = %s
            """
        cursor.execute(
            query + (" FOR SHARE OF orders" if lock else ""), (session_id, order_id)
        )
        return cursor.fetchone()


def read_refund_policy(
    connection: Connection[TupleRow] | Connection[DictRow],
    *,
    version: int,
    lock: bool = False,
) -> RefundPolicy | None:
    """Read the server-selected policy version without choosing a fallback."""
    with connection.cursor(row_factory=class_row(RefundPolicy)) as cursor:
        query = "SELECT version, window_days FROM refund_policies WHERE version = %s"
        cursor.execute(query + (" FOR SHARE" if lock else ""), (version,))
        return cursor.fetchone()
