"""Spec 005 T037 — enrolling an emailed or texted code (FR-031, FR-032).

Written before either could be enrolled. Three properties, each asserted where a status
code alone could be satisfied by an implementation that is wrong underneath:

* **an emailed code is never the only factor** (FR-032, D11): refused without an active
  authenticator or SMS factor, and the refusal leaves no pending row and sends nothing;
* **the phone number is personal data** (FR-031): an invalid one is refused before
  anything is stored or sent; a valid one is sealed to its row and field, only its last
  two digits are ever returned, and it appears in no log line and no audit metadata;
* **SMS is not offered while `mfa_sms_enabled` is off**, and nothing is texted.

SMS is also driven end to end here: enrolled, then used to sign in.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import sealing
from tests.conftest import (
    FACTORS,
    SEND,
    TEST_PHONE,
    VERIFY,
    RecordingEmailSender,
    RecordingSmsSender,
    bearer,
    enroll_sms_code,
    latest_texted_code,
    sign_in_password,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

#: How a number may appear outside its sealed column: whole, without its plus, or as the
#: national part a log formatter might print.
PHONE_FORMS = (TEST_PHONE, TEST_PHONE.lstrip("+"), TEST_PHONE[3:])


async def _rows(session: AsyncSession, sql: str, **params: Any) -> list[Any]:
    return list((await session.execute(text(sql), params)).mappings().all())


async def _factors(session: AsyncSession, email: str) -> list[Any]:
    return await _rows(
        session,
        "SELECT f.id, f.kind, f.status, f.sealed_phone, f.phone_last_digits"
        " FROM second_factors f JOIN users u ON u.id = f.user_id"
        " WHERE u.email_normalized = :e ORDER BY f.created_at",
        e=email.lower(),
    )


async def _messages(session: AsyncSession, email: str, kind: str) -> int:
    (row,) = await _rows(
        session,
        "SELECT count(*) AS n FROM outbound_messages m JOIN users u"
        " ON u.organization_id = m.organization_id"
        " WHERE u.email_normalized = :e AND m.kind = :k",
        e=email.lower(),
        k=kind,
    )
    return int(row["n"])


async def _token(api_client: Any, email: str) -> str:
    return str((await sign_in_password(api_client, email)).json()["access_token"])


class TestEmailIsNeverTheOnlyFactor:
    async def test_without_another_factor_it_is_refused_and_nothing_happens(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        owner_session: AsyncSession,
    ) -> None:
        token = await _token(api_client, confirmed_user)
        response = await api_client.post(
            FACTORS, headers=bearer(token), json={"kind": "email_code"}
        )
        assert response.status_code == 409
        assert response.json()["error_code"] == "email_needs_another_factor"
        assert await _factors(owner_session, confirmed_user) == []
        assert await _messages(owner_session, confirmed_user, "second_factor_code") == 0

    async def test_beside_an_sms_factor_it_is_allowed(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        sms_enabled: None,
        texts: RecordingSmsSender,
    ) -> None:
        """D11 names the authenticator *or* SMS; the authenticator's case is the contract
        test's, so this is the other one."""
        token = await _token(api_client, confirmed_user)
        await enroll_sms_code(api_client, token, TEST_PHONE, texts)
        response = await api_client.post(
            FACTORS, headers=bearer(token), json={"kind": "email_code"}
        )
        assert response.status_code == 201, response.text


class TestThePhoneNumber:
    @pytest.mark.parametrize(
        "phone",
        ["07700900123", "+0447700900123", "+44 7700 900123", "+1234", "+4477009001234567"],
        ids=["no-plus", "leading-zero", "spaces", "too-short", "too-long"],
    )
    async def test_outside_e164_it_is_refused_before_anything_is_kept(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        sms_enabled: None,
        texts: RecordingSmsSender,
        owner_session: AsyncSession,
        phone: str,
    ) -> None:
        token = await _token(api_client, confirmed_user)
        response = await api_client.post(
            FACTORS, headers=bearer(token), json={"kind": "sms_code", "phone": phone}
        )
        assert response.status_code == 422
        assert response.json()["error_code"] == "invalid_phone_number"
        assert await _factors(owner_session, confirmed_user) == []
        assert texts.sent == []

    async def test_it_is_sealed_to_its_row_and_field(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        sms_enabled: None,
        texts: RecordingSmsSender,
        owner_session: AsyncSession,
    ) -> None:
        token = await _token(api_client, confirmed_user)
        await enroll_sms_code(api_client, token, TEST_PHONE, texts)
        (factor,) = await _factors(owner_session, confirmed_user)
        assert factor["kind"] == "sms_code"
        assert factor["status"] == "active"
        sealed = bytes(factor["sealed_phone"])
        for form in PHONE_FORMS:
            assert form.encode() not in sealed
        assert sealing.unseal_factor_value(factor["id"], "phone", sealed) == TEST_PHONE.encode()
        assert factor["phone_last_digits"] == TEST_PHONE[-2:]

    async def test_only_its_last_two_digits_are_ever_returned(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        sms_enabled: None,
        texts: RecordingSmsSender,
    ) -> None:
        token = await _token(api_client, confirmed_user)
        started = await api_client.post(
            FACTORS, headers=bearer(token), json={"kind": "sms_code", "phone": TEST_PHONE}
        )
        assert started.status_code == 201, started.text
        proved = await api_client.post(
            f"{FACTORS}/sms_code/proof",
            headers=bearer(token),
            json={
                "code": await latest_texted_code(texts, TEST_PHONE),
                "acknowledged_recovery_terms": True,
            },
        )
        overview = await api_client.get(FACTORS, headers=bearer(token))
        challenge = await sign_in_password(api_client, confirmed_user)

        for response in (started, proved, overview, challenge):
            for form in PHONE_FORMS:
                assert form not in response.text, response.request.url
        assert overview.json()["factors"][0]["phone_last_digits"] == TEST_PHONE[-2:]
        assert challenge.json()["phone_last_digits"] == TEST_PHONE[-2:]

    async def test_it_appears_in_no_log_line_and_no_audit_metadata(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        sms_enabled: None,
        texts: RecordingSmsSender,
        owner_session: AsyncSession,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        capsys.readouterr()
        token = await _token(api_client, confirmed_user)
        await enroll_sms_code(api_client, token, TEST_PHONE, texts)
        await sign_in_password(api_client, confirmed_user)
        await api_client.post(SEND, json={"method": "sms_code"})

        logged = capsys.readouterr().out
        assert "sms_code" in logged, "the capture saw none of the flow, so proves nothing"
        for form in PHONE_FORMS:
            assert form not in logged
        metadata = await _rows(
            owner_session,
            "SELECT a.metadata::text AS m FROM audit_entries a JOIN users u"
            " ON u.id = a.actor_user_id WHERE u.email_normalized = :e",
            e=confirmed_user.lower(),
        )
        assert metadata, "no audit entries were found, so this proves nothing"
        for row in metadata:
            for form in PHONE_FORMS:
                assert form not in row["m"]


class TestSmsWhileSwitchedOff:
    async def test_it_is_neither_offered_nor_accepted_and_nothing_is_texted(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        texts: RecordingSmsSender,
        owner_session: AsyncSession,
    ) -> None:
        token = await _token(api_client, confirmed_user)
        overview = (await api_client.get(FACTORS, headers=bearer(token))).json()
        assert "sms_code" not in overview["enrollable"]
        response = await api_client.post(
            FACTORS, headers=bearer(token), json={"kind": "sms_code", "phone": TEST_PHONE}
        )
        assert response.status_code == 422
        assert response.json()["error_code"] == "kind_not_enabled"
        assert await _factors(owner_session, confirmed_user) == []
        assert texts.sent == []


class TestSigningInWithSms:
    async def test_a_texted_code_completes_the_sign_in(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        sms_enabled: None,
        texts: RecordingSmsSender,
        outbox: RecordingEmailSender,
    ) -> None:
        token = await _token(api_client, confirmed_user)
        await enroll_sms_code(api_client, token, TEST_PHONE, texts)

        challenge = await sign_in_password(api_client, confirmed_user)
        assert challenge.json()["methods"][:1] == ["sms_code"]
        sent = await api_client.post(SEND, json={"method": "sms_code"})
        assert sent.status_code == 202, sent.text
        code = await latest_texted_code(texts, TEST_PHONE)
        response = await api_client.post(VERIFY, json={"method": "sms_code", "code": code})
        assert response.status_code == 200, response.text
        # A sign-in code goes only where it was asked for.
        codes_by_email = [m for m in await outbox.delivered() if code in m.text_body]
        assert codes_by_email == []
