"""Concise -h text and full --help documentation."""

from __future__ import annotations

from prayer1 import __version__
from prayer1.affix import DEFAULT_PREFIX, DEFAULT_SUFFIX

HELP_POINTER = "Use --help for full option documentation, defaults, and examples."

ROOT_SHORT_HELP = f"""\
usage: prayer1 [-h] [--version] {{generate,list,read,lookup}} ...

Generate and read unsigned prayer DNS TXT records. The tool writes files and
reads DNS. It never changes DNS.

positional arguments:
  {{generate,list,read,lookup}}
    generate            write prayer TXT records
    list                list available prayers
    read (lookup)       read a live prayer TXT record; never changes DNS

options:
  -h                    show this concise help message and exit
  --help                show full option documentation and exit
  --version             show program's version number and exit

{HELP_POINTER}
"""

GENERATE_SHORT_HELP = f"""\
usage: prayer1 generate [-h] --domain DOMAIN [--prayer PRAYER] [--apex]
                        [--pre-edns0] [--no-fit] [--no-prefix] [--no-suffix]
                        [--stdout] [options]

Write prayer TXT records. Defaults: _prayer.<domain>, random prayer,
{DEFAULT_PREFIX} prefix, {DEFAULT_SUFFIX} suffix, --fit, BIND file output.

common overrides:
  -h                    show this concise help message and exit
  --help                show full option documentation and exit
  --domain DOMAIN       domain that will publish the record
  --domains DOMAIN ...  one or more domains
  --prayer PRAYER       bundled prayer id, for example michael
  --text TEXT           prayer text supplied on the command line
  --apex                publish at the zone apex instead of _prayer.<domain>
  --pre-edns0           budget the TXT record against the 512-byte UDP limit
  --no-fit              allow a TXT value longer than 255 bytes
  --no-prefix           omit the default {DEFAULT_PREFIX} prefix
  --no-suffix           omit the default {DEFAULT_SUFFIX} suffix
  --stdout              write raw records to stdout instead of a BIND file

{HELP_POINTER}
Boolean switches use --foo / --no-foo pairs; later flags override earlier ones.
See --help for every pair and which side is the default.
"""

LIST_SHORT_HELP = f"""\
usage: prayer1 list [-h] [--source SOURCE] [--json]

options:
  -h               show this concise help message and exit
  --help           show full option documentation and exit
  --source SOURCE  additional or override prayers from a local JSON file or
                   HTTPS URL
  --json           print the prayer list as JSON

{HELP_POINTER}
See --help for --json / --no-json and defaults.
"""

READ_SHORT_HELP = f"""\
usage: prayer1 read [-h] [--apex] [--json] domain

positional arguments:
  domain      domain to query, for example example.com

options:
  -h          show this concise help message and exit
  --help      show full option documentation and exit
  --apex      query the zone apex instead of _prayer.<domain>
  --json      print the lookup result as JSON

{HELP_POINTER}
See --help for --apex / --no-apex, --json / --no-json, and defaults.
"""

ROOT_FULL_HELP = f"""\
prayer1 {__version__}

Generate and read unsigned prayer DNS TXT records. The tool writes zone files
and reads DNS. It never changes DNS, never asks for registrar credentials, and
never publishes keys.

usage:
  prayer1 generate [options]
  prayer1 list [--source SOURCE] [--json]
  prayer1 read|lookup DOMAIN [--apex | --no-apex] [--json | --no-json]
  prayer1 -h
  prayer1 --help
  prayer1 --version

commands:
  generate
      Write prayer TXT records. Defaults: owner _prayer.<domain> (not apex),
      random bundled prayer, BIND zone syntax, one file per domain named
      <domain>.prayer1.bind, prefix {DEFAULT_PREFIX}, suffix {DEFAULT_SUFFIX},
      and --fit on. A runtime summary is printed to stdout.
  list
      List prayers from the bundled library, optionally overlaid with --source.
  read, lookup
      Read a live v=prayer1 TXT record. Unrelated TXT values, including SPF
      and v=prayer10, are ignored. This never modifies DNS.

global options:
  -h
      Concise help: compact usage and the essential options. This is the short
      listing. It does not replace --help.
  --help
      Full runtime documentation for every switch, default, and example.
      prayer1 --help describes the program. prayer1 generate --help,
      prayer1 list --help, and prayer1 read --help describe that command.
  --version
      Print prayer1 {__version__} and exit.

option pairs:
  Boolean generate, list, and read switches use --foo / --no-foo pairs.
  Later flags override earlier ones, which helps shell aliases and scripts.
  prayer1 generate --help marks the default side of every pair.

defaults for generate:
  Not apex. Records are published at _prayer.<domain> unless --apex is set.
  Random prayer. If --text, --stdin, --prayer, --random, and --wikisource are
  all omitted, prayers are chosen at random from the bundled library or
  --source. One domain gets one prayer. Several --domains values each get
  their own prayer, sampled without replacement when the library is large
  enough. --seed makes that choice reproducible.
  BIND file output. Format defaults to bind. Each domain is written to
  <domain>.prayer1.bind in the current directory, or in --outdir /
  --output-dir. Several --domains values produce several files.
  --fit is on. The TXT value is shortened to one 255-byte string when needed.
  Pass --no-fit to keep a longer split record.
  Prefix {DEFAULT_PREFIX} is added after v=prayer1 unless the prayer already
  starts with it. Disable with --no-prefix or --prefix "".
  Suffix {DEFAULT_SUFFIX} is appended unless the prayer already ends with
  Amen. or Amen (any case). Disable with --no-suffix or --suffix "".
  Runtime summary. Every generate run prints a stdout explanation of the
  prayer, prefix, suffix, fit result, target names, and output paths. When
  raw records go to stdout (--stdout or --output -), that summary goes to
  stderr so pipes stay clean.

examples:
  prayer1 generate --domain example.com
  prayer1 generate --domain example.com --prayer michael
  prayer1 generate --domains example.com example.net
  prayer1 generate --domains example.com,example.net --outdir zones
  prayer1 generate --domain example.com --apex --no-fit --stdout
  prayer1 list
  prayer1 read example.com

See prayer1 generate --help for every generate switch.
"""

GENERATE_FULL_HELP = f"""\
prayer1 generate

Write unsigned v=prayer1 TXT records. The tool writes files and never changes
DNS.

usage:
  prayer1 generate --domain DOMAIN [options]
  prayer1 generate --domains DOMAIN [DOMAIN ...] [options]

defaults:
  Owner name is _prayer.<domain>, not the zone apex (--no-apex).
  Prayer is chosen at random from the bundled library or --source when no
  --text, --stdin, --prayer, --random, or --wikisource is given. Several
  --domains values each receive their own random prayer.
  Output format is BIND. Files are named <domain>.prayer1.bind (--no-stdout).
  --fit is enabled.
  --pre-edns0 is off (--no-pre-edns0).
  Prefix is {DEFAULT_PREFIX}. Suffix is {DEFAULT_SUFFIX}
  A human-readable summary is printed to stdout.

option pairs:
  Boolean switches accept --foo and --no-foo. Later flags override earlier
  ones, so an alias can pass --apex and a later --no-apex restores the
  default owner. The same last-flag-wins rule applies to --prefix /
  --no-prefix and --suffix / --no-suffix. Each pair below marks (default)
  on the active side.

options:
  -h
      Concise help for generate: compact usage and essential options.
  --help
      This full generate documentation.
  --domain DOMAIN
      Domain that will publish the record. Repeat --domain for each domain.
      Names are lowercased and converted to IDNA A-labels.
  --domains DOMAIN [DOMAIN ...]
      One or more domains. Space-separated names and comma-separated lists
      are both accepted, and may be combined with --domain. Duplicate names
      are rejected. Each domain produces its own output file unless --output
      or --stdout asks for one combined stream. With random selection,
      including the default random prayer, each domain receives its own
      prayer. Sample without replacement when there are at least as many
      prayers as domains; otherwise cycle a shuffled library. --seed keeps
      the per-domain assignment reproducible. An explicit --prayer, --text,
      --stdin, or --wikisource is reused for every listed domain.
  --text TEXT
      Prayer text supplied on the command line. Mutually exclusive with
      --stdin, --prayer, --random, and --wikisource.
  --stdin / --no-stdin
      --stdin reads prayer text from standard input.
      --no-stdin (default) does not read standard input.
  --prayer PRAYER
      Id of a prayer from the bundled library or --source, for example
      michael.
  --random / --no-random
      --random chooses a random prayer from the bundled library or --source.
      This is also the default when no other prayer source is given. With
      several --domains values, each domain receives its own prayer.
      --no-random disables that default and requires --text, --stdin,
      --prayer, or --wikisource.
  --wikisource TITLE
      Fetch a Latin Wikisource page title, for example 'Angele Dei'. Mutually
      exclusive with --text, --stdin, --prayer, --random, and --source.
  --seed SEED
      Integer seed for random selection, including the default random prayer.
      Invalid when an explicit --prayer, --text, --stdin, or --wikisource is
      used.
  --prefix PREFIX / --no-prefix
      --prefix PREFIX (default: {DEFAULT_PREFIX}) is placed after v=prayer1.
      If the prayer text already starts with this prefix, it is not added
      again. Pass --prefix "" to disable the prefix.
      --no-prefix omits the prefix. Later flags override earlier ones, so
      --no-prefix --prefix INRI applies INRI and --prefix INRI --no-prefix
      disables the prefix.
  --suffix SUFFIX / --no-suffix
      --suffix SUFFIX (default: {DEFAULT_SUFFIX}) is appended to the prayer
      text. If the prayer already ends with Amen. or Amen, ignoring case,
      the suffix is not added again. Pass --suffix "" to disable the suffix.
      When --fit shortens the prayer, the active suffix is kept at the end.
      --no-suffix omits the suffix. Later flags override earlier ones.
  --source SOURCE
      Additional or override prayers from a local JSON file or HTTPS URL.
      Overlay is by prayer id.
  --apex / --no-apex
      --apex publishes at the zone apex <domain> instead of _prayer.<domain>.
      Prefer the default underscored name so apex TXT records such as SPF
      stay uncluttered. Combine with --pre-edns0 when the apex TXT RRset
      must stay inside a 512-byte UDP response.
      --no-apex (default) publishes at _prayer.<domain>.
  --pre-edns0 / --no-pre-edns0
      --pre-edns0 budgets the generated TXT record against the classic
      pre-EDNS0 512-byte DNS UDP response limit (RFC 1035). The estimated
      wire size is:
      12 B DNS header + Question (wire_len(owner) + 4 B) + compressed
      Answer TXT RR (12 B + 1 B per character-string length prefix).
      The single-string TXT budget is the bytes left under 512 after that
      overhead, and is never larger than 255. With --apex, also reserve
      180 B of headroom for typical existing apex TXT records such as SPF
      plus a verification TXT. When --fit is on (the default), the prayer
      is shortened to that TXT budget while keeping v=prayer1, +JMJ+, and
      Amen. when those affixes are active. When --no-fit is set and the
      estimated response exceeds 512 bytes, generate fails with the TXT
      byte count and the --pre-edns0 budget. The runtime summary reports
      the TXT byte length, estimated wire size, and remaining margin to
      512 B.
      --no-pre-edns0 (default) uses the ordinary 255-byte --fit budget.
  --ascii-fold / --no-ascii-fold
      --ascii-fold transliterates accents and ligatures to ASCII before the
      printable-ASCII check.
      --no-ascii-fold (default) rejects non-ASCII prayer text.
  --fit / --no-fit
      --fit (default) shortens the prayer so the full v=prayer1 value fits
      in one 255-byte TXT character-string. Shortening is deterministic:
      first stanza, then sentence, then clause, then a word boundary plus
      ellipsis. An active suffix such as {DEFAULT_SUFFIX} is preserved.
      --no-fit allows a value longer than 255 bytes. The value is still
      split across TXT character-strings, and a stderr warning is printed.
  --format {{bind,csv,json}}
      Output format. Default: bind.
  --cf-comments / --no-cf-comments
      --cf-comments adds Cloudflare comments, the cf_tags= trailer, and TTL 1
      unless --ttl is set. BIND comments stay inline after ';'. JSON uses a
      comment field. CSV adds a comment column.
      --no-cf-comments (default) writes plain records.
  --comment-lang {{en,sv}}
      Language for Cloudflare comments. Default: en.
  --ttl TTL
      TTL override. Default 3600, or 1 with --cf-comments. Must be zero or
      positive.
  --outdir OUTDIR
  --output-dir OUTDIR
      Write one file per domain into this directory. Created if missing.
      BIND files are named <domain>.prayer1.bind. Cannot be combined with
      --output or --stdout.
  --output OUTPUT
  -o OUTPUT
      Write combined output to this file instead of the default per-domain
      files. Use --output - or -o - to write raw records to stdout. Cannot
      be combined with --outdir or --output-dir.
  --stdout / --no-stdout
      --stdout writes raw record output to stdout. The runtime summary then
      goes to stderr so piping still works. Cannot be combined with
      --output, --outdir, or --output-dir.
      --no-stdout (default) writes BIND or other files.

output files:
  Default BIND name: <domain>.prayer1.bind
  CSV: <domain>.prayer1.csv
  JSON: <domain>.prayer1.json
  If a domain were omitted, the fallback name would be prayer1.bind; generate
  still requires --domain or --domains.

runtime summary:
  On every normal generate run, stdout explains which prayer was selected
  and whether it was random, whether --fit shortened the text, the final TXT
  byte count, the prefix and suffix, the target DNS names, and every file
  written. With several --domains values, the summary lists each domain's
  prayer, fit result, and output file. --pre-edns0 also reports the TXT
  byte length, estimated UDP wire size, and remaining margin to 512 B.
  -h, --help, --version, and list/read do not print this summary.

examples:
  prayer1 generate --domain example.com
  prayer1 generate --domain example.com --prayer michael
  prayer1 generate --domain example.com --random --seed 1
  prayer1 generate --domain example.com --text "Kyrie, eleison." --no-prefix --no-suffix
  prayer1 generate --domains example.com example.net --cf-comments --outdir zones
  prayer1 generate --domains example.com example.net --random --seed 1
  prayer1 generate --domain example.com --stdout
  prayer1 generate --domain example.com --apex --pre-edns0
  prayer1 generate --domain example.com --apex --no-fit
"""

LIST_FULL_HELP = """\
prayer1 list

List available prayers.

usage:
  prayer1 list [--source SOURCE] [--json]

options:
  -h
      Concise help for list.
  --help
      This full list documentation.
  --source SOURCE
      Additional or override prayers from a local JSON file or HTTPS URL.
      Bundled prayers are loaded first; matching ids from --source replace
      them.
  --json / --no-json
      --json prints the prayer list as JSON, including id, lang, title,
      bytes, and optional source and attribution.
      --no-json (default) prints a text table.

examples:
  prayer1 list
  prayer1 list --json
  prayer1 list --source prayers.json
"""

READ_FULL_HELP = """\
prayer1 read
prayer1 lookup

Read a live prayer TXT record. This never changes DNS.

usage:
  prayer1 read DOMAIN [--apex] [--json]
  prayer1 lookup DOMAIN [--apex] [--json]

options:
  -h
      Concise help for read.
  --help
      This full read documentation.
  DOMAIN
      Domain to query, for example example.com. The default owner is
      _prayer.<domain>.
  --apex / --no-apex
      --apex queries the zone apex instead of _prayer.<domain>.
      --no-apex (default) queries _prayer.<domain>.
  --json / --no-json
      --json prints the lookup result as JSON, including owner, text, byte
      length, character-string count, rcode, and the DNSSEC AD flag.
      --no-json (default) prints a text summary.

behaviour:
  Unrelated TXT records at the same name are ignored, including SPF and
  v=prayer10. A bare v=prayer1 value with empty prayer text is ignored.
  More than one v=prayer1 record at the name is rejected as ambiguous.

examples:
  prayer1 read example.com
  prayer1 lookup example.com --json
  prayer1 read example.com --apex
"""

SHORT_HELP = {
	"root": ROOT_SHORT_HELP,
	"generate": GENERATE_SHORT_HELP,
	"list": LIST_SHORT_HELP,
	"read": READ_SHORT_HELP,
}

FULL_HELP = {
	"root": ROOT_FULL_HELP,
	"generate": GENERATE_FULL_HELP,
	"list": LIST_FULL_HELP,
	"read": READ_FULL_HELP,
}


def help_topic(argv: list[str]) -> str:
	"""Return the help topic for a command line that includes --help or -h."""
	commands = {"generate": "generate", "list": "list", "read": "read", "lookup": "read"}
	for item in argv:
		if item in commands:
			return commands[item]
		if item in {"-h", "--help"}:
			return "root"
	return "root"


def wants_full_help(argv: list[str]) -> bool:
	return "--help" in argv


def wants_short_help(argv: list[str]) -> bool:
	return "-h" in argv and "--help" not in argv
