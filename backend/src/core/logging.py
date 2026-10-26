"""T025 / T027 — structured JSON logging with mandatory redaction.

Constitution Principle VI: logs are machine-readable and never contain credential
material. The redaction processor is installed **last** in the chain, after every
other processor has had its say, so it sees the final event dictionary and cannot be
circumvented by something that runs earlier. That position is asserted by
``tests/unit/test_log_redaction.py`` (T028) — it is the whole reason redaction is a
processor rather than a convention at each call site, where one omission is a leak.
"""

from __future__ import annotations

import logging
import re
import sys
from typing import Any, Final

import structlog
from structlog.types import EventDict, Processor, WrappedLogger

from src.core.config import get_settings

REDACTED: Final = "[REDACTED]"

#: Keys whose value is dropped regardless of content. Matched case-insensitively and
#: on substrings, so `refresh_token`, `Authorization`, and `smtp_password` all hit.
SENSITIVE_KEY_FRAGMENTS: Final[frozenset[str]] = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "token",
        "authorization",
        "auth_header",
        "cookie",
        "set-cookie",
        "session_id",
        "sid",
        "api_key",
        "apikey",
        "credential",
        "private_key",
        "hash",
        "salt",
        "otp",
        "reset_link",
        "confirmation_link",
        # Spec 005 (FR-005). `secret`, `otp` and `token` above already cover an
        # authenticator's secret, its `otpauth_uri`, and the recovery cancel token.
        "recovery_code",
        "sent_code",
        "phone",
        "pending_sign_in",
    }
)

#: Keys dropped only on an exact (case-insensitive) match. `code` cannot be a fragment:
#: it would also drop `error_code` and `status_code`, which every problem response and
#: request log carries, and a log that hides why a request failed is its own hazard.
SENSITIVE_EXACT_KEYS: Final[frozenset[str]] = frozenset({"code"})

#: Values that look like credentials even under an innocuous key name.
SENSITIVE_VALUE_PATTERNS: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/-]{16,}=*", re.IGNORECASE),
    re.compile(r"\beyJ[A-Za-z0-9._-]{20,}"),  # JWT
    re.compile(r"\$argon2[a-z]{1,3}\$[^\s\"']+"),  # Argon2 encoded hash
    re.compile(r"(?:token|code)=[A-Za-z0-9._~+/-]{16,}", re.IGNORECASE),
    re.compile(r"\bsk-[A-Za-z0-9]{16,}"),
)

_MAX_DEPTH: Final = 6


def _key_is_sensitive(key: str) -> bool:
    lowered = key.lower()
    return lowered in SENSITIVE_EXACT_KEYS or any(
        fragment in lowered for fragment in SENSITIVE_KEY_FRAGMENTS
    )


def _scrub_value(value: str) -> str:
    for pattern in SENSITIVE_VALUE_PATTERNS:
        value = pattern.sub(REDACTED, value)
    return value


def _redact(value: Any, depth: int = 0) -> Any:
    if depth > _MAX_DEPTH:
        return value
    if isinstance(value, dict):
        return {
            k: (REDACTED if _key_is_sensitive(str(k)) else _redact(v, depth + 1))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        scrubbed = [_redact(v, depth + 1) for v in value]
        return type(value)(scrubbed) if isinstance(value, tuple) else scrubbed
    if isinstance(value, str):
        return _scrub_value(value)
    return value


def redaction_processor(
    _logger: WrappedLogger, _method_name: str, event_dict: EventDict
) -> EventDict:
    """Drop credential material from a fully-assembled event.

    Runs last by construction (see ``configure_logging``). Both halves matter: keys
    catch structured leaks like ``password=...``, patterns catch a token pasted into
    a free-text message where no key name hints at it.
    """
    result = _redact(dict(event_dict))
    assert isinstance(result, dict)
    return result


def add_logger_name(logger: WrappedLogger, _method_name: str, event_dict: EventDict) -> EventDict:
    """Record the emitting module, tolerating loggers that carry no ``name``.

    ``structlog.stdlib.add_logger_name`` reads ``logger.name`` unconditionally, which is
    only safe behind a stdlib logger factory. This service uses ``PrintLoggerFactory``,
    whose loggers have no ``name`` — so that processor raised ``AttributeError`` on every
    record. The failure was invisible in normal operation because nothing in the fast
    test tier emitted through the configured chain, and catastrophic in the one place it
    mattered: the unhandled-exception handler calls ``log.exception``, so a database
    error became an ``AttributeError`` *inside the error handler*, discarding the real
    cause and returning the wrong failure to the caller.

    Falling back to the module recorded at bind time keeps the field populated for both
    factory kinds.
    """
    name = getattr(logger, "name", None) or event_dict.get("logger")
    if name:
        event_dict["logger"] = name
    return event_dict


def _shared_processors() -> list[Processor]:
    return [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
    ]


def build_processor_chain(*, json_output: bool) -> list[Processor]:
    """Assemble the chain. Redaction is always the final dict-level processor."""
    renderer: Processor = (
        structlog.processors.JSONRenderer()
        if json_output
        else structlog.dev.ConsoleRenderer(colors=True)
    )
    return [*_shared_processors(), redaction_processor, renderer]


def configure_logging() -> None:
    settings = get_settings()
    json_output = settings.environment != "development"

    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=logging.DEBUG if settings.debug else logging.INFO,
    )

    structlog.configure(
        processors=build_processor_chain(json_output=json_output),
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.DEBUG if settings.debug else logging.INFO
        ),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
