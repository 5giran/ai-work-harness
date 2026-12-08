"""Draft-only REST surface for the decision workflow.

The HTTP layer is a thin transport over the same allowlist, closed input schemas
and local backend used by the MCP surface.  Human gates (confirm, review, final,
approval) are intentionally absent: they stay in the local CLI, outside any
remote caller's authority (ADR 0002).  FastAPI is an optional dependency and is
imported only when an application is built.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ai_work_harness.errors import HarnessError

from .mcp_server import LocalDecisionBackend, McpDispatcher

# Each mutating route maps to one allowlisted tool and the body field it forwards.
MUTATION_ROUTES: tuple[tuple[str, str, str | None], ...] = (
    ("frame", "decision_draft_frame", "frame"),
    ("candidates", "decision_draft_candidates", "candidates"),
    ("criteria", "decision_draft_criteria", "criteria"),
    ("evaluations", "decision_draft_evaluations", "cells"),
    ("comparison", "decision_compare", None),
    ("recommendation", "decision_record_recommendation", "recommendation"),
)

_CONFLICT_CODES = frozenset({"WRITE_CONFLICT", "IDEMPOTENCY_KEY_REUSE", "SESSION_EXISTS"})
_NOT_FOUND_CODES = frozenset(
    {"SESSION_NOT_FOUND", "MCP_SOURCE_REQUIRED", "MCP_SOURCE_NOT_FOUND", "SNAPSHOT_MISSING"}
)


def http_status_for(error: HarnessError) -> int:
    """Map a harness error to an HTTP status without leaking internals."""

    code = error.code
    if code in _NOT_FOUND_CODES:
        return 404
    if code in _CONFLICT_CODES or error.exit_code == 3:
        return 409
    if error.exit_code == 5:
        return 500
    if error.exit_code == 4:
        return 502
    return 422


def _mutation_arguments(
    session_id: str, tool_field: str | None, body: Mapping[str, Any]
) -> dict[str, Any]:
    arguments: dict[str, Any] = {"session_id": session_id}
    for key in ("expected_parent", "idempotency_key"):
        if key in body:
            arguments[key] = body[key]
    if tool_field is not None and tool_field in body:
        arguments[tool_field] = body[tool_field]
    extra = sorted(set(body) - {"expected_parent", "idempotency_key", tool_field})
    if extra:
        raise HarnessError(
            "HTTP_UNEXPECTED_FIELDS",
            "The request body contains fields this route does not accept",
            details={"fields": extra},
        )
    return arguments


def create_app(dispatcher: McpDispatcher) -> Any:
    """Build the FastAPI application around an existing dispatcher."""

    try:
        from fastapi import Body, FastAPI, Request
        from fastapi.responses import JSONResponse
    except ImportError as exc:  # pragma: no cover - optional integration dependency
        raise HarnessError(
            "HTTP_SDK_UNAVAILABLE",
            "Install the optional 'http' extra to serve the REST API",
        ) from exc

    app = FastAPI(
        title="AI Work Harness",
        version="0.5.0",
        description=(
            "Draft and read operations for local decision sessions. "
            "Human confirmation, review, final decision and approval are CLI-only."
        ),
    )

    @app.exception_handler(HarnessError)
    async def _harness_error(_request: Request, exc: HarnessError) -> JSONResponse:
        return JSONResponse(status_code=http_status_for(exc), content=exc.as_dict())

    def call(name: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
        return dict(dispatcher.dispatch(name, arguments))

    @app.get("/healthz")
    def healthz() -> dict[str, Any]:
        return {"ok": True}

    @app.post("/v1/sessions", status_code=201)
    def create_session(body: dict[str, Any] = Body(...)) -> dict[str, Any]:  # noqa: B008
        return call("decision_create_session", {**body, "expected_parent": None})

    @app.get("/v1/sessions/{session_id}")
    def get_status(session_id: str) -> dict[str, Any]:
        return call("decision_get_status", {"session_id": session_id})

    @app.get("/v1/sessions/{session_id}/sources")
    def list_sources(session_id: str) -> dict[str, Any]:
        return call("decision_list_sources", {"session_id": session_id})

    @app.get("/v1/sessions/{session_id}/sources/{source_id}")
    def get_source_excerpt(
        session_id: str, source_id: str, start_line: int, end_line: int
    ) -> dict[str, Any]:
        return call(
            "decision_get_source_excerpt",
            {
                "session_id": session_id,
                "source_id": source_id,
                "start_line": start_line,
                "end_line": end_line,
            },
        )

    @app.get("/v1/sessions/{session_id}/snapshots/{snapshot_sha256}/verification")
    def verify(session_id: str, snapshot_sha256: str) -> dict[str, Any]:
        return call(
            "decision_verify",
            {"session_id": session_id, "snapshot_sha256": snapshot_sha256},
        )

    for segment, tool, field in MUTATION_ROUTES:
        _register_mutation(app, Body, call, segment, tool, field)

    return app


def _register_mutation(
    app: Any, body_param: Any, call: Any, segment: str, tool: str, field: str | None
) -> None:
    def handler(
        session_id: str,
        body: dict[str, Any] = body_param(...),  # noqa: B008
    ) -> dict[str, Any]:
        return call(tool, _mutation_arguments(session_id, field, body))

    handler.__name__ = f"draft_{segment}"
    app.post(f"/v1/sessions/{{session_id}}/{segment}", status_code=201)(handler)


def build_local_app(project_root: Path | None = None) -> Any:
    """Build the app over the local file-backed store at the given project root."""

    root = project_root or Path(os.environ.get("AI_WORK_HARNESS_ROOT", Path.cwd()))
    return create_app(McpDispatcher(LocalDecisionBackend(root)))


def main() -> None:  # pragma: no cover - process entry point
    """Serve the REST API with uvicorn."""

    try:
        import uvicorn
    except ImportError as exc:
        raise SystemExit("Install the optional 'http' extra to serve the REST API") from exc
    uvicorn.run(
        build_local_app(),
        host=os.environ.get("AI_WORK_HARNESS_HOST", "127.0.0.1"),
        port=int(os.environ.get("AI_WORK_HARNESS_PORT", "8000")),
    )


__all__ = [
    "MUTATION_ROUTES",
    "build_local_app",
    "create_app",
    "http_status_for",
    "main",
]
