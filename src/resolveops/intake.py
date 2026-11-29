import re
from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from resolveops.telemetry import TraceEvent, event

MAX_TICKET_CHARS = 800
OrderID = Annotated[int, Field(ge=1, le=2_147_483_647)]


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    kind: Literal["order_status", "refund", "unsupported"]
    order_id: OrderID | None = None


Extractor = Callable[[str], object]


@dataclass(frozen=True, slots=True)
class HostedExtraction:
    intent: Intent | None
    model: str
    outcome: str
    usage: tuple[int, int] | None = None


@dataclass(frozen=True, slots=True)
class Intake:
    intent: Intent | None
    trace: TraceEvent


def interpret(text: str, extractor: Extractor) -> Intake:
    start = perf_counter()
    if not 1 <= len(text) <= MAX_TICKET_CHARS:
        return Intake(None, event("extract", "ticket_length_limit", start))
    try:
        result = extractor(text)
        if isinstance(result, HostedExtraction):
            trace = event("extract", result.outcome, start)
            trace["model"] = result.model
            if result.usage is not None:
                trace["input_tokens"], trace["output_tokens"] = result.usage
            return Intake(result.intent, trace)
        return Intake(Intent.model_validate(result), event("extract", "parsed", start))
    except TimeoutError:
        return Intake(None, event("extract", "extraction_timeout", start))
    except ValidationError:
        return Intake(None, event("extract", "invalid_extraction", start))


_PRESET = re.compile(
    r"(?P<kind>status|refund)(?:\s+(?:for\s+)?(?:order\s*)?#?\s*(?P<id>[0-9]{1,10}))?[?.!]?",
    re.IGNORECASE,
)


def extract_preset(text: str) -> object:
    """Offline extractor for the documented demo ticket grammar."""
    match = _PRESET.fullmatch(text.strip())
    if match is None:
        return {"kind": "unsupported"}
    order_id = match.group("id")
    kind = "refund" if match.group("kind").lower() == "refund" else "order_status"
    return {"kind": kind, "order_id": int(order_id) if order_id is not None else None}
