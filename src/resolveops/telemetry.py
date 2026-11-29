from time import perf_counter
from typing import Literal, NotRequired

from typing_extensions import TypedDict

Operation = Literal[
    "extract", "order_lookup", "policy_lookup", "operator_decision", "ledger_write"
]


class TraceEvent(TypedDict):
    operation: Operation
    outcome: str
    duration_ms: float
    model: NotRequired[str]
    input_tokens: NotRequired[int]
    output_tokens: NotRequired[int]


def event(operation: Operation, outcome: str, start: float) -> TraceEvent:
    return {
        "operation": operation,
        "outcome": outcome,
        "duration_ms": round((perf_counter() - start) * 1000, 3),
    }
