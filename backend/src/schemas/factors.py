"""Spec 005 — request and response bodies for second factors (contracts/openapi.yaml).

Every code field is `writeOnly` in the contract and appears in no response model here: a
code goes in, and nothing that answers carries one back, except the two places the
contract allows exactly once: an authenticator's secret while enrolling, and the recovery
codes on first activation (FR-004).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from src.schemas.auth import TokenResponse

FactorKindName = Literal["totp", "email_code", "sms_code"]
MethodName = Literal["totp", "email_code", "sms_code", "recovery_code"]
Code = Annotated[str, Field(min_length=6, max_length=16)]


class SecondFactorChallenge(BaseModel):
    """The second `200` body of `POST /auth/login`, for an account with a factor."""

    second_factor_required: Literal[True] = True
    methods: list[str]
    phone_last_digits: str | None
    expires_in: int
    recovery_pending: bool


class VerifyRequest(BaseModel):
    method: MethodName
    code: Code


class SendCodeRequest(BaseModel):
    method: Literal["email_code", "sms_code"]


class CodeSent(BaseModel):
    """A code is committed for delivery. Nothing is said about delivery itself."""

    expires_in: int
    sends_remaining: int


class SignedIn(TokenResponse):
    #: Set when a recovery code was used, or when three or fewer remain (D10).
    recovery_codes_remaining: int | None = None
    recovery_cancelled: bool = False


class ReauthenticateRequest(BaseModel):
    password: Annotated[str, Field(min_length=1, max_length=128)]
    method: MethodName | None = None
    code: Code | None = None


class EnrollmentRequest(BaseModel):
    kind: FactorKindName
    #: E.164, for SMS only (FR-031). Checked by the enrollment service, not here, so a
    #: malformed number is `422 invalid_phone_number` and not a schema `400` (owner's
    #: ruling, 2026-10-25), however long it is.
    phone: str | None = None


class PendingEnrollmentResponse(BaseModel):
    kind: FactorKindName
    expires_in: int
    totp_secret: str | None = None
    totp_qr_svg: str | None = None
    code_sent: bool = False


class ProofRequest(BaseModel):
    code: Code
    #: FR-028: the user has read that recovery without codes takes seven days.
    acknowledged_recovery_terms: Literal[True]


class FactorSummaryResponse(BaseModel):
    kind: FactorKindName
    proved_at: datetime
    last_used_at: datetime | None
    phone_last_digits: str | None


class RecoveryStatusResponse(BaseModel):
    started_at: datetime
    effective_at: datetime


class SecondFactorOverview(BaseModel):
    factors: list[FactorSummaryResponse]
    recovery_codes_remaining: int
    recovery: RecoveryStatusResponse | None
    enrollable: list[FactorKindName]


class FactorActivated(BaseModel):
    overview: SecondFactorOverview
    sessions_ended: int
    recovery_codes: list[str] | None


class CancelRecoveryRequest(BaseModel):
    #: The announcement link's token, `<organization_id>.<secret>`. Bounded so a stranger's
    #: body stays small; its form is not checked, because every token gets one answer.
    token: Annotated[str, Field(min_length=1, max_length=256)]


class RecoveryCodesResponse(BaseModel):
    codes: list[str]
