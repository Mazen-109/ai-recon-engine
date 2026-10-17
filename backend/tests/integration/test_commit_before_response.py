"""A success response must not leave the server before the transaction behind it commits.

Found 2026-09-30 by the CI sweep job's seed: `POST /register` answered 202, the seed
followed the emailed link ~70 ms later, and `POST /confirm-email` said the token did not
exist — because it did not yet. FastAPI (since 0.121) runs a `yield` dependency's exit code
**after** the response is sent by default (`scope="request"`), and the exit code of
`tenant_session` / `unscoped_session` is the `COMMIT`. Measured under uvicorn: the client
held the response 500 ms before a deliberately slow teardown finished.

Two consequences, and the second is the serious one:

1. **Read-your-writes breaks.** Anything acting on a 2xx at once — the frontend listing
   what it just created, a user fast on a link — can race the commit and see nothing.
2. **A commit that fails is reported as a success.** The client already has its 201 when
   the `COMMIT` raises; the write is gone and nothing tells anyone.

`scope="function"` runs the exit code before the response is sent, so the commit (and any
failure in it) happens first. These tests pin that for both session dependencies.

**Driven through raw ASGI, not the shared `api_client`.** `httpx.ASGITransport` returns only
after the whole application call completes, teardown included, so through it the ordering
looks correct even when it is not — the first probe of this bug read that way. Recording the
`send` of `http.response.start` against SQLAlchemy's `after_commit` sees what a socket sees.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy import event, text

from src.api.dependencies import (
    Principal,
    TenantSession,
    UnscopedSession,
    current_principal,
)

pytestmark = [pytest.mark.integration]


def _probe_app(events: list[str]) -> FastAPI:
    app = FastAPI()

    def _record_commit(session: Any) -> None:
        events.append("commit")

    @app.post("/unscoped")
    async def unscoped(session: UnscopedSession) -> dict[str, bool]:
        event.listen(session.sync_session, "after_commit", _record_commit)
        await session.execute(text("SELECT 1"))
        return {"ok": True}

    @app.post("/tenant")
    async def tenant(session: TenantSession) -> dict[str, bool]:
        event.listen(session.sync_session, "after_commit", _record_commit)
        await session.execute(text("SELECT 1"))
        return {"ok": True}

    # `tenant_session` needs a principal; the ordering under test does not depend on who.
    app.dependency_overrides[current_principal] = lambda: Principal(
        user_id=uuid4(),
        organization_id=uuid4(),
        session_id=uuid4(),
        auth_factors=("password",),
        issued_at=0,
    )
    return app


async def _call(app: FastAPI, path: str, events: list[str]) -> None:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"probe")],
        "client": ("127.0.0.1", 1),
        "server": ("probe", 80),
    }
    delivered = False

    async def receive() -> dict[str, Any]:
        nonlocal delivered
        if delivered:
            return {"type": "http.disconnect"}
        delivered = True
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.start":
            events.append(f"response {message['status']}")

    await app(scope, receive, send)


@pytest.mark.parametrize("path", ["/unscoped", "/tenant"])
async def test_the_commit_happens_before_the_response_is_sent(
    configured_environment: None, path: str
) -> None:
    events: list[str] = []
    await _call(_probe_app(events), path, events)

    assert events == ["commit", "response 200"], (
        f"{path}: the response left before the transaction committed ({events}). A client "
        "acting on it can read nothing, and a commit that then fails is a success the "
        "client was already told about. Depends(..., scope='function') on the session."
    )
