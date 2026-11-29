from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

OrderStatus = Literal["processing", "shipped", "delivered", "cancelled"]
RefundOutcome = Literal["propose", "deny", "escalate", "already_refunded"]
RefundReason = Literal[
    "within_window",
    "outside_window",
    "unpaid",
    "awaiting_delivery",
    "invalid_evidence",
    "refund_recorded",
]


@dataclass(frozen=True, slots=True)
class OrderEvidence:
    order_id: int
    status: OrderStatus
    paid_amount_paise: int
    placed_at: datetime
    delivered_at: datetime | None
    refund_recorded: bool


@dataclass(frozen=True, slots=True)
class RefundPolicy:
    version: int
    window_days: int

    def __post_init__(self) -> None:
        if self.version < 1 or self.window_days < 1:
            raise ValueError("Refund policy version and window must be positive")


@dataclass(frozen=True, slots=True)
class RefundDecision:
    outcome: RefundOutcome
    reason: RefundReason
    amount_paise: int | None = None


def evaluate_refund(
    order: OrderEvidence, policy: RefundPolicy, *, now: datetime
) -> RefundDecision:
    if now.utcoffset() is None:
        raise ValueError("The evaluation clock must have a timezone")
    if order.refund_recorded:
        return RefundDecision("already_refunded", "refund_recorded")

    now_utc = now.astimezone(UTC)
    delivery = order.delivered_at
    if (
        order.paid_amount_paise < 0
        or order.placed_at.utcoffset() is None
        or order.placed_at > now_utc
        or (order.status == "delivered") != (delivery is not None)
        or (
            delivery is not None
            and (
                delivery.utcoffset() is None
                or delivery.astimezone(UTC) < order.placed_at.astimezone(UTC)
                or delivery > now_utc
            )
        )
    ):
        return RefundDecision("escalate", "invalid_evidence")
    if order.paid_amount_paise == 0:
        return RefundDecision("deny", "unpaid")
    if delivery is None:
        return RefundDecision("escalate", "awaiting_delivery")
    elapsed = now_utc - delivery.astimezone(UTC)
    if elapsed.days >= policy.window_days and elapsed > timedelta(
        days=policy.window_days
    ):
        return RefundDecision("deny", "outside_window")
    return RefundDecision("propose", "within_window", order.paid_amount_paise)
