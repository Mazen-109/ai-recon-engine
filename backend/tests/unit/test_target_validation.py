"""T006-T009 — the validation core, written before it exists.

Four task groups in one file because they are one boundary: everything a user can type
into the target field, and the named reason it is refused. FR-007 requires the reason to
name the category rather than say "invalid", so every refusal here asserts a `rule`, not
merely that something was raised.

**Three cases in this file are the reason the file exists.** Each defeats an
implementation that looks obviously correct:

* `100.64.0.1` — carrier-grade NAT. `is_private` is **False**, so a private-only check
  accepts it (research R2, measured).
* `224.0.0.1` — multicast. `is_global` is **True**, so a global-only check accepts it
  (research R2, measured).
* `203.0.112.0/23` — reports `is_global=True` and `is_private=False` while containing the
  whole of TEST-NET-3. Network flags describe the network's own address, not its
  contents, so only `overlaps()` catches it (research R3, measured).

T013 is the companion to this file: it weakens each rule in turn and confirms a *named*
test here fails for each. A rule that cannot be shown to fail is a comment.
"""

from __future__ import annotations

import ipaddress

import pytest

from src.services.targets import denylist
from src.services.targets.validation import (
    TargetPolicy,
    TargetRefusedError,
    ancestor_domains,
    classify_address,
    normalize_domain,
    sanitize_value,
    validate_range,
    validate_target,
)

POLICY = TargetPolicy(ipv4_range_max_addresses=1024, ipv6_min_prefix_length=32)


def _rule_for(callable_, *args, **kwargs) -> str:  # type: ignore[no-untyped-def]
    with pytest.raises(TargetRefusedError) as excinfo:
        callable_(*args, **kwargs)
    return excinfo.value.rule


# ── T006 — domain normalization ───────────────────────────────────────────────


class TestDomainNormalization:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("EXAMPLE.COM", "example.com"),
            ("Example.Com", "example.com"),
            ("example.com.", "example.com"),
            ("  example.com  ", "example.com"),
            ("EXAMPLE.COM.", "example.com"),
            ("sub.EXAMPLE.com", "sub.example.com"),
        ],
    )
    def test_case_dot_and_whitespace_collapse_to_one_form(self, raw: str, expected: str) -> None:
        assert normalize_domain(raw) == expected

    def test_an_idn_normalizes_to_its_a_label(self) -> None:
        # Ruling D6: a registrable domain, because `.example` is on FR-003's own
        # reserved-use refusal list and the previous example could never have passed.
        assert normalize_domain("münchen-fixture.com") == "xn--mnchen-fixture-gsb.com"

    def test_the_a_label_form_normalizes_to_itself(self) -> None:
        assert normalize_domain("xn--mnchen-fixture-gsb.com") == "xn--mnchen-fixture-gsb.com"

    def test_both_idn_forms_reduce_to_one_stored_value(self) -> None:
        # This is FR-006's duplicate check in one line: the two spellings collide only
        # because both reduce to the same string, which is what makes the partial unique
        # index able to see them as one target.
        assert normalize_domain("MÜNCHEN-fixture.com.") == normalize_domain(
            "xn--mnchen-fixture-gsb.com"
        )

    def test_uts46_is_used_rather_than_the_stdlib_idna2003_codec(self) -> None:
        # The stdlib codec maps `ß` to `ss`, so `straße.com` and `strasse.com` become one
        # name and the round-trip is lost. UTS-46 keeps them distinct (research R1).
        assert "strasse.com".encode("idna") == b"strasse.com"
        assert normalize_domain("straße.com") == "xn--strae-oqa.com"
        assert normalize_domain("straße.com") != normalize_domain("strasse.com")


class TestDomainRefusals:
    @pytest.mark.parametrize("value", ["localhost", "com", "example", "xn--mnchen-3ya"])
    def test_a_single_label_is_refused(self, value: str) -> None:
        # `localhost` lands here and not on the reserved-use rule, which is what
        # quickstart Scenario 2 expects: the shortest true statement about it is that it
        # has no registrable suffix at all.
        assert _rule_for(normalize_domain, value) == "domain_single_label"

    @pytest.mark.parametrize("value", ["co.uk", "com.au", "github.io"])
    def test_a_public_suffix_is_not_a_target(self, value: str) -> None:
        # Nobody controls `co.uk`, so nobody can be authorized to test it. `github.io`
        # comes from the list's private section and is refused for the same reason.
        assert _rule_for(normalize_domain, value) == "domain_public_suffix"

    @pytest.mark.parametrize(
        "value",
        [
            "test.local",
            "printer.internal",
            "host.test",
            "münchen.example",
            "xn--mnchen-3ya.example",
            "nothing.invalid",
            "deep.sub.local",
        ],
    )
    def test_a_reserved_use_name_is_refused(self, value: str) -> None:
        # `münchen.example` is here on purpose (ruling D6). Four artifacts used it as the
        # IDN round-trip example while FR-003 requires refusing it; this is the assertion
        # that keeps the two facts from being confused again.
        assert _rule_for(normalize_domain, value) == "domain_reserved_use"

    def test_the_reserved_use_check_precedes_the_public_suffix_check(self) -> None:
        # Both would fire for a bare `local`-style name, and the reserved-use reason is
        # the more specific and more useful one to show a user.
        assert _rule_for(normalize_domain, "anything.example") == "domain_reserved_use"

    @pytest.mark.parametrize(
        "value",
        [
            "",
            "   ",
            "..",
            "exam ple.com",
            "-example.com",
            "example-.com",
            "a..b.com",
            # U+2010 HYPHEN, written as an escape because it is visually identical to the
            # ASCII hyphen beside it. UTS-46 disallows the codepoint, which is the point:
            # a name that *looks* like `-.com` and is not.
            "‐.com",  # noqa: RUF001 - the ambiguity IS the case under test
        ],
    )
    def test_a_malformed_name_is_refused(self, value: str) -> None:
        assert _rule_for(normalize_domain, value) == "domain_malformed"

    def test_a_label_over_sixty_three_octets_is_malformed(self) -> None:
        assert _rule_for(normalize_domain, f"{'a' * 64}.com") == "domain_malformed"

    def test_a_name_over_two_hundred_fifty_three_octets_is_malformed(self) -> None:
        oversized = ".".join(["a" * 50] * 5) + ".com"
        assert len(oversized) > 253
        assert _rule_for(normalize_domain, oversized) == "domain_malformed"


# ── T007 — address classification ─────────────────────────────────────────────


class TestAddressClassification:
    @pytest.mark.parametrize(
        "value", ["1.0.0.1", "1.1.1.1", "8.8.8.8", "2606:4700:4700::1111", "2001:4860:4860::8888"]
    )
    def test_a_globally_routable_address_is_accepted(self, value: str) -> None:
        assert classify_address(value) == ipaddress.ip_address(value)

    @pytest.mark.parametrize(
        ("value", "rule"),
        [
            ("192.168.1.1", "address_private"),
            ("10.0.0.5", "address_private"),
            ("172.16.0.1", "address_private"),
            ("fd00::1", "address_private"),
            ("127.0.0.1", "address_loopback"),
            ("::1", "address_loopback"),
            ("169.254.1.1", "address_link_local"),
            ("fe80::1", "address_link_local"),
            ("100.64.0.1", "address_cgnat"),
            ("224.0.0.1", "address_multicast"),
            ("239.255.255.250", "address_multicast"),
            ("ff02::1", "address_multicast"),
            ("192.0.2.9", "address_documentation"),
            ("198.51.100.9", "address_documentation"),
            ("203.0.113.9", "address_documentation"),
            ("2001:db8::1", "address_documentation"),
            ("0.0.0.0", "address_reserved"),  # noqa: S104 - a refusal fixture, not a bind
            ("255.255.255.255", "address_reserved"),
            ("240.0.0.1", "address_reserved"),
            ("198.18.0.1", "address_reserved"),
            ("::", "address_reserved"),
        ],
    )
    def test_each_refused_category_is_named_rather_than_generic(
        self, value: str, rule: str
    ) -> None:
        assert _rule_for(classify_address, value) == rule

    def test_cgnat_is_not_private_and_would_pass_a_private_only_check(self) -> None:
        # The measurement, asserted rather than quoted. If `is_private` alone were the
        # gate, 100.64.0.1 — an address inside a carrier's NAT pool, belonging to that
        # carrier's other subscribers — would be accepted as a scan target.
        assert ipaddress.ip_address("100.64.0.1").is_private is False
        assert _rule_for(classify_address, "100.64.0.1") == "address_cgnat"

    def test_multicast_is_global_and_would_pass_a_global_only_check(self) -> None:
        # The other half of R2: `is_global` is True for multicast, so a global-only gate
        # accepts a group address, and traffic to one reaches every member of the group.
        assert ipaddress.ip_address("224.0.0.1").is_global is True
        assert _rule_for(classify_address, "224.0.0.1") == "address_multicast"

    @pytest.mark.parametrize("value", ["1.2.3", "999.1.1.1", "not-an-address", "1.1.1.1.1", ""])
    def test_a_malformed_address_is_refused(self, value: str) -> None:
        assert _rule_for(classify_address, value) == "address_malformed"

    @pytest.mark.parametrize("value", ["2002::1", "2001:2::1", "2001:10::1"])
    def test_the_stdlib_backstop_catches_what_the_table_omits(self, value: str) -> None:
        # 6to4, benchmarking and ORCHID space: reserved, non-global, and deliberately
        # *not* in the table. The table is the primary answer and the flags are the floor
        # under it, so an entry nobody has added yet is still refused — just less
        # precisely. Asserting this is what makes "the flags can add a refusal, never
        # remove one" a property rather than a claim in a docstring.
        assert ipaddress.ip_address(value).is_global is False
        assert not any(
            ipaddress.ip_address(value) in entry.network
            for entry in denylist.ENTRIES
            if entry.network.version == 6
        )
        assert _rule_for(classify_address, value) == "address_reserved"


# ── T008 — range validation ───────────────────────────────────────────────────


class TestRangeValidation:
    @pytest.mark.parametrize("value", ["1.1.1.0/24", "8.8.8.0/26", "2606:4700::/48", "2a00::/32"])
    def test_a_routable_range_inside_the_cap_is_accepted(self, value: str) -> None:
        assert validate_range(value, policy=POLICY) == ipaddress.ip_network(value)

    def test_a_range_straddling_reserved_space_is_refused(self) -> None:
        # **The case this whole module is shaped around.** 203.0.112.0/23 contains the
        # entirety of TEST-NET-3 and still reports clean flags, because the flags
        # describe the network's own address rather than what it holds.
        network = ipaddress.ip_network("203.0.112.0/23")
        assert network.is_global is True
        assert network.is_private is False
        assert _rule_for(validate_range, "203.0.112.0/23", policy=POLICY) == (
            "range_overlaps_reserved"
        )

    def test_a_range_wholly_inside_reserved_space_names_that_category(self) -> None:
        # Contained is a stronger statement than overlapping, and the more specific
        # reason is the more useful one: quickstart Scenario 4 expects the documentation
        # category here, not the generic overlap rule.
        assert _rule_for(validate_range, "203.0.113.0/24", policy=POLICY) == (
            "address_documentation"
        )

    @pytest.mark.parametrize(
        ("value", "rule"),
        [
            ("192.0.2.0/24", "address_documentation"),
            ("198.51.100.0/24", "address_documentation"),
            ("2001:db8::/32", "address_documentation"),
            ("192.168.0.0/16", "address_private"),
            ("127.0.0.0/8", "address_loopback"),
            ("100.64.0.0/10", "address_cgnat"),
            ("224.0.0.0/4", "address_multicast"),
        ],
    )
    def test_the_documentation_ranges_are_refusals_not_fixtures(
        self, value: str, rule: str
    ) -> None:
        # Research R9: every RFC 5737 / RFC 3849 range is non-global, so the obvious
        # fixture for "a valid CIDR" is one FR-005 requires refusing.
        assert _rule_for(validate_range, value, policy=POLICY) == rule

    def test_an_ipv4_range_above_the_cap_is_refused_and_says_by_how_much(self) -> None:
        with pytest.raises(TargetRefusedError) as excinfo:
            validate_range("1.0.0.0/16", policy=POLICY)
        refusal = excinfo.value
        assert refusal.rule == "range_too_large"
        # T116 requires the cap *and* the submitted size to be nameable, so the message
        # can say why rather than only that.
        assert refusal.detail["maximum"] == 1024
        assert refusal.detail["submitted"] == 65536

    def test_the_ipv4_cap_boundary_is_inclusive(self) -> None:
        assert validate_range("1.0.0.0/22", policy=POLICY).num_addresses == 1024
        assert _rule_for(validate_range, "1.0.0.0/21", policy=POLICY) == "range_too_large"

    def test_ipv6_is_capped_by_prefix_and_never_by_address_count(self) -> None:
        # Research R8, measured: a /48 holds 1.2e24 addresses and is a routine
        # allocation. Under an address-count cap it would be refused, and so would every
        # other real netblock — the rule would not restrict IPv6, it would exclude it.
        accepted = validate_range("2606:4700::/48", policy=POLICY)
        assert accepted.num_addresses > POLICY.ipv4_range_max_addresses
        assert _rule_for(validate_range, "2606::/31", policy=POLICY) == "range_too_large"

    def test_the_ipv6_prefix_boundary_is_inclusive(self) -> None:
        assert validate_range("2606:4700::/32", policy=POLICY).prefixlen == 32

    def test_an_ipv6_range_is_a_membership_test_and_is_never_enumerated(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """T118 — research R8's second half, asserted as behaviour rather than as a number.

        The first half (accepted by prefix length) is the two tests above. This is the
        half that a passing suite would otherwise never state: *nothing walks the range*.

        A timing assertion would say it badly. `/32` holds 7.9e28 addresses, so a test
        that merely finished would be asserting the clock rather than the rule, and it
        would report a hang as a timeout in whichever test happened to run next. The trap
        below raises instead, so the failure names the thing that broke.

        It also guards a plausible future edit. The IPv4 branch of `_check_size` reads
        `num_addresses`, and the obvious way to unify the two branches is to compare
        counts everywhere — which is a property, not an enumeration, and would still pass
        this. What would not pass is anything reaching for `.hosts()` or a comprehension
        over the network to size, sample or display it.
        """

        class NeverEnumerated(ipaddress.IPv6Network):
            def __iter__(self):  # type: ignore[no-untyped-def]
                msg = "an IPv6 range was enumerated"
                raise AssertionError(msg)

            def hosts(self):  # type: ignore[no-untyped-def]
                msg = "an IPv6 range was enumerated"
                raise AssertionError(msg)

        def _trapped(value: str, *, strict: bool = True):  # type: ignore[no-untyped-def]
            parsed = ipaddress.ip_network(value, strict=strict)
            if isinstance(parsed, ipaddress.IPv6Network):
                return NeverEnumerated(value, strict=strict)
            return parsed

        monkeypatch.setattr("src.services.targets.validation.ip_network", _trapped)

        accepted = validate_range("2606:4700::/32", policy=POLICY)

        assert accepted.prefixlen == 32
        # The trap is armed — without this the test passes just as well when the
        # monkeypatch silently fails to apply, which is the usual way a guard like this
        # rots into decoration.
        with pytest.raises(AssertionError, match="enumerated"):
            next(iter(accepted))

    @pytest.mark.parametrize("value", ["1.1.1.0/33", "notacidr", "1.1.1.1/", "2606::/129", ""])
    def test_a_malformed_range_is_refused(self, value: str) -> None:
        assert _rule_for(validate_range, value, policy=POLICY) == "range_malformed"

    def test_the_backstop_also_covers_a_range_the_table_omits(self) -> None:
        # Same floor, applied to containment: 6to4 space is not in the table and is still
        # refused, because a range wholly inside non-global space needs no table entry to
        # be wrong. The limit — which the module docstring states — is that a range only
        # *straddling* an omitted block cannot be seen this way.
        assert ipaddress.ip_network("2002::/16").is_global is False
        assert _rule_for(validate_range, "2002::/16", policy=POLICY) == "address_reserved"

    def test_host_bits_set_are_not_a_silent_reinterpretation(self) -> None:
        # 1.1.1.5/24 is not a network, and quietly rounding it to 1.1.1.0/24 stores
        # something the user did not type.
        assert _rule_for(validate_range, "1.1.1.5/24", policy=POLICY) == "range_malformed"


# ── T009 — input sanitising ───────────────────────────────────────────────────


class TestInputSanitising:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("https://example.com", "example.com"),
            ("http://example.com", "example.com"),
            ("HTTPS://EXAMPLE.COM", "EXAMPLE.COM"),
            ("https://example.com/", "example.com"),
            ("example.com:8443", "example.com"),
            ("https://example.com:8443", "example.com"),
            ("  https://example.com:8443/  ", "example.com"),
            ("[2606:4700::1111]:443", "2606:4700::1111"),
            ("2606:4700::1111", "2606:4700::1111"),
            ("1.1.1.1:8080", "1.1.1.1"),
        ],
    )
    def test_a_scheme_or_port_is_stripped_to_the_host(self, raw: str, expected: str) -> None:
        # Scheme and port are stripped rather than refused because neither changes which
        # host was named — a pasted browser URL is a normal way to arrive here.
        assert sanitize_value(raw) == expected

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("", ""),
            ("   ", ""),
            # Protocol-relative, which is what copying a link out of page source gives.
            ("//example.com", "example.com"),
            # Both of these are malformed bracket syntax and are deliberately handed on
            # unchanged rather than guessed at: the kind-specific rule that follows can
            # say "that is not a valid IP address", which is true, where a sanitiser
            # guess would either invent a host or blame the wrong rule.
            ("[2606:4700::1111", "[2606:4700::1111"),
            ("[2606:4700::1111]x", "[2606:4700::1111]x"),
        ],
    )
    def test_the_odd_shapes_are_handled_rather_than_assumed_away(
        self, raw: str, expected: str
    ) -> None:
        assert sanitize_value(raw) == expected

    def test_a_malformed_bracketed_address_still_ends_in_a_named_refusal(self) -> None:
        assert _rule_for(validate_target, "address", "[2606:4700::1111") == "address_malformed"

    def test_a_bare_ipv6_address_is_not_mistaken_for_a_host_and_port(self) -> None:
        # The reason bracket handling exists: splitting on the last colon would turn this
        # into `2606:4700:` and the refusal would name the wrong rule entirely.
        assert sanitize_value("2606:4700::1111") == "2606:4700::1111"

    @pytest.mark.parametrize(
        "raw",
        [
            "https://example.com:8443/admin?x=1",
            "https://example.com/admin",
            "example.com/admin",
            "https://user:pass@example.com",
            "user@example.com",
            "https://example.com?x=1",
            "https://example.com#frag",
        ],
    )
    def test_credentials_a_path_or_a_query_are_refused_not_discarded(self, raw: str) -> None:
        # Refused rather than stripped, because each one carries intent that silently
        # dropping would misrepresent: `/admin` reads as a scope the user chose, and
        # `user:pass@` is a credential this system must never accept and store.
        assert _rule_for(sanitize_value, raw) == "value_carries_scheme_or_path"

    def test_the_deceptive_input_from_the_spec_never_reaches_the_store_raw(self) -> None:
        # FR-008's edge case, end to end: the value is either a host or an error, and
        # `https://example.com:8443/admin?x=1` is never written down as typed.
        assert _rule_for(validate_target, "domain", "https://example.com:8443/admin?x=1") == (
            "value_carries_scheme_or_path"
        )


# ── The one entry point the service layer calls ───────────────────────────────


class TestValidateTarget:
    def test_a_domain_carries_its_raw_input_alongside_the_normalized_form(self) -> None:
        # Research R1: the raw value is kept so a confusable name can be displayed as
        # typed. Storing only the A-label would make the homograph edge case unanswerable.
        result = validate_target("domain", "  MÜNCHEN-fixture.com.  ")
        assert result.kind == "domain"
        assert result.raw_value == "MÜNCHEN-fixture.com."
        assert result.normalized_value == "xn--mnchen-fixture-gsb.com"
        assert result.address is None
        assert result.network is None

    def test_an_address_populates_exactly_one_column(self) -> None:
        result = validate_target("address", "1.0.0.1")
        assert result.address == ipaddress.ip_address("1.0.0.1")
        assert result.normalized_value is None
        assert result.network is None

    def test_a_range_populates_exactly_one_column(self) -> None:
        result = validate_target("range", "1.1.1.0/24")
        assert result.network == ipaddress.ip_network("1.1.1.0/24")
        assert result.normalized_value is None
        assert result.address is None

    def test_the_kind_the_user_chose_is_the_kind_that_is_validated(self) -> None:
        # An address submitted as a domain must not quietly become an address target:
        # the kind decides the column, the constraint, and the uniqueness scope. Digits
        # are legal DNS labels, so `1.1.1.1` satisfies every IDNA rule and needs an
        # explicit refusal — `domain_malformed`, which can say what to do instead,
        # rather than `domain_single_label`, which would be true of neither.
        assert _rule_for(validate_target, "domain", "1.1.1.1") == "domain_malformed"
        assert _rule_for(validate_target, "address", "example.com") == "address_malformed"
        assert _rule_for(validate_target, "range", "example.com") == "range_malformed"

    def test_sanitising_runs_before_every_kind(self) -> None:
        assert validate_target("address", "http://1.0.0.1:8080").address == ipaddress.ip_address(
            "1.0.0.1"
        )

    def test_a_cidr_prefix_is_the_value_of_a_range_and_a_path_on_anything_else(self) -> None:
        # The slash means two different things depending on the kind, so the kind decides
        # rather than the text. Guessing from the text would make `example.com/24` a
        # plausible range and hide a typed path behind a successful create.
        assert validate_target("range", "1.1.1.0/24").network == ipaddress.ip_network("1.1.1.0/24")
        assert _rule_for(validate_target, "domain", "example.com/24") == (
            "value_carries_scheme_or_path"
        )


# ── T030 — the ancestor set (D1) ──────────────────────────────────────────────


class TestAncestorDomains:
    def test_the_set_is_the_candidate_and_every_parent_above_it(self) -> None:
        assert ancestor_domains("a.b.example.com") == (
            "a.b.example.com",
            "b.example.com",
            "example.com",
        )

    def test_the_public_suffix_is_never_in_the_set(self) -> None:
        # The safety property, stated as its own test rather than left implicit in the
        # tuple above: if `com` were in the set, a target `example.com` would be matched
        # by any candidate that merely shares the TLD, and one verified domain would
        # authorize every host on the internet under it.
        assert "com" not in ancestor_domains("a.b.example.com")
        assert "uk" not in ancestor_domains("a.example.co.uk")
        assert "co.uk" not in ancestor_domains("a.example.co.uk")

    def test_a_multi_label_public_suffix_stops_the_walk_whole(self) -> None:
        assert ancestor_domains("a.example.co.uk") == ("a.example.co.uk", "example.co.uk")

    def test_the_boundary_is_the_suffix_list_and_not_the_last_two_labels(self) -> None:
        # `github.io` is a public suffix, so two unrelated tenants of the same host must
        # not inherit from each other. A "strip to the last two labels" implementation
        # passes every test above and fails this one, which is the reason it is here.
        assert ancestor_domains("user.github.io") == ("user.github.io",)

    def test_a_registrable_domain_is_its_own_only_ancestor(self) -> None:
        assert ancestor_domains("example.com") == ("example.com",)

    @pytest.mark.parametrize("value", ["com", "co.uk", "github.io", "localhost", ""])
    def test_a_name_nobody_controls_has_no_ancestry(self, value: str) -> None:
        # Empty means no inheritance is possible, which is the fail-closed answer: a
        # public suffix has no owner, so nothing can be authorized by inheriting from it.
        assert ancestor_domains(value) == ()

    def test_a_trailing_dot_does_not_produce_a_set_that_matches_nothing(self) -> None:
        # The precondition is a normalized name, but a fully-qualified form is the one
        # shape a caller can plausibly arrive with, and it would otherwise yield
        # `("a.example.com.", "example.com.")` — every element unmatchable against a
        # stored value, which reads as "no target covers this" rather than as an input bug.
        assert ancestor_domains("a.example.com.") == ancestor_domains("a.example.com")

    def test_the_caller_normalizes_and_that_is_what_makes_an_idn_match(self) -> None:
        # Documented as a test because it is the one way to use this function wrongly:
        # the set is compared against stored A-labels, so a u-label yields a set that
        # matches nothing rather than an error.
        assert ancestor_domains(normalize_domain("sub.MÜNCHEN-fixture.com")) == (
            "sub.xn--mnchen-fixture-gsb.com",
            "xn--mnchen-fixture-gsb.com",
        )

    def test_the_set_is_bounded_by_the_name_it_came_from(self) -> None:
        # Research R4's claim that the `IN` lookup stays tiny: one entry per label, and
        # a hostname cannot have more than 127 of those.
        deep = ".".join(f"l{index}" for index in range(20)) + ".example.com"
        assert len(ancestor_domains(deep)) == 21


# ── The denylist table itself ─────────────────────────────────────────────────


class TestDenylistTable:
    def test_no_entry_shadows_a_later_one(self) -> None:
        # First match wins, so a block listed before a block it contains would make the
        # second unreachable and its category unreportable — `255.255.255.255` would be
        # refused as "reserved for future use" instead of as broadcast, and nobody would
        # see a failure. Asserted rather than commented, because the table is edited by
        # hand and this property is invisible when reading it top to bottom.
        for index, earlier in enumerate(denylist.ENTRIES):
            for later in denylist.ENTRIES[index + 1 :]:
                if earlier.network.version != later.network.version:
                    continue
                assert not later.network.subnet_of(earlier.network), (
                    f"{later.network} ({later.rule}) is unreachable: "
                    f"{earlier.network} ({earlier.rule}) is listed before it and contains it"
                )

    def test_every_rule_in_the_table_is_a_documented_validation_rule(self) -> None:
        # The categories are not free text — each one is a value in the ValidationProblem
        # enum in contracts/openapi.yaml, and a typo here would reach the UI as a rule it
        # has no message for.
        documented = {
            "address_private",
            "address_loopback",
            "address_link_local",
            "address_multicast",
            "address_cgnat",
            "address_documentation",
            "address_reserved",
        }
        assert {entry.rule for entry in denylist.ENTRIES} <= documented
