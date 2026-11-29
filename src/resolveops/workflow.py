from collections.abc import Callable
from datetime import datetime
from typing import Literal, TypedDict, cast
from uuid import UUID

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt
from psycopg import Connection
from psycopg.rows import DictRow
from pydantic import ValidationError

from resolveops.intake import MAX_TICKET_CHARS, Extractor, Intent
from resolveops.order_store import read_order, read_refund_policy
from resolveops.policy import OrderStatus, RefundDecision, evaluate_refund

Decision = Literal["approve", "reject"]
Status = Literal[
    "order_status",
    "needs_reference",
    "unavailable",
    "denied",
    "escalated",
    "pending_approval",
    "refunded",
    "rejected",
    "already_refunded",
]
POLICY_VERSION = 1


class TicketState(TypedDict, total=False):
    status: Status
    reason: str
    order_id: int
    order_status: OrderStatus | None
    amount_paise: int | None
    policy_version: int
    decision: Decision


def _policy_state(result: RefundDecision) -> TicketState:
    status: Status
    match result.outcome:
        case "propose":
            status = "pending_approval"
        case "already_refunded":
            status = "already_refunded"
        case "deny":
            status = "denied"
        case "escalate":
            status = "escalated"
    return {
        "status": status,
        "reason": result.reason,
        "amount_paise": result.amount_paise,
    }


def build_workflow(
    connection: Connection[DictRow],
    saver: PostgresSaver,
    *,
    session_id: UUID,
    clock: Callable[[], datetime],
    extractor: Extractor,
    text: str = "",
) -> CompiledStateGraph[TicketState, None, TicketState, TicketState]:
    def triage(state: TicketState) -> TicketState:
        if not 1 <= len(text) <= MAX_TICKET_CHARS:
            return {"status": "escalated", "reason": "ticket_length_limit"}
        try:
            intent = Intent.model_validate(extractor(text))
        except TimeoutError:
            return {"status": "escalated", "reason": "extraction_timeout"}
        except ValidationError:
            return {"status": "escalated", "reason": "invalid_extraction"}
        if intent.kind == "unsupported":
            return {"status": "escalated", "reason": "unsupported_ticket"}
        if intent.order_id is None:
            return {"status": "needs_reference", "reason": "missing_order_reference"}
        # The background checkpointer can enter pipeline mode on this connection.
        with saver.lock:
            return review(intent.kind, intent.order_id)

    def review(kind: Literal["order_status", "refund"], order_id: int) -> TicketState:
        order = read_order(connection, session_id=session_id, order_id=order_id)
        if order is None:
            return {"status": "unavailable", "reason": "order_unavailable"}
        evidence: TicketState = {
            "order_id": order.order_id,
            "order_status": order.status,
        }
        if kind == "order_status":
            return {"status": "order_status", "reason": "order_found", **evidence}
        policy = read_refund_policy(connection, version=POLICY_VERSION)
        if policy is None:
            return {"status": "escalated", "reason": "policy_unavailable", **evidence}
        return {
            **_policy_state(evaluate_refund(order, policy, now=clock())),
            "policy_version": policy.version,
            **evidence,
        }

    def route(state: TicketState) -> Literal["approval", "finish"]:
        return "approval" if state["status"] == "pending_approval" else "finish"

    def approval(state: TicketState) -> TicketState:
        # The graph re-enters this node on resume. Keep all writes after interrupt().
        choice = cast(Decision, interrupt("refund_approval_required"))
        if choice == "reject":
            return {
                "status": "rejected",
                "decision": choice,
                "reason": "operator_rejected",
            }
        if choice != "approve":
            raise ValueError("Unsupported approval decision")
        with saver.lock:
            return record_approval(state)

    def record_approval(state: TicketState) -> TicketState:
        choice: Decision = "approve"
        order_id = state["order_id"]
        version = state["policy_version"]
        order = read_order(
            connection, session_id=session_id, order_id=order_id, lock=True
        )
        policy = read_refund_policy(connection, version=version, lock=True)
        evidence: TicketState = {
            "order_status": order.status if order is not None else None
        }
        if order is None or policy is None:
            return {
                "status": "escalated",
                "decision": choice,
                "reason": "evidence_unavailable",
                "amount_paise": None,
                **evidence,
            }
        current = evaluate_refund(order, policy, now=clock())
        if current.outcome != "propose":
            return {**_policy_state(current), "decision": choice, **evidence}
        if current.amount_paise != state["amount_paise"]:
            return {
                "status": "escalated",
                "decision": choice,
                "reason": "approval_amount_changed",
                "amount_paise": None,
                **evidence,
            }
        inserted = connection.execute(
            """
            INSERT INTO mock_refund_ledger
                (session_id, order_id, customer_id, amount_paise, policy_version)
            SELECT id, %s, customer_id, %s, %s FROM demo_sessions WHERE id = %s
            ON CONFLICT (session_id, order_id) DO NOTHING
            RETURNING order_id
            """,
            (order_id, current.amount_paise, version, session_id),
        ).fetchone()
        if inserted is None:
            return {
                "status": "already_refunded",
                "decision": choice,
                "reason": "refund_recorded",
                "amount_paise": None,
                **evidence,
            }
        return {
            "status": "refunded",
            "decision": choice,
            "reason": "operator_approved",
            **evidence,
        }

    graph: StateGraph[TicketState, None, TicketState, TicketState] = StateGraph(
        TicketState, input_schema=TicketState, output_schema=TicketState
    )
    graph.add_node("triage", triage)
    graph.add_node("approval", approval)
    graph.add_edge(START, "triage")
    graph.add_conditional_edges(
        "triage", route, {"approval": "approval", "finish": END}
    )
    graph.add_edge("approval", END)
    return graph.compile(checkpointer=saver)
