"""Command-line interface for prayer1."""

from __future__ import annotations

import argparse
import json
import random
import sys

from prayer1 import __version__
from prayer1.codec import MAX_TXT_STRING, ascii_fold, prayer_text_from_value, prepare_text
from prayer1.dnslookup import query_txt
from prayer1.domains import normalize_domain, record_name
from prayer1.errors import PrayerError
from prayer1.output import (
	CLOUDFLARE_TTL,
	DEFAULT_TTL,
	FORMATS,
	make_records,
	render,
	write_output_file,
	write_per_domain,
)
from prayer1.records import build_prayer_record, select_prayer_record
from prayer1.shorten import fits_single_txt_string, overflow_warning, shorten_prayer_text
from prayer1.sources import load_prayers, prayer_by_id
from prayer1.wikisource import fetch_wikisource_text


def build_parser() -> argparse.ArgumentParser:
	parser = argparse.ArgumentParser(
		prog="prayer1",
		description=(
			"Generate and read unsigned prayer DNS TXT records. "
			"The tool writes files and reads DNS. It never changes DNS."
		),
	)
	parser.add_argument("--version", action="version", version=f"prayer1 {__version__}")
	sub = parser.add_subparsers(dest="command", required=True)

	generate = sub.add_parser("generate", help="write prayer TXT records")
	generate.add_argument(
		"--domain",
		action="append",
		dest="domain",
		help="domain that will publish the record; repeat for each domain",
	)
	generate.add_argument(
		"--domains",
		help="comma-separated domains, as an alternative to repeating --domain",
	)
	source = generate.add_mutually_exclusive_group(required=True)
	source.add_argument("--text", help="prayer text supplied on the command line")
	source.add_argument(
		"--stdin",
		action="store_true",
		help="read prayer text from standard input",
	)
	source.add_argument("--prayer", help="id of a prayer from the bundled library or --source")
	source.add_argument(
		"--random",
		action="store_true",
		help="choose a random prayer from the bundled library or --source",
	)
	source.add_argument(
		"--wikisource",
		metavar="TITLE",
		help="fetch a Latin Wikisource page title, for example 'Angele Dei'",
	)
	generate.add_argument(
		"--seed",
		type=int,
		help="seed for --random, so tests can reproduce the choice",
	)
	generate.add_argument(
		"--prefix",
		help='optional prefix placed after v=prayer1, for example "+JMJ+"',
	)
	generate.add_argument(
		"--source",
		help="additional or override prayers from a local JSON file or HTTPS URL",
	)
	generate.add_argument(
		"--apex",
		action="store_true",
		help="publish at the zone apex instead of _prayer.<domain>",
	)
	generate.add_argument(
		"--ascii-fold",
		action="store_true",
		help="transliterate accents and ligatures to ASCII",
	)
	generate.add_argument(
		"--fit",
		action="store_true",
		help="shorten the prayer so the TXT value fits in one 255-byte string",
	)
	generate.add_argument(
		"--format",
		choices=FORMATS,
		default="bind",
		help="output format (default: bind)",
	)
	generate.add_argument(
		"--cf-comments",
		action="store_true",
		help="add Cloudflare comments, tags trailer, and TTL 1",
	)
	generate.add_argument(
		"--comment-lang",
		choices=("en", "sv"),
		default="en",
		help="language for Cloudflare comments (default: en)",
	)
	generate.add_argument(
		"--ttl",
		type=int,
		help="TTL override; default 3600, or 1 with --cf-comments",
	)
	generate.add_argument(
		"--outdir",
		help="write one file per domain, because Cloudflare imports one zone at a time",
	)
	generate.add_argument(
		"--output",
		help="write combined output to this file instead of stdout",
	)

	listing = sub.add_parser("list", help="list available prayers")
	listing.add_argument(
		"--source",
		help="additional or override prayers from a local JSON file or HTTPS URL",
	)
	listing.add_argument("--json", action="store_true", help="print the prayer list as JSON")

	read = sub.add_parser(
		"read",
		aliases=["lookup"],
		help="read a live prayer TXT record; never changes DNS",
	)
	read.add_argument("domain", help="domain to query, for example example.com")
	read.add_argument(
		"--apex",
		action="store_true",
		help="query the zone apex instead of _prayer.<domain>",
	)
	read.add_argument("--json", action="store_true", help="print the lookup result as JSON")

	return parser


def collect_domains(args: argparse.Namespace) -> list[str]:
	raw: list[str] = []
	if args.domain:
		raw.extend(args.domain)
	if args.domains:
		raw.extend(part.strip() for part in args.domains.split(","))
	if not raw:
		raise PrayerError("generate requires --domain or --domains")
	normalized: list[str] = []
	seen: set[str] = set()
	for item in raw:
		if not item:
			raise PrayerError("domain list contains an empty domain")
		domain = normalize_domain(item)
		if domain in seen:
			raise PrayerError(f"duplicate domain: {domain}")
		seen.add(domain)
		normalized.append(domain)
	return normalized


def resolve_prayer_text(args: argparse.Namespace) -> str:
	if args.seed is not None and not args.random:
		raise PrayerError("--seed is only valid with --random")
	if args.wikisource and args.source:
		raise PrayerError("choose either --wikisource or --source, not both")
	if args.text is not None:
		return args.text
	if args.stdin:
		return sys.stdin.read()
	if args.wikisource:
		return fetch_wikisource_text(args.wikisource)
	prayers = load_prayers(args.source)
	if args.prayer:
		return prayer_by_id(prayers, args.prayer).text
	rng = random.Random(args.seed) if args.seed is not None else random.Random()
	return rng.choice(prayers).text


def _fit_or_warn(
	text: str,
	*,
	prefix: str | None,
	ascii_fold_enabled: bool,
	fit: bool,
) -> str:
	measured = ascii_fold(text) if ascii_fold_enabled else text
	prepared_prefix = None
	if prefix is not None:
		prepared_prefix = prepare_text(prefix, ascii_fold_enabled=ascii_fold_enabled, what="prefix")
	try:
		measured.encode("ascii")
		if prepared_prefix is not None:
			prepared_prefix.encode("ascii")
	except UnicodeEncodeError:
		return text
	if fit:
		short = shorten_prayer_text(measured, prefix=prepared_prefix)
		if not fits_single_txt_string(measured, prepared_prefix):
			fitted = build_prayer_record(short, prefix=prepared_prefix, ascii_fold=False)
			fitted_len = len(fitted.encode("ascii"))
			print(
				f"note: --fit shortened the TXT value to {fitted_len} / {MAX_TXT_STRING} bytes",
				file=sys.stderr,
			)
		return short
	if not fits_single_txt_string(measured, prepared_prefix):
		print(overflow_warning(measured, prefix=prepared_prefix), file=sys.stderr)
	return text


def resolve_ttl(args: argparse.Namespace) -> int:
	if args.ttl is not None:
		ttl = args.ttl
	elif args.cf_comments:
		ttl = CLOUDFLARE_TTL
	else:
		ttl = DEFAULT_TTL
	if ttl < 0:
		raise PrayerError("TTL must be zero or positive")
	return ttl


def cmd_generate(args: argparse.Namespace) -> int:
	if args.output and args.outdir:
		raise PrayerError("choose either --output or --outdir, not both")
	domains = collect_domains(args)
	text = resolve_prayer_text(args)
	text = _fit_or_warn(text, prefix=args.prefix, ascii_fold_enabled=args.ascii_fold, fit=args.fit)
	value = build_prayer_record(text, prefix=args.prefix, ascii_fold=args.ascii_fold)
	ttl = resolve_ttl(args)
	if args.apex:
		print(
			"note: writing the prayer TXT at the zone apex; "
			"_prayer.<domain> is recommended to keep the apex clear of extra TXT records",
			file=sys.stderr,
		)
	records = make_records(
		domains,
		value,
		ttl,
		apex=args.apex,
		cf_comments=args.cf_comments,
		comment_lang=args.comment_lang,
	)
	if args.outdir:
		written = write_per_domain(records, args.format, args.cf_comments, args.outdir)
		for path in written:
			print(path)
		return 0
	output = render(records, args.format, args.cf_comments)
	if args.output:
		write_output_file(args.output, output)
	else:
		sys.stdout.write(output)
	return 0


def cmd_list(args: argparse.Namespace) -> int:
	prayers = load_prayers(args.source)
	if args.json:
		payload = []
		for item in prayers:
			entry = {
				"id": item.id,
				"lang": item.lang,
				"title": item.title,
				"bytes": item.byte_length,
			}
			if item.source:
				entry["source"] = item.source
			if item.attribution:
				entry["attribution"] = item.attribution
			payload.append(entry)
		sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
		return 0
	id_width = max(len("id"), max(len(item.id) for item in prayers))
	lang_width = max(len("lang"), max(len(item.lang) for item in prayers))
	bytes_width = max(len("bytes"), max(len(str(item.byte_length)) for item in prayers))
	print(f"{'id':<{id_width}}  {'lang':<{lang_width}}  {'bytes':>{bytes_width}}  title")
	for item in prayers:
		print(
			f"{item.id:<{id_width}}  {item.lang:<{lang_width}}  "
			f"{item.byte_length:>{bytes_width}}  {item.title}"
		)
	return 0


def cmd_read(args: argparse.Namespace) -> int:
	domain = normalize_domain(args.domain)
	owner = record_name(domain, apex=args.apex)
	result = query_txt(owner)
	values = [item.value for item in result.records]
	try:
		value = select_prayer_record(values, owner)
	except PrayerError:
		if args.json:
			payload = {
				"domain": domain,
				"owner": owner,
				"found": False,
				"rcode": result.rcode,
				"dnssec_ad": result.dnssec_ad,
			}
			sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
		raise
	matched = next(item for item in result.records if item.value == value)
	text = prayer_text_from_value(value)
	payload = {
		"domain": domain,
		"owner": owner,
		"found": True,
		"value": value,
		"text": text,
		"bytes": len(value.encode("utf-8")),
		"chunks": matched.chunks,
		"dnssec_ad": result.dnssec_ad,
		"rcode": result.rcode,
	}
	if args.json:
		sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
		return 0
	print(f"owner: {owner}")
	print(f"text: {text}")
	print(f"bytes: {payload['bytes']}")
	print(f"chunks: {payload['chunks']}")
	print(f"dnssec_ad: {'yes' if result.dnssec_ad else 'no'}")
	return 0


def main(argv: list[str] | None = None) -> int:
	parser = build_parser()
	args = parser.parse_args(argv)
	try:
		if args.command == "generate":
			return cmd_generate(args)
		if args.command == "list":
			return cmd_list(args)
		if args.command in ("read", "lookup"):
			return cmd_read(args)
		parser.error("unknown command")
		return 2
	except PrayerError as exc:
		print(f"error: {exc}", file=sys.stderr)
		return 2 if args.command != "read" and args.command != "lookup" else 1


if __name__ == "__main__":
	raise SystemExit(main())
