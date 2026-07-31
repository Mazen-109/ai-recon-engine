"""T059 — email identity rules (FR-003, data-model.md).

Two decisions are pinned here because both are easy to "fix" wrongly later:

* Case-insensitive uniqueness — `Alice@x.com` and `alice@x.com` are one account.
* Plus-suffixes and dots are **not** collapsed. Provider alias rules differ per
  provider and change without notice; collapsing them locks a legitimate user out of
  an address they own. Treating them as distinct is the deliberate non-goal.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

REGISTER = "/api/v1/auth/register"


async def _user_count(session, email: str) -> int:
    result = await session.execute(
        text("SELECT count(*) FROM users WHERE email_normalized = :e"), {"e": email.lower()}
    )
    return int(result.scalar_one())


class TestCaseInsensitivity:
    async def test_case_variants_are_the_same_account(
        self, api_client, owner_session, outbox
    ) -> None:
        base = f"case-{id(self)}@example.com"
        await api_client.post(REGISTER, json={"email": base, "password": VALID_PASSWORD})
        await api_client.post(REGISTER, json={"email": base.upper(), "password": VALID_PASSWORD})
        assert await _user_count(owner_session, base) == 1

    async def test_surrounding_whitespace_is_trimmed(
        self, api_client, owner_session, outbox
    ) -> None:
        base = f"trim-{id(self)}@example.com"
        await api_client.post(REGISTER, json={"email": f"  {base}  ", "password": VALID_PASSWORD})
        assert await _user_count(owner_session, base) == 1

    async def test_sign_in_accepts_any_case(self, api_client, confirmed_user, clean_redis) -> None:
        response = await api_client.post(
            "/api/v1/auth/login",
            json={"email": confirmed_user.upper(), "password": VALID_PASSWORD},
        )
        assert response.status_code == 200


class TestAliasesAreDistinct:
    async def test_plus_suffix_is_a_different_account(
        self, api_client, owner_session, outbox
    ) -> None:
        plain = f"alias-{id(self)}@example.com"
        tagged = plain.replace("@", "+recon@")
        await api_client.post(REGISTER, json={"email": plain, "password": VALID_PASSWORD})
        await api_client.post(REGISTER, json={"email": tagged, "password": VALID_PASSWORD})

        assert await _user_count(owner_session, plain) == 1
        assert await _user_count(owner_session, tagged) == 1

    async def test_dots_are_significant(self, api_client, owner_session, outbox) -> None:
        dotted = f"first.last-{id(self)}@example.com"
        undotted = dotted.replace("first.last", "firstlast")
        await api_client.post(REGISTER, json={"email": dotted, "password": VALID_PASSWORD})
        await api_client.post(REGISTER, json={"email": undotted, "password": VALID_PASSWORD})

        assert await _user_count(owner_session, dotted) == 1
        assert await _user_count(owner_session, undotted) == 1


class TestDisplayPreservation:
    async def test_local_part_case_is_preserved(self, api_client, owner_session, outbox) -> None:
        """Uniqueness is enforced on the normalized form; display keeps the local part
        as the user typed it.

        The **domain** is lowercased before it reaches us: `EmailStr` normalizes it at
        the boundary, which is correct — domains are case-insensitive per RFC 1035, so
        two spellings are the same host. The local part is *not* case-insensitive by
        standard, so that is what has to survive round-tripping.
        """
        local = f"Mixed.Case-{id(self)}"
        typed = f"{local}@Example.COM"
        await api_client.post(REGISTER, json={"email": typed, "password": VALID_PASSWORD})
        stored = (
            await owner_session.execute(
                text("SELECT email FROM users WHERE email_normalized = :e"),
                {"e": typed.lower()},
            )
        ).scalar_one()
        assert stored.partition("@")[0] == local, "local-part capitalisation was lost"
        assert stored.partition("@")[2] == "example.com"
