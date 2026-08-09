"""T010 — the reserved-range denylist.

**Pure by design.** No database, no network, no settings, no imports from this package's
service layer. Constitution Principle II applies the denylist *regardless of basis*, which
means Spec 004's dispatcher has to consult it at send time — after a scan has been
authorized, when the candidate host may be something discovery found rather than anything
a tenant typed. A module that needed a session could not be called from there.

**The verdict carries a category, not a boolean.** FR-007 requires the refusal to name the
rule, so the caller can say "carrier-grade NAT" rather than "invalid". Every category here
is a value in `ValidationProblem.rule` in `contracts/openapi.yaml`.

**Why an explicit table rather than the stdlib flags.** `ipaddress` answers three questions
well and one question badly. Measured, in research R2 and R3:

* `100.64.0.1` — carrier-grade NAT — reports ``is_private=False``.
* `224.0.0.1` — multicast — reports ``is_global=True``.
* `203.0.112.0/23` reports ``is_global=True`` and ``is_private=False`` while containing the
  whole of TEST-NET-3, because a network's flags describe its own address and not its
  contents.

So a single flag admits one of the first two, and any flag-based check admits the third.
The flags are still consulted, but only as a **backstop** below the table: they can add a
refusal, never remove one.

**Where the backstop cannot reach.** It answers about one address or one whole network,
so it catches anything *contained* in reserved space that the table happens to omit. It
cannot catch a range that merely *straddles* an omitted block — partial overlap is only
visible against blocks that are actually listed. That makes this table the sole authority
for FR-005, and keeping it aligned with the IANA IPv4 and IPv6 Special-Purpose Address
Registries is a real maintenance obligation rather than a formality.
"""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_network

IPAddress = IPv4Address | IPv6Address
IPNetwork = IPv4Network | IPv6Network


@dataclass(frozen=True, slots=True)
class DenylistEntry:
    """One reserved block, the rule it refuses under, and what to tell the user."""

    network: IPNetwork
    rule: str
    message: str


def _entry(cidr: str, rule: str, message: str) -> DenylistEntry:
    return DenylistEntry(network=ip_network(cidr), rule=rule, message=message)


#: **Order is load-bearing**: the first match wins, so a block must never appear before a
#: block it contains. Only one pair actually nests — ``255.255.255.255/32`` sits inside
#: ``240.0.0.0/4`` — and `test_no_entry_shadows_a_later_one` proves the property for the
#: whole table rather than trusting this comment to stay true.
ENTRIES: tuple[DenylistEntry, ...] = (
    # ── IPv4 ──────────────────────────────────────────────────────────────────
    _entry("0.0.0.0/8", "address_reserved", "this network (RFC 1122)"),
    _entry("10.0.0.0/8", "address_private", "private-use (RFC 1918)"),
    _entry("100.64.0.0/10", "address_cgnat", "carrier-grade NAT (RFC 6598)"),
    _entry("127.0.0.0/8", "address_loopback", "loopback (RFC 1122)"),
    _entry("169.254.0.0/16", "address_link_local", "link-local (RFC 3927)"),
    _entry("172.16.0.0/12", "address_private", "private-use (RFC 1918)"),
    _entry("192.0.0.0/24", "address_reserved", "IETF protocol assignments (RFC 6890)"),
    _entry("192.0.2.0/24", "address_documentation", "documentation, TEST-NET-1 (RFC 5737)"),
    _entry("192.88.99.0/24", "address_reserved", "deprecated 6to4 relay anycast (RFC 7526)"),
    _entry("192.168.0.0/16", "address_private", "private-use (RFC 1918)"),
    _entry("198.18.0.0/15", "address_reserved", "benchmarking (RFC 2544)"),
    _entry("198.51.100.0/24", "address_documentation", "documentation, TEST-NET-2 (RFC 5737)"),
    _entry("203.0.113.0/24", "address_documentation", "documentation, TEST-NET-3 (RFC 5737)"),
    _entry("224.0.0.0/4", "address_multicast", "multicast (RFC 5771)"),
    # Broadcast before the reserved-for-future block that contains it.
    _entry("255.255.255.255/32", "address_reserved", "limited broadcast (RFC 8190)"),
    _entry("240.0.0.0/4", "address_reserved", "reserved for future use (RFC 1112)"),
    # ── IPv6 ──────────────────────────────────────────────────────────────────
    _entry("::/128", "address_reserved", "unspecified address (RFC 4291)"),
    _entry("::1/128", "address_loopback", "loopback (RFC 4291)"),
    _entry("::ffff:0:0/96", "address_reserved", "IPv4-mapped (RFC 4291)"),
    _entry("64:ff9b::/96", "address_reserved", "IPv4/IPv6 translation (RFC 6052)"),
    _entry("100::/64", "address_reserved", "discard-only (RFC 6666)"),
    _entry("2001::/32", "address_reserved", "Teredo (RFC 4380)"),
    _entry("2001:20::/28", "address_reserved", "ORCHIDv2 (RFC 7343)"),
    _entry("2001:db8::/32", "address_documentation", "documentation (RFC 3849)"),
    _entry("fc00::/7", "address_private", "unique local (RFC 4193)"),
    _entry("fe80::/10", "address_link_local", "link-local (RFC 4291)"),
    _entry("ff00::/8", "address_multicast", "multicast (RFC 4291)"),
)

#: Used when the table says nothing but the stdlib still refuses to call the address
#: publicly routable. Deliberately vague, because a category nobody enumerated cannot be
#: named precisely — and a vague refusal is better than a wrong acceptance.
_BACKSTOP_RULE = "address_reserved"
_BACKSTOP_MESSAGE = "not publicly routable"


def entry_for_address(address: IPAddress) -> DenylistEntry | None:
    """The first block containing ``address``, or ``None`` if it may be scanned."""
    for entry in ENTRIES:
        if address.version == entry.network.version and address in entry.network:
            return entry

    # The backstop. `is_global and not is_multicast` is the pair R2 measured: neither
    # half is sufficient alone, and multicast is the case where a True `is_global` is
    # not an endorsement.
    if not address.is_global or address.is_multicast:
        return DenylistEntry(
            network=ip_network(f"{address}/{address.max_prefixlen}"),
            rule=_BACKSTOP_RULE,
            message=_BACKSTOP_MESSAGE,
        )
    return None


def containing_entry(network: IPNetwork) -> DenylistEntry | None:
    """The first block that wholly contains ``network``.

    Separate from :func:`overlapping_entry` because containment supports a more specific
    answer: ``203.0.113.0/24`` *is* TEST-NET-3 and should be refused as documentation
    space, while ``203.0.112.0/23`` merely reaches into it and is refused as an overlap.
    """
    for entry in ENTRIES:
        if network.version == entry.network.version and network.subnet_of(entry.network):  # type: ignore[arg-type]
            return entry
    if not network.is_global:
        return DenylistEntry(network=network, rule=_BACKSTOP_RULE, message=_BACKSTOP_MESSAGE)
    return None


def overlapping_entry(network: IPNetwork) -> DenylistEntry | None:
    """The first block ``network`` intersects at all.

    **This is FR-005**, and `overlaps()` is the whole point: a range that straddles the
    boundary of reserved space carries clean flags, so nothing short of asking about the
    contents will see it.
    """
    for entry in ENTRIES:
        if network.version == entry.network.version and network.overlaps(entry.network):
            return entry
    return None
