"""T062, T064-T067 — proving control of a domain, and the fetch that must not be a weapon.

Four properties, and the reason they share a file is that three of them are only
meaningful in the presence of the first.

**A verified domain is scan-eligible with an ownership basis** (T062). This is the first
`eligible: True` the product can produce, so it is asked of the resolver directly rather
than of the response flag — a denormalization agreeing with itself proves nothing, and
`scan_eligible` is computed from the same row the resolver reads.

**Every outcome is recorded, and none of them records the token** (T064). The four
failure outcomes are four different situations a user fixes differently, so a check that
collapsed them would be a check whose result nobody could act on. The token half is
asserted against `observed_evidence` on every path, including the mismatch case that
*quotes what it found* — which is where a token comes back if nothing strips it.

**The HTTP file method is an SSRF sink and is tested as one** (T065, research R6). The
user supplies the host and the server makes the request; that is the definition of the
vulnerability, and each of the five mitigations gets an assertion rather than a comment.
The tests fake only the socket — `checkers.http_transport` — so every hardening flag
under test is the one production sets. A fixture that built its own client would restate
`follow_redirects=False` and then pass whether or not the real client still had it.

**A refusal happens before the lookup, and expiry happens without anyone acting** (T066,
T067). Both are properties of *what did not happen*, so both are asserted by counting
calls into the fake rather than by reading a status.

**Nothing here touches the network** (Principle IV). Every value in `conftest` is a real
routable address, so a checker that reached the socket layer would be sending traffic to
a real network from a test run — which is the thing this product exists to prevent other
people doing carelessly.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import text

from src.core.db import get_sessionmaker, set_org_context
from src.core.security import utcnow
from src.models.target import TargetStatus
from src.services.targets import checkers
from src.services.targets.checkers import RECORD_PREFIX
from tests.conftest import ROUTABLE_IPV4_ADDRESS, VALID_PASSWORD, organization_id_from_token

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

PROJECTS = "/api/v1/projects"

#: The address the fake resolver hands back for the HTTP method's happy path. Routable,
#: so the denylist gate lets it through — and never connected to, because the transport
#: is faked.
ROUTABLE_HOST_ADDRESS = "1.0.0.1"


# ── fakes ─────────────────────────────────────────────────────────────────────


class FakeRecord:
    """One TXT rdata. `strings` is a tuple of bytes, exactly as dnspython yields it."""

    def __init__(self, value: str) -> None:
        self.strings = (value.encode(),)


class FakeAddress:
    def __init__(self, value: str) -> None:
        self._value = value

    def __str__(self) -> str:
        return self._value


class FakeResolver:
    """A resolver that answers from a script and counts what it was asked.

    Counting matters as much as answering: FR-023 is a claim about a lookup that must
    **not** happen, and the only way to assert an absence is to have something that would
    have noticed.
    """

    def __init__(
        self,
        *,
        txt: list[str] | None = None,
        addresses: list[str] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.txt = txt
        self.addresses = addresses
        self.error = error
        self.calls: list[tuple[str, str]] = []

    async def resolve(self, name: str, rdtype: str) -> list[Any]:
        import dns.resolver

        self.calls.append((name, rdtype))
        if self.error is not None:
            raise self.error
        if rdtype == "TXT":
            if self.txt is None:
                raise dns.resolver.NXDOMAIN
            return [FakeRecord(value) for value in self.txt]

        # Answered **by family**, so a fixture cannot hand an IPv6 address back in an A
        # record — which would let the URL-bracketing test pass against a checker that
        # never looks at AAAA at all. "This family has nothing" is an absence rather than
        # a failure: an IPv4-only host is the common case, not an error.
        wants_v6 = rdtype == "AAAA"
        matching = [value for value in (self.addresses or []) if (":" in value) == wants_v6]
        if not matching:
            raise dns.resolver.NoAnswer
        return [FakeAddress(value) for value in matching]


class RecordingTransport(httpx.MockTransport):
    """A mock transport that keeps every request it was handed.

    The requests are the evidence for resolve-then-connect: the URL must carry the
    *address*, and the `Host` header and TLS server name must carry the name. Asserting
    on the response alone could not tell those two apart.
    """

    def __init__(self, handler: Any) -> None:
        self.requests: list[httpx.Request] = []

        def _record(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return handler(request)

        super().__init__(_record)


def _plain(body: str, status_code: int = 200) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, text=body)

    return handler


@pytest.fixture
def fake_dns(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Install a scripted resolver and hand the test the knob."""

    def _install(**kwargs: Any) -> FakeResolver:
        resolver = FakeResolver(**kwargs)
        monkeypatch.setattr(checkers, "dns_resolver", lambda: resolver)
        return resolver

    return _install


@pytest.fixture
def fake_http(monkeypatch: pytest.MonkeyPatch) -> Any:
    def _install(handler: Any) -> RecordingTransport:
        transport = RecordingTransport(handler)
        monkeypatch.setattr(checkers, "http_transport", lambda: transport)
        return transport

    return _install


# ── fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture
async def signed_in(api_client: Any, confirmed_user: str, clean_redis: None) -> dict[str, Any]:
    login = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    assert login.status_code == 200, login.text
    token = str(login.json()["access_token"])
    headers = {"Authorization": f"Bearer {token}"}

    created = await api_client.post(PROJECTS, headers=headers, json={"name": "Verification"})
    assert created.status_code == 201, created.text

    return {
        "headers": headers,
        "organization_id": organization_id_from_token(token),
        "project_id": created.json()["id"],
        "targets_path": f"{PROJECTS}/{created.json()['id']}/targets",
    }


async def _add(
    api_client: Any, signed_in: dict[str, Any], target_payload: Any, **kwargs: Any
) -> dict[str, Any]:
    response = await api_client.post(
        signed_in["targets_path"], headers=signed_in["headers"], json=target_payload(**kwargs)
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def _verification_path(signed_in: dict[str, Any], target_id: str) -> str:
    return f"{signed_in['targets_path']}/{target_id}/verification"


async def _issue(
    api_client: Any, signed_in: dict[str, Any], target_id: str, method: str = "dns_txt"
) -> dict[str, Any]:
    response = await api_client.post(
        _verification_path(signed_in, target_id),
        headers=signed_in["headers"],
        json={"method": method},
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


async def _check(api_client: Any, signed_in: dict[str, Any], target_id: str) -> Any:
    return await api_client.put(
        _verification_path(signed_in, target_id), headers=signed_in["headers"]
    )


async def _resolve(organization_id: UUID, candidate: str) -> Any:
    """Ask the resolver on its own session — what Spec 004's dispatcher will be told."""
    from src.repositories.base import OrganizationContext
    from src.services.targets.eligibility import EligibilityResolver

    maker = get_sessionmaker()
    async with maker() as session, session.begin():
        await set_org_context(session, organization_id)
        return await EligibilityResolver(session, OrganizationContext(organization_id)).resolve(
            candidate
        )


async def _verify(
    api_client: Any, signed_in: dict[str, Any], fake_dns: Any, target: dict[str, Any]
) -> dict[str, Any]:
    """Take one target all the way to `verified`, the way a user would."""
    challenge = await _issue(api_client, signed_in, target["id"])
    fake_dns(txt=[challenge["expected_record"]])
    checked = await _check(api_client, signed_in, target["id"])
    assert checked.status_code == 200, checked.text
    assert checked.json()["outcome"] == "succeeded", checked.text
    return dict(checked.json())


async def _attempts(organization_id: UUID, target_id: str) -> list[dict[str, Any]]:
    maker = get_sessionmaker()
    async with maker() as session, session.begin():
        await set_org_context(session, organization_id)
        rows = await session.execute(
            text(
                "SELECT method, outcome, observed_evidence FROM verification_attempts"
                " WHERE target_id = :t ORDER BY attempted_at"
            ),
            {"t": UUID(target_id)},
        )
        return [dict(row) for row in rows.mappings()]


# ── T062 — the authorization-basis path ───────────────────────────────────────


class TestAVerifiedDomainIsScannable:
    """NON-NEGOTIABLE. The first `eligible: True` this product can produce."""

    async def test_a_successful_check_verifies_the_target_and_authorizes_traffic(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, fake_dns: Any
    ) -> None:
        target = await _add(api_client, signed_in, target_payload, value="verify-me-fixture.com")

        before = await _resolve(signed_in["organization_id"], target["value"])
        assert before.eligible is False, "the fixture was already eligible; nothing was proven"

        result = await _verify(api_client, signed_in, fake_dns, target)
        assert result["target_status"] == "verified"

        decision = await _resolve(signed_in["organization_id"], target["value"])

        assert decision.eligible is True
        assert decision.reason.value == "verified_domain"
        assert decision.basis.value == "ownership"
        assert decision.matched_target_id == UUID(target["id"])
        assert decision.basis_grant_id is None, "an ownership proof names no grant"

    async def test_the_row_summary_agrees_with_the_resolver(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, fake_dns: Any
    ) -> None:
        """`scan_eligible` is a denormalization, and this is the only thing checking it.

        Asserted separately from the resolver assertion above rather than alongside it:
        the two answers are computed by different modules from the same row, and a test
        that only ever read one of them would not notice them diverging.
        """
        target = await _add(api_client, signed_in, target_payload, value="summary-fixture.com")
        assert target["scan_eligible"] is False
        assert target["authorization_basis"] is None

        await _verify(api_client, signed_in, fake_dns, target)

        detail = await api_client.get(
            f"{signed_in['targets_path']}/{target['id']}", headers=signed_in["headers"]
        )
        body = detail.json()

        assert body["scan_eligible"] is True
        assert body["authorization_basis"]["form"] == "ownership"
        assert body["authorization_basis"]["grant_id"] is None
        assert body["verification"]["verified_at"] is not None
        assert body["verification"]["expires_at"] is not None

    async def test_a_subdomain_inherits_from_a_verified_apex_it_was_never_entered_under(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, fake_dns: Any
    ) -> None:
        """Ruling D1 — the reason the resolver answers about hosts, not about rows."""
        apex = await _add(api_client, signed_in, target_payload, value="inherit-fixture.com")
        await _verify(api_client, signed_in, fake_dns, apex)

        decision = await _resolve(signed_in["organization_id"], "admin.inherit-fixture.com")

        assert decision.eligible is True
        assert decision.reason.value == "verified_domain"
        assert decision.matched_target_id == UUID(apex["id"]), (
            "the apex decided it — a host nobody entered has no id of its own"
        )

    async def test_inheritance_stops_at_the_public_suffix(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, fake_dns: Any
    ) -> None:
        """The safety property that makes D1 survivable.

        Without it, one verified `.com` domain would speak for every other one — the
        ancestry walk would reach `com` and match anything sharing a TLD.
        """
        apex = await _add(api_client, signed_in, target_payload, value="stops-fixture.com")
        await _verify(api_client, signed_in, fake_dns, apex)

        decision = await _resolve(signed_in["organization_id"], "somebody-elses-fixture.com")

        assert decision.eligible is False
        assert decision.reason.value == "no_matching_target"

    async def test_a_separately_entered_subdomain_still_inherits(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, fake_dns: Any
    ) -> None:
        """Entering a host must never make it *less* scannable than not entering it.

        The nearest match is the unverified subdomain and the authorization is the apex's,
        so a resolver that decided on the nearest row alone would refuse — and the user's
        fix would be to delete a target they added deliberately. Narrowing is what an
        exclusion is for, and exclusions run two steps earlier.
        """
        apex = await _add(api_client, signed_in, target_payload, value="both-fixture.com")
        child = await _add(api_client, signed_in, target_payload, value="www.both-fixture.com")
        await _verify(api_client, signed_in, fake_dns, apex)

        decision = await _resolve(signed_in["organization_id"], child["value"])

        assert decision.eligible is True
        assert decision.matched_target_id == UUID(apex["id"])

    async def test_a_derived_host_resolves_through_its_parents_basis(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, fake_dns: Any
    ) -> None:
        """T073a / FR-011. Spec 003 writes no derived rows, so the fixture inserts one.

        The row is deliberately a name **outside** the parent's ancestry — otherwise D1
        would authorize it and this test would pass without the derived path existing at
        all.
        """
        parent = await _add(api_client, signed_in, target_payload, value="parent-fixture.com")
        await _verify(api_client, signed_in, fake_dns, parent)

        discovered = "unrelated-discovered-fixture.net"
        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, signed_in["organization_id"])
            await session.execute(
                text(
                    "INSERT INTO derived_targets (id, organization_id, parent_target_id,"
                    " normalized_value, discovered_by, first_seen_at, last_seen_at)"
                    " VALUES (gen_random_uuid(), :org, :p, :v, 'fixture', now(), now())"
                ),
                {
                    "org": signed_in["organization_id"],
                    "p": UUID(parent["id"]),
                    "v": discovered,
                },
            )

        decision = await _resolve(signed_in["organization_id"], discovered)

        assert decision.eligible is True
        assert decision.reason.value == "verified_domain"
        assert decision.matched_target_id == UUID(parent["id"])

    async def test_a_derived_host_loses_eligibility_when_its_parent_does(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, fake_dns: Any
    ) -> None:
        """FR-011's other half — inheritance is *only* inheritance, in both directions."""
        parent = await _add(api_client, signed_in, target_payload, value="losing-fixture.com")
        await _verify(api_client, signed_in, fake_dns, parent)

        discovered = "child-of-losing-fixture.net"
        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, signed_in["organization_id"])
            await session.execute(
                text(
                    "INSERT INTO derived_targets (id, organization_id, parent_target_id,"
                    " normalized_value, discovered_by, first_seen_at, last_seen_at)"
                    " VALUES (gen_random_uuid(), :org, :p, :v, 'fixture', now(), now())"
                ),
                {"org": signed_in["organization_id"], "p": UUID(parent["id"]), "v": discovered},
            )
            # The parent's proof lapses. Both columns move together, because
            # `ck_targets_verified_at_consistent` will not hold one without the other.
            await session.execute(
                text(
                    "UPDATE targets SET status = 'unverified', verified_at = NULL,"
                    " verification_expires_at = NULL WHERE id = :id"
                ),
                {"id": UUID(parent["id"])},
            )

        decision = await _resolve(signed_in["organization_id"], discovered)

        assert decision.eligible is False
        assert decision.reason.value == "no_authorization_basis"


# ── T064 — every outcome, and never the token ─────────────────────────────────


class TestEveryOutcomeIsRecorded:
    async def test_a_missing_record_is_record_absent(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, fake_dns: Any
    ) -> None:
        target = await _add(api_client, signed_in, target_payload, value="absent-fixture.com")
        await _issue(api_client, signed_in, target["id"])
        fake_dns(txt=None)

        result = await _check(api_client, signed_in, target["id"])

        assert result.status_code == 200
        assert result.json()["outcome"] == "record_absent"
        assert result.json()["target_status"] == "verification_failed"

    async def test_a_wrong_record_is_record_mismatch_and_says_what_was_found(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, fake_dns: Any
    ) -> None:
        target = await _add(api_client, signed_in, target_payload, value="mismatch-fixture.com")
        await _issue(api_client, signed_in, target["id"])
        fake_dns(txt=[f"{RECORD_PREFIX}some-other-value"])

        result = await _check(api_client, signed_in, target["id"])

        assert result.json()["outcome"] == "record_mismatch"
        assert "some-other-value" in result.json()["observed_evidence"], (
            "a mismatch that cannot say what it found leaves the user guessing"
        )

    async def test_a_broken_resolver_is_lookup_failed_rather_than_a_user_error(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, fake_dns: Any
    ) -> None:
        """The distinction the four outcomes exist for.

        `record_absent` says "publish the record"; `lookup_failed` says "this was our
        problem, or your zone's". Reporting the second as the first sends the user to
        re-check a record that is already correct.
        """
        import dns.exception

        target = await _add(api_client, signed_in, target_payload, value="broken-fixture.com")
        await _issue(api_client, signed_in, target["id"])
        fake_dns(error=dns.exception.Timeout())

        result = await _check(api_client, signed_in, target["id"])

        assert result.json()["outcome"] == "lookup_failed"

    async def test_the_challenge_survives_a_failure_so_the_user_can_retry(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, fake_dns: Any
    ) -> None:
        """DNS propagation is the ordinary case, so "not yet" must not spend the token."""
        target = await _add(api_client, signed_in, target_payload, value="retry-fixture.com")
        challenge = await _issue(api_client, signed_in, target["id"])

        fake_dns(txt=None)
        first = await _check(api_client, signed_in, target["id"])
        assert first.json()["outcome"] == "record_absent"

        fake_dns(txt=[challenge["expected_record"]])
        second = await _check(api_client, signed_in, target["id"])

        assert second.json()["outcome"] == "succeeded"
        assert second.json()["target_status"] == "verified"

    @pytest.mark.parametrize(
        ("published", "expected_outcome"),
        [
            # The record with a trailing character: close enough to fail the comparison,
            # close enough to quote the secret straight back into the evidence column.
            ("{record} ", "succeeded"),
            ("{record}-extra", "record_mismatch"),
            ("prefix-{record}", "record_mismatch"),
        ],
    )
    async def test_no_attempt_ever_stores_the_token(
        self,
        api_client: Any,
        signed_in: dict[str, Any],
        target_payload: Any,
        fake_dns: Any,
        published: str,
        expected_outcome: str,
    ) -> None:
        """Principle VI, asserted where the far end controls the string.

        The first case is not a mistake in the table: a trailing space *is* the record, so
        it verifies. The other two are the ones that matter — they fail, and what they
        found contains the token, so anything short of stripping it at the boundary puts a
        live secret into a column that outlives the challenge.
        """
        target = await _add(api_client, signed_in, target_payload)
        challenge = await _issue(api_client, signed_in, target["id"])
        token = challenge["expected_record"].removeprefix(RECORD_PREFIX)
        fake_dns(txt=[published.format(record=challenge["expected_record"])])

        result = await _check(api_client, signed_in, target["id"])
        assert result.json()["outcome"] == expected_outcome

        rows = await _attempts(signed_in["organization_id"], target["id"])
        assert rows, "no attempt was recorded at all"
        for row in rows:
            assert token not in (row["observed_evidence"] or "")
        assert token not in result.text

    async def test_the_audit_entry_carries_the_outcome_and_no_secret(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, fake_dns: Any
    ) -> None:
        """T074. The allowlist is the enforcement; this is the check that it is wired."""
        target = await _add(api_client, signed_in, target_payload, value="audited-fixture.com")
        challenge = await _issue(api_client, signed_in, target["id"])
        token = challenge["expected_record"].removeprefix(RECORD_PREFIX)
        fake_dns(txt=[challenge["expected_record"]])
        await _check(api_client, signed_in, target["id"])

        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, signed_in["organization_id"])
            rows = await session.execute(
                text(
                    # `action::text` — the column is an enum type and `LIKE` has no
                    # operator for it, which reads as a missing function rather than as a
                    # type error.
                    "SELECT action::text AS action, metadata FROM audit_entries"
                    " WHERE resource_id = :t AND action::text LIKE 'target.verification%'"
                    " ORDER BY occurred_at"
                ),
                {"t": UUID(target["id"])},
            )
            entries = [dict(row) for row in rows.mappings()]

        actions = [entry["action"] for entry in entries]
        assert "target.verification_issued" in actions
        assert "target.verification_attempted" in actions

        attempted = next(e for e in entries if e["action"] == "target.verification_attempted")
        assert attempted["metadata"]["outcome"] == "succeeded"
        assert attempted["metadata"]["method"] == "dns_txt"
        for entry in entries:
            assert token not in str(entry["metadata"])
            assert "expected_record" not in entry["metadata"]


# ── T065 — the HTTP file method is an SSRF sink ───────────────────────────────


class TestTheHttpFileFetchIsHardened:
    """research R6, one assertion per mitigation."""

    async def test_it_connects_to_the_address_it_resolved_and_carries_the_name(
        self,
        api_client: Any,
        signed_in: dict[str, Any],
        target_payload: Any,
        fake_dns: Any,
        fake_http: Any,
    ) -> None:
        """Resolve-then-connect, which is the mitigation the other four depend on.

        Handing a hostname to an HTTP client means the client resolves it again, after
        the judgement — so the address that was checked and the address that is connected
        to are two different lookups, and DNS decides which. The URL must therefore carry
        the address and the name must travel as a header and a TLS server name.
        """
        target = await _add(api_client, signed_in, target_payload, value="ssrf-fixture.com")
        challenge = await _issue(api_client, signed_in, target["id"], method="http_file")
        fake_dns(addresses=[ROUTABLE_HOST_ADDRESS])
        transport = fake_http(_plain(challenge["expected_record"]))

        result = await _check(api_client, signed_in, target["id"])

        assert result.json()["outcome"] == "succeeded"
        assert transport.requests, "no request was made at all"
        request = transport.requests[0]
        assert request.url.host == ROUTABLE_HOST_ADDRESS
        assert request.headers["Host"] == "ssrf-fixture.com"
        assert request.extensions["sni_hostname"] == "ssrf-fixture.com"
        assert request.url.path == checkers.HTTP_FILE_PATH

    @pytest.mark.parametrize(
        "resolved", ["127.0.0.1", "169.254.169.254", "10.0.0.5", "192.168.1.1"]
    )
    async def test_a_name_resolving_into_reserved_space_is_refused_before_any_request(
        self,
        api_client: Any,
        signed_in: dict[str, Any],
        target_payload: Any,
        fake_dns: Any,
        fake_http: Any,
        resolved: str,
    ) -> None:
        """The whole attack, in one parametrization.

        `169.254.169.254` is there by name: a target with a perfectly ordinary domain
        pointing at the cloud metadata endpoint is what this method would otherwise fetch
        on the attacker's behalf. The assertion is that **no request was made** — refusing
        after connecting would already have sent the packet.
        """
        target = await _add(api_client, signed_in, target_payload, value="rebind-fixture.com")
        await _issue(api_client, signed_in, target["id"], method="http_file")
        fake_dns(addresses=[resolved])
        transport = fake_http(_plain("anything"))

        result = await _check(api_client, signed_in, target["id"])

        assert result.json()["outcome"] == "lookup_failed"
        assert transport.requests == [], "the fetch happened despite the address being reserved"
        assert resolved not in result.text, (
            "the refusal echoed the resolved address, which is a fact about the far end's "
            "network that this product has no reason to relay"
        )

    async def test_one_hostile_address_among_several_refuses_the_whole_check(
        self,
        api_client: Any,
        signed_in: dict[str, Any],
        target_payload: Any,
        fake_dns: Any,
        fake_http: Any,
    ) -> None:
        """Every resolved address is judged, not only the one that would be used.

        A name answering with one routable address and one loopback address is hostile,
        and which one comes back first is the attacker's to choose. Judging only the
        connect candidate leaves a rebinding window open by design.
        """
        target = await _add(api_client, signed_in, target_payload, value="mixed-fixture.com")
        await _issue(api_client, signed_in, target["id"], method="http_file")
        fake_dns(addresses=[ROUTABLE_HOST_ADDRESS, "127.0.0.1"])
        transport = fake_http(_plain("anything"))

        result = await _check(api_client, signed_in, target["id"])

        assert result.json()["outcome"] == "lookup_failed"
        assert transport.requests == []

    async def test_a_redirect_is_refused_outright_and_not_followed(
        self,
        api_client: Any,
        signed_in: dict[str, Any],
        target_payload: Any,
        fake_dns: Any,
        fake_http: Any,
    ) -> None:
        """Not "follow up to N" — a redirect is how a public host hands off the fetch.

        Two assertions, because one of them alone is satisfiable by the wrong code: the
        outcome says refused, **and** exactly one request was made. A client that followed
        the redirect and then failed on the second response would report a failure too.
        """
        target = await _add(api_client, signed_in, target_payload, value="redirect-fixture.com")
        await _issue(api_client, signed_in, target["id"], method="http_file")
        fake_dns(addresses=[ROUTABLE_HOST_ADDRESS])

        def _redirect(request: httpx.Request) -> httpx.Response:
            return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/"})

        transport = fake_http(_redirect)

        result = await _check(api_client, signed_in, target["id"])

        assert result.json()["outcome"] == "lookup_failed"
        assert len(transport.requests) == 1, "the redirect was followed"
        assert "169.254.169.254" not in result.text
        assert "redirect" in result.json()["observed_evidence"]

    async def test_the_response_is_size_capped_and_a_token_past_the_cap_does_not_verify(
        self,
        api_client: Any,
        signed_in: dict[str, Any],
        target_payload: Any,
        fake_dns: Any,
        fake_http: Any,
    ) -> None:
        """The cap is a control, so it is asserted by what it *prevents*.

        A body that carries the correct record ten kilobytes in is a body this service
        must refuse to read that far — so the proof fails. Asserting only that a large
        response is truncated would pass against an implementation that truncated the
        evidence and read the whole thing.
        """
        from src.core.config import get_settings

        target = await _add(api_client, signed_in, target_payload, value="huge-fixture.com")
        challenge = await _issue(api_client, signed_in, target["id"], method="http_file")
        fake_dns(addresses=[ROUTABLE_HOST_ADDRESS])
        padding = "x" * (get_settings().verification_http_max_bytes * 2)
        fake_http(_plain(padding + challenge["expected_record"]))

        result = await _check(api_client, signed_in, target["id"])

        assert result.json()["outcome"] == "record_mismatch"
        assert "capped" in result.json()["observed_evidence"]

    async def test_the_body_is_never_returned_to_the_caller(
        self,
        api_client: Any,
        signed_in: dict[str, Any],
        target_payload: Any,
        fake_dns: Any,
        fake_http: Any,
    ) -> None:
        """The mitigation that survives all the others failing.

        If everything above were somehow bypassed, echoing the body would still hand the
        caller the contents of whatever was fetched — which is most of what an attacker
        wanted from the SSRF. So evidence for this method describes the response and never
        quotes it.
        """
        secret = "INTERNAL-DASHBOARD-CONTENTS-42"
        target = await _add(api_client, signed_in, target_payload, value="proxy-fixture.com")
        await _issue(api_client, signed_in, target["id"], method="http_file")
        fake_dns(addresses=[ROUTABLE_HOST_ADDRESS])
        fake_http(_plain(secret))

        result = await _check(api_client, signed_in, target["id"])

        assert result.json()["outcome"] == "record_mismatch"
        assert secret not in result.text
        rows = await _attempts(signed_in["organization_id"], target["id"])
        assert all(secret not in (row["observed_evidence"] or "") for row in rows)

    async def test_the_client_is_time_capped_and_refuses_redirects_by_construction(self) -> None:
        """The two flags, asserted on the object production builds.

        Every test above runs through a faked transport, which can demonstrate that a
        redirect *response* is refused but cannot demonstrate that the client would not
        have followed one on its own. This reads the real client instead.
        """
        from src.core.config import get_settings

        client = checkers.http_client()
        try:
            assert client.follow_redirects is False
            assert client.timeout.connect == get_settings().verification_http_timeout_seconds
        finally:
            await client.aclose()

    async def test_the_resolver_is_time_capped_by_construction(self) -> None:
        """The other half of R6's time cap, on the object production builds.

        `lifetime` as well as `timeout`: the first bounds the whole query including
        retries and the second bounds one attempt, so setting only `timeout` lets a
        resolver retry its way past the budget — which is the version that holds a request
        open long enough to make "check now" a denial-of-service lever.
        """
        from src.core.config import get_settings

        budget = get_settings().verification_dns_timeout_seconds
        resolver = checkers.dns_resolver()

        assert resolver.timeout == budget
        assert resolver.lifetime == budget

    async def test_a_failed_address_lookup_is_reported_as_a_lookup_failure(
        self,
        api_client: Any,
        signed_in: dict[str, Any],
        target_payload: Any,
        fake_dns: Any,
        fake_http: Any,
    ) -> None:
        """A name that cannot be resolved never reaches the socket, and says so."""
        import dns.exception

        target = await _add(api_client, signed_in, target_payload, value="noresolve-fixture.com")
        await _issue(api_client, signed_in, target["id"], method="http_file")
        fake_dns(error=dns.exception.Timeout())
        transport = fake_http(_plain("anything"))

        result = await _check(api_client, signed_in, target["id"])

        assert result.json()["outcome"] == "lookup_failed"
        assert transport.requests == []

    async def test_a_name_with_no_address_at_all_is_a_lookup_failure(
        self,
        api_client: Any,
        signed_in: dict[str, Any],
        target_payload: Any,
        fake_dns: Any,
        fake_http: Any,
    ) -> None:
        """`NoAnswer` on both families is an empty union, not an error per family.

        A name with an MX record and no A or AAAA reaches here, and it is not a *failed*
        lookup in the resolver's terms — which is why the empty union is checked
        separately rather than left to fall through to a fetch with no address to use.
        """
        target = await _add(api_client, signed_in, target_payload, value="noaddress-fixture.com")
        await _issue(api_client, signed_in, target["id"], method="http_file")
        fake_dns(addresses=None)
        transport = fake_http(_plain("anything"))

        result = await _check(api_client, signed_in, target["id"])

        assert result.json()["outcome"] == "lookup_failed"
        assert transport.requests == []

    async def test_a_host_that_cannot_be_connected_to_on_either_scheme_is_a_lookup_failure(
        self,
        api_client: Any,
        signed_in: dict[str, Any],
        target_payload: Any,
        fake_dns: Any,
        fake_http: Any,
    ) -> None:
        """The HTTPS-then-HTTP fallback, exercised to its end.

        Two requests, not one: a TLS or connect failure is the only thing that earns the
        plain-HTTP retry, so a test that asserted a single attempt would be pinning the
        fallback shut.
        """
        target = await _add(api_client, signed_in, target_payload, value="unreachable-fixture.com")
        await _issue(api_client, signed_in, target["id"], method="http_file")
        fake_dns(addresses=[ROUTABLE_HOST_ADDRESS])

        def _refuse(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused", request=request)

        transport = fake_http(_refuse)

        result = await _check(api_client, signed_in, target["id"])

        assert result.json()["outcome"] == "lookup_failed"
        assert [request.url.scheme for request in transport.requests] == ["https", "http"]

    async def test_a_non_200_response_is_record_absent_rather_than_a_failure(
        self,
        api_client: Any,
        signed_in: dict[str, Any],
        target_payload: Any,
        fake_dns: Any,
        fake_http: Any,
    ) -> None:
        """A 404 means the user has not published the file — their move, not ours.

        `lookup_failed` would tell them nothing needs changing, which is the opposite of
        true here and would leave them waiting for a problem on our side to clear.
        """
        target = await _add(api_client, signed_in, target_payload, value="missing-fixture.com")
        await _issue(api_client, signed_in, target["id"], method="http_file")
        fake_dns(addresses=[ROUTABLE_HOST_ADDRESS])
        fake_http(_plain("not found", status_code=404))

        result = await _check(api_client, signed_in, target["id"])

        assert result.json()["outcome"] == "record_absent"
        assert result.json()["observed_evidence"] == "HTTP 404"

    async def test_an_empty_file_is_record_absent_rather_than_a_mismatch(
        self,
        api_client: Any,
        signed_in: dict[str, Any],
        target_payload: Any,
        fake_dns: Any,
        fake_http: Any,
    ) -> None:
        """A served-but-empty file is "you have not published it yet", not "wrong value".

        The distinction matters for the same reason the 404 above does: `record_mismatch`
        sends a user to compare a value against nothing.
        """
        target = await _add(api_client, signed_in, target_payload, value="empty-fixture.com")
        await _issue(api_client, signed_in, target["id"], method="http_file")
        fake_dns(addresses=[ROUTABLE_HOST_ADDRESS])
        fake_http(_plain("   \n"))

        result = await _check(api_client, signed_in, target["id"])

        assert result.json()["outcome"] == "record_absent"

    async def test_an_ipv6_address_is_bracketed_in_the_url(
        self,
        api_client: Any,
        signed_in: dict[str, Any],
        target_payload: Any,
        fake_dns: Any,
        fake_http: Any,
    ) -> None:
        """The one syntax rule that turns a working fetch into an unparseable URL.

        Unbracketed, `https://2606:4700::1111/...` reads its first colon as the
        scheme separator and the rest as a port.
        """
        target = await _add(api_client, signed_in, target_payload, value="v6-fixture.com")
        challenge = await _issue(api_client, signed_in, target["id"], method="http_file")
        fake_dns(addresses=["2606:4700:4700::1111"])
        transport = fake_http(_plain(challenge["expected_record"]))

        result = await _check(api_client, signed_in, target["id"])

        assert result.json()["outcome"] == "succeeded"
        assert transport.requests[0].url.host == "2606:4700:4700::1111"

    async def test_only_http_and_https_are_ever_requested(
        self,
        api_client: Any,
        signed_in: dict[str, Any],
        target_payload: Any,
        fake_dns: Any,
        fake_http: Any,
    ) -> None:
        """The scheme is not user-supplied, so this pins that it stays that way."""
        target = await _add(api_client, signed_in, target_payload, value="scheme-fixture.com")
        await _issue(api_client, signed_in, target["id"], method="http_file")
        fake_dns(addresses=[ROUTABLE_HOST_ADDRESS])
        transport = fake_http(_plain("nope"))

        await _check(api_client, signed_in, target["id"])

        assert transport.requests
        assert {request.url.scheme for request in transport.requests} <= {"http", "https"}


# ── T066 — refused before any lookup ──────────────────────────────────────────


class TestARateLimitedCheckPerformsNoLookup:
    async def test_the_refusal_happens_before_the_resolver_is_touched(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, fake_dns: Any
    ) -> None:
        """FR-023, asserted as an absence — the only way a "no lookup" claim is testable.

        The limit is read from settings rather than hard-coded so that raising it in
        configuration does not turn this into a test of a number nobody changed.
        """
        from src.core.config import get_settings

        limit = get_settings().verification_max_checks_per_target_per_hour
        target = await _add(api_client, signed_in, target_payload, value="limited-fixture.com")
        await _issue(api_client, signed_in, target["id"])
        resolver = fake_dns(txt=None)

        for _ in range(limit):
            allowed = await _check(api_client, signed_in, target["id"])
            assert allowed.status_code == 200, allowed.text

        calls_before = len(resolver.calls)
        refused = await _check(api_client, signed_in, target["id"])

        assert refused.status_code == 429
        assert refused.headers["Retry-After"], "a 429 with no Retry-After is a closed door"
        assert int(refused.headers["Retry-After"]) > 0
        assert len(resolver.calls) == calls_before, (
            "the resolver was consulted on a refused check — FR-023 requires no lookup"
        )

    async def test_the_refusal_is_recorded_rather_than_dropped(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, fake_dns: Any
    ) -> None:
        """A rate limit that leaves no trace cannot be shown to have worked.

        The request raises 429, which rolls the request transaction back — so this is also
        the test that the refusal is written on a transaction of its own.
        """
        from src.core.config import get_settings

        limit = get_settings().verification_max_checks_per_target_per_hour
        target = await _add(api_client, signed_in, target_payload, value="recorded-fixture.com")
        await _issue(api_client, signed_in, target["id"])
        fake_dns(txt=None)

        for _ in range(limit + 1):
            await _check(api_client, signed_in, target["id"])

        rows = await _attempts(signed_in["organization_id"], target["id"])
        outcomes = [row["outcome"] for row in rows]

        assert outcomes.count("refused_rate_limit") == 1
        assert len(outcomes) == limit + 1, (
            "the refusal was dropped rather than recorded, or a permitted check was lost"
        )


# ── T067 — expiry, and a value edit ───────────────────────────────────────────


class TestVerificationDoesNotLastForever:
    async def test_a_lapsed_proof_authorizes_nothing(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, fake_dns: Any
    ) -> None:
        """FR-024. Nothing acts when a proof expires, so the answer must not need it to.

        The row is left exactly as a verified target looks — `status = 'verified'`,
        `verified_at` set — and only the expiry is moved into the past. A resolver reading
        the status column would still say yes, which is the failure this asserts against.
        """
        target = await _add(api_client, signed_in, target_payload, value="lapsing-fixture.com")
        await _verify(api_client, signed_in, fake_dns, target)

        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, signed_in["organization_id"])
            await session.execute(
                text("UPDATE targets SET verification_expires_at = :past WHERE id = :id"),
                {"past": utcnow() - timedelta(days=1), "id": UUID(target["id"])},
            )
            stored = await session.execute(
                text("SELECT status FROM targets WHERE id = :id"), {"id": UUID(target["id"])}
            )
            assert stored.scalar_one() == "verified", "the fixture did not reproduce the state"

        decision = await _resolve(signed_in["organization_id"], target["value"])

        assert decision.eligible is False
        assert decision.reason.value == "verification_expired", (
            "`no_authorization_basis` would say the proof never happened, which is a "
            "different problem with a different fix"
        )

    async def test_a_lapsed_proof_is_visible_in_the_row_summary(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, fake_dns: Any
    ) -> None:
        target = await _add(api_client, signed_in, target_payload, value="lapsed-row-fixture.com")
        await _verify(api_client, signed_in, fake_dns, target)

        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, signed_in["organization_id"])
            await session.execute(
                text("UPDATE targets SET verification_expires_at = :past WHERE id = :id"),
                {"past": utcnow() - timedelta(days=1), "id": UUID(target["id"])},
            )

        detail = await api_client.get(
            f"{signed_in['targets_path']}/{target['id']}", headers=signed_in["headers"]
        )

        assert detail.json()["scan_eligible"] is False
        assert detail.json()["authorization_basis"] is None

    async def test_editing_the_value_discards_the_proof(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, fake_dns: Any
    ) -> None:
        """FR-025 — a proof is bound to the value that was proven.

        **Asserted at the service seam rather than through an endpoint**, because the
        endpoint that edits a value is T106's and does not exist yet. Writing the rule now
        is what makes T106 inherit it; the alternative is that the edit ships and someone
        notices later that a target is carrying a proof of a name it no longer holds.
        """
        from src.repositories.base import OrganizationContext
        from src.repositories.target import TargetRepository
        from src.services.targets.verification import discard_verification

        target = await _add(api_client, signed_in, target_payload, value="edited-fixture.com")
        await _verify(api_client, signed_in, fake_dns, target)

        organization_id = signed_in["organization_id"]
        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, organization_id)
            repo = TargetRepository(session, OrganizationContext(organization_id))
            row = await repo.get(UUID(target["id"]))
            assert row is not None

            discarded = discard_verification(row)

            assert discarded is True
            assert row.status is TargetStatus.UNVERIFIED, (
                "`verification_failed` would claim an attempt against the new value that "
                "nobody made"
            )
            assert row.verified_at is None
            assert row.verification_expires_at is None

        decision = await _resolve(organization_id, target["value"])
        assert decision.eligible is False
        assert decision.reason.value == "no_authorization_basis"

    async def test_discarding_nothing_reports_that_it_discarded_nothing(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any
    ) -> None:
        """The return value is what the edit's audit entry records, so it has to be true.

        A target nobody has tried to verify has no proof to discard, and saying otherwise
        would put "verification discarded" into the permanent record of an edit that
        discarded none.
        """
        from src.repositories.base import OrganizationContext
        from src.repositories.target import TargetRepository
        from src.services.targets.verification import discard_verification

        target = await _add(api_client, signed_in, target_payload, value="nothing-fixture.com")
        organization_id = signed_in["organization_id"]

        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, organization_id)
            row = await TargetRepository(session, OrganizationContext(organization_id)).get(
                UUID(target["id"])
            )
            assert row is not None

            assert discard_verification(row) is False
            assert row.status is TargetStatus.UNVERIFIED


# ── the two refusals that are not 404s ────────────────────────────────────────


class TestVerificationAppliesOnlyToDomains:
    @pytest.mark.parametrize("kind", ["address", "range"])
    async def test_an_address_or_range_target_is_refused_with_a_named_rule(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any, kind: str
    ) -> None:
        """Ruling D2 and FR-026 — a 409, deliberately, rather than a 404.

        The target exists and the operation does not apply to it. Answering "not found"
        would send an address owner looking for a target that is on their screen, and the
        thing they actually need to be told is that their route to scan-eligibility is a
        grant.
        """
        target = await _add(api_client, signed_in, target_payload, kind=kind)

        response = await api_client.post(
            _verification_path(signed_in, target["id"]),
            headers=signed_in["headers"],
            json={"method": "dns_txt"},
        )

        assert response.status_code == 409, response.text
        assert response.json()["rule"] == "verification_not_applicable"

    async def test_a_second_challenge_is_refused_while_one_is_live(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any
    ) -> None:
        """One live challenge per target, so a user is never shown two records to publish."""
        target = await _add(api_client, signed_in, target_payload, value="twice-fixture.com")
        await _issue(api_client, signed_in, target["id"])

        second = await api_client.post(
            _verification_path(signed_in, target["id"]),
            headers=signed_in["headers"],
            json={"method": "dns_txt"},
        )

        assert second.status_code == 409, second.text
        assert second.json()["rule"] == "challenge_already_live"

    async def test_an_expired_challenge_does_not_hold_the_slot(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any
    ) -> None:
        """The gap between `ux_challenges_one_live` and the rule it stands for.

        The index cannot include `expires_at > now()` — `now()` is not immutable — so an
        expired, unconsumed challenge occupies the unique slot forever unless issuance
        retires it first. Without that, a user whose challenge timed out is locked out of
        the one affordance that would fix their problem.
        """
        target = await _add(api_client, signed_in, target_payload, value="stale-fixture.com")
        first = await _issue(api_client, signed_in, target["id"])

        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, signed_in["organization_id"])
            await session.execute(
                text("UPDATE verification_challenges SET expires_at = :past WHERE id = :id"),
                {"past": utcnow() - timedelta(hours=1), "id": UUID(first["id"])},
            )

        reissued = await api_client.post(
            _verification_path(signed_in, target["id"]),
            headers=signed_in["headers"],
            json={"method": "dns_txt"},
        )

        assert reissued.status_code == 201, reissued.text
        assert reissued.json()["expected_record"] != first["expected_record"]

    async def test_checking_without_a_live_challenge_is_a_404(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any
    ) -> None:
        target = await _add(api_client, signed_in, target_payload, value="unissued-fixture.com")

        response = await _check(api_client, signed_in, target["id"])

        assert response.status_code == 404

    async def test_a_target_that_does_not_exist_in_a_project_that_does_is_a_404(
        self, api_client: Any, signed_in: dict[str, Any]
    ) -> None:
        """The project resolves and the target does not, which is the second of two checks.

        Worth its own case because the cross-tenant matrix cannot reach it: every request
        it makes fails at the *project* lookup, so the target check behind it was
        unexercised.
        """
        response = await api_client.post(
            _verification_path(signed_in, str(uuid4())),
            headers=signed_in["headers"],
            json={"method": "dns_txt"},
        )

        assert response.status_code == 404

    async def test_two_simultaneous_issues_yield_one_challenge_and_one_conflict(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any
    ) -> None:
        """Two tabs pressing the button at once. The index arbitrates, not the guard.

        The service check before the insert can be passed by both requests — that is what
        makes it advisory — so `ux_challenges_one_live` is what actually holds the rule,
        and the `IntegrityError` catch is what turns its verdict into the same 409 the
        guard produces. Without the catch, the loser gets a 500 for a request that was
        refused correctly.
        """
        target = await _add(api_client, signed_in, target_payload, value="race-fixture.com")

        results = await asyncio.gather(
            *(
                api_client.post(
                    _verification_path(signed_in, target["id"]),
                    headers=signed_in["headers"],
                    json={"method": "dns_txt"},
                )
                for _ in range(2)
            )
        )

        codes = sorted(response.status_code for response in results)
        assert codes == [201, 409], f"expected one issue and one conflict, got {codes}"
        for response in results:
            assert "IntegrityError" not in response.text

    async def test_the_record_name_tells_the_user_where_to_publish(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any
    ) -> None:
        """FR-021 — "display the exact record" means the name as well as the value."""
        target = await _add(api_client, signed_in, target_payload, value="where-fixture.com")

        dns_challenge = await _issue(api_client, signed_in, target["id"])
        assert dns_challenge["record_name"] == "_recon-verify.where-fixture.com"
        assert dns_challenge["expected_record"].startswith(RECORD_PREFIX)

        other = await _add(api_client, signed_in, target_payload, value="where-http-fixture.com")
        http_challenge = await _issue(api_client, signed_in, other["id"], method="http_file")
        assert http_challenge["record_name"] == checkers.HTTP_FILE_PATH


class TestAnAddressTargetIsUnaffected:
    async def test_it_is_not_reported_as_failing_verification(
        self, api_client: Any, signed_in: dict[str, Any], target_payload: Any
    ) -> None:
        """FR-026's second half, which is about the *display* rather than the refusal.

        An address target has no ownership route at all, so showing it as
        `verification_failed` would be reporting a failure at something it was never
        offered. It stays `unverified` — accurate, and the state a grant moves it out of.
        """
        target = await _add(
            api_client, signed_in, target_payload, kind="address", value=ROUTABLE_IPV4_ADDRESS
        )

        detail = await api_client.get(
            f"{signed_in['targets_path']}/{target['id']}", headers=signed_in["headers"]
        )

        assert detail.json()["status"] == "unverified"
        assert detail.json()["verification"] is None
