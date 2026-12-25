"""T041 — operating metrics.

Constitution Principle VI: every phase ships with the metrics needed to operate it.
"Add monitoring later" is not an acceptable plan entry, which is why this module is
in the foundational phase rather than alongside US5.

Implemented as an in-process registry that emits a structured log record per
observation. Two reasons for that shape rather than a Prometheus client:

* It adds no dependency and no HTTP surface, so ``contracts/openapi.yaml`` stays the
  complete description of what this service exposes.
* Log-based metrics work identically once Spec 004 introduces workers, where the
  interesting counters (queue depth, job latency) are emitted from a process that is
  not serving HTTP at all.

A scrape endpoint is a deployment concern and can wrap ``snapshot()`` without any
change here.
"""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from threading import Lock
from typing import Any

import structlog

log = structlog.get_logger("metrics")


@dataclass
class _Histogram:
    count: int = 0
    total_ms: float = 0.0
    max_ms: float = 0.0

    def observe(self, ms: float) -> None:
        self.count += 1
        self.total_ms += ms
        self.max_ms = max(self.max_ms, ms)

    @property
    def mean_ms(self) -> float:
        return self.total_ms / self.count if self.count else 0.0


@dataclass
class _Registry:
    counters: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    histograms: dict[str, _Histogram] = field(default_factory=dict)
    lock: Lock = field(default_factory=Lock)


_registry = _Registry()


def _key(name: str, labels: dict[str, str] | None) -> str:
    if not labels:
        return name
    rendered = ",".join(f"{k}={v}" for k, v in sorted(labels.items()))
    return f"{name}{{{rendered}}}"


def increment(name: str, *, labels: dict[str, str] | None = None, by: int = 1) -> None:
    with _registry.lock:
        _registry.counters[_key(name, labels)] += by
    log.debug("metric_counter", metric=name, value=by, **(labels or {}))


def observe(name: str, milliseconds: float, *, labels: dict[str, str] | None = None) -> None:
    k = _key(name, labels)
    with _registry.lock:
        hist = _registry.histograms.setdefault(k, _Histogram())
        hist.observe(milliseconds)
    log.debug("metric_timing", metric=name, ms=round(milliseconds, 2), **(labels or {}))


def gauge(name: str, value: float, *, labels: dict[str, str] | None = None) -> None:
    """Report a level — a count or a horizon that is true of one tenant right now.

    **Log-only, not held in the registry**, and that is the T171 argument applied to a
    value rather than a label. Every level Spec 003 reports is per organization, so a
    registry key would either carry the tenant (one key per organization, unbounded) or
    not (the last tenant to write wins, and `snapshot()` would present one tenant's
    inventory as the service's). The log record carries `organization_id` from the
    contextvars, which is where a per-tenant series costs nothing to aggregate.
    """
    log.info("metric_gauge", metric=name, value=value, **(labels or {}))


@contextmanager
def timed(name: str, *, labels: dict[str, str] | None = None) -> Iterator[None]:
    started = time.perf_counter()
    try:
        yield
    finally:
        observe(name, (time.perf_counter() - started) * 1000.0, labels=labels)


def snapshot() -> dict[str, Any]:
    with _registry.lock:
        return {
            "counters": dict(_registry.counters),
            "histograms": {
                k: {"count": h.count, "mean_ms": round(h.mean_ms, 2), "max_ms": round(h.max_ms, 2)}
                for k, h in _registry.histograms.items()
            },
        }


def reset() -> None:
    """Test hook only."""
    with _registry.lock:
        _registry.counters.clear()
        _registry.histograms.clear()


# ── Metric names ──────────────────────────────────────────────────────────────
# Named constants so a typo is an import error rather than a silently-missing series.

HTTP_REQUESTS = "http_requests_total"
HTTP_REQUEST_DURATION = "http_request_duration_ms"
HTTP_ERRORS = "http_errors_total"

AUTH_LOGIN_ATTEMPTS = "auth_login_attempts_total"
AUTH_THROTTLE_TRIPS = "auth_throttle_trips_total"
SESSION_REUSE_DETECTED = "session_reuse_detected_total"

#: T171 — Constitution VI names per-tenant usage among the metrics every phase must
#: ship. Deliberately emitted **without** an organization label: a label would put one
#: registry key per tenant in `_registry.counters`, which grows without bound and is
#: the classic way a metrics layer becomes the memory leak. The dimension is not lost —
#: `increment` logs a record, and by the time this fires `bind_request_context` has
#: already put `organization_id` and `user_id` in the structlog contextvars, so every
#: emission carries the tenant in the log stream where cardinality is free.
TENANT_REQUESTS = "tenant_authenticated_requests_total"

#: Audit writes are on the request's critical path by design (research.md R5). That
#: is an accepted trade, and this is how it stays visible rather than assumed.
AUDIT_WRITE_DURATION = "audit_write_duration_ms"

#: Provider latency and failures, per attempt. Since Spec 004 US6 these are measured in
#: the `message.deliver` worker, not on any request: a slow provider delays delivery and
#: no longer delays a response.
EMAIL_SEND_DURATION = "email_send_duration_ms"
EMAIL_SEND_FAILURES = "email_send_failures_total"

# ── Spec 003 (T126) ───────────────────────────────────────────────────────────
# Labels are bounded enumerations — status, method, outcome, reason — never an id.

#: Gauge: live targets in the caller's organization, one record per status. Emitted
#: after each change to the inventory, so the latest record per organization is its size.
TARGETS_BY_STATUS = "targets_by_status"

#: Counter: verification checks by `method` and `outcome`. A rise in `unreachable` is
#: the resolver or the network; a rise in `mismatch` is users publishing the wrong value.
VERIFICATION_ATTEMPTS = "verification_attempts_total"

#: Gauge: seconds until the organization's soonest live grant expires, labelled
#: `state=live`, or `state=none_live` when there is nothing to expire. Expiry is the one
#: authorization change that happens with no act to audit (FR-041), so this is the only
#: warning an operator gets before it lands.
GRANT_EXPIRY_HORIZON = "grant_expiry_horizon_seconds"

#: Counter: every eligibility answer by `eligible` and `reason`. The refusal reasons are
#: `contracts/eligibility.md`'s fixed list, so the label set is closed.
ELIGIBILITY_DECISIONS = "eligibility_decisions_total"

# ── Spec 004 (T027) ───────────────────────────────────────────────────────────

#: Gauge: pending outbox instructions across every organization, sampled once per relay
#: pass. The relay is the only process that can count them (research R4), which is why
#: queue depth comes from there rather than from the workers that drain it.
OUTBOX_QUEUE_DEPTH = "outbox_queue_depth"

#: Counter: instructions published by the relay, by `kind`. A relay publishing nothing
#: while depth rises is a stalled relay; depth rising while this rises is slow workers.
OUTBOX_PUBLISHED = "outbox_published_total"

# ── Spec 004 US6 (T085) ───────────────────────────────────────────────────────

#: Counter: account emails that ended `undelivered` — retries exhausted, expired before
#: delivery, or unsealable (FR-036). Each one is also a row an operator can read.
MESSAGES_UNDELIVERED = "messages_undelivered_total"

# ── Spec 004 US7 (T087, FR-038) ───────────────────────────────────────────────
# Emitted from `lifecycle.apply_transition`, which every state change goes through, so
# no path, worker or API, can move a scan without moving these. Labels are the closed
# state and reason sets; the organization rides in the log record, never in a label.

#: Histogram: from creation to the first take. Retries are not counted again: their
#: wait is the backoff, which is configuration, not load.
SCAN_WAIT_MS = "scan_wait_ms"
#: Histogram: from the first take to the terminal state, for scans that ever ran.
SCAN_RUN_MS = "scan_run_ms"
#: Counter: terminal outcomes by `state` and `reason` (`none` for Succeeded).
SCAN_OUTCOMES = "scan_outcomes_total"
#: Counter: automatic retries scheduled (Running -> Queued `retry_scheduled`).
SCAN_RETRIES = "scan_retries_total"
#: Gauge: Running scans in the organization, emitted whenever one starts or stops.
SCANS_RUNNING = "scans_running"
#: Counter: outbox instructions dead-lettered (FR-025), from `OutboxRepository.finish`.
OUTBOX_DEAD = "outbox_dead_total"

# ── Spec 005 (T031) ───────────────────────────────────────────────────────────
# Throttle trips are not new series: they are `auth_throttle_trips_total` with the scopes
# `second_factor_account` and `second_factor_source`.

#: Counter: pending sign-ins created, one per correct password on an enrolled account.
MFA_CHALLENGES = "mfa_challenges_total"
#: Counter: second-factor checks by `method` (a closed set) and `outcome` (`success`,
#: `failure`, `throttled`). Failures against challenges show guessing as it happens.
MFA_OUTCOMES = "mfa_challenge_outcomes_total"

# ── Spec 006 (T030) — the HexStrike execution backend ─────────────────────────
# Observability shipped with the feature, not after an incident needs it. Labels are the
# tool name (a closed set from the profiles) and a small outcome set — never a target value,
# a payload, or the backend URL, which belong in neither a metric label nor a log line.

#: Histogram: one named tool's call duration against the backend, by `tool`. Rising latency
#: on one tool is the first sign the isolated host is under load or a tool is wedging.
HEXSTRIKE_TOOL_DURATION = "hexstrike_tool_duration_ms"
#: Counter: named-tool runs by `tool` and `outcome` (`ok`, `failed`). A tool that is
#: suddenly all `failed` is a backend regression the scan lifecycle would otherwise only
#: surface as retries.
HEXSTRIKE_TOOL_OUTCOMES = "hexstrike_tool_outcomes_total"
#: Counter: MSFVenom payload generations by `outcome` (`generated`, `refused`,
#: `unavailable`). `refused` rising is an authorization-shaped signal (engagements without a
#: live basis); `unavailable` is a backend-health one.
HEXSTRIKE_PAYLOAD_OUTCOMES = "hexstrike_payload_outcomes_total"
