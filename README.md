# prayer1

**Proof of concept.** `prayer1` is a small Python CLI that generates and checks signed DNS TXT records. A head domain publishes an Ed25519 signature claiming one or more parked domains. Each parked domain publishes a back-pointer to the head. The signature shows that the key holder made the claim. The back-pointers show that the parked domains agree.

This repository is an early sketch of a general open-source tool. Examples use documentation domains such as `example.com`, `example.net`, and `example.org`.

The tool only writes files and reads DNS. It never changes DNS and never asks for Cloudflare credentials.

## Trust model

Read this before treating a successful-looking check as proof of ownership.

- The public key in the head record (`k=`) only proves **internal consistency**: the signature matches the key that was published next to it. Anyone can generate a key and publish a self-consistent record.
- Pin a public key or SHA-256 fingerprint that you obtained out of band (`--pubkey` or `--fingerprint`). A matching pin authenticates the head claim.
- DNSSEC can authenticate DNS answers, but only when `prayer1` asks a **trusted validating resolver over a protected connection** (DNS-over-HTTPS or DNS-over-TLS). The checker distinguishes `secure`, `insecure`, and `failed`, and it rejects `SERVFAIL`.
- Without a pin and without a secure DNSSEC result, verification reports the records it saw and **does not** claim full success.
- Parked back-pointers are not covered by the head signature. If DNSSEC is the only trust source, parked lookups must also be `secure`.
- The checker does not follow `head=` chains. It only inspects the domains listed in the verified `own=` field.
- Unsigned DNS on an unprotected path can be forged. Enable DNSSEC on the participating domains when the registry supports it.

## Record format

Records live at `_prayer.<domain>`, not at the apex, so existing apex TXT records such as SPF stay untouched.

Head record (`_prayer.example.com`):

```
v=prayer1; set=guardian; own=example.net,example.org; k=<base64 public key>; text=<encoded text>; s=<base64 signature>
```

The signature is Ed25519 over the UTF-8 bytes of `<head>|<payload>`, where `<payload>` is the record without the trailing `; s=...`.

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

- Domains are normalized to lowercase punycode with no trailing dot.
- Duplicate fields are rejected.
- More than one `v=prayer1` TXT RR at the same name is rejected as ambiguous.
- Character-strings inside one TXT record are concatenated with no separator.
- Separate TXT records are never concatenated.

## Install

```
python3 -m pip install -e .
```

Python 3.10+, `cryptography`, and `dnspython` are required.

## Usage

Generate a key if `prayer.key` is missing. An existing key is never overwritten. The private key is never printed. Keep it offline.

```
prayer1 generate \
  --head example.com \
  --own example.net \
  --own example.org \
  --text "Sancte Michael Archangele; defende nos in praelio."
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

`--outdir` writes one file per domain, because Cloudflare imports records into one zone at a time.

Print the public key and fingerprint for later pinning:

```
prayer1 pubkey --key prayer.key
```

Verify live DNS:

```
prayer1 verify --head example.com --pubkey '<base64 public key>'
prayer1 verify --head example.com --fingerprint '<sha256 hex>'
prayer1 verify --head example.com --dnssec
prayer1 verify --head example.com --dnssec --doh https://cloudflare-dns.com/dns-query
prayer1 verify --head example.com --dnssec --dot 1.1.1.1 --tls-name cloudflare-dns.com
```

`--dnssec` defaults to Cloudflare DNS-over-HTTPS. Use a resolver you trust.

## Cloudflare import

Cloudflare zone import **adds** records. It does not replace an existing record. If `_prayer.example.com` already exists and the new value differs, import can leave two TXT records at that name. `prayer1 verify` rejects that as ambiguous. Remove or edit the old record yourself before importing a replacement.

Cloudflare reads comments only when they are inline on the same line as the record, after `;`. Separate comment lines are ignored. With `--cf-comments`, BIND output uses TTL `1` (Cloudflare automatic TTL) and ends each record with a space and `cf_tags=`:

```
_prayer.example.com. 1 IN TXT "v=prayer1; ..." ; [info/prayer1] TXT v=prayer1 Ed25519: signed link to owned domains cf_tags=
```

JSON uses Cloudflare's `comment` field. CSV adds a `comment` column. Without `--cf-comments`, BIND output is plain and uses TTL 3600.

Comment pattern: `[category/service] TYPE detail: short explanation`. Comments stay on one line, at most 100 characters, and never include free text, keys, or signatures.

See [Cloudflare: Import and export records](https://developers.cloudflare.com/dns/manage-dns-records/how-to/import-and-export/).

## Development

```
python3 -m pip install -e ".[dev]"
python3 -m pytest
python3 -m ruff check prayer1 tests
python3 -m ruff format --check prayer1 tests
```

## License

MIT. See [LICENSE](LICENSE).
