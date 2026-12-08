from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from ai_work_harness.decision.http_api import (
    MUTATION_ROUTES,
    build_local_app,
    http_status_for,
)
from ai_work_harness.decision.mcp_server import FORBIDDEN_HUMAN_GATE_TERMS
from ai_work_harness.decision.service import DecisionService
from ai_work_harness.errors import HarnessError


def _frame() -> dict[str, Any]:
    return {
        "user_statement_verbatim": "Choose a bounded local workflow.",
        "ai_initial_interpretation": "Compare two operating choices.",
        "business_user": "operator",
        "blocked_decision": "which workflow to use",
        "problem_statement": "Choose one local workflow.",
        "scope_in": ["synthetic evidence"],
        "scope_out": ["production data"],
        "assumptions": [],
        "open_questions": [],
    }


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(build_local_app(tmp_path))


def test_routes_expose_no_human_gate(client: TestClient) -> None:
    paths = {route.path for route in client.app.routes}  # type: ignore[attr-defined]
    assert not any(term in path for path in paths for term in FORBIDDEN_HUMAN_GATE_TERMS)
    for segment, _tool, _field in MUTATION_ROUTES:
        assert f"/v1/sessions/{{session_id}}/{segment}" in paths
    assert client.get("/healthz").json() == {"ok": True}


def test_session_lifecycle_sources_drafts_and_verification(
    client: TestClient, tmp_path: Path
) -> None:
    created = client.post("/v1/sessions", json={"session_id": "rest", "idempotency_key": "k1"})
    assert created.status_code == 201
    parent = created.json()["snapshot_sha256"]

    source = tmp_path / "facts.md"
    source.write_text("line one\nline two\n", encoding="utf-8")
    parent = DecisionService(tmp_path, "rest").capture_source(
        source_id="facts", source=source, expected_parent=parent, media_type="text/markdown"
    )["snapshot_sha256"]

    status = client.get("/v1/sessions/rest")
    assert status.status_code == 200
    assert status.json()["snapshot_sha256"] == parent

    sources = client.get("/v1/sessions/rest/sources").json()["sources"]
    assert [item["source_id"] for item in sources] == ["facts"]
    excerpt = client.get("/v1/sessions/rest/sources/facts", params={"start_line": 2, "end_line": 2})
    assert excerpt.json()["excerpt"] == "line two\n"

    body = {"expected_parent": parent, "idempotency_key": "frame-1", "frame": _frame()}
    first = client.post("/v1/sessions/rest/frame", json=body)
    assert first.status_code == 201
    replay = client.post("/v1/sessions/rest/frame", json=body)
    assert replay.json()["snapshot_sha256"] == first.json()["snapshot_sha256"]

    stale = client.post(
        "/v1/sessions/rest/frame",
        json={**body, "idempotency_key": "frame-2"},
    )
    assert stale.status_code == 409

    snapshot = first.json()["snapshot_sha256"]
    verified = client.get(f"/v1/sessions/rest/snapshots/{snapshot}/verification")
    assert verified.status_code == 200


def test_errors_map_to_http_statuses(client: TestClient) -> None:
    missing = client.get("/v1/sessions/nobody")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "SESSION_NOT_FOUND"

    invalid = client.get("/v1/sessions/Not_Valid")
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "MCP_INVALID_ARGUMENTS"

    extra = client.post(
        "/v1/sessions/rest/comparison",
        json={"expected_parent": "a" * 64, "idempotency_key": "c", "approve": True},
    )
    assert extra.status_code == 422
    assert extra.json()["error"]["code"] == "HTTP_UNEXPECTED_FIELDS"


@pytest.mark.parametrize(
    ("code", "status"),
    [
        ("SESSION_NOT_FOUND", 404),
        ("WRITE_CONFLICT", 409),
        ("CHALLENGE_STALE", 409),
        ("SNAPSHOT_INTEGRITY_FAILED", 500),
        ("PROVIDER_TIMEOUT", 502),
        ("MCP_INVALID_ARGUMENTS", 422),
    ],
)
def test_http_status_mapping(code: str, status: int) -> None:
    assert http_status_for(HarnessError(code, "x")) == status
