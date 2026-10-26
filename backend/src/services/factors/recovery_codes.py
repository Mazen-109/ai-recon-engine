"""Spec 005 T027 — recovery codes: issued in sets of ten, shown once (FR-004, D10).

A code is ten characters from a 32-letter alphabet, 50 random bits, shown as two groups of
five. The alphabet leaves out 0, O, 1 and I, which are the letters people misread when they
copy a code from paper; nothing is lost, since each character still carries five bits.

Stored as SHA-256 of the normalized form (research R3): 50 random bits do not need the
slow hash a password does, and the digest is what lets redemption be one indexed lookup.
Normalizing (upper case, no spaces or dashes) before hashing is what lets a user type the
code the way they wrote it down.

Issuing replaces: every code the user held is deleted in the same transaction the new set
is inserted, so no moment exists in which an old code and a new one both work (FR-017).

Redeeming is one `UPDATE … WHERE used_at IS NULL RETURNING`, so a code is spent once even
when two requests present it together: the second finds it used (FR-015).
"""

from __future__ import annotations

import secrets
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.ids import new_id
from src.core.security import hash_token
from src.models.recovery_code import RecoveryCode

CODES_PER_SET = 10
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_GROUP = 5


def generate_code() -> str:
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(_GROUP * 2))
    return f"{raw[:_GROUP]}-{raw[_GROUP:]}"


def normalize(code: str) -> str:
    return "".join(code.split()).replace("-", "").upper()


def digest(code: str) -> bytes:
    return hash_token(normalize(code))


async def issue_set(db: AsyncSession, *, user_id: UUID, organization_id: UUID) -> list[str]:
    """Replace the user's codes with a new set and return it. The only time it is readable."""
    await db.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user_id))
    set_id = new_id()
    codes = [generate_code() for _ in range(CODES_PER_SET)]
    db.add_all(
        RecoveryCode(
            id=new_id(),
            organization_id=organization_id,
            user_id=user_id,
            set_id=set_id,
            code_hash=digest(code),
        )
        for code in codes
    )
    await db.flush()
    return codes


async def remaining(db: AsyncSession, user_id: UUID) -> int:
    return int(
        (
            await db.execute(
                select(func.count())
                .select_from(RecoveryCode)
                .where(RecoveryCode.user_id == user_id, RecoveryCode.used_at.is_(None))
            )
        ).scalar_one()
    )


async def redeem(db: AsyncSession, user_id: UUID, code: str) -> bool:
    """Spend `code` if it is one of the user's unused codes."""
    spent = await db.execute(
        update(RecoveryCode)
        .where(
            RecoveryCode.user_id == user_id,
            RecoveryCode.code_hash == digest(code),
            RecoveryCode.used_at.is_(None),
        )
        .values(used_at=func.now())
        .returning(RecoveryCode.id)
    )
    return spent.first() is not None


async def discard(db: AsyncSession, user_id: UUID) -> None:
    """Every code goes when the account's last factor does: they stood in for it."""
    await db.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user_id))
