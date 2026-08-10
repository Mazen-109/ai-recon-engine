"""T023 — the ownership basis: a challenge issued, and every attempt made against it.

The two halves are separate tables because they have opposite lifetimes. A challenge holds
a live secret and is spent once; an attempt is evidence that something was tried, and has
to outlive the secret it was tried against — which is why `challenge_id` is `SET NULL`
rather than `CASCADE`. Cleaning up spent challenges must not delete the record of what was
attempted.

**`VerificationAttempt` has no column a token could be written to, and that absence is the
enforcement.** The sanitizer and the log configuration state the same rule at call sites,
and only this one cannot be forgotten (Principle VI). `observed_evidence` records what was
actually found, truncated — never the expected value.

**`REFUSED_RATE_LIMIT` is an outcome rather than a silent drop.** FR-023 requires the
refusal to perform no outbound lookup *and* every attempt to be recorded; a refusal that
leaves no trace makes the rate limit unauditable.

Mirrors migration `0008_targets`; see `models/target.py` on what keeps this copy honest.
"""

from __future__ import annotations

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, Index, func, text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, String, Text, Uuid

from src.core.db import Base
from src.core.ids import new_id
from src.models.target import enum_values


class VerificationMethod(enum.StrEnum):
    DNS_TXT = "dns_txt"
    HTTP_FILE = "http_file"


class VerificationOutcome(enum.StrEnum):
    SUCCEEDED = "succeeded"
    RECORD_ABSENT = "record_absent"
    RECORD_MISMATCH = "record_mismatch"
    LOOKUP_FAILED = "lookup_failed"
    REFUSED_RATE_LIMIT = "refused_rate_limit"


VERIFICATION_METHOD = SAEnum(
    VerificationMethod, name="verification_method", values_callable=enum_values
)


class VerificationChallenge(Base):
    __tablename__ = "verification_challenges"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    target_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("targets.id", ondelete="CASCADE"), nullable=False
    )
    method: Mapped[VerificationMethod] = mapped_column(VERIFICATION_METHOD, nullable=False)
    #: Secret. Never logged, never copied into an attempt (Principle VI). Generated on the
    #: same CSPRNG path as `one_time_token`.
    token: Mapped[str] = mapped_column(String(64), nullable=False)
    #: The rendered instruction the user must publish.
    expected_record: Mapped[str] = mapped_column(Text, nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        # One live challenge per target, arbitrated by an index rather than a service check
        # — two concurrent issue requests can both pass a check and only one can pass an
        # index.
        #
        # **The predicate is narrower than the rule it stands for.** `WHERE consumed_at IS
        # NULL AND expires_at > now()` is not creatable, because `now()` is not immutable,
        # so what exists here ignores expiry and an expired-but-unconsumed challenge holds
        # the slot indefinitely. Reissuing after a timeout therefore fails with a duplicate
        # key unless the issuance path retires the stale row first (T068). The expiry half
        # of the rule lives in the query.
        Index(
            "ux_challenges_one_live",
            "target_id",
            unique=True,
            postgresql_where=text("consumed_at IS NULL"),
        ),
    )

    @property
    def is_consumed(self) -> bool:
        return self.consumed_at is not None


class VerificationAttempt(Base):
    __tablename__ = "verification_attempts"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    target_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("targets.id", ondelete="CASCADE"), nullable=False
    )
    #: SET NULL, not CASCADE — see the module docstring.
    challenge_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("verification_challenges.id", ondelete="SET NULL"), nullable=True
    )
    method: Mapped[VerificationMethod] = mapped_column(VERIFICATION_METHOD, nullable=False)
    outcome: Mapped[VerificationOutcome] = mapped_column(
        SAEnum(VerificationOutcome, name="verification_outcome", values_callable=enum_values),
        nullable=False,
    )
    observed_evidence: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    attempted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_attempts_target_attempted", "target_id", text("attempted_at DESC")),
    )
