"""T026 — correlation identifier handling (FR-031, SC-007)."""

from __future__ import annotations

from uuid import UUID, uuid4

import structlog

from src.core.correlation import _coerce_request_id, bind_request_context, get_correlation_id


class TestRequestIdCoercion:
    def test_absent_header_generates_one(self) -> None:
        generated = _coerce_request_id(None)
        assert UUID(generated)

    def test_well_formed_inbound_id_is_reused(self) -> None:
        """This is what will make a trace span the API -> queue -> worker hop."""
        supplied = str(uuid4())
        assert _coerce_request_id(supplied) == supplied

    def test_malformed_inbound_id_is_replaced_not_propagated(self) -> None:
        """Echoing arbitrary caller text into every log line is log injection."""
        for hostile in ["../../etc/passwd", "a" * 500, "not-a-uuid", "\n\rINJECTED"]:
            result = _coerce_request_id(hostile)
            assert result != hostile
            assert UUID(result)

    def test_empty_string_generates_one(self) -> None:
        assert UUID(_coerce_request_id(""))


class TestContextBinding:
    def setup_method(self) -> None:
        structlog.contextvars.clear_contextvars()

    def teardown_method(self) -> None:
        structlog.contextvars.clear_contextvars()

    def test_correlation_is_readable_after_binding(self) -> None:
        cid = str(uuid4())
        bind_request_context(correlation_id=cid)
        assert get_correlation_id() == cid

    def test_organization_and_user_are_bound_when_known(self) -> None:
        cid, org, user = str(uuid4()), str(uuid4()), str(uuid4())
        bind_request_context(correlation_id=cid, organization_id=org, user_id=user)
        ctx = structlog.contextvars.get_contextvars()
        assert ctx["correlation_id"] == cid
        assert ctx["organization_id"] == org
        assert ctx["user_id"] == user

    def test_absent_identity_is_not_bound_as_none(self) -> None:
        """An anonymous request must not log `organization_id: null` noise."""
        bind_request_context(correlation_id=str(uuid4()))
        ctx = structlog.contextvars.get_contextvars()
        assert "organization_id" not in ctx
        assert "user_id" not in ctx

    def test_no_context_returns_none(self) -> None:
        assert get_correlation_id() is None
