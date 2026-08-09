# Vendored Public Suffix List — T003

`public_suffix_list.dat` is a **pinned snapshot**, loaded from disk. There is no runtime fetch,
and adding one would be a defect.

| | |
|---|---|
| Source | <https://publicsuffix.org/list/public_suffix_list.dat> — the only supported URL |
| Upstream `VERSION` | `2026-07-25_14-20-03_UTC` |
| Upstream `COMMIT` | `e1b8015c3b2f0f4f8c18659c2480fc1a22c07b20` |
| Retrieved | 2026-08-09 |
| SHA-256 | `084a5674d77c1d14900b16da5fc8afee9765af2f00a638552a8c7aa18f44ae81` |
| Size | 332,855 bytes · 16,409 lines · 10,239 rules |
| Licence | Mozilla Public License 2.0 (the file carries its own notice) |

## Why the file is not fetched at runtime

FR-003 refuses a domain that is itself a public suffix, and research R1 makes the PSL part of
normalization. That makes it a **validation rule**, and a validation rule that arrives over the
network has three properties none of the others have: it can differ between two processes started
minutes apart, it can fail to arrive at all, and it turns an inbound request into an outbound one.
A rule that answers differently in dev, CI, and production is a rule nobody has tested.

The same argument rules out the bundled copy inside `publicsuffixlist`: that copy moves whenever
the dependency is upgraded, which makes a validation boundary shift as a side effect of an
unrelated version bump. The library is used as a *parser*; this file is the data it parses.

## Why the snapshot is byte-identical to upstream

No provenance header was prepended, which is the one place this file departs from T003's literal
wording — the header lives in this README instead. The reason is that the pin is only checkable if
the bytes are the upstream bytes: with the table above, `sha256sum` settles what this file is, and
with a local preamble it would settle nothing. Upstream already carries its own `// VERSION:` and
`// COMMIT:` lines in the first ten lines of the file, so the date is recorded *inside* the
snapshot as well as here.

The pin is also protected at the version-control layer. `.gitattributes` marks this file `-text`,
because `core.autocrlf` would otherwise rewrite it to CRLF on a Windows checkout: the same commit
would hash to the documented value on Linux CI and to something else on a developer machine. That
was caught while committing it, not while designing it.

## Refreshing it

The PSL changes when registries add or remove suffixes — the practical cadence is a few times a
month, and none of it is urgent. Refresh deliberately, never automatically:

```bash
curl -sSf -o backend/src/services/targets/data/public_suffix_list.dat \
  https://publicsuffix.org/list/public_suffix_list.dat
sha256sum backend/src/services/targets/data/public_suffix_list.dat
grep -m2 '^// VERSION:\|^// COMMIT:' backend/src/services/targets/data/public_suffix_list.dat
```

Then, in the same commit:

1. Update the table above — `VERSION`, `COMMIT`, retrieval date, SHA-256, and the size line.
2. Re-run the domain validation suite:
   `cd backend && .venv/Scripts/python.exe -m pytest tests/unit/test_target_validation.py`
3. Read the diff before committing. A refresh that *removes* a suffix widens what the validator
   accepts, and a refresh that adds one can retroactively make an existing stored target look
   like a public suffix. Neither is a reason not to refresh; both are reasons to know which
   happened.

A refresh is a schema-adjacent change even though it touches no schema: it moves the boundary
between "valid domain" and "refused". Treat the diff the way a migration is treated.
