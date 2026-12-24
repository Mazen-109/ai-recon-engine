"""T132 — every one of the 16 CR-Audit actions produces an entry (SC-006).

`test_audit_auth.py` (T066) covers items 1-11 and `test_audit_projects.py` (T089)
covers items 12-16. Both assert against `IDENTITY_ACTIONS` / `PROJECT_ACTIONS` —
frozensets **derived from the enum**. That is the right check for those files and it
leaves one seam open, which is what this file closes:

    every existing audit test compares the code against itself.

If a row is added to the CR-Audit table in `spec.md` and nobody adds the enum member,
`IDENTITY_ACTIONS` shrinks to match the enum and every audit test still passes. The
specification and the implementation drift apart and the suite reports green. So this
file reads the **documents** — `spec.md`'s enumerated table and `data-model.md`'s list
of action strings — and asserts the enum agrees with both.

That is also why the prose-to-value mapping below is written out longhand rather than
derived. It is the enumeration the task asks to assert against: a new row in the spec
has no entry here, and the test fails naming the row.
"""

from __future__ import annotations

import re
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text

from src.models.audit_entry import AuditAction
from tests.conftest import BACKEND_ROOT, VALID_PASSWORD
from tests.integration.test_audit_auth import _exercise_every_identity_path
from tests.integration.test_audit_projects import _exercise_every_project_action

pytestmark = pytest.mark.integration

SPEC_DIR = BACKEND_ROOT.parent / "specs" / "001-project-foundation"
SPEC_MD = SPEC_DIR / "spec.md"
DATA_MODEL_MD = SPEC_DIR / "data-model.md"

#: T025 — the enum now implements two documents, and this file previously asserted it
#: implemented exactly one. `test_every_enum_member_appears_in_the_spec_table` compared
#: every member against Spec 001's sixteen-row table, so adding Spec 003's fourteen made
#: it fail — correctly, and for the reason this file exists: an action nobody wrote down
#: is an action nobody agreed to. The fix is a second authority, not a looser assertion.
SPEC_003_DATA_MODEL_MD = BACKEND_ROOT.parent / "specs" / "003-target-management" / "data-model.md"
SPEC_004_DATA_MODEL_MD = BACKEND_ROOT.parent / "specs" / "004-scan-engine" / "data-model.md"
SPEC_005_DATA_MODEL_MD = BACKEND_ROOT.parent / "specs" / "005-mfa" / "data-model.md"
SPEC_006_DATA_MODEL_MD = (
    BACKEND_ROOT.parent / "specs" / "006-hexstrike-integration" / "data-model.md"
)
SPEC_007_DATA_MODEL_MD = BACKEND_ROOT.parent / "specs" / "007-local-mcp-gateway" / "data-model.md"

#: The CR-Audit table in `spec.md` names actions in prose; the enum names them as
#: machine values. Neither is derivable from the other, so the correspondence is
#: declared here and asserted in both directions. Keys are exactly the table's
#: labels with `**` emphasis stripped.
SPEC_LABEL_TO_ACTION: dict[str, AuditAction] = {
    "Registration": AuditAction.USER_REGISTERED,
    "Email confirmed": AuditAction.USER_EMAIL_CONFIRMED,
    "Sign-in succeeded": AuditAction.AUTH_LOGIN_SUCCEEDED,
    "Sign-in failed": AuditAction.AUTH_LOGIN_FAILED,
    "Sign-out": AuditAction.AUTH_LOGOUT,
    "Authentication throttled": AuditAction.AUTH_THROTTLED,
    "Password changed": AuditAction.AUTH_PASSWORD_CHANGED,
    "Password reset requested": AuditAction.AUTH_PASSWORD_RESET_REQUESTED,
    "Password reset completed": AuditAction.AUTH_PASSWORD_RESET_COMPLETED,
    "Session revoked": AuditAction.SESSION_REVOKED,
    "Refresh-token reuse detected": AuditAction.SESSION_REUSE_DETECTED,
    "Project created": AuditAction.PROJECT_CREATED,
    "Project renamed": AuditAction.PROJECT_RENAMED,
    "Project archived": AuditAction.PROJECT_ARCHIVED,
    "Project restored": AuditAction.PROJECT_RESTORED,
    "Project deleted": AuditAction.PROJECT_DELETED,
}

#: `| 1 | Registration | 9 | Password reset completed |`, indented inside a list item.
_TABLE_ROW = re.compile(r"^\s*\|\s*(\d+)\s*\|\s*([^|]+?)\s*\|\s*(\d+)\s*\|\s*([^|]+?)\s*\|\s*$")


def _strip_emphasis(label: str) -> str:
    return label.replace("**", "").strip()


def parse_cr_audit_table() -> dict[int, str]:
    """Return `{row number: action label}` from the CR-Audit table in `spec.md`.

    The table is two logical columns of eight rows rendered as one four-column
    table, so each line contributes two entries.
    """
    numbered: dict[int, str] = {}
    for line in SPEC_MD.read_text(encoding="utf-8").splitlines():
        match = _TABLE_ROW.match(line)
        if match is None:
            continue
        left_n, left_label, right_n, right_label = match.groups()
        numbered[int(left_n)] = _strip_emphasis(left_label)
        numbered[int(right_n)] = _strip_emphasis(right_label)
    return numbered


def parse_data_model_actions() -> set[str]:
    """Return the backticked action strings from data-model.md's audit_entries section."""
    text_content = DATA_MODEL_MD.read_text(encoding="utf-8")
    start = text_content.index("**Actions audited**")
    section = text_content[start : text_content.index("\n\n", start)]
    return set(re.findall(r"`([a-z_]+\.[a-z_]+)`", section))


def parse_spec_003_actions() -> set[str]:
    """Return the fourteen action strings from Spec 003's `## Audit actions` block.

    A different shape from Spec 001's, which is why this is a second parser rather than a
    second path argument: Spec 001 backticks its actions inside a paragraph, Spec 003
    lists them bare inside a fenced block with trailing `#` notes. Both are parsed from
    the document itself rather than restated here, because a list copied into a test is a
    list that agrees with the test forever and with the document until someone edits it.
    """
    text_content = SPEC_003_DATA_MODEL_MD.read_text(encoding="utf-8")
    start = text_content.index("## Audit actions")
    section = text_content[start : text_content.index("\n---", start)]
    return set(re.findall(r"^([a-z_]+\.[a-z_]+)", section, flags=re.MULTILINE))


def parse_spec_004_actions() -> set[str]:
    """Return the seven scan actions from Spec 004's `## Audit actions` table.

    A third shape: a Markdown table whose first column backticks the action. Parsed from
    the first column only, because the table's other columns name actions too (`scan.retried`
    "names both scans"), and a looser match would count a mention as a definition.
    """
    return _first_column_actions(SPEC_004_DATA_MODEL_MD)


def parse_spec_005_actions() -> set[str]:
    """The fifteen second-factor actions from Spec 005's `## Audit actions` table, which
    has Spec 004's shape."""
    return _first_column_actions(SPEC_005_DATA_MODEL_MD)


def parse_spec_006_actions() -> set[str]:
    """The six Spec 006 actions from its `## Audit actions` table (3 execution + 3 payload)."""
    return _first_column_actions(SPEC_006_DATA_MODEL_MD)


def parse_spec_007_actions() -> set[str]:
    """The three MCP actions from Spec 007's `## Audit actions` table.

    Its own parser because one of them — `mcp.session.authenticated` — is a three-segment
    dotted name, and `_first_column_actions`'s regex stops at the second segment. A looser
    segment pattern is used here rather than widened there, so the Spec 004/005/006 parsers
    keep their deliberately strict two-segment shape.
    """
    text_content = SPEC_007_DATA_MODEL_MD.read_text(encoding="utf-8")
    start = text_content.index("## Audit actions")
    following = text_content.find("\n## ", start + 1)
    section = text_content[start : following if following != -1 else None]
    return set(re.findall(r"^\| `([a-z_]+(?:\.[a-z_]+)+)` \|", section, flags=re.MULTILINE))


def _first_column_actions(path: Path) -> set[str]:
    text_content = path.read_text(encoding="utf-8")
    start = text_content.index("## Audit actions")
    following = text_content.find("\n## ", start + 1)
    section = text_content[start : following if following != -1 else None]
    return set(re.findall(r"^\| `([a-z_]+\.[a-z_]+)` \|", section, flags=re.MULTILINE))


class TestTheEnumMatchesTheSpecification:
    """The documents are the authority; the enum is the implementation of them."""

    def test_the_table_still_enumerates_exactly_sixteen_actions(self) -> None:
        rows = parse_cr_audit_table()

        assert rows, (
            f"no CR-Audit table rows were parsed out of {SPEC_MD}. The table moved or "
            "changed shape — fix this parser rather than deleting the test, because "
            "every assertion below depends on it."
        )
        assert sorted(rows) == list(range(1, 17)), (
            f"CR-Audit is numbered 1-16 in spec.md; parsed {sorted(rows)}"
        )

    def test_every_spec_row_maps_to_an_enum_member(self) -> None:
        rows = parse_cr_audit_table()
        unmapped = {n: label for n, label in rows.items() if label not in SPEC_LABEL_TO_ACTION}

        assert not unmapped, (
            f"CR-Audit rows in spec.md have no AuditAction: {unmapped}. A row was added "
            "to the specification without an action to emit for it, so nothing would "
            "record it and no other test would notice."
        )

    def test_every_enum_member_is_authorised_by_some_document(self) -> None:
        """No member exists that neither specification asked for.

        Two authorities now, and a member has to appear in one of them — Spec 001's
        CR-Audit table or Spec 003's `## Audit actions` list. The union is the assertion,
        not either one, because the enum spans both specs and checking it against one
        would either fail on the other's members or have to stop checking.
        """
        authorised = (
            {a.value for a in SPEC_LABEL_TO_ACTION.values()}
            | parse_spec_003_actions()
            | parse_spec_004_actions()
            | parse_spec_005_actions()
            | parse_spec_006_actions()
            | parse_spec_007_actions()
        )
        orphaned = {a.value for a in AuditAction} - authorised

        assert not orphaned, (
            f"AuditAction members no specification lists: {sorted(orphaned)}. Either a "
            "document needs the entry or the enum has an action nobody agreed to."
        )

    def test_data_model_lists_the_same_actions_as_the_enum(self) -> None:
        documented = (
            parse_data_model_actions()
            | parse_spec_003_actions()
            | parse_spec_004_actions()
            | parse_spec_005_actions()
            | parse_spec_006_actions()
            | parse_spec_007_actions()
        )
        implemented = {a.value for a in AuditAction}

        assert documented == implemented, (
            f"the data models and AuditAction disagree. "
            f"Only in the documents: {sorted(documented - implemented)}. "
            f"Only in the code: {sorted(implemented - documented)}."
        )

    def test_spec_003_still_enumerates_its_fourteen(self) -> None:
        """The parser above is load-bearing for two assertions, so it is checked itself.

        If the `## Audit actions` block moves or changes shape this returns an empty set,
        and an empty second authority makes both assertions above weaker without either
        of them failing — the exact shape of a check that quietly stops checking.
        """
        actions = parse_spec_003_actions()
        assert len(actions) == 14, (
            f"parsed {len(actions)} actions out of {SPEC_003_DATA_MODEL_MD}, expected 14: "
            f"{sorted(actions)}. Fix this parser rather than the number — two assertions "
            "above rest on it and both go quiet if it returns nothing."
        )

    def test_spec_004_still_enumerates_its_seven(self) -> None:
        """Same guard as Spec 003's: an empty third authority would weaken two assertions."""
        actions = parse_spec_004_actions()
        assert len(actions) == 7, (
            f"parsed {len(actions)} actions out of {SPEC_004_DATA_MODEL_MD}, expected 7: "
            f"{sorted(actions)}"
        )

    def test_spec_005_still_enumerates_its_fifteen(self) -> None:
        """Same guard again, for the fourth authority (Spec 005's data model)."""
        actions = parse_spec_005_actions()
        assert len(actions) == 15, (
            f"parsed {len(actions)} actions out of {SPEC_005_DATA_MODEL_MD}, expected 15: "
            f"{sorted(actions)}"
        )

    def test_spec_006_still_enumerates_its_six(self) -> None:
        """Same guard for the fifth authority (Spec 006's data model): 3 execution + 3 payload."""
        actions = parse_spec_006_actions()
        assert len(actions) == 6, (
            f"parsed {len(actions)} actions out of {SPEC_006_DATA_MODEL_MD}, expected 6: "
            f"{sorted(actions)}"
        )

    def test_spec_007_still_enumerates_its_three(self) -> None:
        """Same guard for the sixth authority (Spec 007's data model): the three MCP actions.

        This one also pins that the three-segment `mcp.session.authenticated` is captured —
        a regression to the two-segment regex would silently drop it and weaken both unions
        above without failing here."""
        actions = parse_spec_007_actions()
        assert actions == {
            "mcp_token.issued",
            "mcp_token.revoked",
            "mcp.session.authenticated",
        }, f"parsed {sorted(actions)} out of {SPEC_007_DATA_MODEL_MD}, want the three MCP actions"

    def test_the_mapping_is_one_to_one(self) -> None:
        """Two labels pointing at one action would hide a missing action behind a
        duplicate — the same failure mode counting has, reintroduced by hand."""
        actions = list(SPEC_LABEL_TO_ACTION.values())
        assert len(actions) == len(set(actions)) == 16


@pytest.mark.asyncio
class TestEveryActionIsActuallyEmitted:
    async def test_all_sixteen_actions_reach_the_audit_trail(
        self, api_client, owner_session, outbox, confirmed_user, clean_redis
    ) -> None:
        """SC-006 end to end: drive every flow, then check the trail names all 16.

        Two accounts, deliberately, and the second one is minted here rather than
        taken from the `unique_email` fixture: `confirmed_user` is built *from* that
        fixture, so requesting both yields the same address, and the identity walk's
        opening `register` would hit an address that already exists. That path
        correctly sends a "someone tried to register your address" notice instead of
        a confirmation token (FR-006) — so the walk fails looking for a token that
        was never meant to be sent.
        """
        from src.core.rate_limit import get_redis

        identity_email = f"audit-{uuid4().hex[:12]}@example.com"
        await _exercise_every_identity_path(api_client, owner_session, outbox, identity_email)

        # The identity walk trips the source-tier throttle on its way past item 6.
        # Left in place it would 429 the sign-in below, and the project actions would
        # go missing for a reason that has nothing to do with auditing.
        await get_redis().flushdb()

        signed_in = await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        assert signed_in.status_code == 200, signed_in.text
        auth = {"Authorization": f"Bearer {signed_in.json()['access_token']}"}
        await _exercise_every_project_action(api_client, auth)

        written = {
            str(row)
            for row in (
                await owner_session.execute(text("SELECT DISTINCT action FROM audit_entries"))
            ).scalars()
        }

        missing = {
            label: action.value
            for label, action in SPEC_LABEL_TO_ACTION.items()
            if action.value not in written
        }
        assert not missing, (
            f"{len(missing)} of the 16 CR-Audit actions were never written: {missing}. "
            "Reported by their spec.md labels because that is the list an incident "
            "responder reads."
        )

    async def test_no_entry_is_written_without_an_organization(self, owner_session) -> None:
        """`organization_id` is NOT NULL in the schema, so a violation cannot persist —
        but a failed-sign-in for an unknown address has no tenant to attribute to, and
        the tempting fix is a nullable column. This pins the choice that was made."""
        orphans = (
            await owner_session.execute(
                text("SELECT count(*) FROM audit_entries WHERE organization_id IS NULL")
            )
        ).scalar_one()
        assert int(orphans) == 0

    async def test_every_entry_carries_a_correlation_id(self, owner_session) -> None:
        """SC-007 — an audit entry an operator cannot tie back to a request is a
        record that something happened with no way to find out what else did."""
        uncorrelated = (
            await owner_session.execute(
                text("SELECT count(*) FROM audit_entries WHERE correlation_id IS NULL")
            )
        ).scalar_one()
        assert int(uncorrelated) == 0


# ── Spec 005 T054 — every factor action is produced by some flow ──────────────────


class TestEveryFactorActionIsEmitted:
    """Spec 005's fifteen actions (`FACTOR_ACTIONS`), each driven through the API the way a
    user or the worker would cause it, then read back from the trail. The enum test above
    proves the names agree with the data model; this proves each one is actually written."""

    @pytest.mark.asyncio
    async def test_all_fifteen_reach_the_audit_trail(
        self, api_client, owner_session, email_enrolled_user, outbox
    ) -> None:
        from src.models.audit_entry import FACTOR_ACTIONS
        from tests.conftest import (
            FACTORS,
            MY_RECOVERY,
            REAUTHENTICATE,
            RECOVERY_CODES,
            SEND,
            VERIFY,
            bearer,
            run_recovery_instruction,
            sign_in_password,
            totp_now,
        )

        user = email_enrolled_user
        email, headers = user["email"], bearer(user["access_token"])

        # mfa.enrollment_started and mfa.factor_activated: the fixture enrolled two factors.
        confirmed = await api_client.post(
            REAUTHENTICATE,
            headers=headers,
            json={"password": VALID_PASSWORD, "method": "totp", "code": totp_now(user["secret"])},
        )
        assert confirmed.status_code == 204, confirmed.text  # mfa.reauthenticated
        codes = (await api_client.post(RECOVERY_CODES, headers=headers)).json()["codes"]

        started = await api_client.post(FACTORS, headers=headers, json={"kind": "totp"})
        replaced = await api_client.post(
            f"{FACTORS}/totp/proof",
            headers=headers,
            json={
                "code": totp_now(started.json()["totp_secret"]),
                "acknowledged_recovery_terms": True,
            },
        )
        assert replaced.status_code == 200, replaced.text  # mfa.factor_replaced

        await sign_in_password(api_client, email)
        used = await api_client.post(VERIFY, json={"method": "recovery_code", "code": codes[0]})
        assert used.status_code == 200, used.text  # recovery_code_used, challenge_succeeded

        await sign_in_password(api_client, email)
        sends = [
            (await api_client.post(SEND, json={"method": "email_code"})).status_code
            for _ in range(4)
        ]
        assert sends[-1] == 429  # mfa.code_send_limited

        await sign_in_password(api_client, email)
        for _ in range(5):  # mfa.challenge_failed, then mfa.throttled
            await api_client.post(VERIFY, json={"method": "recovery_code", "code": "AAAAA-AAAAA"})

        organization_id, recovery_id = await _start_recovery(api_client, owner_session, email)
        await run_recovery_instruction(
            owner_session, "recovery.remind", recovery_id, organization_id
        )
        assert (await api_client.delete(MY_RECOVERY, headers=headers)).status_code == 204

        removed = await api_client.delete(f"{FACTORS}/email_code", headers=headers)
        assert removed.status_code == 200, removed.text  # mfa.factor_removed

        organization_id, recovery_id = await _start_recovery(api_client, owner_session, email)
        await run_recovery_instruction(
            owner_session, "recovery.complete", recovery_id, organization_id
        )

        written = {
            str(action)
            for action in (
                await owner_session.execute(
                    text(
                        "SELECT DISTINCT a.action FROM audit_entries a JOIN users u"
                        " ON u.id = a.actor_user_id WHERE u.email_normalized = :e"
                    ),
                    {"e": email.lower()},
                )
            ).scalars()
        }
        missing = sorted(a.value for a in FACTOR_ACTIONS if a.value not in written)
        assert not missing, f"never written: {missing}"


async def _start_recovery(api_client, owner_session, email: str) -> tuple:
    from tests.conftest import RECOVERY, sign_in_password

    await sign_in_password(api_client, email)
    assert (await api_client.post(RECOVERY)).status_code == 202
    row = (
        await owner_session.execute(
            text(
                "SELECT r.organization_id, r.id FROM recovery_requests r JOIN users u"
                " ON u.id = r.user_id WHERE u.email_normalized = :e"
                " AND r.cancelled_at IS NULL AND r.completed_at IS NULL"
            ),
            {"e": email.lower()},
        )
    ).one()
    return row[0], row[1]
