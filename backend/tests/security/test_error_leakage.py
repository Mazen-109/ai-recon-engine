"""T140 — no error response across the 24 documented operations leaks internals.

FR-034: an error says what to do next and reveals nothing about implementation, stack
traces, or dependency identities.

`tests/security/test_log_leakage.py` (T127) covers the same question for *logs*. This
is the response-body half, and the two are not interchangeable: a log leak needs an
attacker who can already read logs, while a response-body leak is served to whoever
sent the request.

**Where the risk actually is.** `errors.py` is careful — the unhandled-exception
handler replaces everything with a fixed sentence, and every deliberate error carries a
hand-written detail. The seam is `problem_response(**extra)`, which merges arbitrary
keyword arguments into the response body verbatim. That exists for good reasons
(`retry_after`, field-level validation errors), and it means one careless raise site —
`ConflictError("duplicate", db_detail=str(exc))` — ships a driver message to the caller
without touching this file or that handler.

So the test is written as a **sweep, not a list**: it walks every operation the contract
documents, drives each into as many error paths as it can reach unauthenticated, and
scans whole response bodies for markers. A new endpoint is covered the day it is added.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

import pytest
import yaml

# The `contract` fixture lives in tests/contract/conftest.py and is scoped to that
# directory, so this module reads the same file directly rather than duplicating the
# fixture. Importing the path constant keeps one definition of where the contract is.
from tests.contract.conftest import CONTRACT_PATHS, HTTP_METHODS

pytestmark = [pytest.mark.security, pytest.mark.integration]


@lru_cache(maxsize=1)
def load_contract() -> dict[str, Any]:
    """The documented surface, across **every** contract this service serves.

    Spec 003 adds twenty-three operations, and a leak sweep that only knew about Spec 001
    would have kept reporting a clean bill of health over a surface it had stopped
    covering — the quietest way for this test to stop being true.
    """
    paths: dict[str, Any] = {}
    for contract_path in CONTRACT_PATHS:
        with contract_path.open(encoding="utf-8") as fh:
            for route, operations in yaml.safe_load(fh).get("paths", {}).items():
                assert route not in paths, f"{route} is documented in two contracts"
                paths[route] = operations
    return {"paths": paths}


#: Substrings that must never appear in a response body. Split by what each betrays.
LEAK_MARKERS: dict[str, tuple[str, ...]] = {
    "stack trace": ("Traceback (most recent call", 'File "', "__main__", ".py:"),
    "database internals": (
        "asyncpg",
        "sqlalchemy",
        "psycopg",
        "postgresql://",
        "relation ",
        "DETAIL:",
        "HINT:",
        "duplicate key value",
        "violates foreign key",
        "current_setting",
        "row-level security",
    ),
    "sql": ("SELECT ", "INSERT INTO", "DELETE FROM"),
    "dependency identity": (
        "redis://",
        "mailpit",
        "argon2",
        "haveibeenpwned",
        "pwnedpasswords",
        "uvicorn",
        "starlette",
    ),
    # S104 flags the literal below as a bind address. It is the opposite: a string
    # this test searches response bodies *for*, so that a leaked bind address fails.
    "network detail": ("127.0.0.1", "0.0.0.0", ":5432", ":6379", ":1025"),  # noqa: S104
    "filesystem": ("/app/", "site-packages", "/src/"),
    "credential material": ("password_hash", "refresh_token_hash", "secret_key", "token_hash"),
}

#: Placeholder values for path parameters. A well-formed UUID that belongs to nobody is
#: the interesting case: it reaches the handler rather than being rejected by parsing.
ABSENT_UUID = "00000000-0000-0000-0000-000000000000"
MALFORMED_ID = "not-a-uuid"


def scan(body: str) -> list[str]:
    """Return the markers present in `body`, as "category: marker"."""
    lowered = body.lower()
    found: list[str] = []
    for category, markers in LEAK_MARKERS.items():
        for marker in markers:
            if marker.lower() in lowered:
                found.append(f"{category}: {marker!r}")
    return found


def operations() -> list[tuple[str, str]]:
    return sorted(
        (method.upper(), path)
        for path, methods in load_contract().get("paths", {}).items()
        for method in methods
        if method.lower() in HTTP_METHODS
    )


def concrete(path: str, value: str) -> str:
    """Substitute every `{param}` in a documented path."""
    return re.sub(r"\{[^}]+\}", value, path)


def full_url(path: str) -> str:
    # `/health` and `/ready` are unversioned; everything else sits under the prefix.
    return path if path in {"/health", "/ready"} else f"/api/v1{path}"


async def send(api_client: Any, method: str, url: str, body: Any = None) -> Any:
    return await api_client.request(
        method, url, json=body, headers={"Authorization": "Bearer not-a-real-token"}
    )


class TestNoOperationLeaksInternals:
    async def test_the_sweep_covers_every_documented_operation(self) -> None:
        """Guards the sweep itself. A parser that silently yields nothing would make
        every test below pass without sending a request.

        This asserted `== 24` while there was one contract. Reading two introduced a
        second way to yield nothing — dropping a whole file — which a count could only
        catch by being updated on every new operation, and a number that has to be bumped
        routinely is a number people bump without reading. Asserting that **each contract
        contributed** catches both failures and needs no maintenance.
        """
        swept = {path for _, path in operations()}
        assert swept, "the sweep found no operations at all"

        for contract_path in CONTRACT_PATHS:
            with contract_path.open(encoding="utf-8") as fh:
                documented = set(yaml.safe_load(fh).get("paths", {}))
            assert documented <= swept, (
                f"{contract_path.parent.parent.name} contributed nothing to the sweep: "
                f"{sorted(documented - swept)}"
            )

    async def test_unauthenticated_requests_leak_nothing(self, api_client) -> None:
        """Every operation, called with a garbage bearer token and no body."""
        offenders: dict[str, list[str]] = {}

        for method, path in operations():
            response = await send(api_client, method, full_url(concrete(path, ABSENT_UUID)))
            leaks = scan(response.text)
            if leaks:
                offenders[f"{method} {path} -> {response.status_code}"] = leaks

        assert not offenders, json.dumps(offenders, indent=2)

    async def test_malformed_path_parameters_leak_nothing(self, api_client) -> None:
        """`not-a-uuid` in a UUID slot is parsed by pydantic, and a validation error
        that echoed the raw parser message would name the internal type."""
        offenders: dict[str, list[str]] = {}

        for method, path in operations():
            if "{" not in path:
                continue
            response = await send(api_client, method, full_url(concrete(path, MALFORMED_ID)))
            leaks = scan(response.text)
            if leaks:
                offenders[f"{method} {path} -> {response.status_code}"] = leaks

        assert not offenders, json.dumps(offenders, indent=2)

    async def test_malformed_bodies_leak_nothing(self, api_client) -> None:
        """Bodies of the wrong *shape*, not merely the wrong values.

        A dict where a string belongs, a list where an object belongs, and a deeply
        nested structure each take a different path through pydantic, and the
        validation handler stringifies `err["msg"]` from whichever one raised.
        """
        offenders: dict[str, list[str]] = {}
        payloads: list[Any] = [
            {"email": {"nested": "object"}, "password": ["a", "list"]},
            {"name": {"deeply": {"nested": {"value": 1}}}},
            {"token": 12345, "new_password": None},
            [],
        ]

        for method, path in operations():
            if method in {"GET", "DELETE"}:
                continue
            for payload in payloads:
                response = await send(
                    api_client, method, full_url(concrete(path, ABSENT_UUID)), payload
                )
                leaks = scan(response.text)
                if leaks:
                    offenders[f"{method} {path} {payload!r} -> {response.status_code}"] = leaks

        assert not offenders, json.dumps(offenders, indent=2)


class TestProblemShape:
    async def test_every_error_is_a_well_formed_problem_document(self, api_client) -> None:
        """FR-034's other half: the response has to be *usable*, not merely safe.

        An empty body reveals nothing and also tells the user nothing about what to do
        next, which is the requirement.
        """
        malformed: dict[str, str] = {}
        required = ("type", "title", "status", "detail", "error_code")

        for method, path in operations():
            response = await send(api_client, method, full_url(concrete(path, ABSENT_UUID)))
            if response.status_code < 400:
                continue

            try:
                body = response.json()
            except ValueError:
                malformed[f"{method} {path}"] = f"non-JSON body: {response.text[:80]!r}"
                continue

            missing = [key for key in required if key not in body]
            if missing:
                malformed[f"{method} {path} -> {response.status_code}"] = f"missing {missing}"
            elif not str(body.get("detail", "")).strip():
                malformed[f"{method} {path} -> {response.status_code}"] = "empty detail"

        assert not malformed, json.dumps(malformed, indent=2)

    async def test_the_instance_field_carries_no_query_string(self, api_client) -> None:
        """`instance` is set from `request.url.path`, deliberately not `str(request.url)`.

        Reset and confirmation tokens travel as query parameters on the links in our
        own emails. Echoing the full URL into an error body would put a live
        credential into a document users paste into support tickets.
        """
        response = await api_client.get(
            f"/api/v1/projects/{ABSENT_UUID}?secret_token=super-secret-value",
            headers={"Authorization": "Bearer not-a-real-token"},
        )
        body = json.dumps(response.json())

        assert "secret_token" not in body
        assert "super-secret-value" not in body
        assert "?" not in str(response.json().get("instance", ""))

    async def test_a_cross_tenant_miss_is_shaped_like_a_plain_miss(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        """FR-012 / R4 — the error body must not distinguish the two.

        Checked here rather than only in the isolation suite because this is the file
        that reads response *bodies*: a 404 whose detail says "belongs to another
        organization" is the right status code and a complete disclosure.
        """
        from tests.conftest import VALID_PASSWORD

        signed_in = await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        auth = {"Authorization": f"Bearer {signed_in.json()['access_token']}"}

        response = await api_client.get(f"/api/v1/projects/{ABSENT_UUID}", headers=auth)
        assert response.status_code == 404

        detail = json.dumps(response.json()).lower()
        for word in ("organization", "tenant", "another", "forbidden", "permission", "owner"):
            assert word not in detail, (
                f"the 404 body contains {word!r}, which hints that the resource exists "
                "somewhere — the whole point of answering 404 is that it must not"
            )
