import os
from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import uuid4

import psycopg
import pytest
from psycopg import Connection
from psycopg.errors import CheckViolation, ForeignKeyViolation, UniqueViolation
from psycopg.rows import TupleRow

from resolveops.order_store import read_order, read_refund_policy
from resolveops.policy import RefundDecision, evaluate_refund

pytestmark = pytest.mark.postgres


@pytest.fixture
def connection() -> Iterator[Connection[TupleRow]]:
    dsn = os.environ.get("RESOLVEOPS_TEST_DSN")
    if not dsn:
        pytest.fail(
            "Set RESOLVEOPS_TEST_DSN to a disposable seeded PostgreSQL database"
        )
    with psycopg.connect(dsn) as conn:
        try:
            yield conn
        finally:
            conn.rollback()


INSERT_SESSION = "INSERT INTO demo_sessions (id, customer_id) VALUES (%s, %s)"
INSERT_REFUND = """
    INSERT INTO mock_refund_ledger (session_id, order_id, customer_id, amount_paise, policy_version)
    VALUES (%s, %s, %s, %s, %s)
"""


def test_order_lookup_enforces_customer_scope(connection: Connection[TupleRow]) -> None:
    first, second, unknown = uuid4(), uuid4(), uuid4()
    connection.execute(INSERT_SESSION, (first, 1))
    connection.execute(INSERT_SESSION, (second, 2))

    order = read_order(connection, session_id=first, order_id=1001)
    assert order is not None
    policy = read_refund_policy(connection, version=1)
    assert policy is not None
    now = datetime(2026, 1, 21, tzinfo=UTC)
    assert evaluate_refund(order, policy, now=now) == RefundDecision(
        "propose", "within_window", 49_900
    )
    assert read_order(connection, session_id=second, order_id=1001) is None
    assert read_order(connection, session_id=first, order_id=9999) is None
    assert read_order(connection, session_id=unknown, order_id=1001) is None
    assert read_refund_policy(connection, version=99) is None


def test_ledger_deduplicates_and_isolates_visitors_with_same_fixture(
    connection: Connection[TupleRow],
) -> None:
    first, second = uuid4(), uuid4()
    connection.execute(INSERT_SESSION, (first, 1))
    connection.execute(INSERT_SESSION, (second, 1))
    first_refund = (first, 1001, 1, 49_900, 1)
    connection.execute(INSERT_REFUND, first_refund)
    with pytest.raises(UniqueViolation), connection.transaction():
        connection.execute(INSERT_REFUND, first_refund)

    first_order = read_order(connection, session_id=first, order_id=1001)
    second_order = read_order(connection, session_id=second, order_id=1001)
    assert first_order is not None and first_order.refund_recorded
    assert second_order is not None and not second_order.refund_recorded
    connection.execute(INSERT_REFUND, (second, 1001, 1, 49_900, 1))


@pytest.mark.parametrize(
    ("order_id", "customer_id", "amount", "version", "error"),
    [
        (1001, 2, 49_900, 1, ForeignKeyViolation),
        (1006, 1, 62_400, 1, ForeignKeyViolation),
        (1001, 1, 49_899, 1, ForeignKeyViolation),
        (1001, 1, 49_900, 99, ForeignKeyViolation),
        (1004, 1, 0, 1, CheckViolation),
    ],
)
def test_ledger_rejects_inconsistent_records(
    connection: Connection[TupleRow],
    order_id: int,
    customer_id: int,
    amount: int,
    version: int,
    error: type[Exception],
) -> None:
    session = uuid4()
    connection.execute(INSERT_SESSION, (session, 1))
    with pytest.raises(error), connection.transaction():
        connection.execute(
            INSERT_REFUND, (session, order_id, customer_id, amount, version)
        )
