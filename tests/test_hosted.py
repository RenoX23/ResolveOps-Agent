import asyncio
import json
from typing import Any

import httpx2
import pytest

from resolveops import hosted
from resolveops.hosted import ENDPOINT, MAX_OUTPUT_TOKENS, MODEL, GroqExtractor
from resolveops.intake import Intent, interpret


def envelope(
    content: str | None, *, finish: str = "stop", completion_tokens: int = 11
) -> dict[str, Any]:
    return {
        "choices": [{"finish_reason": finish, "message": {"content": content}}],
        "usage": {"prompt_tokens": 92, "completion_tokens": completion_tokens},
    }


def test_bounded_provider_call_keeps_only_structured_trace() -> None:
    calls = 0

    def respond(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        payload = json.loads(request.content)
        assert str(request.url) == ENDPOINT
        assert payload["model"] == MODEL
        assert payload["max_completion_tokens"] == MAX_OUTPUT_TOKENS
        assert payload["response_format"]["json_schema"]["strict"] is True
        assert (
            payload["messages"][1]["content"] == "Where is order #1001? Sample ticket."
        )
        assert "tools" not in payload
        return httpx2.Response(
            200, json=envelope('{"kind":"order_status","order_id":1001}')
        )

    adapter = GroqExtractor("local-test-credential", httpx2.MockTransport(respond))
    result = interpret("Where is order #1001? Sample ticket.", adapter)
    assert calls == 1
    assert result.intent == Intent(kind="order_status", order_id=1001)
    assert result.trace == {
        "operation": "extract",
        "outcome": "parsed",
        "duration_ms": result.trace["duration_ms"],
        "model": MODEL,
        "input_tokens": 92,
        "output_tokens": 11,
    }
    assert "local-test-credential" not in repr(adapter)


@pytest.mark.parametrize(
    ("status", "body", "outcome"),
    [
        (429, {}, "provider_rate_limited"),
        (503, {}, "provider_unavailable"),
        (200, {}, "invalid_extraction"),
        (200, envelope('{"kind":"refund","order_id":"1001"}'), "invalid_extraction"),
        (
            200,
            envelope('{"kind":"refund","order_id":1002}'),
            "unverified_order_reference",
        ),
        (200, envelope(None, finish="length"), "provider_output_incomplete"),
        (200, envelope(None, completion_tokens=257), "provider_output_incomplete"),
        (200, {"extra": "x" * 40_000}, "provider_response_limit"),
    ],
)
def test_provider_failure_is_visible_and_not_retried(
    status: int, body: dict[str, Any], outcome: str
) -> None:
    calls = 0

    def respond(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        return httpx2.Response(status, json=body)

    adapter = GroqExtractor("local-test-credential", httpx2.MockTransport(respond))
    result = interpret("refund #1001", adapter)
    assert result.intent is None
    assert result.trace["outcome"] == outcome
    assert calls == 1


def test_total_deadline_cancels_inflight_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(hosted, "TIMEOUT_SECONDS", 0.03)
    cancelled = False

    async def respond(request: httpx2.Request) -> httpx2.Response:
        nonlocal cancelled
        try:
            await asyncio.sleep(2)
        finally:
            cancelled = True
        raise AssertionError("The request deadline did not cancel the transport")

    result = GroqExtractor("local-test-credential", httpx2.MockTransport(respond))(
        "refund #1001"
    )
    assert result.outcome == "extraction_timeout"
    assert cancelled


@pytest.mark.parametrize(
    "text",
    [
        "I paid 1001 rupees",
        "Refund order 1001 or #1002",
        "I am unsure if it was order 1001 or 1002. Where is it?",
        "It may be 1002 or order 1001.",
    ],
)
def test_number_without_unique_order_reference_cannot_select_order(text: str) -> None:
    transport = httpx2.MockTransport(
        lambda request: httpx2.Response(
            200, json=envelope('{"kind":"refund","order_id":1001}')
        )
    )
    result = GroqExtractor("local-test-credential", transport)(text)
    assert result.outcome == "unverified_order_reference"
    assert result.intent is None
