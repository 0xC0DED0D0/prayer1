# prayer1

`prayer1` is a small Python CLI that generates and reads unsigned prayer DNS TXT records. Version 0.5.0 keeps that single job, writes BIND files by default, and prints a runtime summary of what was generated. Domain chaining, signatures, and key management now live in the separate `domkin` project.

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

The default owner name is the underscored node `_prayer.<domain>.`, following the underscored name practice in RFC 8552. That keeps the record away from apex TXT records such as SPF, DMARC, and domain-verification values, and it avoids CNAME clashes at names that already have other data.

`--apex` writes or reads `<domain>.` instead. Use it only when you explicitly want the record at the zone apex. Prefer `_prayer.<domain>` so the apex stays uncluttered.

Domains are lowercased, converted to IDNA A-labels, and stored without a trailing dot. Names that contain `/`, whitespace, or invalid labels are rejected.

## Prayer sources

If `generate` is given no `--text`, `--stdin`, `--prayer`, `--random`, or `--wikisource`, it chooses a prayer at random from the bundled library or `--source`. `--seed` makes that choice reproducible.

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
prayer1 generate --domains example.com,example.net --prayer gloria --outdir zones
prayer1 generate --domain example.com --prayer michael --stdout
```

`--domains` accepts space-separated names, comma-separated names, or both. Each domain gets its own file, named `<domain>.prayer1.bind` for BIND output. `--outdir` and `--output-dir` write those files into a directory. `--output` / `-o` writes one combined file. `--stdout` or `--output -` writes raw records to stdout; the runtime summary then goes to stderr so pipes stay clean.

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
