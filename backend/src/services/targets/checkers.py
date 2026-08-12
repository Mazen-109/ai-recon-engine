"""T069, T070 — the two proofs. One is a lookup; the other is an SSRF sink.

Both answer the same question — *is the token we issued published where only someone
controlling this name could have put it?* — and both return an :class:`Observation`
rather than raising, because every way a check can fail is a `verification_outcome` the
user is entitled to see (FR-022). An exception here would become a 500 on a request whose
whole purpose is to report what happened.

**The asymmetry between the two methods is the point of this module.** A DNS TXT lookup
asks a resolver for a record at a name; nothing about it lets a user aim this service at
a host of their choosing. The HTTP file method does exactly that — *the user supplies the
host and the server makes the request*, which is the definition of server-side request
forgery — so it carries every mitigation research R6 lists:

* **Resolve first, then connect to the resolved address.** The URL that reaches the
  client holds an IP, never a name. Handing a hostname to an HTTP client is what makes an
  SSRF, because the name is resolved again inside the client, after the check.
* **Refuse every resolved address that is not globally routable**, by the same denylist
  that refuses a target at creation. One table, so a block added for targets covers this
  fetch on the same commit.
* **No redirects.** Not "follow up to N" — a redirect is how a public host hands the
  fetch to `169.254.169.254`.
* **Size and time caps**, both small: the file holds one short line.
* **HTTP and HTTPS only**, and nothing else can be reached because the scheme is not
  user-supplied at all.
* **The body is never returned.** `observed_evidence` for this method describes the
  response — status, byte count — and never quotes it. A body echoed into the UI turns
  this fetch into a content proxy for internal pages, which is most of the value an
  attacker wanted from the SSRF in the first place.

That last rule is why evidence differs by method, which looks inconsistent until you ask
what each string is for. DNS evidence quotes the TXT values found, because "you published
the previous token" is the diagnosis the user needs and a TXT record at
`_recon-verify.<name>` is public data by construction. HTTP evidence describes the
response, because the response is whatever the far end serves at a path we asked for and
may be an internal page the caller was fishing for.

**Nothing here talks to the network in tests.** `dns_resolver` and `http_transport` are
module-level factories precisely so a test can replace them (Principle IV forbids a test
touching a real third-party host, and every value in the fixtures is a *real* routable
address). The seam is at the *transport* rather than at the client, so the hardening
above cannot be faked along with the socket — see `http_transport`. What tests then
exercise is this module's own logic — the exception mapping, the record joining, the
address gate, the caps — with only the wire faked.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from ipaddress import ip_address as parse_address
from typing import Any

import dns.asyncresolver
import dns.exception
import dns.resolver
import httpx
import structlog

from src.core.config import get_settings
from src.models.target_verification import VerificationMethod, VerificationOutcome
from src.services.targets import denylist
from src.services.targets.denylist import IPAddress

log = structlog.get_logger(__name__)

#: The label the TXT record is published at, and the path the file is served from. Both
#: are underscore/`.well-known` prefixed so they cannot collide with a name or route the
#: domain owner is using for anything else.
DNS_RECORD_LABEL = "_recon-verify"
HTTP_FILE_PATH = "/.well-known/recon-verify.txt"

#: The published value, for both methods. `expected_record` therefore *contains the
#: token*, which is why it is excluded from audit metadata by name — see the Spec 003
#: block in `services/audit.py`.
RECORD_PREFIX = "recon-verify="

#: `observed_evidence` is `varchar(1000)`; this is the truncation applied before it gets
#: near the column. Well under the limit because evidence is a diagnostic sentence, not a
#: capture — a value that needs a kilobyte to describe is one that should be described
#: differently.
EVIDENCE_LIMIT = 200


def expected_record(token: str) -> str:
    """The exact string the user must publish, for either method."""
    return f"{RECORD_PREFIX}{token}"


def record_name(method: VerificationMethod, hostname: str) -> str:
    """Where to publish it — a DNS name, or a URL path."""
    if method is VerificationMethod.DNS_TXT:
        return f"{DNS_RECORD_LABEL}.{hostname}"
    return HTTP_FILE_PATH


@dataclass(frozen=True, slots=True)
class Observation:
    """What one check found. Never an exception, never the expected token."""

    outcome: VerificationOutcome
    observed_evidence: str | None = None


# ── the fakeable seams ────────────────────────────────────────────────────────


def dns_resolver() -> Any:
    """The resolver both methods use — TXT here, A/AAAA for the HTTP method's gate.

    One function rather than two so a test that fakes DNS fakes *all* of it. Two seams
    would let a fake cover the TXT lookup while the address lookup quietly went to the
    real network, which is the failure Principle IV is about and the kind that only shows
    up as an unexplained slow test.
    """
    resolver = dns.asyncresolver.Resolver()
    timeout = get_settings().verification_dns_timeout_seconds
    resolver.timeout = timeout
    # `lifetime` is the one that bounds the whole query including retries; `timeout`
    # alone bounds a single attempt, so setting only that lets a resolver retry its way
    # past the budget.
    resolver.lifetime = timeout
    return resolver


def http_transport() -> httpx.AsyncBaseTransport | None:
    """The socket layer, and **the only thing a test is meant to replace**.

    Separated from `http_client` below so the hardening and the transport cannot be faked
    together. A test that swapped the whole client would have to restate
    `follow_redirects=False` in its own fixture — and would then pass whether or not
    production still set it, which makes the most important assertion in this module a
    test of its own scaffolding. Replacing only this leaves every flag production's.

    `None` is httpx's default transport, which is what runs outside tests.
    """
    return None


def http_client() -> httpx.AsyncClient:
    """The client the file fetch runs on, hardened at construction.

    `follow_redirects=False` is httpx's default and is restated here anyway: it is the
    single most important line in this module, and a default is a thing someone changes
    globally without reading this file.
    """
    settings = get_settings()
    return httpx.AsyncClient(
        transport=http_transport(),
        follow_redirects=False,
        timeout=httpx.Timeout(settings.verification_http_timeout_seconds),
        # The response is read in bounded chunks below; this bounds the connection pool
        # so one tenant's checks cannot hold many sockets open at once.
        limits=httpx.Limits(max_connections=4),
    )


# ── DNS TXT (T069) ────────────────────────────────────────────────────────────


async def check_dns_txt(*, hostname: str, token: str) -> Observation:
    """Look for the token in a TXT record at `_recon-verify.<hostname>`.

    The three failure outcomes are genuinely different facts and are mapped from three
    different resolver behaviours: no such name or no TXT at it is `record_absent` — the
    user has not published yet; TXT records that do not carry the token is
    `record_mismatch` — they published something, and evidence says what; anything else
    (timeout, SERVFAIL, a broken zone) is `lookup_failed`, which is a statement about the
    check rather than about the user.
    """
    name = f"{DNS_RECORD_LABEL}.{hostname}"
    try:
        answer = await dns_resolver().resolve(name, "TXT")
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return Observation(VerificationOutcome.RECORD_ABSENT)
    except dns.exception.DNSException as exc:
        log.info("verification_dns_lookup_failed", error=type(exc).__name__)
        return Observation(VerificationOutcome.LOOKUP_FAILED, type(exc).__name__)

    # An answer is never empty — dnspython raises `NoAnswer` for that, caught above — so
    # reaching here with no match is a published record that is the wrong one.
    values = [_txt_value(rdata) for rdata in answer]
    wanted = expected_record(token)
    if any(hmac.compare_digest(value, wanted) for value in values):
        return Observation(VerificationOutcome.SUCCEEDED)
    return Observation(VerificationOutcome.RECORD_MISMATCH, "; ".join(values)[:EVIDENCE_LIMIT])


def _txt_value(rdata: Any) -> str:
    """One TXT record as a single string.

    A TXT record is a *list* of character-strings, each capped at 255 bytes, and a value
    longer than that arrives split across several with no separator — which is exactly
    what a 300-character token would do. Joining without a delimiter is what RFC 1035
    means by them being one value; joining with a space would break every long record and
    only long ones, which is the sort of bug that survives a test suite full of short
    fixtures.
    """
    return b"".join(rdata.strings).decode("utf-8", errors="replace").strip()


# ── HTTP file (T070) ──────────────────────────────────────────────────────────


async def check_http_file(*, hostname: str, token: str) -> Observation:
    """Fetch `/.well-known/recon-verify.txt` from an address we resolved ourselves.

    Read the order of operations here as the mitigation it is: **resolve, judge, then
    connect** — and connect to the *address*, carrying the name only as a `Host` header
    and a TLS server name. There is no point in the flow at which a hostname is handed to
    something that will resolve it again, which is what makes the judgement binding
    rather than advisory.

    HTTPS is tried first and plain HTTP only if the TLS attempt could not connect at all.
    A domain that serves the file over HTTPS is never downgraded, and a domain with no
    TLS at all can still prove control — the transport is not what the proof rests on,
    since an attacker who can serve this file over HTTP for a name they do not control
    can already do considerably worse to it.
    """
    try:
        addresses = await _resolve_addresses(hostname)
    except dns.exception.DNSException as exc:
        log.info("verification_http_resolve_failed", error=type(exc).__name__)
        return Observation(VerificationOutcome.LOOKUP_FAILED, type(exc).__name__)

    if not addresses:
        return Observation(VerificationOutcome.LOOKUP_FAILED, f"{hostname} resolves to no address")

    for address in addresses:
        entry = denylist.entry_for_address(address)
        if entry is not None:
            # Refused before a socket is opened, and the evidence names the rule rather
            # than the address: which reserved block a name points at is a fact about the
            # far end's network that this product has no reason to relay.
            log.warning("verification_http_refused_non_global", hostname=hostname, rule=entry.rule)
            return Observation(
                VerificationOutcome.LOOKUP_FAILED,
                f"{hostname} resolves into reserved space ({entry.rule}); refused",
            )

    # One address, not all of them: a name with ten A records would otherwise be ten
    # outbound requests per check, and the rate limit counts checks rather than sockets.
    return await _fetch(hostname=hostname, address=addresses[0], token=token)


async def _resolve_addresses(hostname: str) -> list[IPAddress]:
    """Every A and AAAA for the name — **all** of them, because all of them are judged.

    Checking only the address that will be connected to would leave a DNS-rebinding
    window: a name answering with one routable address and one loopback address is
    hostile, and which one comes back first is the attacker's to choose.

    `NXDOMAIN`/`NoAnswer` on one family is normal — an IPv4-only host has no AAAA — so
    those are absences rather than failures, and only an empty union is a failure.
    """
    resolver = dns_resolver()
    found: list[IPAddress] = []
    for rdtype in ("A", "AAAA"):
        try:
            answer = await resolver.resolve(hostname, rdtype)
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            continue
        found.extend(parse_address(str(rdata)) for rdata in answer)
    return found


async def _fetch(*, hostname: str, address: IPAddress, token: str) -> Observation:
    """GET the file from `address`, presenting `hostname`, and read at most a few KiB."""
    authority = f"[{address}]" if address.version == 6 else str(address)
    wanted = expected_record(token)

    async with http_client() as client:
        last_error: str | None = None
        for scheme in ("https", "http"):
            url = f"{scheme}://{authority}{HTTP_FILE_PATH}"
            try:
                return await _read_capped(client, url=url, hostname=hostname, wanted=wanted)
            except httpx.TransportError as exc:
                # Connect failures, TLS failures and timeouts. The HTTPS attempt failing
                # this way is the only thing that earns the plain-HTTP retry; an HTTP
                # *status* is an answer and is handled inside `_read_capped`.
                last_error = type(exc).__name__
                log.info("verification_http_transport_error", scheme=scheme, error=last_error)

    return Observation(VerificationOutcome.LOOKUP_FAILED, last_error)


async def _read_capped(
    client: httpx.AsyncClient, *, url: str, hostname: str, wanted: str
) -> Observation:
    """Stream the response, stop at the cap, and answer without quoting the body."""
    max_bytes = get_settings().verification_http_max_bytes
    headers = {"Host": hostname, "Accept": "text/plain"}
    # `sni_hostname` is what keeps certificate verification honest while the URL carries
    # an address: without it the handshake would present the IP as the server name and
    # every HTTPS fetch would fail verification, which would silently turn this method
    # into an HTTP-only one.
    async with client.stream(
        "GET", url, headers=headers, extensions={"sni_hostname": hostname}
    ) as response:
        if response.is_redirect:
            location = response.headers.get("location", "")
            log.warning("verification_http_redirect_refused", status=response.status_code)
            return Observation(
                VerificationOutcome.LOOKUP_FAILED,
                # The status and *whether* there was a Location, never the Location
                # itself: where a host wants to send us is the one piece of the response
                # that is fully attacker-chosen.
                f"redirect refused (HTTP {response.status_code}"
                f"{', Location present' if location else ''})",
            )
        if response.status_code != httpx.codes.OK:
            return Observation(VerificationOutcome.RECORD_ABSENT, f"HTTP {response.status_code}")

        body = bytearray()
        truncated = False
        async for chunk in response.aiter_bytes():
            body.extend(chunk)
            if len(body) > max_bytes:
                truncated = True
                break

    served = bytes(body[:max_bytes]).decode("utf-8", errors="replace").strip()
    if hmac.compare_digest(served, wanted):
        return Observation(VerificationOutcome.SUCCEEDED)
    if not served:
        return Observation(VerificationOutcome.RECORD_ABSENT, "empty response body")
    return Observation(
        VerificationOutcome.RECORD_MISMATCH,
        # Shape, never content (research R6). "You served something else" is all the user
        # needs; anything more makes this endpoint a way to read a page and get the bytes
        # back out.
        f"served {len(body)} bytes{' (capped)' if truncated else ''}; content did not match",
    )


#: Method to checker. A mapping rather than an `if`, so adding the PTR method research R7
#: costs almost nothing is a row here plus a rendering rule, and so the service layer has
#: no branch on method at all.
CHECKERS = {
    VerificationMethod.DNS_TXT: check_dns_txt,
    VerificationMethod.HTTP_FILE: check_http_file,
}
