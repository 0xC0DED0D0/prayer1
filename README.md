# prayer1

`prayer1` is a small Python CLI that generates and reads unsigned prayer DNS TXT records. Version 0.6.0 keeps that single job, writes BIND files by default, and prints a runtime summary of what was generated. Domain chaining, signatures, and key management now live in the separate `domkin` project.

The tool writes zone files and reads DNS. It never changes DNS, never asks for registrar credentials, and never publishes keys.

Examples use documentation domains such as `example.com`, `example.net`, and `example.org`.

## Record format

A prayer record is a single TXT value:

```
v=prayer1 Sancte Michael Archangele, defende nos in praelio; contra nequitiam et insidias diaboli esto praesidium. Amen.
```

With the default prefix:

```
v=prayer1 +JMJ+ Sancte Michael Archangele, defende nos in praelio; contra nequitiam et insidias diaboli esto praesidium. Amen.
```

Rules:

- The value always starts with `v=prayer1 ` (including the trailing space). SPF parsers look for `v=spf1`, so they ignore this record even if it is placed at the zone apex.
- `v=prayer10` is a different tag and is never treated as a prayer1 record.
- Prayer text is printable ASCII by default. Control characters, double quotes, backslashes, and non-ASCII are rejected. `--ascii-fold` transliterates common Latin accents and ligatures to ASCII first.
- Newlines and runs of whitespace collapse to single spaces.
- Each TXT character-string is at most 255 bytes. Adjacent strings are concatenated with no added space.
- Prefer **one** TXT character-string of at most 255 bytes for the whole value `v=prayer1 ...`, including any `--prefix` and suffix. RFC 1035 allows longer TXT records by splitting, but a single string is the recommended size.
- `--fit` is enabled by default and shortens the prayer so the published value stays within 255 bytes. `--no-fit` keeps a longer value, still emits a split record for compatibility, and prints a stderr warning with the exact byte count, a shortened excerpt, and a reminder that `--fit` is the default.
- Each record stays within 4096 bytes in DNS wire format, matching Cloudflare's TXT record limit.
- The default prefix is `+JMJ+`. It is not added again when the prayer already starts with `+JMJ+`. Override with `--prefix`, or disable with `--no-prefix` or `--prefix ""`.
- The default suffix is `Amen.`. It is not added again when the prayer already ends with `Amen.` or `Amen`, ignoring case. Override with `--suffix`, or disable with `--no-suffix` or `--suffix ""`. When `--fit` shortens a prayer, the active suffix stays at the end.

## Owner name

The default owner name is the underscored node `_prayer.<domain>.`, following the underscored name practice in RFC 8552. That keeps the record away from apex TXT records such as SPF and domain-verification values, and it avoids CNAME clashes at names that already have other data.

`--apex` writes or reads `<domain>.` instead. Use it only when you explicitly want the record at the zone apex. Prefer `_prayer.<domain>` so the apex stays uncluttered.

Domains are lowercased, converted to IDNA A-labels, and stored without a trailing dot. Names that contain `/`, whitespace, or invalid labels are rejected.

### Why `_prayer.<domain>` is the default

A plain `dig TXT example.com` is an apex TXT lookup. Most zones already publish several TXT records at that name: an SPF policy, one or more domain-verification strings, and sometimes other vendor tokens. Putting `v=prayer1` at `_prayer.example.com` leaves that apex RRset unchanged, so SPF lookups stay as small as the zone owner already made them.

The underscored name is a dedicated prayer node. A resolver that asks for `_prayer.example.com TXT` receives the prayer record, not the rest of the zone's TXT clutter.

### What `--apex` gives you

`--apex` publishes the same `v=prayer1` value at `example.com` itself. The practical gain is immediate visibility: `dig TXT example.com` shows the prayer next to the other apex TXT records, with no need to know the `_prayer` label.

That convenience has real DNS tradeoffs.

RFC 7208 SPF parsers look for a TXT record that starts with `v=spf1 `. A `v=prayer1` value does not match that prefix, so SPF evaluation ignores it. DMARC lives at `_dmarc.<domain>`, and DKIM lives at `<selector>._domainkey.<domain>`. Those names are independent of the apex, so a prayer TXT at the apex does not break SPF, DKIM, or DMARC.

Every apex `TXT` lookup still returns **all** apex TXT records together: SPF, domain-verification records, and `v=prayer1`. When the zone is signed, the response also carries DNSSEC RRSIGs for that RRset. The prayer record is therefore paid for on every SPF or verification lookup, not only on a dedicated prayer query.

### DNS packet sizes: 1,232 bytes and 512 bytes

Modern DNS UDP responses commonly use EDNS0. DNS Flag Day 2020 set **1,232 bytes** as the safe EDNS0 UDP payload size that avoids fragmentation on typical Internet paths. A typical domain with SPF, a verification TXT, `v=prayer1`, and DNSSEC usually sits comfortably under 1,232 bytes.

Classic DNS without EDNS0 is different. RFC 1035 limits a UDP DNS message to **512 bytes**. The same apex RRset that fits under 1,232 bytes can cross 512 bytes once SPF, verification, `v=prayer1`, and RRSIGs are counted together. Resolvers that still receive a truncated 512-byte answer must retry over TCP.

`_prayer.<domain>` avoids that apex pile-up: the prayer response is just the prayer TXT RR, plus DNSSEC material when the zone is signed.

### `--pre-edns0`

`--pre-edns0` budgets `generate` against the classic 512-byte UDP limit. The estimated response size is:

```
12 B DNS header
+ Question section: wire_len(owner) + 4 B
+ compressed Answer TXT RR: 12 B + 1 B per character-string length prefix
+ TXT payload bytes
```

`wire_len(owner)` is the uncompressed DNS wire length of `_prayer.<domain>` or, with `--apex`, of `<domain>`. The answer owner name is counted as a 2-byte compression pointer, plus type, class, TTL, and RDLENGTH (10 B), for 12 B of RR overhead.

The single-string TXT budget is the bytes left under 512 after the header, question, 12 B RR overhead, and one character-string length prefix. That budget is never larger than the 255-byte TXT character-string maximum.

When `--apex` is combined with `--pre-edns0`, the estimator also reserves **180 B** of headroom for typical existing apex TXT records, such as SPF plus a verification TXT. The prayer TXT itself still stays at most 255 bytes, so a typical apex TXT RRset can remain under 512 bytes on UDP without EDNS0.

With `--fit` (the default), the prayer is shortened to the `--pre-edns0` TXT budget. The `v=prayer1` prefix, `+JMJ+`, and `Amen.` suffix stay in place when those affixes are active. With `--no-fit`, a record whose estimated response exceeds 512 bytes fails with the TXT byte count and the `--pre-edns0` budget. Random selection uses the same rule: `--fit` shortens the chosen prayer, and `--no-fit` validates the chosen prayer against the budget.

The runtime summary reports the TXT byte length, the estimated wire size, and the remaining margin to 512 B.

```
prayer1 generate --domain example.com --pre-edns0
prayer1 generate --domain example.com --apex --pre-edns0
```

## Prayer sources

If `generate` is given no `--text`, `--stdin`, `--prayer`, `--random`, or `--wikisource`, it chooses prayers at random from the bundled library or `--source`. `--seed` makes that choice reproducible.

When random selection is active and `--domains` lists several names, **each domain receives its own prayer**. If there are at least as many available prayers as domains, the prayers are sampled without replacement, so every domain gets a distinct prayer. If more domains than prayers are requested, a shuffled library is cycled. An explicit `--prayer`, `--text`, `--stdin`, or `--wikisource` is reused for every listed domain.

Prayer text can also come from:

1. `--text "..."` or `--stdin`
2. The bundled public-domain library in `prayer1/data/prayers.json`
3. A custom JSON file or HTTPS URL passed as `--source`
4. A Latin Wikisource page title passed as `--wikisource`

`--source` adds prayers and overrides bundled entries with the same `id`. HTTPS fetches use the Python standard library, require TLS, time out, and reject oversized responses.

### JSON schema

A prayer library is either a JSON array or an object with a `prayers` array. Each entry has:

```json
{
  "id": "michael",
  "title": "Sancte Michael Archangele",
  "lang": "la",
  "text": "Sancte Michael Archangele, defende nos in praelio; contra nequitiam et insidias diaboli esto praesidium. Amen."
}
```

- `id`: lowercase letters, digits, and hyphens
- `title`: short display name
- `lang`: language tag such as `la` or `en`
- `text`: printable ASCII prayer text
- `source`: optional source URL
- `attribution`: optional source attribution

Anyone can host that JSON over HTTPS and pass the URL to `--source`.

The original bundled ids remain available: `michael`, `pater`, `ave`, `gloria`, `sub-tuum`, `anima-christi`, `salve-regina`, `veni-creator`, `angele-dei`, `requiem`, `de-profundis`, `memorare`, and `kyrie`.

Version 0.4.0 added a curated selection of public-domain Latin prayers from [Latin Wikisource, Categoria:Precationes christianae](https://la.wikisource.org/wiki/Categoria:Precationes_christianae), including `actus-caritatis`, `actus-fidei`, `actus-spei`, `actus-contritionis`, `ave-verum-corpus`, `oratio-fatimae`, `oremus-pro-pontifice`, `signum-crucis`, and `tantum-ergo`. Duplicate editions, index pages, and multi-kilobyte works such as `Psalterium majus`, `Ordinarium missae`, and `Litaniae Sanctorum` are omitted. Bundled texts are normalized to printable ASCII. Where a Wikisource page is the source, `prayers.json` records the page URL and attribution.

`--wikisource TITLE` fetches `https://la.wikisource.org/w/api.php` with a polite User-Agent, strips wikitext and HTML, and folds the result to printable ASCII. It is mutually exclusive with `--prayer`, `--text`, `--stdin`, and `--random`.

## Install

```
python3 -m pip install -e .
```

Python 3.10+ and `dnspython>=2.6` are required.

## Usage

`-h` prints concise help. `--help` prints full documentation for every switch, default, and example.

Boolean switches use `--foo` / `--no-foo` pairs. Later flags override earlier ones, which is useful for shell aliases and scripts. `--help` marks `(default)` on the active side of each pair.

| Pair | Default | Meaning |
| --- | --- | --- |
| `--fit` / `--no-fit` | `--fit` | Shorten the TXT value to one 255-byte string |
| `--apex` / `--no-apex` | `--no-apex` | Publish or query `_prayer.<domain>` |
| `--pre-edns0` / `--no-pre-edns0` | `--no-pre-edns0` | Leave the ordinary 255-byte `--fit` budget in place |
| `--stdout` / `--no-stdout` | `--no-stdout` | Write a BIND file instead of raw stdout |
| `--prefix` / `--no-prefix` | `--prefix +JMJ+` | Add the default prefix after `v=prayer1` |
| `--suffix` / `--no-suffix` | `--suffix Amen.` | Append the default suffix |
| `--ascii-fold` / `--no-ascii-fold` | `--no-ascii-fold` | Reject non-ASCII prayer text |
| `--cf-comments` / `--no-cf-comments` | `--no-cf-comments` | Write plain records without Cloudflare comments |
| `--stdin` / `--no-stdin` | `--no-stdin` | Do not read prayer text from standard input |
| `--random` / `--no-random` | random when no other source is given | Choose a bundled prayer at random |
| `--json` / `--no-json` | `--no-json` | Print `list` and `read` results as text |

`--no-prefix --prefix INRI` applies `INRI`. `--prefix INRI --no-prefix` disables the prefix. The same last-flag-wins rule applies to `--suffix` / `--no-suffix`. `--no-random` requires an explicit `--text`, `--stdin`, `--prayer`, or `--wikisource`.

List the bundled prayers:

```
prayer1 list
prayer1 list --json
```

Generate a BIND record at `_prayer.example.com`. With no prayer source, `generate` picks a random bundled prayer, adds `+JMJ+` and `Amen.` when needed, fits the value to 255 bytes, writes `example.com.prayer1.bind`, and explains the result on stdout:

```
prayer1 generate --domain example.com
prayer1 generate --domain example.com --prayer michael
prayer1 generate --domain example.com --prayer adoro-te-devote
prayer1 generate --domain example.com --wikisource "Angele Dei"
```

Default BIND output, written to `example.com.prayer1.bind`:

```
_prayer.example.com. 3600 IN TXT "v=prayer1 +JMJ+ Sancte Michael Archangele, defende nos in praelio; contra nequitiam et insidias diaboli esto praesidium. Amen."
```

Other inputs and formats:

```
prayer1 generate --domain example.com --text "Kyrie, eleison."
prayer1 generate --domain example.com --random --seed 1
printf 'Ave Maria, gratia plena.\n' | prayer1 generate --domain example.com --stdin
prayer1 generate --domain example.com --prayer ave --format csv
prayer1 generate --domain example.com --prayer ave --format json
prayer1 generate --domains example.com example.net --prayer gloria
prayer1 generate --domains example.com example.net --random --seed 1
prayer1 generate --domains example.com,example.net --prayer gloria --outdir zones
prayer1 generate --domain example.com --pre-edns0
prayer1 generate --domain example.com --prayer michael --stdout
```

`--domains` accepts space-separated names, comma-separated names, or both. Each domain gets its own file, named `<domain>.prayer1.bind` for BIND output. With random selection, each of those files contains that domain's own prayer, and the stdout summary lists the prayer, fit result, and file for each domain. `--outdir` and `--output-dir` write those files into a directory. `--output` / `-o` writes one combined file. `--stdout` or `--output -` writes raw records to stdout; the runtime summary then goes to stderr so pipes stay clean.

`--output` and `--outdir` cannot be combined. `--outdir` writes one file per domain, because Cloudflare imports records into one zone at a time.

Place a record at the apex only when you mean to:

```
prayer1 generate --domain example.com --prayer michael --apex
```

Cloudflare comments (English by default, Swedish with `--comment-lang sv`):

```
prayer1 generate \
  --domain example.com \
  --prayer michael \
  --cf-comments \
  --outdir zones
```

Read a live record. This never modifies DNS:

```
prayer1 read example.com
prayer1 lookup example.com --json
prayer1 read example.com --apex
```

`read` ignores unrelated TXT records at the same name, including SPF and `v=prayer10`. It prints the concatenated prayer text, byte length, character-string count, and the DNSSEC `AD` flag when the resolver sets it.

## Cloudflare import

Cloudflare zone import **adds** records. It does not replace an existing record. If `_prayer.example.com` already exists and the new value differs, import can leave two TXT records at that name. `prayer1 read` rejects that as ambiguous. Remove or edit the old record yourself before importing a replacement.

Cloudflare limits checked for this layout:

- each TXT character-string is at most 255 bytes
- each DNS record is at most 4096 bytes in wire format

Cloudflare reads comments only when they are inline on the same line as the record, after `;`. Separate comment lines are ignored. With `--cf-comments`, BIND output uses TTL `1` (Cloudflare automatic TTL) unless `--ttl` is set, and ends each record with a space and `cf_tags=`:

```
_prayer.example.com. 1 IN TXT "v=prayer1 ..." ; [info/prayer1] TXT v=prayer1: unsigned prayer text under _prayer cf_tags=
```

JSON uses Cloudflare's `comment` field. CSV adds a `comment` column. Without `--cf-comments`, BIND output is plain and uses TTL 3600.

Comment pattern: `[category/service] TYPE detail: short explanation`. Comments stay on one line, at most 100 characters, and never include the prayer text.

See [Cloudflare: Import and export records](https://developers.cloudflare.com/dns/manage-dns-records/how-to/import-and-export/) and [DNS record types](https://developers.cloudflare.com/dns/manage-dns-records/reference/dns-record-types/).

## Development

```
python3 -m pip install -e ".[dev]"
python3 -m pytest
python3 -m ruff check .
python3 -m ruff format --check prayer1 tests
```

## License

MIT. See [LICENSE](LICENSE).
