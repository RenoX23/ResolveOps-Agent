import os
import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from typing import Annotated
from uuid import UUID, uuid4

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import Command
from psycopg import Connection
from psycopg.errors import QueryCanceled
from psycopg.rows import DictRow, class_row, dict_row
from pydantic import BaseModel, ConfigDict, Field

from resolveops.hosted import GroqExtractor
from resolveops.intake import MAX_TICKET_CHARS, Extractor, extract_preset, interpret
from resolveops.policy import OrderStatus
from resolveops.public_demo import (
    PRESETS,
    reserve_public_action,
    reserve_public_session,
    serve_console,
)
from resolveops.telemetry import TraceEvent
from resolveops.workflow import Decision, Status, build_workflow

_BEARER = HTTPBearer(auto_error=False)
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
_FIXTURE_NOW = datetime(2026, 1, 21, tzinfo=UTC)
_SESSION_LIFETIME = timedelta(hours=24)


class SessionView(BaseModel):
    access_token: str


class SessionIdentity(BaseModel):
    id: UUID
    created_at: datetime


class SubmitTicket(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=MAX_TICKET_CHARS)


class SubmitDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    decision: Decision


class TicketView(BaseModel):
    ticket_id: UUID
    status: Status
    reason: str
    order_id: int | None = None
    order_status: OrderStatus | None = None
    amount_paise: int | None = None
    policy_version: int | None = None
    decision: Decision | None = None
    trace: list[TraceEvent] = Field(default_factory=list)


Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(_BEARER)]


def _authenticate(
    connection: Connection[DictRow], credential: Bearer, now: datetime
) -> SessionIdentity:
    if credential is not None and _TOKEN.fullmatch(credential.credentials):
        digest = sha256(credential.credentials.encode("ascii")).digest()
        with connection.cursor(row_factory=class_row(SessionIdentity)) as cursor:
            cursor.execute(
                "SELECT id, created_at FROM demo_sessions WHERE token_digest = %s AND created_at > %s",
                (digest, now - _SESSION_LIFETIME),
            )
            identity = cursor.fetchone()
        if identity is not None:
            return identity
    raise HTTPException(401, "invalid_session", headers={"WWW-Authenticate": "Bearer"})


def _checkpointer(connection: Connection[DictRow]) -> PostgresSaver:
    return PostgresSaver(
        connection, serde=JsonPlusSerializer(allowed_msgpack_modules=None)
    )


def _require_ticket(
    connection: Connection[DictRow], *, session_id: UUID, ticket_id: UUID, lock: bool
) -> None:
    query = "SELECT id FROM support_tickets WHERE id = %s AND session_id = %s"
    row = connection.execute(
        query + (" FOR UPDATE" if lock else ""), (ticket_id, session_id)
    )
    if row.fetchone() is None:
        raise HTTPException(404, "ticket_unavailable")


def _config(ticket_id: UUID) -> RunnableConfig:
    return {"configurable": {"thread_id": str(ticket_id)}, "recursion_limit": 5}


def _configured_extractor() -> Extractor:
    mode = os.environ.get("RESOLVEOPS_INTAKE", "preset")
    if mode == "preset":
        return extract_preset
    if mode != "groq":
        raise RuntimeError("RESOLVEOPS_INTAKE must be preset or groq")
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GROQ_API_KEY is required for groq intake")
    return GroqExtractor(key)


def create_app(
    dsn: str | None = None,
    *,
    extractor: Extractor | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    public_demo: bool = False,
) -> FastAPI:
    database = dsn or os.environ.get("RESOLVEOPS_DSN")
    if not database:
        raise RuntimeError("Set RESOLVEOPS_DSN to an initialized PostgreSQL database")
    public_demo = public_demo or os.environ.get("RESOLVEOPS_PUBLIC_DEMO") == "1"
    if public_demo and (
        extractor is not None
        or os.environ.get("RESOLVEOPS_INTAKE", "preset") != "preset"
    ):
        raise RuntimeError("Public demo mode requires preset intake")
    run_extractor = extractor if extractor is not None else _configured_extractor()

    def connect() -> Connection[DictRow]:
        return psycopg.connect(
            database,
            autocommit=True,
            row_factory=dict_row,
            connect_timeout=3,
            options="-c statement_timeout=5000 -c lock_timeout=3000",
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with connect() as connection:
            connection.execute("SELECT 1 FROM support_tickets LIMIT 1")
            if public_demo:
                connection.execute("SELECT 1 FROM public_demo_limits LIMIT 1")
            # The lock is scoped to this connection and serializes worker startup.
            connection.execute("SELECT pg_advisory_lock(19826, 1)")
            _checkpointer(connection).setup()
        yield

    app = FastAPI(title="ResolveOps-Agent", lifespan=lifespan, max_body_size=12 * 1024)
    if web_root := os.environ.get("RESOLVEOPS_WEB_ROOT"):
        serve_console(app, Path(web_root))

    @app.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, error: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": "invalid_request"})

    @app.exception_handler(psycopg.OperationalError)
    @app.exception_handler(QueryCanceled)
    async def unavailable(request: Request, error: Exception) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": "storage_unavailable"})

    @app.get("/health")
    def health() -> dict[str, str]:
        with connect() as connection:
            connection.execute("SELECT 1 FROM support_tickets LIMIT 1")
        return {"status": "ok"}

    @app.post("/sessions", status_code=201)
    def create_session(response: Response) -> SessionView:
        token = token_urlsafe(32)
        with connect() as connection:
            if public_demo:
                reserve_public_session(connection)
            connection.execute(
                "INSERT INTO demo_sessions (id, customer_id, token_digest, created_at) "
                "VALUES (%s, 1, %s, %s)",
                (uuid4(), sha256(token.encode("ascii")).digest(), clock()),
            )
        response.headers["Cache-Control"] = "no-store"
        return SessionView(access_token=token)

    @app.post("/tickets", status_code=201)
    def submit_ticket(payload: SubmitTicket, credentials: Bearer) -> TicketView:
        ticket_id = uuid4()
        with connect() as connection:
            active = _authenticate(connection, credentials, clock())
            if public_demo:
                if payload.text not in PRESETS:
                    raise HTTPException(422, "demo_preset_required")
                reserve_public_action(connection, active.id, "ticket")
        intake = interpret(payload.text, run_extractor)
        with connect() as connection, connection.transaction():
            session = _authenticate(connection, credentials, clock())
            connection.execute(
                "INSERT INTO support_tickets (id, session_id) VALUES (%s, %s)",
                (ticket_id, session.id),
            )
            graph = build_workflow(
                connection,
                _checkpointer(connection),
                session_id=session.id,
                clock=lambda: _FIXTURE_NOW + (clock() - session.created_at),
                intake=intake,
            )
            graph.invoke({"status": "escalated"}, _config(ticket_id), durability="sync")
            return TicketView(
                ticket_id=ticket_id, **graph.get_state(_config(ticket_id)).values
            )

    def resume_or_read(
        ticket_id: UUID, credentials: Bearer, choice: Decision | None
    ) -> TicketView:
        if public_demo and choice is not None:
            with connect() as connection:
                active = _authenticate(connection, credentials, clock())
                _require_ticket(
                    connection, session_id=active.id, ticket_id=ticket_id, lock=False
                )
                reserve_public_action(connection, active.id, "decision")
        with connect() as connection, connection.transaction():
            session = _authenticate(connection, credentials, clock())
            _require_ticket(
                connection,
                session_id=session.id,
                ticket_id=ticket_id,
                lock=choice is not None,
            )
            graph = build_workflow(
                connection,
                _checkpointer(connection),
                session_id=session.id,
                clock=lambda: _FIXTURE_NOW + (clock() - session.created_at),
            )
            config = _config(ticket_id)
            snapshot = graph.get_state(config)
            view = TicketView(ticket_id=ticket_id, **snapshot.values)
            if choice is None or view.decision == choice:
                return view
            if view.status != "pending_approval" or snapshot.next != ("approval",):
                raise HTTPException(409, "decision_not_available")
            graph.invoke(Command(resume=choice), config, durability="sync")
            return TicketView(ticket_id=ticket_id, **graph.get_state(config).values)

    @app.get("/tickets/{ticket_id}")
    def get_ticket(ticket_id: UUID, credentials: Bearer) -> TicketView:
        return resume_or_read(ticket_id, credentials, None)

    @app.post("/tickets/{ticket_id}/decision")
    def decide(
        ticket_id: UUID, payload: SubmitDecision, credentials: Bearer
    ) -> TicketView:
        return resume_or_read(ticket_id, credentials, payload.decision)

    return app
