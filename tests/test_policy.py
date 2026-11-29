from dataclasses import replace
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from resolveops.policy import (
    OrderEvidence,
    RefundDecision,
    RefundPolicy,
    evaluate_refund,
)

NOW = datetime(2026, 1, 21, tzinfo=UTC)
POLICY = RefundPolicy(version=1, window_days=14)
ORDER = OrderEvidence(1001, "delivered", 49_900, NOW - timedelta(days=20), NOW, False)


@pytest.mark.parametrize(
    ("age", "expected"),
    [
        (timedelta(0), RefundDecision("propose", "within_window", 49_900)),
        (timedelta(days=14), RefundDecision("propose", "within_window", 49_900)),
        (timedelta(days=14, microseconds=1), RefundDecision("deny", "outside_window")),
        (-timedelta(microseconds=1), RefundDecision("escalate", "invalid_evidence")),
    ],
)
def test_delivery_window(age: timedelta, expected: RefundDecision) -> None:
    assert (
        evaluate_refund(replace(ORDER, delivered_at=NOW - age), POLICY, now=NOW)
        == expected
    )


def test_window_measures_elapsed_time_across_dst() -> None:
    local = ZoneInfo("America/New_York")
    delivery = datetime(2026, 10, 26, 12, tzinfo=local)
    now = datetime(2026, 11, 9, 12, tzinfo=local)
    order = replace(
        ORDER, placed_at=delivery - timedelta(days=1), delivered_at=delivery
    )
    assert evaluate_refund(order, POLICY, now=now) == RefundDecision(
        "deny", "outside_window"
    )


@pytest.mark.parametrize(
    ("order", "expected"),
    [
        (replace(ORDER, paid_amount_paise=0), RefundDecision("deny", "unpaid")),
        (
            replace(ORDER, status="shipped", delivered_at=None),
            RefundDecision("escalate", "awaiting_delivery"),
        ),
        (
            replace(ORDER, delivered_at=None),
            RefundDecision("escalate", "invalid_evidence"),
        ),
        (
            replace(ORDER, delivered_at=NOW.replace(tzinfo=None), paid_amount_paise=0),
            RefundDecision("escalate", "invalid_evidence"),
        ),
        (
            replace(ORDER, delivered_at=ORDER.placed_at - timedelta(microseconds=1)),
            RefundDecision("escalate", "invalid_evidence"),
        ),
        (
            replace(ORDER, delivered_at=None, refund_recorded=True),
            RefundDecision("already_refunded", "refund_recorded"),
        ),
    ],
)
def test_decision_precedence(order: OrderEvidence, expected: RefundDecision) -> None:
    assert evaluate_refund(order, POLICY, now=NOW) == expected


def test_clock_requires_timezone() -> None:
    with pytest.raises(ValueError, match="timezone"):
        evaluate_refund(ORDER, POLICY, now=NOW.replace(tzinfo=None))
