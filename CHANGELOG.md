# Changelog

## 0.1.0 — 2026-12-28

Proof-of-concept release.

- Generate Ed25519-signed `v=prayer1` TXT records at `_prayer.<domain>`.
- Default BIND zone output, with `--format bind|csv|json`.
- Optional Cloudflare comments via `--cf-comments`, including per-domain files.
- Verify live DNS with optional pinned public key or fingerprint and optional DNSSEC checks.
- Percent-encode free text so values may contain semicolons.
