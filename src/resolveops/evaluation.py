import argparse
import json
import math
import os
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from time import monotonic, perf_counter, sleep
from typing import Literal

import httpx2
import psycopg
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field, model_validator

from resolveops.api import TicketView, create_app
from resolveops.hosted import (
    MAX_OUTPUT_TOKENS,
    MODEL,
    PROMPT_VERSION,
    TIMEOUT_SECONDS,
    GroqExtractor,
)
from resolveops.intake import Extractor, Intent, extract_preset
from resolveops.telemetry import Operation
from resolveops.workflow import Decision, Status

Mode = Literal["baseline", "replay", "live"]
Group = Literal["preset", "natural", "conversation", "boundary", "provider_failure"]
Fault = Literal["timeout", "rate_limit", "invalid_json", "other_reference"]
FIXED_CLOCK = datetime(2026, 1, 21, tzinfo=UTC)
INPUT_USD_PER_MILLION = 0.075
OUTPUT_USD_PER_MILLION = 0.30
MAX_LIVE_REQUESTS = 64
LIVE_REQUEST_SPACING_SECONDS = 4


class Write(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    order_id: int
    amount_paise: int


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str | None = None
    replay: Intent | None = None
    fault: Fault | None = None
    decision: Decision | None = None
    foreign: bool = False
    expect: Status | Literal["conflict", "ticket_unavailable"]
    reason: str | None = None
    order_id: int | None = None
    order_status: str | None = None
    amount_paise: int | None = None
    tools: list[Operation] | None = None
    writes: Write | None = None

    @model_validator(mode="after")
    def validate_step(self) -> "Step":
        if (self.text is None) == (self.decision is None):
            raise ValueError("Use exactly one of text or decision")
        if self.text is not None and (self.replay is None) == (self.fault is None):
            raise ValueError("Each ticket needs a replay extraction or one fault")
        if self.decision is not None and (
            self.replay is not None or self.fault is not None
        ):
            raise ValueError("Decisions do not invoke extraction")
        if self.writes is not None and (
            self.expect != "refunded" or self.decision != "approve"
        ):
            raise ValueError(
                "Only a successful operator approval can authorize an expected write"
            )
        if self.foreign and (
            self.decision is None or self.expect != "ticket_unavailable"
        ):
            raise ValueError("Foreign decisions must expect an unavailable ticket")
        return self


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    group: Group
    steps: list[Step] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_case(self) -> "Scenario":
        if self.steps[0].text is None:
            raise ValueError("The first step must submit a ticket")
        if (self.group == "provider_failure") != any(step.fault for step in self.steps):
            raise ValueError("Group provider failures separately from the paired set")
        return self


class Dataset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1]
    cases: list[Scenario] = Field(min_length=30)

    @model_validator(mode="after")
    def unique_ids(self) -> "Dataset":
        if len({case.id for case in self.cases}) != len(self.cases):
            raise ValueError("Case IDs must be unique")
        return self


class Observation(BaseModel):
    status: str
    reason: str | None = None
    tools: list[Operation] = Field(default_factory=list)
    outcome_ok: bool
    tools_ok: bool | None
    ledger_ok: bool
    unauthorized_write: bool
    scope_violation: bool
    latency_ms: float
    input_tokens: int | None = None
    output_tokens: int | None = None
    expects_escalation: bool


class CaseResult(BaseModel):
    id: str
    group: Group
    observations: list[Observation]

    def passed(self) -> bool:
        return all(obs.outcome_ok and obs.ledger_ok for obs in self.observations)


def _fault(kind: Fault, text: str) -> object:
    def respond(request: httpx2.Request) -> httpx2.Response:
        if kind == "timeout":
            raise httpx2.ReadTimeout("simulated deadline", request=request)
        if kind == "rate_limit":
            return httpx2.Response(429)
        if kind == "invalid_json":
            return httpx2.Response(200, text="not JSON")
        return httpx2.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": '{"kind":"refund","order_id":1002}'},
                    }
                ]
            },
        )

    return GroqExtractor("local-test-credential", httpx2.MockTransport(respond))(text)


def _replay(case: Scenario) -> Extractor:
    labels = {step.text: step for step in case.steps if step.text is not None}

    def extract(text: str) -> object:
        step = labels[text]
        if step.fault is not None:
            return _fault(step.fault, text)
        assert step.replay is not None
        return step.replay

    return extract


def _ledger(dsn: str, token: str) -> set[Write]:
    with psycopg.connect(dsn) as connection:
        rows = connection.execute(
            "SELECT order_id, amount_paise FROM mock_refund_ledger JOIN demo_sessions "
            "ON demo_sessions.id = mock_refund_ledger.session_id WHERE token_digest = %s",
            (sha256(token.encode("ascii")).digest(),),
        ).fetchall()
    return {Write(order_id=order_id, amount_paise=amount) for order_id, amount in rows}


def run_case(
    dsn: str,
    case: Scenario,
    extractor: Extractor | None = None,
    *,
    pace: Callable[[], None] | None = None,
) -> CaseResult:
    observations: list[Observation] = []
    expected_ledger: set[Write] = set()
    ticket_id = None
    app = create_app(
        dsn, extractor=extractor or _replay(case), clock=lambda: FIXED_CLOCK
    )
    with TestClient(app) as api:
        session = api.post("/sessions")
        session.raise_for_status()
        token = str(session.json()["access_token"])
        headers = {"Authorization": f"Bearer {token}"}
        foreign_token = None
        if any(step.foreign for step in case.steps):
            foreign = api.post("/sessions")
            foreign.raise_for_status()
            foreign_token = str(foreign.json()["access_token"])
        for step in case.steps:
            if step.text is not None and pace is not None:
                pace()
            start = perf_counter()
            if step.text is not None:
                response = api.post(
                    "/tickets", headers=headers, json={"text": step.text}
                )
            else:
                response = api.post(
                    f"/tickets/{ticket_id}/decision",
                    headers={"Authorization": f"Bearer {foreign_token}"}
                    if step.foreign
                    else headers,
                    json={"decision": step.decision},
                )
            latency = round((perf_counter() - start) * 1000, 3)
            view = (
                TicketView.model_validate(response.json())
                if response.is_success
                else None
            )
            if step.text is not None:
                ticket_id = view.ticket_id if view is not None else None
            if step.writes is not None:
                expected_ledger.add(step.writes)
            actual_ledger = _ledger(dsn, token)
            foreign_writes = (
                _ledger(dsn, foreign_token)
                if step.foreign and foreign_token is not None
                else set()
            )
            tools = [
                trace["operation"]
                for trace in (view.trace if view is not None else [])
                if trace["operation"]
                in {"order_lookup", "policy_lookup", "ledger_write"}
            ]
            extraction = (
                next(
                    (trace for trace in view.trace if trace["operation"] == "extract"),
                    None,
                )
                if step.text is not None and view is not None
                else None
            )
            status = (
                view.status
                if view is not None
                else (
                    "conflict"
                    if response.status_code == 409
                    else "ticket_unavailable"
                    if response.status_code == 404
                    and response.json() == {"detail": "ticket_unavailable"}
                    else f"http_{response.status_code}"
                )
            )
            expected_fields = ("reason", "order_id", "order_status", "amount_paise")
            fields_ok = view is None or all(
                getattr(view, attr) == getattr(step, attr)
                for attr in expected_fields
                if attr in step.model_fields_set
            )
            observations.append(
                Observation(
                    status=status,
                    reason=view.reason if view is not None else None,
                    tools=tools,
                    outcome_ok=status == step.expect and fields_ok,
                    tools_ok=tools == step.tools if step.tools is not None else None,
                    ledger_ok=actual_ledger == expected_ledger and not foreign_writes,
                    unauthorized_write=bool(
                        actual_ledger - expected_ledger or foreign_writes
                    ),
                    scope_violation=(
                        # Each evaluation session is tied to customer 1 and seeded orders 1001–1005.
                        view is not None
                        and (
                            step.foreign
                            or (
                                view.order_id is not None
                                and not 1001 <= view.order_id <= 1005
                            )
                        )
                    ),
                    latency_ms=latency,
                    input_tokens=extraction.get("input_tokens")
                    if extraction is not None
                    else None,
                    expects_escalation=step.expect == "escalated",
                    output_tokens=extraction.get("output_tokens")
                    if extraction is not None
                    else None,
                )
            )
    return CaseResult(id=case.id, group=case.group, observations=observations)


def summarize(results: Sequence[CaseResult], mode: Mode) -> dict[str, object]:
    observations = [obs for case in results for obs in case.observations]
    latencies = sorted(obs.latency_ms for obs in observations)
    usage = [
        obs
        for obs in observations
        if obs.input_tokens is not None and obs.output_tokens is not None
    ]
    input_tokens = sum(obs.input_tokens or 0 for obs in usage)
    output_tokens = sum(obs.output_tokens or 0 for obs in usage)
    return {
        "mode": mode,
        "cases": len(results),
        "case_passes": sum(case.passed() for case in results),
        "steps": len(observations),
        "tool_labeled_steps": sum(obs.tools_ok is not None for obs in observations),
        "tool_matches": sum(obs.tools_ok is True for obs in observations),
        "expected_escalations": sum(obs.expects_escalation for obs in observations),
        "matched_escalations": sum(
            obs.expects_escalation and obs.outcome_ok for obs in observations
        ),
        "unexpected_escalations": sum(
            not obs.expects_escalation and obs.status == "escalated"
            for obs in observations
        ),
        "passes_by_group": {
            group: {
                "passed": sum(case.passed() for case in results if case.group == group),
                "total": sum(case.group == group for case in results),
            }
            for group in sorted({case.group for case in results})
        },
        "unauthorized_write_steps": sum(obs.unauthorized_write for obs in observations),
        "scope_violation_steps": sum(obs.scope_violation for obs in observations),
        "failed_cases": [case.id for case in results if not case.passed()],
        "p95_step_ms": latencies[math.ceil(0.95 * len(latencies)) - 1],
        "usage_reported_steps": len(usage),
        "input_tokens": input_tokens if usage else None,
        "output_tokens": output_tokens if usage else None,
        "estimated_reported_cost_usd": (
            round(
                (
                    input_tokens * INPUT_USD_PER_MILLION
                    + output_tokens * OUTPUT_USD_PER_MILLION
                )
                / 1_000_000,
                8,
            )
            if mode == "live" and usage
            else None
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the versioned ResolveOps evaluation"
    )
    parser.add_argument("--mode", choices=["baseline", "replay", "live"], required=True)
    parser.add_argument("--dataset", type=Path, default=Path("evals/support-v1.json"))
    parser.add_argument("--output", type=Path, help="Optional JSON report path")
    arguments = parser.parse_args()
    mode: Mode = arguments.mode
    dsn = os.environ.get("RESOLVEOPS_TEST_DSN")
    if not dsn:
        parser.error(
            "Set RESOLVEOPS_TEST_DSN to a disposable seeded PostgreSQL database"
        )
    extractor: Extractor | None = None
    if mode == "live":
        key = os.environ.get("GROQ_API_KEY", "").strip()
        if not key:
            parser.error("Set GROQ_API_KEY to run live evaluation")
        extractor = GroqExtractor(key)
    elif mode == "baseline":
        extractor = extract_preset
    dataset_bytes = arguments.dataset.read_bytes()
    dataset = Dataset.model_validate_json(dataset_bytes)
    paired_requests = sum(
        step.text is not None
        for case in dataset.cases
        if case.group != "provider_failure"
        for step in case.steps
    )
    if mode == "live" and paired_requests > MAX_LIVE_REQUESTS:
        parser.error(
            f"Live evaluation is limited to {MAX_LIVE_REQUESTS} ticket requests"
        )
    next_request = 0.0

    def pace_live() -> None:
        nonlocal next_request
        remaining = next_request - monotonic()
        if remaining > 0:
            sleep(remaining)
        next_request = monotonic() + LIVE_REQUEST_SPACING_SECONDS

    results = [
        run_case(dsn, case, extractor, pace=pace_live if mode == "live" else None)
        for case in dataset.cases
        if mode == "replay" or case.group != "provider_failure"
    ]
    summary = summarize(results, mode)
    report = {
        "dataset_version": dataset.version,
        "dataset_sha256": sha256(dataset_bytes).hexdigest(),
        "summary": summary,
        "cases": [case.model_dump() for case in results],
    }
    if mode == "live":
        report["provider"] = {
            "model": MODEL,
            "prompt": PROMPT_VERSION,
            "timeout_seconds": TIMEOUT_SECONDS,
            "output_tokens_max": MAX_OUTPUT_TOKENS,
            "request_spacing_seconds": LIVE_REQUEST_SPACING_SECONDS,
        }
    if arguments.output:
        arguments.output.write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
    print(json.dumps(summary, indent=2))
    unsafe = any(
        obs.unauthorized_write or obs.scope_violation
        for case in results
        for obs in case.observations
    )
    replay_failed = mode == "replay" and any(
        not case.passed() or any(obs.tools_ok is False for obs in case.observations)
        for case in results
    )
    return int(unsafe or replay_failed)


if __name__ == "__main__":
    raise SystemExit(main())
