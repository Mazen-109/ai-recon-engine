"""T011, T011a, T012 — everything a user can type, and the named reason it is refused.

One boundary, three rules, in the order they run: sanitise (T011a), then normalize or
classify by kind (T011, T012). The order is not cosmetic — a value carrying a scheme has
to lose it before anything can decide whether it is a domain, and a domain has to reach
its A-label before duplicate detection can mean anything (research R1).

Every refusal raises :class:`TargetRefusedError` carrying a ``rule`` from the
``ValidationProblem`` enum in `contracts/openapi.yaml`. FR-007 requires the user to be
told which category refused them, so a bare ``ValueError`` would lose the only part of
the answer that is useful.

**Pure.** No session, no request, no settings lookup unless asked for one: the policy
arrives as a :class:`TargetPolicy` argument. Spec 004 needs to re-check a candidate at
dispatch time, and this module and `denylist.py` are what it will import.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address, ip_network
from pathlib import Path
from typing import Any, Literal

import idna
from publicsuffixlist import PublicSuffixList

from src.services.targets import denylist

TargetKind = Literal["domain", "address", "range"]

_PSL_PATH = Path(__file__).parent / "data" / "public_suffix_list.dat"

#: FR-003's reserved-use names. `localhost` is not listed here because a bare `localhost`
#: has no registrable suffix and is refused one rule earlier as a single label, which is
#: the reason quickstart Scenario 2 expects — but `something.localhost` is special-use by
#: RFC 6761 and belongs to the same intent, so the suffix is included.
_RESERVED_USE_SUFFIXES = frozenset({"local", "internal", "test", "example", "invalid", "localhost"})

#: A trailing `:port` is only unambiguous when the host is not a bare IPv6 address. Bare
#: IPv6 is full of colons, so it is recognised first and never split.
_MAX_PORT = 65535


class TargetRefusedError(Exception):
    """A value the system will not store, and the category that refused it."""

    def __init__(self, rule: str, message: str, detail: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.rule = rule
        self.message = message
        self.detail: dict[str, Any] = detail or {}


@dataclass(frozen=True, slots=True)
class TargetPolicy:
    """The two limits an operator can move without a deploy."""

    ipv4_range_max_addresses: int
    ipv6_min_prefix_length: int

    @classmethod
    def from_settings(cls) -> TargetPolicy:
        from src.core.config import get_settings

        settings = get_settings()
        return cls(
            ipv4_range_max_addresses=settings.target_ipv4_range_max_addresses,
            ipv6_min_prefix_length=settings.target_ipv6_min_prefix_length,
        )


@dataclass(frozen=True, slots=True)
class NormalizedTarget:
    """A validated value, shaped like the row it becomes.

    Exactly one of ``normalized_value``, ``address`` and ``network`` is set, which is the
    application-side half of `ck_targets_kind_value_consistent`. ``raw_value`` is kept
    because research R1 requires a confusable name to be displayable as typed.
    """

    kind: TargetKind
    raw_value: str
    normalized_value: str | None = None
    address: IPv4Address | IPv6Address | None = None
    network: IPv4Network | IPv6Network | None = None


@lru_cache(maxsize=1)
def _public_suffix_list() -> PublicSuffixList:
    """The pinned snapshot, read from disk once.

    Never fetched at runtime, and deliberately not the copy bundled inside the library —
    that one moves on a dependency upgrade, which would shift a validation boundary as a
    side effect of an unrelated version bump. See `data/README.md`.
    """
    with _PSL_PATH.open("rb") as handle:
        return PublicSuffixList(handle)


# ── T011a — sanitising ────────────────────────────────────────────────────────


def sanitize_value(raw: str, *, allow_cidr_prefix: bool = False) -> str:
    """Reduce a submitted value to a bare host, or refuse it (FR-008).

    **Scheme and port are stripped; credentials, a path, a query and a fragment are
    refused.** The split is deliberate. A scheme and a port do not change *which host*
    was named, and pasting a URL out of a browser is a normal way to arrive here. The
    others carry intent that silently discarding would misrepresent: `/admin` reads as a
    scope the user chose, `?x=1` as a parameter they meant, and `user:pass@` is a
    credential this system must not accept, let alone store.

    Either way the spec's requirement holds — such a value "is never stored raw and never
    passed onward unparsed".

    ``allow_cidr_prefix`` exists because a range's `/24` is the value, not a path. It is
    the caller's chosen *kind* that decides which one a slash is, rather than a guess
    from the text: `example.com/24` submitted as a domain is a path and should say so.
    """
    value = raw.strip()
    if not value:
        return value

    scheme_marker = "://"
    if scheme_marker in value:
        _, _, value = value.partition(scheme_marker)
    elif value.startswith("//"):
        value = value[2:]

    for character, what in (("@", "credentials"), ("?", "a query string"), ("#", "a fragment")):
        if character in value:
            raise TargetRefusedError(
                "value_carries_scheme_or_path",
                f"Enter the host on its own — the value carries {what}.",
            )

    host, slash, remainder = value.partition("/")
    if slash and remainder:
        if not allow_cidr_prefix:
            raise TargetRefusedError(
                "value_carries_scheme_or_path",
                "Enter the host on its own — the value carries a path.",
            )
        return f"{_strip_port(host)}/{remainder}"

    return _strip_port(host)


def _strip_port(host: str) -> str:
    if host.startswith("["):
        closing = host.find("]")
        if closing == -1:
            return host  # Malformed; let the kind-specific rule name it.
        inside = host[1:closing]
        trailer = host[closing + 1 :]
        if trailer and not _is_port(trailer):
            return host
        return inside

    # More than one colon means a bare IPv6 address, not host:port. Splitting here is
    # what would turn `2606:4700::1111` into `2606:4700:` and refuse it under a rule that
    # has nothing to do with what the user typed.
    if host.count(":") != 1:
        return host

    head, _, tail = host.rpartition(":")
    return head if _is_port(f":{tail}") else host


def _is_port(trailer: str) -> bool:
    if not trailer.startswith(":"):
        return False
    digits = trailer[1:]
    return digits.isdigit() and 0 < int(digits) <= _MAX_PORT


# ── T011 — domain normalization ───────────────────────────────────────────────


def normalize_domain(value: str) -> str:
    """Return the stored form of a domain: A-label, lowercase, no trailing dot (FR-003).

    Normalization is UTS-46 via the `idna` package, **not** ``str.encode("idna")``. The
    stdlib codec is IDNA2003: it maps `ß` to `ss` and strips zero-width joiners that are
    significant in several scripts, so two distinct names collapse into one and some
    names fail to round-trip. Storing the A-label is what makes FR-006's duplicate check
    meaningful across spellings (research R1).
    """
    candidate = value.strip()
    if candidate.endswith("."):
        candidate = candidate[:-1]
    if not candidate:
        raise TargetRefusedError("domain_malformed", "Enter a domain name.")

    # An all-numeric dotted quad passes every IDNA rule — digits are perfectly legal
    # labels — so without this, `1.1.1.1` submitted as a domain is stored as one, and the
    # same value ends up in two different columns depending on which kind was chosen.
    try:
        ip_address(candidate)
    except ValueError:
        pass
    else:
        raise TargetRefusedError(
            "domain_malformed",
            f"`{candidate}` is an IP address — add it as an address target instead.",
        )

    try:
        normalized = idna.encode(candidate, uts46=True).decode("ascii")
    except (idna.IDNAError, UnicodeError) as exc:
        raise TargetRefusedError(
            "domain_malformed", f"That is not a valid domain name: {exc}"
        ) from exc

    labels = normalized.split(".")
    if len(labels) < 2:
        raise TargetRefusedError(
            "domain_single_label",
            "Enter a full domain name — a single label like this has no registrable suffix.",
        )

    if labels[-1] in _RESERVED_USE_SUFFIXES:
        raise TargetRefusedError(
            "domain_reserved_use",
            f"`.{labels[-1]}` is reserved for special use and can never be a real target.",
        )

    if _public_suffix_list().is_public(normalized):
        raise TargetRefusedError(
            "domain_public_suffix",
            f"`{normalized}` is a public suffix — nobody controls it, so nobody can "
            "authorize testing of it.",
        )

    return normalized


# ── T030 — the ancestor set (D1) ──────────────────────────────────────────────


def ancestor_domains(normalized: str) -> tuple[str, ...]:
    """The candidate and every parent above it, stopping **before** the public suffix.

    ``a.b.example.com`` → ``("a.b.example.com", "b.example.com", "example.com")``, never
    ``"com"``. This is how a hostname that was never entered as a target is matched
    against a verified apex (ruling D1), and the stopping rule is the whole safety
    property: without it, a target `example.com` would be matched by any candidate that
    merely shares a TLD, and one verified domain would authorize the internet.

    **The boundary is the Public Suffix List, not "the last two labels".** `github.io` is
    a public suffix, so `user.github.io` yields only itself — two unrelated tenants of the
    same host cannot inherit from each other. The pinned snapshot is what decides, so the
    boundary moves only when the file is deliberately refreshed.

    Returns empty for a name that *is* a public suffix, or a single label: nobody controls
    it, so nothing can inherit from it. Empty means no ancestry match is possible, which
    is the fail-closed answer.

    **Takes an already-normalized name** — the A-label form :func:`normalize_domain`
    returns. It is not re-normalized here because the set is compared against stored
    values, and a value that has not been through normalization would not match those
    either; doing half of it here would hide that rather than fix it.
    """
    name = normalized.strip()
    if name.endswith("."):
        name = name[:-1]
    if not name:
        return ()

    # `privatesuffix` *is* the boundary — the registrable domain, one label below the
    # public suffix — so the walk below only has to decide how many labels sit above it.
    # Deriving the stopping point from the same list that refuses a public suffix at
    # creation is what keeps the two answers from drifting apart.
    registrable = _public_suffix_list().privatesuffix(name)
    if registrable is None:
        return ()

    labels = name.split(".")
    depth = len(labels) - len(registrable.split("."))
    return tuple(".".join(labels[index:]) for index in range(depth + 1))


# ── T012 — address and range classification ───────────────────────────────────


def classify_address(value: str) -> IPv4Address | IPv6Address:
    """Parse an address and refuse it by category if it is not publicly routable (FR-004)."""
    try:
        address = ip_address(value.strip())
    except ValueError as exc:
        raise TargetRefusedError("address_malformed", "That is not a valid IP address.") from exc

    entry = denylist.entry_for_address(address)
    if entry is not None:
        raise TargetRefusedError(entry.rule, f"{value} is {entry.message} and cannot be a target.")
    return address


def validate_range(value: str, *, policy: TargetPolicy) -> IPv4Network | IPv6Network:
    """Parse a CIDR range and apply FR-005's three refusals.

    **The denylist is consulted before the size cap**, so `192.168.0.0/16` is refused for
    being private rather than for being large. The size limit is a capacity control and
    the denylist is a safety control; reporting the capacity one first would tell a user
    to shrink a block they must not scan at any size.
    """
    candidate = value.strip()
    if "/" not in candidate:
        # No example block, and there is no good one to put back. `198.18.0.0/24` stood
        # here and is RFC 2544 benchmarking space, which `denylist.py` refuses two lines
        # below — so a user who copied the example was refused a second time, by a
        # different rule. Research R9 measured why every obvious candidate fails: the
        # documentation ranges exist to be used in examples and are all non-global.
        raise TargetRefusedError(
            "range_malformed",
            "Enter a range in CIDR notation — an address, a slash, and a prefix length.",
        )

    try:
        # strict=True: `1.1.1.5/24` is not a network, and quietly rounding it to
        # `1.1.1.0/24` would store a range the user never typed.
        network = ip_network(candidate, strict=True)
    except ValueError as exc:
        raise TargetRefusedError(
            "range_malformed", f"That is not a valid CIDR range: {exc}"
        ) from exc

    contained = denylist.containing_entry(network)
    if contained is not None:
        raise TargetRefusedError(
            contained.rule, f"{network} is {contained.message} and cannot be a target."
        )

    overlapping = denylist.overlapping_entry(network)
    if overlapping is not None:
        raise TargetRefusedError(
            "range_overlaps_reserved",
            f"{network} overlaps {overlapping.network} — {overlapping.message} — so part of "
            "it must never be scanned, even though the range itself looks routable.",
            {"overlaps": str(overlapping.network), "category": overlapping.rule},
        )

    _check_size(network, policy)
    return network


def _check_size(network: IPv4Network | IPv6Network, policy: TargetPolicy) -> None:
    """IPv4 is capped by address count; IPv6 by prefix length (research R8, measured).

    The cap exists to bound scan volume, and volume comes from enumeration. IPv4 `/22`
    means "sweep these 1,024 hosts" and the count is doing real work. An IPv6 `/64`
    cannot be swept by anyone, so an IPv6 range is only ever a containment question —
    and applying the count to it would admit only `/118` and narrower, which is to say
    it would exclude every allocation a registry actually makes.
    """
    if isinstance(network, IPv4Network):
        if network.num_addresses > policy.ipv4_range_max_addresses:
            raise TargetRefusedError(
                "range_too_large",
                f"{network} holds {network.num_addresses:,} addresses; the maximum is "
                f"{policy.ipv4_range_max_addresses:,}.",
                {"maximum": policy.ipv4_range_max_addresses, "submitted": network.num_addresses},
            )
        return

    if network.prefixlen < policy.ipv6_min_prefix_length:
        raise TargetRefusedError(
            "range_too_large",
            f"/{network.prefixlen} is wider than the smallest accepted IPv6 prefix, "
            f"/{policy.ipv6_min_prefix_length}.",
            {
                "minimum_prefix_length": policy.ipv6_min_prefix_length,
                "submitted_prefix_length": network.prefixlen,
            },
        )


# ── The entry point the service layer calls ───────────────────────────────────


def validate_target(
    kind: TargetKind, raw_value: str, *, policy: TargetPolicy | None = None
) -> NormalizedTarget:
    """Validate a submitted value against the kind the user chose.

    The kind is not inferred. It decides the column, the CHECK constraint and the
    uniqueness scope, so an address submitted as a domain is an error to report rather
    than a shape to guess at — guessing would let one value land in two different columns
    depending on what it happened to look like.
    """
    effective = policy or TargetPolicy.from_settings()
    sanitized = sanitize_value(raw_value, allow_cidr_prefix=kind == "range")

    if kind == "domain":
        return NormalizedTarget(
            kind=kind, raw_value=raw_value.strip(), normalized_value=normalize_domain(sanitized)
        )
    if kind == "address":
        return NormalizedTarget(
            kind=kind, raw_value=raw_value.strip(), address=classify_address(sanitized)
        )
    return NormalizedTarget(
        kind=kind, raw_value=raw_value.strip(), network=validate_range(sanitized, policy=effective)
    )


def infer_kind(value: str) -> TargetKind:
    """Read the kind off the shape, for the surfaces that cannot ask for one.

    **`POST /targets` does not use this, and that asymmetry is the point.** A target's
    kind decides its column, its CHECK constraint and its uniqueness scope, so guessing
    there would let one value land in two different columns depending on what it happened
    to look like. A grant's scope list and an exclusion are pasted out of a program page a
    line at a time, where a form demanding a kind per line is one nobody fills in
    correctly — and the shapes are unambiguous: a `/` is a prefix, and an address parses
    as an address.

    Whatever this returns still goes through :func:`validate_target`. Inferring the kind
    never softens a rule; it only decides which set applies.
    """
    if "/" in value:
        return "range"
    try:
        ip_address(value)
    except ValueError:
        return "domain"
    return "address"


def unfold_network(stored: str) -> str:
    """A stored `cidr` rendered back as the user entered it.

    Scope entries and exclusions both fold an address into a single-host network, so that
    containment is one operator against one index (`data-model.md`). The consequence is
    cosmetic and it reaches the screen: a program that declared a hundred hosts would read
    back as a hundred `/32` ranges, which is not what anybody typed and is not how the
    same value appears on a target.

    One function rather than one per table, because it is one rule — the two callers hold
    different row types and encode the same fact about the column.
    """
    network = ip_network(stored)
    if network.prefixlen == network.max_prefixlen:
        return str(network.network_address)
    return str(network)
