# Changelog

## 0.2.0 — 2026-12-28

Refocus `prayer1` as a simple CLI for unsigned prayer DNS TXT records.

- Generate plain `v=prayer1` TXT records from `--text`, `--stdin`, a bundled prayer id, or `--random`.
- Publish at `_prayer.<domain>` by default, following RFC 8552 underscored names. `--apex` remains available when a zone owner explicitly wants the record at the apex.
- Keep records printable ASCII, split TXT character-strings at 255 bytes, and enforce a 4096-byte wire-size limit.
- Bundle a public-domain Latin prayer library and allow extra or override prayers from a local JSON file or HTTPS URL.
- Add `prayer1 list` and `prayer1 read` (`lookup`) for the library and for live DNS. Lookups ignore unrelated TXT records, including SPF and `v=prayer10`.
- Keep BIND, CSV, and JSON output, including optional Cloudflare comments.
- Remove domain chaining, Ed25519 and ML-DSA signatures, key files, and the `cryptography` dependency. Domain chaining continues in the separate `domkin` project.

## 0.1.0 — 2026-12-28

Initial proof of concept that combined prayer text with signed domain chaining.
