# Changelog

## [0.6.1] - 2026-12-30

Declare the MIT license with PEP 639 metadata so packaging builds stay free of the setuptools license deprecation warning.

- Set `project.license` to the SPDX expression `MIT` and list `LICENSE` in `project.license-files`.
- Require `setuptools>=77.0.0` in `[build-system]`.
- Rewrite `README.md` in the present tense around current `v=prayer1` behaviour, DNS considerations, usage, installation, and development.

## [0.6.0] - 2026-12-29

Budget generate against the classic 512-byte DNS UDP limit, and give each domain its own random prayer.

- Add `--pre-edns0` to `generate`. The estimated UDP response is 12 B DNS header + Question (`wire_len(owner) + 4` B) + compressed Answer TXT RR (12 B + 1 B per character-string length prefix) + TXT payload. The single-string TXT budget is the remainder under 512 B, capped at 255 B.
- With `--apex --pre-edns0`, reserve 180 B of headroom for typical existing apex TXT records such as SPF plus a verification TXT, so a typical apex RRset can stay under 512 B without EDNS0.
- When `--fit` is on, shorten the prayer to the `--pre-edns0` TXT budget while keeping `v=prayer1`, `+JMJ+`, and `Amen.` where those affixes are active. When `--no-fit` is set and the estimated response exceeds 512 B, fail with the TXT byte count and the budget.
- Report the TXT byte length, estimated wire size, and remaining margin to 512 B in the stdout runtime summary. Document the formula in `--help` and `README.md`.
- When random selection is used with several `--domains` values, give each domain its own prayer. Sample without replacement when the library is large enough; otherwise cycle a shuffled library. `--seed` keeps the assignment reproducible. An explicit `--prayer`, `--text`, `--stdin`, or `--wikisource` is still reused for every listed domain.
- Expand `README.md` with `_prayer.<domain>` versus `--apex`, SPF/DKIM/DMARC behaviour, the 1,232-byte EDNS0 and 512-byte pre-EDNS0 UDP limits, and the per-domain random `--domains` behaviour.
- Make boolean CLI switches consistent `--foo` / `--no-foo` pairs with last-flag-wins semantics, including `--fit`, `--apex`, `--pre-edns0`, `--stdout`, `--prefix` / `--no-prefix`, and `--suffix` / `--no-suffix`. `--help` marks the default side of every pair. `-h` stays concise and points to `--help` for the full pair list.

## [0.5.0] - 2026-12-29

Make generate safer and quieter to run by default, and split concise `-h` from full `--help`.

- Publish at `_prayer.<domain>` by default. `--apex` is still required to write the zone apex.
- Choose a random bundled prayer when `generate` is given no `--text`, `--stdin`, `--prayer`, `--random`, or `--wikisource`. `--seed` still reproduces the choice.
- Write BIND output to `<domain>.prayer1.bind` by default. `--domains` with several names writes one file per domain. `--stdout` and `--output -` keep raw records on stdout.
- Print a stdout runtime summary of the chosen prayer, prefix, suffix, fit result, target names, and files written. When raw records go to stdout, that summary moves to stderr.
- Enable `--fit` by default so the TXT value stays within one 255-byte string. `--no-fit` restores split records and the overflow warning.
- Default `--prefix` to `+JMJ+` and add `--suffix Amen.`, without duplicating either affix when the prayer already has it. `--fit` keeps the active suffix when shortening.
- Keep `-h` concise and document every switch, default, and example under `--help`.

## [0.4.0] - 2026-12-28

Keep prayer TXT records to one 255-byte string when possible, and expand the Latin prayer library.

- Treat 255 bytes as the recommended maximum for the full `v=prayer1 ...` TXT value, including any `--prefix`.
- Warn on stderr when a generated value exceeds 255 bytes, show the exact count, suggest a shortened excerpt, and hint `--fit`.
- Add `--fit` to `prayer1 generate` so the emitted record is a single unsplit TXT character-string.
- Keep multi-string TXT splitting for values longer than 255 bytes when `--fit` is not set.
- Add a deterministic shortening helper that prefers the first stanza, then a sentence boundary, then a clause boundary, then a word boundary plus an ellipsis.
- Expand the bundled library with public-domain Latin prayers from Latin Wikisource `Categoria:Precationes christianae`, while keeping the original 13 prayer ids.
- Add `--wikisource <title>` to fetch, clean, and ASCII-fold a Latin Wikisource page with the Python standard library.

## [0.3.0] - 2026-12-28

Refocus `prayer1` as a simple CLI for unsigned prayer DNS TXT records.

- Generate plain `v=prayer1` TXT records from `--text`, `--stdin`, a bundled prayer id, or `--random`.
- Publish at `_prayer.<domain>` by default, following RFC 8552 underscored names. `--apex` remains available when a zone owner explicitly wants the record at the apex.
- Keep records printable ASCII, split TXT character-strings at 255 bytes, and enforce a 4096-byte wire-size limit.
- Bundle a public-domain Latin prayer library and allow extra or override prayers from a local JSON file or HTTPS URL.
- Add `prayer1 list` and `prayer1 read` (`lookup`) for the library and for live DNS. Lookups ignore unrelated TXT records, including SPF and `v=prayer10`.
- Ignore a bare `v=prayer1` TXT value whose prayer text is empty after trimming.
- Keep BIND, CSV, and JSON output, including optional Cloudflare comments.
- Remove domain chaining, Ed25519 and ML-DSA signatures, key files, and the `cryptography` dependency. Domain chaining continues in the separate `domkin` project.

## 0.2.1 — 2026-12-28

Review fixes for hostname checks, DNSSEC honesty, and output safety.

- Reject invalid hostnames such as `example.com/evil`, `http://example.com`, `example.com:53`, `example.com@x`, and `-bad.example.com` when generating and when parsing records. IDNA names are still accepted.
- Match `v=prayer1` exactly, so `v=prayer10` is not treated as a prayer1 record.
- Ignore unrelated TXT records at the same name instead of failing the whole lookup.
- With `--dnssec`, require a secure DNSSEC result for every involved record, including parked back-pointers.
- When only pinned keys are given, DNSSEC-check parked back-pointers automatically. If the head claim is authenticated but the back-pointers are not, report `partial` and exit non-zero.
- Reject combining `--output` and `--outdir`.
- Refuse to write zone output over a private key file.

## 0.2.0 — 2026-12-28

Proof-of-concept hybrid signatures.

- Make Ed25519 + ML-DSA-44 the default signature scheme for new records.
- Keep `--alg ed25519` for classical-only generation and verification.
- Publish the ML-DSA-44 signature at `_prayer-pqs.<head>` so each TXT stays within Cloudflare's 4096-byte wire limit.
- Require both signatures for hybrid records and reject Ed25519-only records as a downgrade unless `--alg ed25519` is set.
- Pin both public keys, or a combined hybrid fingerprint.
- Document that prayer1 signatures can be post-quantum while DNSSEC on most zones still uses classical algorithms.

## 0.1.0 — 2026-12-28

Proof-of-concept release.

- Generate Ed25519-signed `v=prayer1` TXT records at `_prayer.<domain>`.
- Default BIND zone output, with `--format bind|csv|json`.
- Optional Cloudflare comments via `--cf-comments`, including per-domain files.
- Verify live DNS with optional pinned public key or fingerprint and optional DNSSEC checks.
- Percent-encode free text so values may contain semicolons.
