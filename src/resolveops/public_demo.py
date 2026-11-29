from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from psycopg import Connection
from psycopg.rows import DictRow

PRESETS = frozenset({"refund #1001", "status #1003", "refund #1002", "refund #1003"})


def reserve_public_session(connection: Connection[DictRow]) -> None:
    accepted = connection.execute(
        """
        INSERT INTO public_demo_limits (scope, minute_started, used)
        VALUES ('session', date_trunc('minute', statement_timestamp()), 1)
        ON CONFLICT (scope) DO UPDATE
            SET minute_started = GREATEST(public_demo_limits.minute_started, EXCLUDED.minute_started),
                used = CASE WHEN public_demo_limits.minute_started < EXCLUDED.minute_started
                            THEN 1 ELSE public_demo_limits.used + 1 END
        WHERE public_demo_limits.minute_started < EXCLUDED.minute_started
           OR public_demo_limits.used < 12
        RETURNING scope
        """
    ).fetchone()
    if accepted is None:
        raise HTTPException(429, "demo_rate_limit", headers={"Retry-After": "60"})


def reserve_public_action(
    connection: Connection[DictRow],
    session_id: UUID,
    kind: Literal["ticket", "decision"],
) -> None:
    query = (
        "UPDATE demo_sessions SET tickets_used = tickets_used + 1 "
        "WHERE id = %s AND tickets_used < 20 RETURNING id"
        if kind == "ticket"
        else "UPDATE demo_sessions SET decisions_used = decisions_used + 1 "
        "WHERE id = %s AND decisions_used < 20 RETURNING id"
    )
    if connection.execute(query, (session_id,)).fetchone() is None:
        raise HTTPException(429, "demo_session_limit")


def serve_console(app: FastAPI, root: Path) -> None:
    index = root / "index.html"
    assets = root / "assets"
    if not index.is_file() or not assets.is_dir():
        raise RuntimeError("RESOLVEOPS_WEB_ROOT must point to a built console")
    app.mount("/assets", StaticFiles(directory=assets), name="console-assets")

    @app.get("/", include_in_schema=False)
    def console() -> FileResponse:
        return FileResponse(
            index,
            headers={
                "Cache-Control": "no-cache",
                "Content-Security-Policy": (
                    "default-src 'self'; object-src 'none'; base-uri 'none'; "
                    "frame-ancestors 'none'; form-action 'self'"
                ),
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
            },
        )
