"""0014 — outbound account emails, sealed and scrubbed (T080, research R7).

Separate from `0013` because it changes the authentication path: US6 must be able to ship,
and roll back, without taking the scan engine with it. `data-model.md` §outbound_messages
is the specification; `src/models/outbound_message.py` is the second description that
`test_model_metadata.py` compares against this one.

**A finished row cannot hold a link.** `ck_outbound_messages_scrubbed` refuses a delivered
or undelivered row whose `sealed_body` is not NULL, so "scrubbed after use" is a property
of the table rather than a step the worker must remember.

**`recon_app` gets no DELETE.** A message row is the operator's record of what was sent
(FR-036). Nothing in the application removes one, so nothing in the application may.

**`recon_relay` gets nothing.** The relay sees the `message.deliver` instruction, which is
ids only. It never needs to learn that a message exists, let alone to whom.

Revision ID: 0014_outbound_messages
Revises: 0013_scan_engine
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from migrations.helpers.rls import APP_ROLE, drop_tenant_rls, enable_tenant_rls

revision: str = "0014_outbound_messages"
down_revision: str | None = "0013_scan_engine"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Restated rather than imported from `models/outbound_message.py`, for the reason `0013`
#: gives: a migration describes the schema as it was when it was written.
KINDS = (
    "confirmation",
    "confirmation_resend",
    "password_reset",
    "duplicate_registration",
    "password_changed",
)
STATES = ("pending", "delivered", "undelivered")


def _in(column: str, values: Sequence[str]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def upgrade() -> None:
    op.create_table(
        "outbound_messages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("recipient_hash", sa.String(64), nullable=False),
        sa.Column("sealed_body", sa.LargeBinary(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(64), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(_in("kind", KINDS), name="ck_outbound_messages_kind"),
        sa.CheckConstraint(_in("state", STATES), name="ck_outbound_messages_state"),
        sa.CheckConstraint(
            "state = 'pending' OR sealed_body IS NULL", name="ck_outbound_messages_scrubbed"
        ),
        sa.CheckConstraint("attempts >= 0", name="ck_outbound_messages_attempts"),
    )
    # FR-038's `messages_undelivered`, and the operator's "what is stuck" query.
    op.create_index("ix_outbound_messages_state", "outbound_messages", ["state", "created_at"])

    enable_tenant_rls("outbound_messages")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON outbound_messages TO {APP_ROLE}")


def downgrade() -> None:
    op.execute(f"REVOKE ALL ON outbound_messages FROM {APP_ROLE}")
    drop_tenant_rls("outbound_messages")
    op.drop_table("outbound_messages")
