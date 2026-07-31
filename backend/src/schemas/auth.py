"""T072 — request and response models for the auth endpoints.

Mirrors `contracts/openapi.yaml`. The password field validates composition here, at the
boundary, so a malformed password is refused before it reaches Argon2 — which is both
faster and one less place for a weak password to slip through.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from src.services.password_policy import PasswordPolicy

Token = Annotated[str, Field(min_length=32, max_length=128)]


def _validate_password(value: str) -> str:
    result = PasswordPolicy().check_composition(value)
    if not result.ok:
        raise ValueError(result.message or "Password does not meet the policy.")
    return value


Password = Annotated[str, Field(min_length=8, max_length=128)]


class RegisterRequest(BaseModel):
    email: Annotated[EmailStr, Field(max_length=254)]
    password: Password
    display_name: Annotated[str | None, Field(default=None, max_length=100)]
    organization_name: Annotated[str | None, Field(default=None, max_length=100)]

    _check_password = field_validator("password")(_validate_password)


class LoginRequest(BaseModel):
    email: Annotated[EmailStr, Field(max_length=254)]
    #: Deliberately *not* policy-validated: an existing account may predate a policy
    #: change, and refusing to even attempt sign-in would lock them out.
    password: Annotated[str, Field(min_length=1, max_length=128)]


class EmailRequest(BaseModel):
    email: Annotated[EmailStr, Field(max_length=254)]


class ConfirmEmailRequest(BaseModel):
    token: Token


class PasswordResetConfirmRequest(BaseModel):
    token: Token
    new_password: Password

    _check_password = field_validator("new_password")(_validate_password)


class AcceptedResponse(BaseModel):
    """The constant response shared by registration, resend, and reset request.

    Identical for every address, registered or not — that is the whole point (FR-006).
    """

    status: Literal["accepted"] = "accepted"
    message: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["Bearer"] = "Bearer"  # noqa: S105
    expires_in: int


class SimpleMessage(BaseModel):
    message: str
