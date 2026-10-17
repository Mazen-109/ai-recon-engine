"""T028 — the resolver's default, written before the resolver exists.

Every rule that can answer *yes* is stubbed at T029, so almost everything here asserts a
refusal. That is the point rather than a limitation: the contract's guarantee is that the
answer is ineligible unless something specific authorized it, and the moment to prove a
default is before any rule has been enabled to hide it. Each user story then flips one
rule on and brings its own truth-table rows — T073, T089, T101, T113, T120.

Three properties are tested here that no later phase re-tests:

* **The denylist runs before any tenant data is read.** Asserted as "no statement reached
  the database", not by reading the code, because ordering is the kind of thing a later
  refactor changes without noticing.
* **A denylisted candidate stays denylisted even when the tenant stored a target that
  covers it.** Vacuous today and load-bearing from T120: it is the assertion that catches
  containment being enabled *above* the denylist rather than below it.
* **Every error path is ineligible.** Including the one that cannot happen yet — a step
  that raises — because that guarantee is the difference between a resolver that fails
  closed and a caller that has to remember a `try`.

The fixture inserts its rows directly rather than through the API, which is also how it
gets a target holding a private range: creation refuses those (FR-004), and a row that
predates a rule is exactly the case the denylist's second line exists for.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core.db import get_engine, get_sessionmaker, set_org_context
from src.repositories.base import OrganizationContext
from src.repositories.resolution import DenylistedCandidateError
from src.services.targets import denylist
from src.services.targets.eligibility import (
    Basis,
    Candidate,
    Decision,
    EligibilityResolver,
    Reason,
)
from tests.conftest import (
    ROUTABLE_IPV4_ADDRESS,
    ROUTABLE_IPV4_ADDRESS_INSIDE_RANGE,
    ROUTABLE_IPV4_RANGE,
    ROUTABLE_IPV6_ADDRESS_INSIDE_RANGE,
    ROUTABLE_IPV6_RANGE,
    VALID_PASSWORD,
    organization_id_from_token,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

#: Routable and stored, so "nothing matched" is an answer about scope rather than about an
#: empty table.
ROUTABLE_RANGE = "1.1.1.0/24"

#: Private, stored, and impossible to create through the API. Simulates a row written
#: before FR-004 existed — or a range that was reassigned into reserved space afterwards.
RESERVED_RANGE = "10.31.0.0/24"


def _owner_maker() -> async_sessionmaker[AsyncSession]:
    from src.core.config import get_settings

    return async_sessionmaker(
        create_async_engine(get_settings().migration_database_url), expire_on_commit=False
    )


@pytest.fixture(scope="module")
async def eligibility_tenant(configured_environment: None) -> dict[str, UUID]:
    """One organization holding two range targets — one routable, one reserved."""
    ids = {
        key: uuid4()
        for key in (
            "organization_id",
            "user_id",
            "project_id",
            "routable_target_id",
            "reserved_target_id",
        )
    }
    org, user, project = ids["organization_id"], ids["user_id"], ids["project_id"]
    marker = org.hex[:8]

    maker = _owner_maker()
    async with maker() as session, session.begin():
        await session.execute(
            text(
                "INSERT INTO organizations (id, name, slug, owner_user_id) VALUES (:id, :n, :n, :o)"
            ),
            {"id": org, "n": f"elig-{marker}", "o": user},
        )
        await session.execute(
            text(
                "INSERT INTO users (id, organization_id, email, email_normalized,"
                " password_hash, status, timezone)"
                " VALUES (:id, :org, :e, :e, 'not-a-real-hash', 'active', 'UTC')"
            ),
            {"id": user, "org": org, "e": f"elig-{marker}@example.com"},
        )
        await session.execute(
            text(
                "INSERT INTO projects (id, organization_id, name, status,"
                " created_by_user_id, created_at, updated_at)"
                " VALUES (:id, :org, :n, 'active', :u, now(), now())"
            ),
            {"id": project, "org": org, "n": f"elig-{marker}", "u": user},
        )
        for key, value in (
            ("routable_target_id", ROUTABLE_RANGE),
            ("reserved_target_id", RESERVED_RANGE),
        ):
            await session.execute(
                text(
                    "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
                    " normalized_value, network, status, labels, created_by_user_id,"
                    " created_at, updated_at)"
                    # `raw` and `net` carry the same string deliberately as two
                    # parameters: bound once, asyncpg deduces `text` and `cidr` for the
                    # same placeholder and refuses the statement.
                    " VALUES (:id, :org, :p, 'range', :raw, NULL, CAST(:net AS cidr),"
                    " 'unverified', '{}', :u, now(), now())"
                ),
                {
                    "id": ids[key],
                    "org": org,
                    "p": project,
                    "raw": value,
                    "net": value,
                    "u": user,
                },
            )
    return ids


@pytest.fixture
async def resolver(
    app_session: AsyncSession, eligibility_tenant: dict[str, UUID]
) -> EligibilityResolver:
    """A resolver on a real application-role session with the tenant context bound."""
    organization_id = eligibility_tenant["organization_id"]
    await set_org_context(app_session, organization_id)
    return EligibilityResolver(app_session, OrganizationContext(organization_id))


class TestTheDefaultIsDeny:
    async def test_an_unknown_candidate_is_ineligible_and_says_nothing_covers_it(
        self, resolver: EligibilityResolver
    ) -> None:
        decision = await resolver.resolve("9.9.9.9")
        assert decision == Decision.deny(Reason.NO_MATCHING_TARGET)

    async def test_a_hostname_nobody_registered_here_is_ineligible(
        self, resolver: EligibilityResolver
    ) -> None:
        decision = await resolver.resolve("nothing-here.example.com")
        assert decision.eligible is False
        assert decision.reason is Reason.NO_MATCHING_TARGET

    async def test_no_refusal_ever_carries_a_basis(self, resolver: EligibilityResolver) -> None:
        # FR-046's shape, checked on the paths a caller actually reaches. `basis` is what
        # travels with the scan record, so a populated basis on a refusal would be an
        # authorization record for traffic that was never authorized.
        for candidate in ("9.9.9.9", "127.0.0.1", "co.uk", ROUTABLE_RANGE):
            decision = await resolver.resolve(candidate)
            assert decision.eligible is False
            assert decision.basis is None
            assert decision.basis_grant_id is None


class TestTheDenylistRunsFirst:
    @pytest.mark.parametrize(
        "candidate",
        [
            "127.0.0.1",
            "10.0.0.5",
            "192.168.1.1",
            "169.254.1.1",
            "100.64.0.1",  # CGNAT — `is_private` is False (research R2)
            "224.0.0.1",  # multicast — `is_global` is True (research R2)
            "203.0.113.9",
            "::1",
            "ff02::1",
            "fe80::1",
            "192.168.0.0/24",
            "203.0.112.0/23",  # routable flags, contains TEST-NET-3 whole (research R3)
        ],
    )
    async def test_reserved_space_is_refused_by_name(
        self, resolver: EligibilityResolver, candidate: str
    ) -> None:
        decision = await resolver.resolve(candidate)
        assert decision.eligible is False
        assert decision.reason is Reason.DENYLISTED

    @pytest.mark.parametrize("candidate", ["1.0.0.1", "9.9.9.0/24", "2606:4700:4700::1111"])
    async def test_routable_space_reaches_the_inclusion_rules(
        self, resolver: EligibilityResolver, candidate: str
    ) -> None:
        # The control for the parametrization above. Without it, a denylist that refused
        # everything would pass every test in this class.
        #
        # None of these three is a value the fixture stored — deliberately, since T036
        # enabled exact-match inclusion: `1.1.1.0/24` *is* stored and now answers
        # `no_authorization_basis`, which is a different correct answer and would make
        # this a test of two things at once.
        decision = await resolver.resolve(candidate)
        assert decision.reason is Reason.NO_MATCHING_TARGET

    async def test_a_stored_routable_target_is_matched_and_refused_for_want_of_a_basis(
        self, resolver: EligibilityResolver, eligibility_tenant: dict[str, UUID]
    ) -> None:
        """The other half of the control, so the pair pins step 1 against step 3.

        `1.1.1.0/24` is stored and routable, so the denylist has nothing to say about it
        and inclusion does. A resolver that refused it as `denylisted` would be applying
        the table to tenant data, which is the mirror image of the defect above.
        """
        decision = await resolver.resolve(ROUTABLE_RANGE)

        assert decision.reason is Reason.NO_AUTHORIZATION_BASIS
        assert decision.matched_target_id == eligibility_tenant["routable_target_id"]
        assert decision.eligible is False

    async def test_a_denylisted_candidate_reads_no_tenant_data_at_all(
        self, resolver: EligibilityResolver, app_session: AsyncSession
    ) -> None:
        """Step 1 is ordered before step 2, asserted as an absence of queries.

        The contract's reason for the ordering outlives any one implementation: the answer
        for `127.0.0.1` must not depend on what a tenant stored, and a reserved candidate
        must not be able to make the privileged resolver path run at all.
        """
        statements: list[str] = []

        def _record(*args: Any) -> None:
            statements.append(str(args[2]))

        sync_engine = get_engine().sync_engine
        event.listen(sync_engine, "before_cursor_execute", _record)
        try:
            decision = await resolver.resolve("127.0.0.1")
        finally:
            event.remove(sync_engine, "before_cursor_execute", _record)

        assert decision.reason is Reason.DENYLISTED
        assert statements == [], f"the denylist ran after a query: {statements}"

    async def test_the_probe_above_would_have_seen_a_query(
        self, resolver: EligibilityResolver, app_session: AsyncSession
    ) -> None:
        # Otherwise the assertion above passes because the listener was never wired to
        # the engine this session runs on, which is the failure it could not distinguish.
        statements: list[str] = []

        def _record(*args: Any) -> None:
            statements.append(str(args[2]))

        sync_engine = get_engine().sync_engine
        event.listen(sync_engine, "before_cursor_execute", _record)
        try:
            await app_session.execute(text("SELECT 1"))
        finally:
            event.remove(sync_engine, "before_cursor_execute", _record)

        assert statements

    async def test_a_stored_target_covering_reserved_space_does_not_authorize_it(
        self, resolver: EligibilityResolver
    ) -> None:
        """The ordering assertion that bites from T120 onwards.

        The fixture stored `10.31.0.0/24` as a target, which the API would refuse today.
        Once range containment is enabled, a resolver that consulted inclusion before the
        denylist would answer about this row — so this test is the one that fails if the
        step order is ever inverted.
        """
        decision = await resolver.resolve("10.31.0.9")
        assert decision.reason is Reason.DENYLISTED

    async def test_a_hostname_is_not_denylisted_here(self, resolver: EligibilityResolver) -> None:
        # A name has no address until something resolves it, and resolution is dispatch
        # time — Spec 004 re-applies the denylist to whatever the name resolved to. A name
        # refused *here* would have to be refused on a lookup this module does not do.
        decision = await resolver.resolve("localhost.example.com")
        assert decision.reason is Reason.NO_MATCHING_TARGET


class TestEveryErrorPathIsIneligible:
    @pytest.mark.parametrize(
        "candidate",
        [
            "",
            "   ",
            "not a host",
            "co.uk",  # a public suffix — nobody controls it, so nobody can authorize it
            "localhost",
            "http://example.com",
            "example.com/admin",
            "1.1.1.5/24",  # not a network; widening it silently would answer about 256 hosts
            "1.1.1.0/33",
        ],
    )
    async def test_a_candidate_that_cannot_be_read_is_covered_by_nothing(
        self, resolver: EligibilityResolver, candidate: str
    ) -> None:
        decision = await resolver.resolve(candidate)
        assert decision.eligible is False
        assert decision.reason is Reason.NO_MATCHING_TARGET

    async def test_a_step_that_raises_resolves_to_ineligible_rather_than_propagating(
        self, resolver: EligibilityResolver
    ) -> None:
        """The guarantee, fault-injected — it has no other way to be exercised.

        `resolution_failed` rather than `no_matching_target` on purpose: the tenant
        authorized nothing is a claim about their data, and an audit trail that records it
        for a database outage is wrong in the direction that gets believed.
        """

        async def _explode(candidate: Candidate) -> Decision | None:
            raise RuntimeError("the database went away mid-resolution")

        resolver._exclusion_step = _explode  # type: ignore[method-assign]
        decision = await resolver.resolve("9.9.9.9")

        assert decision.eligible is False
        assert decision.reason is Reason.RESOLUTION_FAILED
        assert decision.basis is None

    async def test_the_repositorys_own_denylist_guard_still_answers_denylisted(
        self, resolver: EligibilityResolver
    ) -> None:
        """The second line, fault-injected past the first.

        `ResolutionRepository` refuses reserved space at the D7 boundary as well. If a
        future step reaches it with a candidate step 1 no longer catches, the answer must
        still be `denylisted` — the same refusal, arrived at more expensively.
        """

        async def _raise_at_the_boundary(candidate: Candidate) -> Decision | None:
            raise DenylistedCandidateError(denylist.ENTRIES[0])

        resolver._exclusion_step = _raise_at_the_boundary  # type: ignore[method-assign]
        decision = await resolver.resolve("9.9.9.9")

        assert decision.eligible is False
        assert decision.reason is Reason.DENYLISTED


# ── T078, T079, T081, T083 — the grant basis (US4) ────────────────────────────────────
#
# **This is the second rule that can answer yes, and the first one that authorizes
# something the tenant does not control.** Everything above is a refusal; T073 added
# ownership, and these rows add the basis constitution v1.1.0 exists for — a bug bounty
# hunter, who cannot publish DNS for a domain they do not own, reaching eligibility.
#
# Driven through the API rather than by seeding rows, unlike the fixtures above. Those
# seed states the API deliberately cannot produce (a target holding a private range); a
# grant reaching eligibility is the whole user journey of SC-015, and a test that inserted
# the attachment directly would pass with the scope check deleted.

GRANTS = "/api/v1/authorization-grants"
PROJECTS = "/api/v1/projects"


@pytest.fixture
async def tenant(api_client: Any, confirmed_user: str, clean_redis: None) -> dict[str, Any]:
    login = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    assert login.status_code == 200, login.text
    token = str(login.json()["access_token"])
    headers = {"Authorization": f"Bearer {token}"}

    created = await api_client.post(PROJECTS, headers=headers, json={"name": "Bounty work"})
    assert created.status_code == 201, created.text
    project_id = str(created.json()["id"])

    return {
        "headers": headers,
        "organization_id": organization_id_from_token(token),
        "project_id": project_id,
        "targets_path": f"{PROJECTS}/{project_id}/targets",
    }


async def _add_target(api_client: Any, tenant: dict[str, Any], payload: Any) -> dict[str, Any]:
    response = await api_client.post(
        tenant["targets_path"], headers=tenant["headers"], json=payload
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


async def _record_grant(api_client: Any, tenant: dict[str, Any], payload: Any) -> dict[str, Any]:
    response = await api_client.post(GRANTS, headers=tenant["headers"], json=payload)
    assert response.status_code == 201, response.text
    return dict(response.json())


def _authorization_path(tenant: dict[str, Any], target_id: str) -> str:
    return f"{tenant['targets_path']}/{target_id}/authorization"


async def _current_version(api_client: Any, tenant: dict[str, Any], target_id: str) -> str:
    """Read the target's `version` so a write can carry the precondition (T112).

    A read before the write, which is what the guard is *for* — a client that has not seen
    the row has no business overwriting it. Read here rather than threaded through every
    caller because this file's subject is the resolver's answer, not concurrency: a test
    about grant scope should not have to carry a version counter to say what it means.
    """
    read = await api_client.get(f"{tenant['targets_path']}/{target_id}", headers=tenant["headers"])
    assert read.status_code == 200, read.text
    return str(read.json()["version"])


async def _attach(api_client: Any, tenant: dict[str, Any], target_id: str, grant_id: str) -> Any:
    return await api_client.put(
        _authorization_path(tenant, target_id),
        headers={
            **tenant["headers"],
            "If-Match": await _current_version(api_client, tenant, target_id),
        },
        json={"grant_id": grant_id},
    )


async def _resolve(organization_id: UUID, candidate: str) -> Decision:
    """Ask the resolver on its own session — what Spec 004's dispatcher will be told."""
    maker = get_sessionmaker()
    async with maker() as session, session.begin():
        await set_org_context(session, organization_id)
        return await EligibilityResolver(session, OrganizationContext(organization_id)).resolve(
            candidate
        )


class TestAnAttestationIsNeverABasis:
    """T079, FR-046, SC-013 — **the test that catches the grant model degrading back**.

    A grant sitting in the tenant's account authorizes nothing on its own; a target
    sitting under an affirmed attestation authorizes nothing either. Only the attachment
    of one to the other, inside the declared scope, produces a basis. Delete the scope
    check and the first test here still passes — which is why the second one exists.
    """

    async def test_a_target_with_only_an_attestation_is_refused(
        self, api_client, tenant, target_payload
    ) -> None:
        target = await _add_target(api_client, tenant, target_payload())

        decision = await _resolve(tenant["organization_id"], target["value"])

        assert decision.eligible is False
        assert decision.reason is Reason.NO_AUTHORIZATION_BASIS
        assert decision.basis is None

    async def test_a_grant_that_covers_it_but_is_not_attached_authorizes_nothing(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        """Scope alone is not a basis, and this is the assertion that says so.

        The grant's scope names this exact domain and the grant is live. Nothing is
        attached, so the answer is still `no_authorization_basis` — the attachment is the
        recorded decision that *this* target stands on *that* engagement, and inferring it
        from an overlap would make every scope a standing authorization for anything a
        tenant ever adds inside it.
        """
        target = await _add_target(api_client, tenant, target_payload())
        await _record_grant(api_client, tenant, grant_payload(scope=[target["value"]]))

        decision = await _resolve(tenant["organization_id"], target["value"])

        assert decision.eligible is False
        assert decision.reason is Reason.NO_AUTHORIZATION_BASIS

    async def test_the_row_summary_agrees(self, api_client, tenant, target_payload) -> None:
        """`scan_eligible` and the resolver read the same facts and must not disagree."""
        target = await _add_target(api_client, tenant, target_payload())

        assert target["scan_eligible"] is False
        assert target["authorization_basis"] is None


class TestAttachingInsideAndOutsideTheScope:
    """T078, FR-042 — the check that makes `authorization_grant_id` mean something."""

    async def test_a_target_inside_the_scope_reaches_eligibility(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        target = await _add_target(api_client, tenant, target_payload())
        grant = await _record_grant(api_client, tenant, grant_payload(scope=[target["value"]]))

        attached = await _attach(api_client, tenant, target["id"], grant["id"])

        assert attached.status_code == 200, attached.text
        assert attached.json()["status"] == "authorized"
        assert attached.json()["scan_eligible"] is True
        assert attached.json()["authorization_basis"] == {
            "form": "grant",
            "grant_id": grant["id"],
            "grant_name": grant["name"],
            "expires_at": attached.json()["authorization_basis"]["expires_at"],
        }
        assert attached.json()["lapsed_grant"] is None

        decision = await _resolve(tenant["organization_id"], target["value"])
        assert decision.eligible is True
        assert decision.reason is Reason.GRANT_AUTHORIZED
        assert decision.basis is Basis.GRANT
        assert str(decision.basis_grant_id) == grant["id"]

    async def test_a_target_outside_the_scope_is_refused_by_name(
        self, api_client, tenant, target_payload, grant_payload, routable_domain
    ) -> None:
        target = await _add_target(api_client, tenant, target_payload())
        grant = await _record_grant(api_client, tenant, grant_payload(scope=[routable_domain()]))

        attached = await _attach(api_client, tenant, target["id"], grant["id"])

        assert attached.status_code == 400, attached.text
        assert attached.json()["rule"] == "outside_grant_scope"

    async def test_the_refused_attachment_wrote_nothing(
        self, api_client, tenant, target_payload, grant_payload, routable_domain
    ) -> None:
        target = await _add_target(api_client, tenant, target_payload())
        grant = await _record_grant(api_client, tenant, grant_payload(scope=[routable_domain()]))

        await _attach(api_client, tenant, target["id"], grant["id"])

        decision = await _resolve(tenant["organization_id"], target["value"])
        assert decision.reason is Reason.NO_AUTHORIZATION_BASIS

    async def test_a_subdomain_inherits_from_the_scoped_apex(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        """Ruling D1 for the grant basis — the consequence the contract spells out.

        A live grant covering `acme.com` authorizes `api.acme.com` exactly as a verified
        apex does, and the *reason* differs so FR-044 stays answerable: `grant_authorized`
        rather than `verified_domain`.
        """
        apex = await _add_target(api_client, tenant, target_payload())
        grant = await _record_grant(api_client, tenant, grant_payload(scope=[apex["value"]]))
        assert (await _attach(api_client, tenant, apex["id"], grant["id"])).status_code == 200

        decision = await _resolve(tenant["organization_id"], f"api.{apex['value']}")

        assert decision.eligible is True
        assert decision.reason is Reason.GRANT_AUTHORIZED
        assert decision.matched_target_id == UUID(apex["id"])

    async def test_a_sibling_domain_is_not_covered(
        self, api_client, tenant, target_payload, grant_payload, routable_domain
    ) -> None:
        """The control for the inheritance above — ancestry stops at the registrable name."""
        apex = await _add_target(api_client, tenant, target_payload())
        grant = await _record_grant(api_client, tenant, grant_payload(scope=[apex["value"]]))
        await _attach(api_client, tenant, apex["id"], grant["id"])

        decision = await _resolve(tenant["organization_id"], routable_domain())

        assert decision.eligible is False
        assert decision.reason is Reason.NO_MATCHING_TARGET


class TestRevocationAndExpiryBiteImmediately:
    """T081, FR-041, SC-014 — **no grace period**, and two distinct reasons."""

    async def test_revocation_makes_an_attached_target_ineligible_at_once(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        target = await _add_target(api_client, tenant, target_payload())
        grant = await _record_grant(api_client, tenant, grant_payload(scope=[target["value"]]))
        await _attach(api_client, tenant, target["id"], grant["id"])
        assert (await _resolve(tenant["organization_id"], target["value"])).eligible is True

        revoked = await api_client.request(
            "DELETE", f"{GRANTS}/{grant['id']}", headers=tenant["headers"]
        )

        assert revoked.status_code == 200, revoked.text
        assert revoked.json()["attached_target_count"] == 1
        decision = await _resolve(tenant["organization_id"], target["value"])
        assert decision.eligible is False
        assert decision.reason is Reason.GRANT_REVOKED
        # The screen must be able to say what the resolver says. Before `lapsed_grant`
        # this target read exactly like one that never had a grant (quickstart Scenario 6).
        detail = await api_client.get(
            f"{tenant['targets_path']}/{target['id']}", headers=tenant["headers"]
        )
        assert detail.json()["authorization_basis"] is None
        lapsed = detail.json()["lapsed_grant"]
        assert lapsed["grant_id"] == grant["id"]
        assert lapsed["grant_name"] == grant["name"]
        assert lapsed["state"] == "revoked"
        assert lapsed["revoked_at"] is not None

    async def test_expiry_makes_an_attached_target_ineligible_at_once(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        """Distinct from revocation, and reached by shortening a real engagement.

        The window is opened in the past so the amendment that closes it is a legitimate
        one — `ck_grants_window_ordered` still holds, and no test writes a state the API
        could not produce.
        """
        started = datetime.now(UTC) - timedelta(days=30)
        target = await _add_target(api_client, tenant, target_payload())
        grant = await _record_grant(
            api_client,
            tenant,
            grant_payload(
                scope=[target["value"]],
                effective_from=started.isoformat(),
                expires_at=(started + timedelta(days=60)).isoformat(),
            ),
        )
        await _attach(api_client, tenant, target["id"], grant["id"])
        assert (await _resolve(tenant["organization_id"], target["value"])).eligible is True

        amended = await api_client.request(
            "PATCH",
            f"{GRANTS}/{grant['id']}",
            headers=tenant["headers"],
            json={"expires_at": (started + timedelta(days=1)).isoformat()},
        )

        assert amended.status_code == 200, amended.text
        assert amended.json()["state"] == "expired"
        decision = await _resolve(tenant["organization_id"], target["value"])
        assert decision.eligible is False
        assert decision.reason is Reason.GRANT_EXPIRED
        detail = await api_client.get(
            f"{tenant['targets_path']}/{target['id']}", headers=tenant["headers"]
        )
        lapsed = detail.json()["lapsed_grant"]
        assert lapsed["grant_id"] == grant["id"]
        assert lapsed["state"] == "expired"
        assert lapsed["revoked_at"] is None

    async def test_narrowing_the_scope_orphans_the_target_without_detaching_it(
        self, api_client, tenant, target_payload, grant_payload, routable_domain
    ) -> None:
        """T088 — reported, not silently detached, and `outside_grant_scope` afterwards.

        Eligibility is computed, so no target row changes and the host stops being
        scannable at commit. The attachment survives because it is the record of what
        authorized the traffic already sent; the response is the only place the user will
        be told which rows it just cost them.
        """
        target = await _add_target(api_client, tenant, target_payload())
        grant = await _record_grant(
            api_client, tenant, grant_payload(scope=[target["value"], routable_domain()])
        )
        await _attach(api_client, tenant, target["id"], grant["id"])

        amended = await api_client.request(
            "PATCH",
            f"{GRANTS}/{grant['id']}",
            headers=tenant["headers"],
            json={"scope": [routable_domain()]},
        )

        assert amended.status_code == 200, amended.text
        assert amended.json()["orphaned_target_ids"] == [target["id"]]
        decision = await _resolve(tenant["organization_id"], target["value"])
        assert decision.eligible is False
        assert decision.reason is Reason.OUTSIDE_GRANT_SCOPE

    async def test_attaching_to_a_revoked_grant_is_refused_by_name(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        target = await _add_target(api_client, tenant, target_payload())
        grant = await _record_grant(api_client, tenant, grant_payload(scope=[target["value"]]))
        await api_client.request("DELETE", f"{GRANTS}/{grant['id']}", headers=tenant["headers"])

        attached = await _attach(api_client, tenant, target["id"], grant["id"])

        assert attached.status_code == 400, attached.text
        assert attached.json()["rule"] == "grant_revoked"

    async def test_attaching_to_an_expired_grant_is_refused_by_name(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        started = datetime.now(UTC) - timedelta(days=30)
        target = await _add_target(api_client, tenant, target_payload())
        grant = await _record_grant(
            api_client,
            tenant,
            grant_payload(
                scope=[target["value"]],
                effective_from=started.isoformat(),
                expires_at=(started + timedelta(days=1)).isoformat(),
            ),
        )

        attached = await _attach(api_client, tenant, target["id"], grant["id"])

        assert attached.status_code == 400, attached.text
        assert attached.json()["rule"] == "grant_expired"


class TestTheBountyHunterJourney:
    """T083, SC-015 — **full eligibility with no DNS control anywhere**.

    The scenario the constitution amendment exists for, end to end: a program publishes a
    scope of domains and a netblock, the hunter records it with its evidence and expiry,
    attaches both kinds of target, and both become scannable. Nothing in this test issues
    a challenge, publishes a record, or resolves a name — because the persona cannot.
    """

    async def test_domains_and_a_netblock_reach_eligibility_without_verification(
        self, api_client, tenant, target_payload, grant_payload, routable_domain
    ) -> None:
        program_domain = routable_domain()
        grant = await _record_grant(
            api_client,
            tenant,
            grant_payload(
                name="Acme Public Bug Bounty",
                scope=[program_domain, ROUTABLE_IPV4_RANGE],
                scope_statement="*.acme and the published netblock are in scope.",
            ),
        )

        domain_target = await _add_target(
            api_client, tenant, target_payload(kind="domain", value=program_domain)
        )
        range_target = await _add_target(
            api_client, tenant, target_payload(kind="range", value=ROUTABLE_IPV4_RANGE)
        )

        for target in (domain_target, range_target):
            attached = await _attach(api_client, tenant, target["id"], grant["id"])
            assert attached.status_code == 200, attached.text
            assert attached.json()["scan_eligible"] is True
            assert attached.json()["verification"] is None

        for candidate in (program_domain, f"www.{program_domain}", ROUTABLE_IPV4_RANGE):
            decision = await _resolve(tenant["organization_id"], candidate)
            assert decision.eligible is True, candidate
            assert decision.reason is Reason.GRANT_AUTHORIZED, candidate
            assert decision.basis is Basis.GRANT, candidate

    async def test_an_address_inside_the_scoped_netblock_is_reached_from_t120(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        """The boundary US4 shipped with, moved by T120 — kept as the record of the move.

        Through US4 and US5 this asserted `no_matching_target` and named T120 as the task
        that would flip it. The grant's scope always covered `1.1.1.1` — containment is
        what `resolve_grant_scope_matches` answers — and what was missing was step 3:
        nothing matched an address candidate against a stored **range** target, so there
        was no `matched_target_id` for a basis to attach to.

        Rewritten rather than deleted. The deferral was deliberate and asserted, and the
        assertion changing is the evidence the deferral closed; a test quietly removed
        leaves no record that the boundary ever existed. `TestARangeCoversTheAddressesInsideIt`
        below is where the behaviour is covered in full.
        """
        range_target = await _add_target(
            api_client, tenant, target_payload(kind="range", value=ROUTABLE_IPV4_RANGE)
        )
        grant = await _record_grant(api_client, tenant, grant_payload(scope=[ROUTABLE_IPV4_RANGE]))
        await _attach(api_client, tenant, range_target["id"], grant["id"])

        decision = await _resolve(tenant["organization_id"], ROUTABLE_IPV4_ADDRESS_INSIDE_RANGE)

        assert decision.eligible is True
        assert decision.reason is Reason.GRANT_AUTHORIZED
        assert decision.matched_target_id == UUID(range_target["id"])


class TestOwnershipSupersedesAGrant:
    """The precedence `ck_targets_verified_at_consistent` decided, asserted as behaviour.

    A verified target cannot be written as `authorized` — the constraint ties `verified_at`
    to `status = 'verified'` — so attaching a grant to one records the basis beside the
    proof and leaves the status alone. It is also the right way round: an ownership proof
    is the stronger claim and does not end when somebody else's engagement does.
    """

    async def test_a_verified_target_keeps_its_ownership_basis(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        target = await _add_target(api_client, tenant, target_payload())
        grant = await _record_grant(api_client, tenant, grant_payload(scope=[target["value"]]))

        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, tenant["organization_id"])
            await session.execute(
                text(
                    "UPDATE targets SET status = 'verified', verified_at = now(),"
                    " verification_expires_at = now() + interval '90 days' WHERE id = :id"
                ),
                {"id": target["id"]},
            )

        attached = await _attach(api_client, tenant, target["id"], grant["id"])

        assert attached.status_code == 200, attached.text
        assert attached.json()["status"] == "verified"
        assert attached.json()["authorization_basis"]["form"] == "ownership"

        decision = await _resolve(tenant["organization_id"], target["value"])
        assert decision.reason is Reason.VERIFIED_DOMAIN
        assert decision.basis is Basis.OWNERSHIP


# ── T095, T096, T098 — exclusions (US5) ───────────────────────────────────────────────
#
# **Step 2, and the only step that can overrule a yes.** Everything above this line is
# about reaching eligibility; these rows are about taking it away again, and FR-013 makes
# that precedence absolute: it does not depend on creation order, it is not scoped to the
# target that would otherwise include the candidate, and it beats both bases equally.
#
# Driven through the API for the reason the grant rows above give — an exclusion inserted
# directly would pass with the containment check deleted, and that check is FR-014.


async def _verify(organization_id: UUID, target_id: str) -> None:
    """Give a target a current ownership proof, the way T073's rows do.

    Written directly because publishing a real DNS record is not something a test can do;
    `TestOwnershipSupersedesAGrant` above established the shape.
    """
    maker = get_sessionmaker()
    async with maker() as session, session.begin():
        await set_org_context(session, organization_id)
        await session.execute(
            text(
                "UPDATE targets SET status = 'verified', verified_at = now(),"
                " verification_expires_at = now() + interval '90 days' WHERE id = :id"
            ),
            {"id": target_id},
        )


async def _exclude(api_client: Any, tenant: dict[str, Any], target_id: str, value: str) -> Any:
    return await api_client.post(
        f"{tenant['targets_path']}/{target_id}/exclusions",
        headers=tenant["headers"],
        json={"value": value},
    )


async def _exclude_from_grant(
    api_client: Any, tenant: dict[str, Any], grant_id: str, value: str
) -> Any:
    return await api_client.post(
        f"{GRANTS}/{grant_id}/exclusions", headers=tenant["headers"], json={"value": value}
    )


class TestAnExclusionOutranksEveryInclusion:
    """T095, FR-013 — absolute precedence over both bases, in either creation order."""

    async def test_an_exclusion_beats_inheritance_from_a_verified_apex(
        self, api_client, tenant, target_payload
    ) -> None:
        apex = await _add_target(api_client, tenant, target_payload())
        await _verify(tenant["organization_id"], apex["id"])
        excluded = f"legacy.{apex['value']}"

        assert (await _exclude(api_client, tenant, apex["id"], excluded)).status_code == 201

        decision = await _resolve(tenant["organization_id"], excluded)
        assert decision.eligible is False
        assert decision.reason is Reason.EXCLUDED
        assert decision.matched_target_id == UUID(apex["id"])
        assert decision.basis is None

    async def test_a_sibling_of_the_excluded_host_is_untouched(
        self, api_client, tenant, target_payload
    ) -> None:
        """The control. An exclusion that took its whole apex with it would pass the test
        above and be useless — narrowing has to be as precise as the granting was."""
        apex = await _add_target(api_client, tenant, target_payload())
        await _verify(tenant["organization_id"], apex["id"])
        await _exclude(api_client, tenant, apex["id"], f"legacy.{apex['value']}")

        decision = await _resolve(tenant["organization_id"], f"api.{apex['value']}")

        assert decision.eligible is True
        assert decision.reason is Reason.VERIFIED_DOMAIN

    async def test_an_exclusion_beats_a_grants_declared_scope(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        target = await _add_target(api_client, tenant, target_payload())
        grant = await _record_grant(api_client, tenant, grant_payload(scope=[target["value"]]))
        await _attach(api_client, tenant, target["id"], grant["id"])
        excluded = f"payments.{target['value']}"

        assert (await _exclude(api_client, tenant, target["id"], excluded)).status_code == 201

        assert (await _resolve(tenant["organization_id"], excluded)).reason is Reason.EXCLUDED
        still_covered = await _resolve(tenant["organization_id"], target["value"])
        assert still_covered.reason is Reason.GRANT_AUTHORIZED

    async def test_precedence_does_not_depend_on_creation_order(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        """FR-013 in as many words: the exclusion is written **before** the basis exists.

        A resolver that applied exclusions only to what was authorized at the time they
        were added would pass every test above this one.
        """
        target = await _add_target(api_client, tenant, target_payload())
        excluded = f"payments.{target['value']}"
        assert (await _exclude(api_client, tenant, target["id"], excluded)).status_code == 201

        grant = await _record_grant(api_client, tenant, grant_payload(scope=[target["value"]]))
        await _attach(api_client, tenant, target["id"], grant["id"])

        assert (await _resolve(tenant["organization_id"], excluded)).reason is Reason.EXCLUDED

    async def test_excluding_a_targets_own_value_leaves_nothing_eligible(
        self, api_client, tenant, target_payload
    ) -> None:
        """The spec's edge case, permitted and surfaced rather than refused.

        Excluding `example.com` from the target `example.com` is a target that can never
        be scanned. That is a state a user can reach on purpose — an engagement paused
        without dismantling its inventory — and refusing it would be the system deciding
        what they meant.
        """
        apex = await _add_target(api_client, tenant, target_payload())
        await _verify(tenant["organization_id"], apex["id"])

        assert (await _exclude(api_client, tenant, apex["id"], apex["value"])).status_code == 201

        for candidate in (apex["value"], f"api.{apex['value']}"):
            assert (await _resolve(tenant["organization_id"], candidate)).reason is Reason.EXCLUDED


class TestPrecedenceIsOrganizationWide:
    """T096 — **not** scoped to the target that would otherwise include the candidate.

    The defeat this prevents is cheap to perform: narrow a scope with an exclusion, then
    add a second, broader target and the narrowing evaporates. FR-013 is evaluated over
    the organization for exactly that reason, and this is the only test that tells the two
    implementations apart.
    """

    async def test_a_host_excluded_under_one_target_stays_excluded_under_another(
        self, api_client, tenant, target_payload, routable_domain
    ) -> None:
        apex_value = routable_domain()
        branch = await _add_target(api_client, tenant, target_payload(value=f"sub.{apex_value}"))
        apex = await _add_target(api_client, tenant, target_payload(value=apex_value))
        await _verify(tenant["organization_id"], apex["id"])

        excluded = f"deep.sub.{apex_value}"
        assert (await _exclude(api_client, tenant, branch["id"], excluded)).status_code == 201

        decision = await _resolve(tenant["organization_id"], excluded)

        assert decision.eligible is False
        assert decision.reason is Reason.EXCLUDED
        assert decision.matched_target_id == UUID(branch["id"])

    async def test_the_broader_target_still_authorizes_everything_else(
        self, api_client, tenant, target_payload, routable_domain
    ) -> None:
        apex_value = routable_domain()
        branch = await _add_target(api_client, tenant, target_payload(value=f"sub.{apex_value}"))
        apex = await _add_target(api_client, tenant, target_payload(value=apex_value))
        await _verify(tenant["organization_id"], apex["id"])
        await _exclude(api_client, tenant, branch["id"], f"deep.sub.{apex_value}")

        decision = await _resolve(tenant["organization_id"], f"other.sub.{apex_value}")

        assert decision.eligible is True
        assert decision.reason is Reason.VERIFIED_DOMAIN
        assert decision.matched_target_id == UUID(apex["id"])


class TestAGrantCarriesItsOwnOutOfScopeList:
    """T098, FR-043 — the program's published exclusions, on the grant that carries them.

    Copied onto every target instead, the list drifts the moment the program edits it —
    and one grant commonly covers targets in several projects, so "every target" is not a
    set the user can see in one place.
    """

    async def test_a_grant_exclusion_suppresses_a_host_inside_the_scope(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        target = await _add_target(api_client, tenant, target_payload())
        grant = await _record_grant(api_client, tenant, grant_payload(scope=[target["value"]]))
        await _attach(api_client, tenant, target["id"], grant["id"])
        excluded = f"out-of-scope.{target['value']}"

        response = await _exclude_from_grant(api_client, tenant, grant["id"], excluded)

        assert response.status_code == 201, response.text
        assert (await _resolve(tenant["organization_id"], excluded)).reason is Reason.EXCLUDED
        sibling = await _resolve(tenant["organization_id"], f"api.{target['value']}")
        assert sibling.reason is Reason.GRANT_AUTHORIZED

    async def test_a_grant_exclusion_also_beats_an_ownership_proof(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        """Neither level outranks the other — both are read by the same step.

        The grant's out-of-scope list suppresses a host a *verified* target would
        otherwise authorize, which is what "the same absolute precedence" in FR-043 has
        to mean if it means anything.
        """
        target = await _add_target(api_client, tenant, target_payload())
        await _verify(tenant["organization_id"], target["id"])
        grant = await _record_grant(api_client, tenant, grant_payload(scope=[target["value"]]))
        excluded = f"out-of-scope.{target['value']}"

        created = await _exclude_from_grant(api_client, tenant, grant["id"], excluded)
        assert created.status_code == 201, created.text

        decision = await _resolve(tenant["organization_id"], excluded)
        assert decision.reason is Reason.EXCLUDED
        assert decision.matched_target_id is None

    async def test_removing_the_exclusion_gives_the_host_back(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        target = await _add_target(api_client, tenant, target_payload())
        grant = await _record_grant(api_client, tenant, grant_payload(scope=[target["value"]]))
        await _attach(api_client, tenant, target["id"], grant["id"])
        excluded = f"out-of-scope.{target['value']}"
        created = await _exclude_from_grant(api_client, tenant, grant["id"], excluded)

        removed = await api_client.delete(
            f"{GRANTS}/{grant['id']}/exclusions/{created.json()['id']}",
            headers=tenant["headers"],
        )

        assert removed.status_code == 204, removed.text
        back = await _resolve(tenant["organization_id"], excluded)
        assert back.reason is Reason.GRANT_AUTHORIZED

    async def test_a_revoked_grants_out_of_scope_list_still_denies(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        """A narrowing does not lapse on its own, at either level.

        The tempting reading is that a revoked grant should stop having opinions — its
        *authorization* certainly does, at the instant it is revoked. But an exclusion is
        not an authorization, and filtering these by the owner's state would mean scope
        widens by the passage of time, with no act to audit and nobody to notice. Here the
        target keeps an ownership proof of its own, so the grant dying takes nothing else
        with it and the carve-out is the only thing deciding.
        """
        target = await _add_target(api_client, tenant, target_payload())
        await _verify(tenant["organization_id"], target["id"])
        grant = await _record_grant(api_client, tenant, grant_payload(scope=[target["value"]]))
        excluded = f"out-of-scope.{target['value']}"
        await _exclude_from_grant(api_client, tenant, grant["id"], excluded)

        revoked = await api_client.delete(f"{GRANTS}/{grant['id']}", headers=tenant["headers"])
        assert revoked.status_code == 200, revoked.text

        assert (await _resolve(tenant["organization_id"], excluded)).reason is Reason.EXCLUDED
        # And the control: revocation took nothing else away, because ownership is the
        # basis here and it does not end when somebody else's engagement does.
        sibling = await _resolve(tenant["organization_id"], f"api.{target['value']}")
        assert sibling.reason is Reason.VERIFIED_DOMAIN


# ── T117, T120 — containment (US7) ────────────────────────────────────────────────────


class TestARangeCoversTheAddressesInsideIt:
    """T117, T120, FR-005 — the whole point of storing a netblock as one target.

    Until this phase the resolver matched an address candidate only against an address
    target, so a tenant who entered `1.1.1.0/24` and then asked about `1.1.1.1` was told
    nothing covered it. Every other surface disagreed with that answer — the target
    existed, it was in scope, the list showed it as scannable — which is the shape a
    resolver bug takes when it is the only reader of a rule nothing else consults. It is
    the second time this spec has found that shape; the first was Phase 8's retired rows.

    A range cannot carry an ownership proof (FR-026), so a grant is the only basis these
    tests can use. That is not a limitation of the fixture; it is the product.
    """

    async def _covered_range(
        self, api_client: Any, tenant: dict[str, Any], target_payload: Any, grant_payload: Any
    ) -> dict[str, Any]:
        """A stored range with a live grant covering it — the precondition, once."""
        target = await _add_target(
            api_client, tenant, target_payload(kind="range", value=ROUTABLE_IPV4_RANGE)
        )
        grant = await _record_grant(api_client, tenant, grant_payload(scope=[ROUTABLE_IPV4_RANGE]))
        attached = await _attach(api_client, tenant, target["id"], grant["id"])
        assert attached.status_code == 200, attached.text
        return {"target": target, "grant": grant}

    async def test_an_address_inside_a_stored_range_is_eligible(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        """The row that flips at T120.

        `test_an_address_inside_the_scoped_netblock_is_not_yet_reached` asserted the
        opposite two phases ago and named this task as the reason it would change. That
        test was rewritten in place rather than left beside this one: a suite holding both
        answers has stopped saying which is right.
        """
        covered = await self._covered_range(api_client, tenant, target_payload, grant_payload)

        decision = await _resolve(tenant["organization_id"], ROUTABLE_IPV4_ADDRESS_INSIDE_RANGE)

        assert decision.eligible is True
        assert decision.reason is Reason.GRANT_AUTHORIZED
        assert decision.basis is Basis.GRANT
        # The range is the row a user would go and look at, and naming it is what makes
        # the decision reviewable — an allow that cannot say which target authorized it
        # is not auditable.
        assert decision.matched_target_id == UUID(covered["target"]["id"])

    async def test_an_address_outside_the_range_is_still_covered_by_nothing(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        """The control, and the one that fails if the operator degrades to something wider.

        `1.0.0.1` is routable, is not inside `1.1.1.0/24`, and differs from an address
        that is by two octets. Without this, a containment query matching every row in the
        organization would pass the test above perfectly.
        """
        await self._covered_range(api_client, tenant, target_payload, grant_payload)

        decision = await _resolve(tenant["organization_id"], ROUTABLE_IPV4_ADDRESS)

        assert decision.eligible is False
        assert decision.reason is Reason.NO_MATCHING_TARGET

    async def test_an_excluded_sub_range_splits_the_eligible_set_not_the_target(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        """FR-013 over containment — the spec's edge case, which names the property.

        One carve-out, three answers from one stored row: the excluded address is denied,
        another address in the same excluded `/28` is denied with it, and the rest of the
        `/24` is untouched. The target is not modified, which is what the edge case is
        about — narrowing scope must not force a user to re-enter their inventory as a set
        of non-contiguous blocks.
        """
        covered = await self._covered_range(api_client, tenant, target_payload, grant_payload)

        response = await _exclude(api_client, tenant, covered["target"]["id"], "1.1.1.0/28")
        assert response.status_code == 201, response.text

        inside = await _resolve(tenant["organization_id"], ROUTABLE_IPV4_ADDRESS_INSIDE_RANGE)
        assert inside.eligible is False
        assert inside.reason is Reason.EXCLUDED
        assert inside.matched_target_id == UUID(covered["target"]["id"])

        # A second address in the carve-out, so the assertion is about the *block* rather
        # than about the one address the exclusion happens to share a spelling with.
        neighbour = await _resolve(tenant["organization_id"], "1.1.1.14")
        assert neighbour.reason is Reason.EXCLUDED

        remainder = await _resolve(tenant["organization_id"], "1.1.1.200")
        assert remainder.eligible is True
        assert remainder.reason is Reason.GRANT_AUTHORIZED
        assert remainder.basis is Basis.GRANT

    async def test_the_range_itself_is_denied_when_part_of_it_is_carved_out(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        """Migration `0011`'s operator, asked the question only a range candidate can ask.

        Spec 004 may dispatch against the block rather than against a host. Inclusion asks
        `>>=` and exclusion asks `&&`, so a `/24` that merely *overlaps* the excluded `/28`
        is refused — an eligible answer here would authorize a sweep of every host the
        tenant carved out, one operator away from the answer above.
        """
        covered = await self._covered_range(api_client, tenant, target_payload, grant_payload)
        await _exclude(api_client, tenant, covered["target"]["id"], "1.1.1.0/28")

        decision = await _resolve(tenant["organization_id"], ROUTABLE_IPV4_RANGE)

        assert decision.eligible is False
        assert decision.reason is Reason.EXCLUDED

    async def test_a_retired_range_stops_covering_the_addresses_inside_it(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        """Step 5 reaching the kind it was never exercised on.

        Phase 8 found the resolver authorizing retired targets and fixed it against
        domains and addresses, because ranges matched nothing at the time. Containment now
        puts a retired range in the match set for every host inside it, so the suspension
        rule has a far larger blast radius than the rows it was written against.
        """
        covered = await self._covered_range(api_client, tenant, target_payload, grant_payload)
        target_id = covered["target"]["id"]

        retired = await api_client.put(
            f"{tenant['targets_path']}/{target_id}/retirement",
            headers={
                **tenant["headers"],
                "If-Match": await _current_version(api_client, tenant, target_id),
            },
            json={},
        )
        assert retired.status_code == 200, retired.text

        decision = await _resolve(tenant["organization_id"], ROUTABLE_IPV4_ADDRESS_INSIDE_RANGE)

        assert decision.eligible is False
        assert decision.reason is Reason.TARGET_RETIRED
        assert decision.matched_target_id == UUID(target_id)

    async def test_the_more_specific_range_decides_where_two_overlap(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        """Nearest-first, for containment rather than for ancestry.

        `_basis_step` reads matches in the order step 3 produced them and takes the first
        *authorization* it finds, which only means anything if the order means something.
        For domains that ordering is the ancestry walk; for containment it has to be
        prefix length, or "nearest" quietly becomes "whichever row Postgres returned
        first" — an answer that is right today and different after the planner changes its
        mind.

        Here the narrow block carries the basis and the wide one carries none, so an
        unordered match set decides by luck between `no_authorization_basis` from the `/22`
        and `grant_authorized` from the `/24`.

        The wide block is a `/22` rather than the `/16` this test was first written with,
        because a `/16` is 65,536 addresses and FR-005's cap is 1,024 — the fixture was
        refused by the rule it had nothing to do with. `/22` is the widest block this
        product accepts, which makes it the widest overlap the ordering can ever be asked
        about.
        """
        wide = await _add_target(
            api_client, tenant, target_payload(kind="range", value="1.1.0.0/22")
        )
        narrow = await _add_target(
            api_client, tenant, target_payload(kind="range", value=ROUTABLE_IPV4_RANGE)
        )
        grant = await _record_grant(api_client, tenant, grant_payload(scope=[ROUTABLE_IPV4_RANGE]))
        await _attach(api_client, tenant, narrow["id"], grant["id"])

        decision = await _resolve(tenant["organization_id"], ROUTABLE_IPV4_ADDRESS_INSIDE_RANGE)

        assert decision.eligible is True
        assert decision.reason is Reason.GRANT_AUTHORIZED
        assert decision.matched_target_id == UUID(narrow["id"])
        assert decision.matched_target_id != UUID(wide["id"])

    async def test_an_ipv6_address_inside_a_stored_ipv6_range_is_eligible(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        """Research R8's decision, asserted as the behaviour it was made for.

        The whole argument for accepting an IPv6 `/48` by prefix length rather than
        refusing it by address count is that containment is useful and costs nothing. If
        this did not work, the cap decision would have bought nothing and the honest
        change would be to refuse IPv6 ranges outright — which R8 considered and rejected.
        """
        target = await _add_target(
            api_client, tenant, target_payload(kind="range", value=ROUTABLE_IPV6_RANGE)
        )
        grant = await _record_grant(api_client, tenant, grant_payload(scope=[ROUTABLE_IPV6_RANGE]))
        await _attach(api_client, tenant, target["id"], grant["id"])

        decision = await _resolve(tenant["organization_id"], ROUTABLE_IPV6_ADDRESS_INSIDE_RANGE)

        assert decision.eligible is True
        assert decision.reason is Reason.GRANT_AUTHORIZED
        assert decision.matched_target_id == UUID(target["id"])
