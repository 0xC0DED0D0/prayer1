# prayer1

**Proof of concept.** `prayer1` is a small Python CLI that generates and checks signed DNS TXT records. A head domain publishes signatures claiming one or more parked domains. Each parked domain publishes a back-pointer to the head. The signatures show that the key holder made the claim. The back-pointers show that the parked domains agree.

This repository is an early sketch of a general open-source tool. Examples use documentation domains such as `example.com`, `example.net`, and `example.org`.

The tool only writes files and reads DNS. It never changes DNS and never asks for Cloudflare credentials.

## Trust model

Read this before treating a successful-looking check as proof of ownership.

- The public keys in the published records only prove **internal consistency**: the signatures match the keys published next to them. Anyone can generate keys and publish a self-consistent record.
- Pin public keys or fingerprints obtained out of band. Hybrid records need both the Ed25519 key and the ML-DSA-44 key, or the combined `--hybrid-fingerprint`. Pinning only the Ed25519 key is not enough.
- DNSSEC can authenticate DNS answers, but only when `prayer1` asks a **trusted validating resolver over a protected connection** (DNS-over-HTTPS or DNS-over-TLS). The checker distinguishes `secure`, `insecure`, and `failed`, and it rejects `SERVFAIL`.
- Without a complete pin and without a secure DNSSEC result, verification reports the records it saw and **does not** claim full success.
- Default verification expects hybrid records. An Ed25519-only head record is rejected as a downgrade unless `--alg ed25519` is set. A hybrid record is never accepted as Ed25519-only.
- Parked back-pointers are not covered by the head signatures. Pinned keys authenticate the head claim only.
- If you pass pinned keys and do not pass `--dnssec`, `prayer1` still looks up parked back-pointers with DNSSEC over the default validating DoH resolver, or over `--doh` / `--dot` if you set one. Full success requires those back-pointers to be `secure`. If the head claim is authenticated but a back-pointer is not DNSSEC-secure, the result is `partial` and the exit status is non-zero.
- If you pass `--dnssec`, every involved record must be DNSSEC-`secure`: the head claim, the ML-DSA signature record when the scheme is hybrid, and every parked back-pointer. An insecure parked lookup is a failure, even when the keys are pinned.
- The checker does not follow `head=` chains. It only inspects the domains listed in the verified `own=` field.
- Unsigned DNS on an unprotected path can be forged. Enable DNSSEC on the participating domains when the registry supports it.
- The prayer1 signatures themselves can be post-quantum (ML-DSA-44 plus Ed25519). DNSSEC on most zones still uses classical algorithms, so a quantum attacker who can break DNSSEC could still forge DNS answers unless the keys are pinned out of band.

## Record format

Records live under `_prayer` names, not at the apex, so existing apex TXT records such as SPF stay untouched.

Hybrid is the default. The head zone publishes two TXT records:

Head claim (`_prayer.example.com`):

```
v=prayer1; set=guardian; own=example.net,example.org; alg=hybrid; k=<Ed25519 public key>; kpq=<ML-DSA-44 public key>; text=<encoded text>; s=<Ed25519 signature>
```

ML-DSA signature (`_prayer-pqs.example.com`):

```
v=prayer1; alg=hybrid; spq=<ML-DSA-44 signature>
```

Both signatures cover the UTF-8 bytes of `<head>|<payload>`, where `<payload>` is the head record without the trailing `; s=...`. ML-DSA uses the context string `prayer1`.

The ML-DSA-44 public key is 1312 bytes (1752 base64 characters). The signature is 2420 bytes (3228 base64 characters). Putting both in one TXT would exceed Cloudflare's 4096-byte wire-format limit, so the signature is a separate record at a distinct name. Each character-string is at most 255 bytes. Parked domains still publish one record each.

`--alg ed25519` writes the earlier single-signature head record with no `alg=` field.

Parked record (`_prayer.example.net`):

```
v=prayer1; head=example.com
```

An optional unsigned `; text=` field may be added to parked records.

### Free text encoding

Tags are separated by `; ` (semicolon + space). Free text may contain semicolons. `text=` is percent-encoded so the DNS value stays printable ASCII:

- `%` → `%25`
- `;` → `%3B`
- `"`, `\`, and any character outside printable ASCII are also percent-encoded (UTF-8 for non-ASCII)

### Parsing rules

- Domains are normalized to lowercase punycode with no trailing dot, then checked as hostnames: at least two LDH labels, no empty labels, and no `/`, `:`, `@`, or other URL punctuation.
- Duplicate fields are rejected.
- A prayer1 record must be exactly `v=prayer1` or start with `v=prayer1;`. Values such as `v=prayer10` are ignored.
- More than one `v=prayer1` TXT RR at the same name is rejected as ambiguous.
- Other TXT records at the same name are ignored, including values that are not printable ASCII.
- Character-strings inside one TXT record are concatenated with no separator.
- Separate TXT records are never concatenated.

## Install

```
python3 -m pip install -e .
```

Python 3.10+, `dnspython`, and `cryptography>=48` are required. ML-DSA needs a cryptography wheel, or a build against OpenSSL 3.5 or later. The distro package `cryptography` 41 does not provide ML-DSA.

## Usage

Generate keys if they are missing. Existing key files are never overwritten. Private keys are never printed. Keep them offline.

```
prayer1 generate \
  --head example.com \
  --own example.net \
  --own example.org \
  --text "Sancte Michael Archangele; defende nos in praelio."
```

Classical-only generation:

```
prayer1 generate --alg ed25519 --head example.com --own example.net --text "hello"
```

Default output is a BIND zone file on stdout.

Other formats:

```
prayer1 generate --head example.com --own example.net --text "hello" --format csv
prayer1 generate --head example.com --own example.net --text "hello" --format json
```

Cloudflare comments (English by default, Swedish with `--comment-lang sv`):

```
prayer1 generate \
  --head example.com \
  --own example.net \
  --own example.org \
  --text "hello" \
  --cf-comments \
  --outdir zones
```

`--outdir` writes one file per domain, because Cloudflare imports records into one zone at a time. The head file contains both `_prayer` and `_prayer-pqs` records. `--output` and `--outdir` cannot be combined. Output files are never written over `prayer.key` or `prayer-mldsa.key`.

Print the public keys and fingerprints for later pinning:

```
prayer1 pubkey --key prayer.key --pq-key prayer-mldsa.key
```

Verify live DNS:

```
prayer1 verify --head example.com --pubkey '<ed25519>' --pq-pubkey '<mldsa>'
prayer1 verify --head example.com --hybrid-fingerprint '<sha256 hex>'
prayer1 verify --head example.com --dnssec
prayer1 verify --alg ed25519 --head example.com --pubkey '<ed25519>'
```

`--dnssec` defaults to Cloudflare DNS-over-HTTPS and requires a secure result for every involved record. Use a resolver you trust. Pinning without `--dnssec` still DNSSEC-checks parked back-pointers; if those answers are not secure, verification reports `partial` and exits non-zero.

## Cloudflare import

Cloudflare zone import **adds** records. It does not replace an existing record. If `_prayer.example.com` already exists and the new value differs, import can leave two TXT records at that name. `prayer1 verify` rejects that as ambiguous. Remove or edit the old record yourself before importing a replacement.

Cloudflare limits checked for this layout:

- each TXT character-string is at most 255 bytes
- each DNS record is at most 4096 bytes in wire format
- TXT records that share a name and type have a combined content limit of 8192 characters

Cloudflare reads comments only when they are inline on the same line as the record, after `;`. Separate comment lines are ignored. With `--cf-comments`, BIND output uses TTL `1` (Cloudflare automatic TTL) and ends each record with a space and `cf_tags=`:

```
_prayer.example.com. 1 IN TXT "v=prayer1; ..." ; [info/prayer1] TXT v=prayer1 hybrid: Ed25519 and ML-DSA-44 signed claim cf_tags=
```

JSON uses Cloudflare's `comment` field. CSV adds a `comment` column. Without `--cf-comments`, BIND output is plain and uses TTL 3600.

Comment pattern: `[category/service] TYPE detail: short explanation`. Comments stay on one line, at most 100 characters, and never include free text, keys, or signatures.

See [Cloudflare: Import and export records](https://developers.cloudflare.com/dns/manage-dns-records/how-to/import-and-export/) and [DNS record types](https://developers.cloudflare.com/dns/manage-dns-records/reference/dns-record-types/).

## Development

```
python3 -m pip install -e ".[dev]"
python3 -m pytest
python3 -m ruff check prayer1 tests
python3 -m ruff format --check prayer1 tests
```

## License

MIT. See [LICENSE](LICENSE).
