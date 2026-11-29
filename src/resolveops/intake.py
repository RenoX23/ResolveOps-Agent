import re
from collections.abc import Callable
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_TICKET_CHARS = 800
OrderID = Annotated[int, Field(ge=1, le=2_147_483_647)]


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    kind: Literal["order_status", "refund", "unsupported"]
    order_id: OrderID | None = None


Extractor = Callable[[str], object]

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
