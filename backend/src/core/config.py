"""T013 — typed application settings.

Fails fast on missing or malformed configuration. A service that starts with a bad
secret and discovers it on the first sign-in is worse than one that refuses to start.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

EmailAdapter = Literal["smtp", "console", "filesystem"]
SmsProvider = Literal["console", "filesystem", "twilio"]
Environment = Literal["development", "test", "staging", "production"]

_BACKEND_ROOT = Path(__file__).resolve().parents[2]
_REPO_ROOT = _BACKEND_ROOT.parent

#: quickstart.md puts `.env` at the repository root, but the backend is normally run
#: from `backend/` (and Alembic always is). Resolve both, absolutely, so the working
#: directory stops mattering. Later entries win, so a backend-local file can override.
_ENV_FILES = (_REPO_ROOT / ".env", _BACKEND_ROOT / ".env")


def _key_bytes(value: SecretStr) -> bytes:
    """A hex-encoded key as bytes, or empty when it is not hex."""
    try:
        return bytes.fromhex(value.get_secret_value())
    except ValueError:
        return b""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    environment: Environment = "development"
    debug: bool = False

    # ── Database ──────────────────────────────────────────────────────────────
    # Two roles by design (research.md R2). `database_url` is RLS-bound; the auth
    # URL exists solely so pre-authentication lookups do not require weakening a
    # tenant policy.
    database_url: str
    auth_database_url: str
    migration_database_url: str
    # T134 — the retention purge connects as `recon_maint`, which may delete expired
    # sessions and spent tokens and nothing else. Optional because the API never needs
    # it: the purge is a separate process, and a running service that cannot find this
    # URL should start normally rather than refuse to serve.
    maintenance_database_url: str | None = None
    db_pool_size: int = 10
    db_max_overflow: int = 5

    # 127.0.0.1 rather than localhost: see the Redis note in .env.example.
    redis_url: str = "redis://127.0.0.1:6379/0"

    secret_key: SecretStr

    # ── Token and session lifetimes (research.md R1, R8) ──────────────────────
    access_token_ttl_seconds: int = 900
    # A session dies after this much *inactivity* (FR-008, clarified 2026-07-29).
    # `last_active_at` advances on refresh, so the clock costs no extra write on the
    # hot path. This replaces the former 14-day refresh lifetime outright — that was
    # a different rule, not a looser form of this one, and keeping both would leave
    # two expiry semantics in one codebase with no way to tell which governs.
    session_idle_timeout_seconds: int = 1_800
    refresh_token_absolute_ttl_seconds: int = 2_592_000
    email_confirmation_ttl_seconds: int = 86_400
    password_reset_ttl_seconds: int = 3_600
    token_clock_skew_leeway_seconds: int = 30

    # ── Retention (T134; spec Assumptions, "Standard retention") ──────────────
    # Grace periods measured from the moment the row became useless, not from when
    # it was created. Sessions keep a longer tail than tokens because the session
    # list (FR-027) and any "where was I signed in from" question read that table;
    # a spent one-time token answers nothing once redeemed.
    session_retention_days: int = 30
    one_time_token_retention_days: int = 7

    # ── Argon2id (research.md R3) ─────────────────────────────────────────────
    argon2_time_cost: int = 3
    argon2_memory_cost_kib: int = 65_536
    argon2_parallelism: int = 4
    # Per **process**, not per container. `backend/Dockerfile` runs uvicorn with
    # `--workers 4`, and each worker builds its own PasswordHashService with its own
    # semaphore, so the container ceiling is `workers x this x argon2_memory_cost_kib`.
    # At 2 that is 4 x 2 x 64 MiB = 512 MiB, which is the budget security.py argues
    # for. This was 8 while the Dockerfile said 4 workers, i.e. 2 GiB — twice the
    # figure that same comment rejects as too much. Change this and the worker count
    # together, or tests/integration/test_argon2_load.py fails on the product.
    argon2_max_concurrent: int = 2

    # ── Password policy (FR-002, clarified 2026-07-29) ────────────────────────
    # Composition-based, superseding the earlier length-only rule. Note the trade
    # recorded in research.md R3: composition rules admit `Password123!`, so the HIBP
    # screen below is the control that actually catches weak-but-compliant passwords.
    # It is load-bearing here, not optional hardening.
    password_min_length: int = 8
    password_max_length: int = 128
    password_require_uppercase: bool = True
    password_require_lowercase: bool = True
    password_require_digit: bool = True
    password_require_symbol: bool = True
    hibp_enabled: bool = True
    hibp_timeout_seconds: float = 2.0

    # ── Rate limiting (FR-010, research.md R6, clarified 2026-07-29) ──────────
    # Flat policy on both tiers: 5 failures inside a 15-minute sliding window trip a
    # 15-minute throttle. Replaces the earlier exponential backoff.
    #
    # ⚠️ The source tier at 5 is aggressive for shared egress addresses: five
    # colleagues behind one office IP each mistyping once trip a shared throttle, and
    # the fifth is locked out by the other four. Research R6 proposed 20 for exactly
    # this reason and 20 remains the NAT-safe value to raise to. These are settings
    # rather than literals so that is a configuration change, not a deploy.
    login_max_failures_per_account: int = 5
    login_max_failures_per_source: int = 5
    login_throttle_duration_seconds: int = 900
    login_source_window_seconds: int = 900
    registration_max_per_source_per_minute: int = 5
    password_reset_max_per_account_per_hour: int = 3
    #: Cap on messages any single address can be made to receive per hour, across
    #: registration, resend, and reset-request. Keyed on the *target address* rather
    #: than the source, because the harm here is not brute force — it is using the
    #: platform to mail a third party who never asked for it (spec Edge Cases). A
    #: per-source limit alone is walked around by rotating IPs.
    email_dispatch_max_per_address_per_hour: int = 3

    # ── Projects (FR-017, clarified 2026-07-29) ───────────────────────────────
    project_name_max_length: int = 64

    # ── Targets (Spec 003, T002) ──────────────────────────────────────────────
    # The cap exists to bound scan volume, and volume comes from enumeration: /22
    # means "sweep these 1,024 hosts", so on IPv4 the count is doing real work.
    target_ipv4_range_max_addresses: int = Field(default=1_024, ge=1)
    #: **IPv6 is capped by prefix length, never by address count** (research R8,
    #: measured). Applying the count above to IPv6 admits only /118 and narrower — a
    #: prefix no registry allocates and no tenant would enter — so the "same" rule does
    #: not restrict IPv6 ranges, it excludes every real one. A /64 cannot be swept by
    #: anybody, which is why an IPv6 range is only ever a containment question, and
    #: containment costs the resolver nothing regardless of prefix size. Longer is
    #: narrower: a range is accepted when its prefix length is >= this value. The floor
    #: is 1 rather than 0 because `::/0` is not a range, it is the internet.
    target_ipv6_min_prefix_length: int = Field(default=32, ge=1, le=128)

    # ── Ownership verification (FR-023, FR-024) ───────────────────────────────
    target_verification_validity_days: int = 90
    #: Per target, then per organization. The per-target limit is sized for a human
    #: waiting on DNS propagation — publish the record, then check every few minutes —
    #: and the org limit is the one that matters for safety rather than patience: an
    #: HTTP file challenge is an outbound fetch to a user-supplied host (research R6),
    #: so this bounds how much traffic one tenant can aim at third parties by adding
    #: targets and pressing "Check now". FR-023 requires the refusal to perform **no**
    #: lookup, which is what makes these limits a control and not merely a queue.
    verification_max_checks_per_target_per_hour: int = 10
    verification_max_checks_per_org_per_hour: int = 100
    #: How long an issued challenge stays live. Days rather than minutes because the
    #: user's half of this is a DNS change, and a zone with a long TTL can take most of
    #: a day to serve it everywhere. The window bounds how long a token that leaked from
    #: a shared zone file remains redeemable; a week is the compromise, and reissuing is
    #: one request.
    verification_challenge_ttl_hours: int = 168
    #: T070 — the two caps research R6 requires on the HTTP file fetch. Both are small
    #: on purpose: the challenge file holds one short line, so a slow or large response
    #: is never a legitimate proof and is always either a mistake or a probe using this
    #: service as a fetcher.
    verification_http_timeout_seconds: float = Field(default=5.0, gt=0)
    verification_http_max_bytes: int = Field(default=4_096, ge=64)
    #: The DNS half. Sized to the same order as the HTTP timeout so neither method can
    #: hold a request open long enough to make "check now" a denial-of-service lever.
    verification_dns_timeout_seconds: float = Field(default=5.0, gt=0)

    # ── The authorization attestation (FR-002, ruling D5) ─────────────────────
    # Stored verbatim on every target, because the record is what the user was actually
    # shown — not a pointer to whatever this constant says later. `Settings` is where it
    # lives so the wording is deployment-visible rather than buried in a template.
    #
    # ⚠️ **This wording is ruled, not drafted here.** It is spec 003's D5, reproduced
    # verbatim; the spec is the authority and this is the deployment copy. Changing it is
    # a product decision, and **the text and the version move in the same edit** — two
    # wordings sharing one version makes `statement_version` useless for the one thing it
    # is for (grouping attestations by what was in force), and nothing in the schema can
    # catch it, because the stored text will be correct and only the label on it wrong.
    attestation_statement_text: str = (
        "I confirm that I am authorized to perform reconnaissance and security testing "
        "against this target, either because my organization owns or controls it or "
        "because a named engagement or published program scope authorizes it, and I "
        "accept responsibility for the activity this platform performs against it on "
        "my behalf."
    )
    attestation_statement_version: str = "2026-08-09"

    # ── The scan engine (Spec 004, T002) ─────────────────────────────────────
    # Operator configuration, never tenant preference: Principle II caps scan intensity
    # by policy. Every value here is one a test pins in tests/unit/test_scan_settings.py.
    #
    # The relay connects as `recon_relay`, which can read `outbox_instructions` and
    # nothing else (research R4). Optional for the same reason the maintenance URL is:
    # the API never needs it, and the relay is its own process.
    relay_database_url: str | None = None
    #: Celery's broker. Defaults to the cache Redis; a deployment may split them.
    broker_url: str | None = None
    #: FR-019 — Running scans per organization. A scan above it waits as Queued; it is
    #: never refused or failed for waiting.
    scan_max_running_per_org: int = Field(default=5, ge=1)
    #: FR-024 — automatic retries after the first attempt, so 3 means 4 attempts.
    scan_max_retries: int = Field(default=3, ge=0, le=10)
    #: Backoff is base x 3^n seconds, capped. Bounded above by design: Principle V
    #: forbids a retry loop with no ceiling, and an uncapped exponent is one in time.
    scan_retry_base_seconds: float = Field(default=5.0, gt=0)
    scan_retry_cap_seconds: float = Field(default=300.0, gt=0)
    #: FR-022 — the wall-clock ceiling on a Running scan. Spec 006 raises it with tools.
    scan_max_duration_seconds: int = Field(default=900, ge=10)
    #: Research R3. The lease must lapse in under a minute (spec Assumptions), and
    #: renewal must happen well inside it, or a healthy step loses its own scan.
    scan_lease_seconds: int = Field(default=45, ge=5)
    scan_lease_renew_seconds: int = Field(default=15, ge=1)
    #: How long a scan waits before its take is retried when its organization is full.
    scan_capacity_wait_seconds: float = Field(default=5.0, gt=0)
    #: Research R1 — the relay's poll. SC-003 allows 5 s end to end; this plus the
    #: client's 2 s poll leaves the rest for the worker.
    relay_poll_interval_seconds: float = Field(default=0.5, gt=0)
    relay_batch_size: int = Field(default=100, ge=1)
    #: Research R5 — the preflight resolver's total budget for A + AAAA.
    scan_resolver_timeout_seconds: float = Field(default=5.0, gt=0)
    #: Research R7 — AES-GCM key for sealed outbound messages, 32 bytes as hex. Required
    #: in production. Elsewhere, an unset key is derived from SECRET_KEY, so a laptop and
    #: CI need no extra secret; a configured key of the wrong length refuses start.
    message_sealing_key: SecretStr | None = None
    #: FR-036 — delivery retries after the first attempt, with the scan engine's shape of
    #: backoff (base x 3^n, capped). Five attempts across about eight minutes outlast a
    #: provider restart; a longer outage ends in a visible `undelivered` row, and the
    #: user's resend still works. The base must exceed EMAIL_TIMEOUT_SECONDS, because the
    #: retry is scheduled before the attempt it backs up (services/email/outbox.py).
    message_max_retries: int = Field(default=4, ge=0, le=10)
    message_retry_base_seconds: float = Field(default=15.0, gt=0)
    message_retry_cap_seconds: float = Field(default=300.0, gt=0)

    # Development switches for quickstart scenarios 4-7. **Refused in production**:
    # each one makes the dispatch layer answer something other than the truth, which
    # is acceptable on a laptop and nowhere else. See `_refuse_dev_switches_in_production`.
    #: `name=addr[,addr];name=addr` — what the preflight resolver returns for a name.
    dev_resolver_overrides: str = ""
    #: `servfail` | `timeout` | `nxdomain` — every lookup fails this way.
    dev_resolver_fail: Literal["", "servfail", "timeout", "nxdomain"] = ""
    #: Holds the preflight step open, so a Running scan can be cancelled or killed.
    dev_preflight_hold_seconds: float = Field(default=0.0, ge=0, le=300)

    # ── HexStrike execution backend (Spec 006) ───────────────────────────────
    # The worker — never the API process (constitution V) — calls an isolated HexStrike
    # service for tool execution. These are operator configuration; none is a tenant
    # preference, and none is ever logged. Every value is pinned in
    # tests/unit/test_hexstrike_settings.py.
    #: Base URL of the isolated HexStrike service, reachable only from the worker network.
    #: Empty disables the backend (the recon step then fails closed rather than running).
    hexstrike_base_url: str = ""
    #: Optional shared token the backend may require; sent as a bearer header, never logged.
    hexstrike_token: SecretStr | None = None
    #: Per-tool call timeout. Tool runtime is bounded here, not by the API poll.
    hexstrike_tool_timeout_seconds: float = Field(default=120.0, gt=0)
    #: Readiness probe timeout for GET /health before a dispatch.
    hexstrike_health_timeout_seconds: float = Field(default=5.0, gt=0)
    #: Hard cap on a single stored evidence blob; larger tool output is truncated and
    #: flagged (data-model `evidence_blobs.truncated`), never stored unbounded.
    hexstrike_evidence_max_bytes: int = Field(default=1_048_576, ge=1_024)
    #: FR-011 — per-target intensity cap enforced by the worker, independent of tool
    #: flags. The maximum tool invocations one scan may dispatch in a single run.
    hexstrike_max_tools_per_scan: int = Field(default=25, ge=1)
    #: US4 — hard cap on a single generated payload artifact; a larger result is rejected
    #: rather than retained unbounded (T029). Separate from the evidence cap: a payload is
    #: retained whole or not at all, never truncated into a partial binary.
    hexstrike_payload_max_bytes: int = Field(default=5_242_880, ge=1_024)

    # ── Email (research.md R7) ────────────────────────────────────────────────
    email_adapter: EmailAdapter = "console"
    email_from: str = "no-reply@recon.local"
    email_from_name: str = "AI Recon Engine"
    smtp_host: str = "127.0.0.1"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_use_tls: bool = False
    email_timeout_seconds: float = 5.0
    mail_output_dir: str = ".mail"

    # ── Multi-factor authentication (Spec 005) ────────────────────────────────
    #: Research R3 — AES-GCM key for authenticator secrets and phone numbers, 32 bytes as
    #: hex. The message key's rules: required in production, derived from SECRET_KEY
    #: elsewhere. Unlike it, refused when equal to MESSAGE_SEALING_KEY: messages are
    #: scrubbed within a day and factors live for years.
    factor_sealing_key: SecretStr | None = None
    #: The deployment gate (plan, Design notes). It gates **enrollment** only: an account
    #: that already has a factor is challenged whatever this says, so turning it off can
    #: never silently remove someone's protection.
    mfa_enrollment_enabled: bool = True
    #: Off by default, because on in production needs a provider account (research R8).
    mfa_sms_enabled: bool = False
    sms_provider: SmsProvider = "console"
    sms_account_sid: str = ""
    sms_auth_token: SecretStr = SecretStr("")
    sms_from: str = ""
    sms_timeout_seconds: float = 5.0
    sms_output_dir: str = ".sms"
    #: FR-030 — caps on sending email and SMS codes (research R5). Separate from the
    #: failure throttle: a sent code costs money and lands on someone's phone even when
    #: nobody is guessing.
    factor_code_sends_per_challenge: int = Field(default=3, ge=1)
    factor_code_sends_per_account_per_hour: int = Field(default=10, ge=1)
    factor_code_sends_per_source_per_hour: int = Field(default=30, ge=1)

    public_app_url: str = "http://localhost:5173"
    cors_allowed_origins: str = "http://localhost:5173"
    #: Extra Host header values the mounted MCP server accepts, comma-separated, beyond the
    #: loopback names and the host of `public_app_url`. DNS-rebinding protection stays on; this
    #: is how a hosted deployment names the public host(s) it is reached by (a bare name matches
    #: that name with any port). Empty is correct for a loopback-only (local-client) deployment.
    mcp_extra_allowed_hosts: str = ""

    @field_validator("secret_key")
    @classmethod
    def _reject_dev_secret_outside_local(cls, v: SecretStr) -> SecretStr:
        if len(v.get_secret_value()) < 16:
            msg = "SECRET_KEY must be at least 16 characters"
            raise ValueError(msg)
        return v

    @field_validator("password_max_length")
    @classmethod
    def _cap_password_length(cls, v: int) -> int:
        # Argon2id cost scales with input length, so an unbounded password is a
        # cheap way to burn server CPU. This is a DoS control, not a policy.
        if v > 1024:
            msg = "PASSWORD_MAX_LENGTH above 1024 is a denial-of-service risk"
            raise ValueError(msg)
        return v

    @field_validator("attestation_statement_text")
    @classmethod
    def _reject_empty_attestation(cls, v: str) -> str:
        # FR-002 requires the exact statement shown to be stored. An empty one deployed
        # by accident does not fail anywhere else: creation still succeeds, the row is
        # still written, and every target from then on carries an attestation that says
        # nothing. The one place this is catchable is startup.
        if not v.strip():
            msg = "ATTESTATION_STATEMENT_TEXT must not be empty"
            raise ValueError(msg)
        return v

    @field_validator("message_sealing_key", "factor_sealing_key")
    @classmethod
    def _require_a_256_bit_sealing_key(cls, v: SecretStr | None, info: Any) -> SecretStr | None:
        if v is None:
            return v
        if len(_key_bytes(v)) != 32:
            name = str(info.field_name).upper()
            msg = f"{name} must be 32 bytes, hex-encoded (64 characters)"
            raise ValueError(msg)
        return v

    @model_validator(mode="after")
    def _refuse_dev_switches_in_production(self) -> Settings:
        # A switch that makes the resolver lie, or holds a step open, is a test
        # instrument. In production it would let configuration route a scan around the
        # denylist check it exists to perform, so the service refuses to start rather
        # than starting and trusting that nobody set it.
        if self.is_production:
            set_switches = [
                name
                for name, value in (
                    ("DEV_RESOLVER_OVERRIDES", self.dev_resolver_overrides),
                    ("DEV_RESOLVER_FAIL", self.dev_resolver_fail),
                    ("DEV_PREFLIGHT_HOLD_SECONDS", self.dev_preflight_hold_seconds),
                )
                if value
            ]
            if set_switches:
                msg = f"development switches are set in production: {', '.join(set_switches)}"
                raise ValueError(msg)
            if self.email_adapter != "smtp":
                # The console adapter logs each body and the filesystem adapter writes it to
                # disk, and every confirmation or reset body is a working link. Found by the
                # US6 security review: `console` is the default.
                msg = f"EMAIL_ADAPTER={self.email_adapter} is refused in production; use smtp"
                raise ValueError(msg)
            if self.message_sealing_key is None:
                # A derived key would tie every sealed message to SECRET_KEY, so rotating
                # one would silently strand the other's ciphertext.
                msg = "MESSAGE_SEALING_KEY is required in production"
                raise ValueError(msg)
            if self.factor_sealing_key is None:
                msg = "FACTOR_SEALING_KEY is required in production"
                raise ValueError(msg)
            if self.mfa_sms_enabled and self.sms_provider != "twilio":
                # The same reason as email: these adapters log or write each body, and a
                # sign-in code is a credential until it expires.
                msg = f"SMS_PROVIDER={self.sms_provider} is refused in production; use twilio"
                raise ValueError(msg)
        if (
            self.message_sealing_key is not None
            and self.factor_sealing_key is not None
            and _key_bytes(self.message_sealing_key) == _key_bytes(self.factor_sealing_key)
        ):
            msg = "FACTOR_SEALING_KEY must differ from MESSAGE_SEALING_KEY"
            raise ValueError(msg)
        if (
            self.mfa_sms_enabled
            and self.sms_provider == "twilio"
            and not (
                self.sms_account_sid and self.sms_auth_token.get_secret_value() and self.sms_from
            )
        ):
            msg = "SMS_PROVIDER=twilio requires SMS_ACCOUNT_SID, SMS_AUTH_TOKEN and SMS_FROM"
            raise ValueError(msg)
        if self.message_retry_base_seconds <= self.email_timeout_seconds:
            # Otherwise a retry can start while the attempt it backs up is still waiting on
            # the provider, and both may deliver.
            msg = "MESSAGE_RETRY_BASE_SECONDS must exceed EMAIL_TIMEOUT_SECONDS"
            raise ValueError(msg)
        if self.scan_lease_renew_seconds * 2 > self.scan_lease_seconds:
            # Renewal must fit at least twice inside the lease, or one slow renewal
            # hands a healthy scan to another worker.
            msg = "SCAN_LEASE_RENEW_SECONDS must be at most half of SCAN_LEASE_SECONDS"
            raise ValueError(msg)
        return self

    @property
    def effective_broker_url(self) -> str:
        return self.broker_url or self.redis_url

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]

    @property
    def mcp_allowed_hosts(self) -> list[str]:
        """Host header values the MCP server accepts (DNS-rebinding protection stays on).

        Always the loopback names (so a local client keeps working) plus the host of
        `public_app_url` — bare and with any port (`host:*`) — plus `mcp_extra_allowed_hosts`.
        Without this the SDK's default allows only loopback, so a valid token reached by any
        real hostname got a 421 'Invalid Host header'.
        """
        from urllib.parse import urlsplit

        hosts = ["localhost", "localhost:*", "127.0.0.1", "127.0.0.1:*"]
        netloc = urlsplit(self.public_app_url).netloc.rsplit("@", 1)[-1]
        if netloc:
            bare = netloc.rsplit(":", 1)[0] if ":" in netloc and "]" not in netloc else netloc
            hosts += [netloc, bare, f"{bare}:*"]
        hosts += [h.strip() for h in self.mcp_extra_allowed_hosts.split(",") if h.strip()]
        return list(dict.fromkeys(hosts))

    @property
    def mcp_allowed_origins(self) -> list[str]:
        """Origin header values the MCP server accepts. A desktop MCP client usually sends no
        Origin (then the check passes); a browser client must send an allowed one. The web
        CORS origins plus `public_app_url`."""
        origins = list(self.cors_origins)
        if self.public_app_url not in origins:
            origins.append(self.public_app_url)
        return origins

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def cookie_secure(self) -> bool:
        return self.environment != "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # values are supplied by the environment / .env


settings_field = Field  # re-export to keep import surface small
