import os
from pathlib import Path

import psycopg
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from resolveops.api import create_app
from resolveops.public_demo import reserve_public_session


@pytest.fixture
def dsn() -> str:
    value = os.environ.get("RESOLVEOPS_TEST_DSN")
    if value is None:
        pytest.fail(
            "Set RESOLVEOPS_TEST_DSN to a disposable seeded PostgreSQL database"
        )
    return value


def test_public_mode_refuses_hosted_intake(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RESOLVEOPS_INTAKE", "groq")
    with pytest.raises(RuntimeError, match="requires preset intake"):
        create_app("local-test", public_demo=True)


def test_console_serves_built_app_with_security_headers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<title>ResolveOps</title>", encoding="utf-8")
    monkeypatch.setenv("RESOLVEOPS_WEB_ROOT", str(tmp_path))
    client = TestClient(create_app("local-test"))
    try:
        response = client.get("/")
        assert response.status_code == 200
        assert response.text == "<title>ResolveOps</title>"
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
        assert response.headers["x-content-type-options"] == "nosniff"
    finally:
        client.close()


@pytest.mark.postgres
def test_public_demo_limits_inputs_and_writes(dsn: str) -> None:
    with TestClient(create_app(dsn, public_demo=True)) as client:
        session = client.post("/sessions")
        assert session.status_code == 201
        token = session.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert (
            client.post(
                "/tickets", headers=headers, json={"text": "status #1001"}
            ).status_code
            == 422
        )
        pending = client.post(
            "/tickets", headers=headers, json={"text": "refund #1001"}
        )
        assert pending.status_code == 201
        assert pending.json()["status"] == "pending_approval"
        with psycopg.connect(dsn) as conn:
            conn.execute(
                "UPDATE demo_sessions SET tickets_used = 20, decisions_used = 20 "
                "WHERE token_digest = sha256(convert_to(%s, 'UTF8'))",
                (token,),
            )
        assert (
            client.post(
                "/tickets", headers=headers, json={"text": "refund #1001"}
            ).status_code
            == 429
        )
        path = f"/tickets/{pending.json()['ticket_id']}"
        assert (
            client.post(
                f"{path}/decision", headers=headers, json={"decision": "approve"}
            ).status_code
            == 429
        )
        assert client.get(path, headers=headers).json()["status"] == "pending_approval"


@pytest.mark.postgres
def test_public_session_budget_blocks_over_limit(dsn: str) -> None:
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        conn.execute(
            "CREATE TEMP TABLE public_demo_limits (LIKE public.public_demo_limits INCLUDING ALL)"
        )
        reserve_public_session(conn)
        newer = conn.execute(
            "UPDATE public_demo_limits SET minute_started = now() + interval '1 minute' "
            "RETURNING minute_started"
        ).fetchone()
        assert newer is not None
        reserve_public_session(conn)
        assert conn.execute(
            "SELECT minute_started, used FROM public_demo_limits"
        ).fetchone() == {
            "minute_started": newer["minute_started"],
            "used": 2,
        }
        conn.execute("UPDATE public_demo_limits SET used = 12")
        with pytest.raises(HTTPException) as blocked:
            reserve_public_session(conn)
        assert blocked.value.status_code == 429
