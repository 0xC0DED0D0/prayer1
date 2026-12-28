# Changelog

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
