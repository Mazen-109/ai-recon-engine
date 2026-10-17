"""T090, T094 — the grant's audit trail, and the invariant the schema half-guarantees.

Two things this file asserts that no other one can.

**Every grant action is emitted** (T090, FR-045). Asserted against the enumerated
`GRANT_ACTIONS` set rather than a count, for the reason `test_audit_projects.py` gives: a
count passes when one action is dropped and another duplicated. The metadata is checked
too, because the allowlist is where "never the evidence artifact" is enforced — a program
URL or a storage key copied into an append-only table is a second, uneditable copy of a
reference that may later have to be withdrawn.

**No target holds `authorized` without a grant behind it** (T094). Half of that is
`ck_targets_authorized_has_grant`, which makes the *attachment* mandatory and is tested
by the schema suite. The half a constraint cannot express is the interesting one: the
grant also has to still be a grant. Revocation is an event this service observes, so it
writes the status back and the invariant holds strictly; **expiry is time passing with
nothing to observe it**, so the column lags exactly as a lapsed ownership proof does. The
last test in this file states that gap as an assertion rather than as a paragraph, so it
cannot quietly become a bug — and pins the thing that actually matters, which is that
every path to `eligible: true` reads the clock instead of the column.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text

from src.models.audit_entry import GRANT_ACTIONS
from tests.conftest import VALID_PASSWORD, organization_id_from_token

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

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

    created = await api_client.post(PROJECTS, headers=headers, json={"name": "Grant audit"})
    assert created.status_code == 201, created.text
    project_id = str(created.json()["id"])

    return {
        "headers": headers,
        "organization_id": organization_id_from_token(token),
        "project_id": project_id,
        "targets_path": f"{PROJECTS}/{project_id}/targets",
    }


async def _exercise_every_grant_action(
    api_client: Any, tenant: dict[str, Any], target_payload: Any, grant_payload: Any
) -> dict[str, Any]:
    """Walk all five transitions that should each produce an audit entry."""
    headers = tenant["headers"]

    target = await api_client.post(tenant["targets_path"], headers=headers, json=target_payload())
    assert target.status_code == 201, target.text
    target_id = str(target.json()["id"])
    value = str(target.json()["value"])

    grant = await api_client.post(GRANTS, headers=headers, json=grant_payload(scope=[value]))
    assert grant.status_code == 201, grant.text
    grant_id = str(grant.json()["id"])

    authorization = f"{tenant['targets_path']}/{target_id}/authorization"
    attached = await api_client.put(
        authorization,
        headers={**headers, "If-Match": str(target.json()["version"])},
        json={"grant_id": grant_id},
    )
    assert attached.status_code == 200, attached.text

    detached = await api_client.request(
        "DELETE",
        authorization,
        headers={**headers, "If-Match": str(attached.json()["version"])},
    )
    assert detached.status_code == 200, detached.text

    amended = await api_client.request(
        "PATCH", f"{GRANTS}/{grant_id}", headers=headers, json={"name": "Amended program"}
    )
    assert amended.status_code == 200, amended.text

    revoked = await api_client.request("DELETE", f"{GRANTS}/{grant_id}", headers=headers)
    assert revoked.status_code == 200, revoked.text

    return {"grant_id": grant_id, "target_id": target_id, "value": value}


class TestEveryGrantActionIsAudited:
    async def test_all_five_actions_are_emitted(
        self, api_client, owner_session, tenant, target_payload, grant_payload
    ) -> None:
        await _exercise_every_grant_action(api_client, tenant, target_payload, grant_payload)

        rows = (
            await owner_session.execute(
                # `action` is a PostgreSQL enum, which has no `LIKE` operator — the cast
                # is what makes the prefix filter legal rather than a 42883 at runtime.
                text("SELECT DISTINCT action FROM audit_entries WHERE action::text LIKE 'grant.%'")
            )
        ).scalars()
        written = {str(row) for row in rows}

        expected = {action.value for action in GRANT_ACTIONS}
        assert written == expected, f"missing: {sorted(expected - written)}"

    async def test_the_evidence_artifact_never_reaches_the_audit_table(
        self, api_client, owner_session, tenant, target_payload, grant_payload
    ) -> None:
        """FR-040 requires the artifact retained on the grant, not copied into the log.

        The allowlist is what enforces it, and this is the assertion that watches it do
        so: the `evidence_ref` here is a distinctive URL, and it must appear nowhere in a
        table that cannot be edited or redacted afterwards.
        """
        marker = "https://acme.example/security/audit-marker-do-not-copy"
        grant = await api_client.post(
            GRANTS,
            headers=tenant["headers"],
            json=grant_payload(evidence={"kind": "url", "ref": marker}),
        )
        assert grant.status_code == 201, grant.text

        rows = (
            await owner_session.execute(
                text("SELECT metadata::text FROM audit_entries WHERE action = 'grant.recorded'")
            )
        ).scalars()
        recorded = list(rows)

        assert recorded, "no grant.recorded entry was written at all"
        for entry in recorded:
            assert marker not in entry

    async def test_the_recorded_entry_carries_what_it_is_allowed_to(
        self, api_client, owner_session, tenant, grant_payload
    ) -> None:
        grant = await api_client.post(
            GRANTS, headers=tenant["headers"], json=grant_payload(kind="pentest_engagement")
        )
        assert grant.status_code == 201, grant.text

        row = (
            await owner_session.execute(
                text(
                    "SELECT metadata FROM audit_entries"
                    " WHERE action = 'grant.recorded' AND resource_id = :id"
                ),
                {"id": grant.json()["id"]},
            )
        ).scalar_one()

        assert row == {
            "grant_kind": "pentest_engagement",
            "evidence_kind": "url",
            "scope_entries": 2,
        }

    async def test_revocation_records_what_it_cost(
        self, api_client, owner_session, tenant, target_payload, grant_payload
    ) -> None:
        """`attached_targets` is the number of rows that lost their basis in that instant.

        The count belongs in the permanent record rather than only in the response: an
        incident review asks "how much was authorized by this engagement when it was
        pulled", and the targets themselves may have been edited or deleted since.
        """
        walked = await _exercise_every_grant_action(
            api_client, tenant, target_payload, grant_payload
        )

        row = (
            await owner_session.execute(
                text(
                    "SELECT metadata FROM audit_entries"
                    " WHERE action = 'grant.revoked' AND resource_id = :id"
                ),
                {"id": walked["grant_id"]},
            )
        ).scalar_one()

        # Detached before revocation in the walk above, so nothing was standing on it.
        assert row == {"grant_kind": "bounty_program", "attached_targets": 0}


class TestDetaching:
    async def test_detaching_removes_the_basis_and_the_eligibility(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        headers = tenant["headers"]
        target = await api_client.post(
            tenant["targets_path"], headers=headers, json=target_payload()
        )
        target_id = str(target.json()["id"])
        grant = await api_client.post(
            GRANTS, headers=headers, json=grant_payload(scope=[target.json()["value"]])
        )
        authorization = f"{tenant['targets_path']}/{target_id}/authorization"
        attached = await api_client.put(
            authorization,
            headers={**headers, "If-Match": str(target.json()["version"])},
            json={"grant_id": grant.json()["id"]},
        )

        detached = await api_client.request(
            "DELETE",
            authorization,
            headers={**headers, "If-Match": str(attached.json()["version"])},
        )

        assert detached.status_code == 200, detached.text
        assert detached.json()["status"] == "unverified"
        assert detached.json()["authorization_basis"] is None
        assert detached.json()["scan_eligible"] is False

    async def test_detaching_a_revoked_grant_clears_the_lapse_too(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        """`lapsed_grant` is read off the attachment, so detaching is what retires it.

        Otherwise a target the user has already dealt with would keep announcing a
        revocation, and "you were authorized once" would outlive anyone needing to know.
        """
        headers = tenant["headers"]
        target = await api_client.post(
            tenant["targets_path"], headers=headers, json=target_payload()
        )
        target_id = str(target.json()["id"])
        grant = await api_client.post(
            GRANTS, headers=headers, json=grant_payload(scope=[target.json()["value"]])
        )
        authorization = f"{tenant['targets_path']}/{target_id}/authorization"
        await api_client.put(
            authorization,
            headers={**headers, "If-Match": str(target.json()["version"])},
            json={"grant_id": grant.json()["id"]},
        )
        await api_client.request("DELETE", f"{GRANTS}/{grant.json()['id']}", headers=headers)
        lapsed = await api_client.get(f"{tenant['targets_path']}/{target_id}", headers=headers)
        assert lapsed.json()["lapsed_grant"]["state"] == "revoked"

        detached = await api_client.request(
            "DELETE",
            authorization,
            headers={**headers, "If-Match": str(lapsed.json()["version"])},
        )

        assert detached.status_code == 200, detached.text
        assert detached.json()["lapsed_grant"] is None

    async def test_detaching_a_target_that_has_no_grant_is_not_an_error(
        self, api_client, tenant, target_payload
    ) -> None:
        """The caller asked for a state and the state already holds.

        A 404 here would make an idempotent operation answer as though the target were
        missing, which is the one thing a 404 on this resource is reserved to mean.
        """
        headers = tenant["headers"]
        target = await api_client.post(
            tenant["targets_path"], headers=headers, json=target_payload()
        )
        target_id = str(target.json()["id"])

        detached = await api_client.request(
            "DELETE",
            f"{tenant['targets_path']}/{target_id}/authorization",
            headers={**headers, "If-Match": str(target.json()["version"])},
        )

        assert detached.status_code == 200, detached.text
        assert detached.json()["authorization_basis"] is None


class TestNoTargetIsAuthorizedWithoutAGrantBehindIt:
    """T094 — the stored invariant, asked of the database rather than of the code."""

    async def test_the_column_invariant_holds_after_the_whole_walk(
        self, api_client, owner_session, tenant, target_payload, grant_payload
    ) -> None:
        """`status = 'authorized'` implies an attachment, and the attachment is not revoked.

        The first half is `ck_targets_authorized_has_grant`'s. The second is this
        service's: revocation and detach both move the status back, so an `authorized`
        row standing on a withdrawn engagement is a defect rather than a lag.
        """
        await _exercise_every_grant_action(api_client, tenant, target_payload, grant_payload)

        offenders = (
            await owner_session.execute(
                text(
                    "SELECT t.id FROM targets t"
                    " LEFT JOIN authorization_grants g ON g.id = t.authorization_grant_id"
                    " WHERE t.status = 'authorized'"
                    "   AND (g.id IS NULL OR g.revoked_at IS NOT NULL)"
                )
            )
        ).scalars()

        assert list(offenders) == []

    async def test_an_expired_grant_leaves_the_status_lagging_and_nothing_eligible(
        self, api_client, tenant, target_payload, grant_payload
    ) -> None:
        """**The gap, stated as an assertion so it cannot become a surprise.**

        Nothing runs when a window closes, so the `authorized` column outlives the grant
        that justified it — exactly as `status = 'verified'` outlives a lapsed ownership
        proof, and for exactly the same reason. What must not lag is anything that can
        authorize traffic, so both `scan_eligible` and `authorization_basis` are checked
        here: they are computed from the clock, and they are what a reader and a
        dispatcher actually consult.

        Closing the gap is a maintenance sweep that rewrites both bases' status columns,
        and it belongs with the one `verification.py` already documents rather than as a
        second half-measure here.
        """
        headers = tenant["headers"]
        started = datetime.now(UTC) - timedelta(days=30)
        target = await api_client.post(
            tenant["targets_path"], headers=headers, json=target_payload()
        )
        target_id = str(target.json()["id"])
        grant = await api_client.post(
            GRANTS,
            headers=headers,
            json=grant_payload(
                scope=[target.json()["value"]],
                effective_from=started.isoformat(),
                expires_at=(started + timedelta(days=60)).isoformat(),
            ),
        )
        grant_id = str(grant.json()["id"])
        await api_client.put(
            f"{tenant['targets_path']}/{target_id}/authorization",
            headers={**headers, "If-Match": str(target.json()["version"])},
            json={"grant_id": grant_id},
        )

        await api_client.request(
            "PATCH",
            f"{GRANTS}/{grant_id}",
            headers=headers,
            json={"expires_at": (started + timedelta(days=1)).isoformat()},
        )

        detail = await api_client.get(f"{tenant['targets_path']}/{target_id}", headers=headers)
        assert detail.status_code == 200, detail.text
        # The column lags…
        assert detail.json()["status"] == "authorized"
        # …and every answer that can authorize traffic does not.
        assert detail.json()["scan_eligible"] is False
        assert detail.json()["authorization_basis"] is None
        # …and the grant that lapsed is still named, so the reader can tell why.
        assert detail.json()["lapsed_grant"]["state"] == "expired"
        assert detail.json()["lapsed_grant"]["grant_id"] == grant_id
