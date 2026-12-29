"""Command-line interface for prayer1."""

from __future__ import annotations

import argparse
import json
import random
import sys
from dataclasses import dataclass
from pathlib import Path

from prayer1 import __version__
from prayer1.affix import (
	DEFAULT_PREFIX,
	DEFAULT_SUFFIX,
	apply_suffix,
	text_starts_with_prefix,
)
from prayer1.codec import (
	MAX_TXT_STRING,
	ascii_fold,
	collapse_whitespace,
	prayer_text_from_value,
	prepare_text,
)
from prayer1.dnslookup import query_txt
from prayer1.domains import normalize_domain, record_name
from prayer1.errors import PrayerError
from prayer1.helptext import FULL_HELP, SHORT_HELP, help_topic, wants_full_help, wants_short_help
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
from prayer1.sources import Prayer, load_prayers, prayer_by_id
from prayer1.wikisource import fetch_wikisource_text


@dataclass(frozen=True)
class PrayerChoice:
	text: str
	source: str
	random: bool
	prayer_id: str | None = None
	title: str | None = None


@dataclass(frozen=True)
class FitResult:
	text: str
	shortened: bool
	byte_length: int


def build_parser() -> argparse.ArgumentParser:
	parser = argparse.ArgumentParser(
		prog="prayer1",
		description=(
			"Generate and read unsigned prayer DNS TXT records. "
			"The tool writes files and reads DNS. It never changes DNS."
		),
		add_help=False,
	)
	parser.add_argument("-h", action="store_true", help=argparse.SUPPRESS)
	parser.add_argument("--help", action="store_true", help=argparse.SUPPRESS)
	parser.add_argument("--version", action="version", version=f"prayer1 {__version__}")
	sub = parser.add_subparsers(dest="command", required=True)

	generate = sub.add_parser("generate", help="write prayer TXT records", add_help=False)
	generate.add_argument("-h", action="store_true", help=argparse.SUPPRESS)
	generate.add_argument("--help", action="store_true", help=argparse.SUPPRESS)
	generate.add_argument(
		"--domain",
		action="append",
		dest="domain",
		help="domain that will publish the record; repeat for each domain",
	)
	generate.add_argument(
		"--domains",
		nargs="+",
		help="one or more domains; comma-separated lists are also accepted",
	)
	source = generate.add_mutually_exclusive_group(required=False)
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
		help="seed for random prayer selection, so tests can reproduce the choice",
	)
	generate.add_argument(
		"--prefix",
		help=f'prefix placed after v=prayer1 (default: "{DEFAULT_PREFIX}")',
	)
	generate.add_argument(
		"--no-prefix",
		action="store_true",
		help="omit the default prefix",
	)
	generate.add_argument(
		"--suffix",
		help=f'suffix appended to the prayer text (default: "{DEFAULT_SUFFIX}")',
	)
	generate.add_argument(
		"--no-suffix",
		action="store_true",
		help="omit the default suffix",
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
		dest="fit",
		action="store_true",
		default=True,
		help="shorten the prayer so the TXT value fits in one 255-byte string",
	)
	generate.add_argument(
		"--no-fit",
		dest="fit",
		action="store_false",
		help="allow a TXT value longer than 255 bytes",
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
		"--output-dir",
		dest="outdir",
		help="write one file per domain, because Cloudflare imports one zone at a time",
	)
	generate.add_argument(
		"--output",
		"-o",
		help="write combined output to this file; use - for stdout",
	)
	generate.add_argument(
		"--stdout",
		action="store_true",
		help="write raw record output to stdout instead of a file",
	)

	listing = sub.add_parser("list", help="list available prayers", add_help=False)
	listing.add_argument("-h", action="store_true", help=argparse.SUPPRESS)
	listing.add_argument("--help", action="store_true", help=argparse.SUPPRESS)
	listing.add_argument(
		"--source",
		help="additional or override prayers from a local JSON file or HTTPS URL",
	)
	listing.add_argument("--json", action="store_true", help="print the prayer list as JSON")

	read = sub.add_parser(
		"read",
		aliases=["lookup"],
		help="read a live prayer TXT record; never changes DNS",
		add_help=False,
	)
	read.add_argument("-h", action="store_true", help=argparse.SUPPRESS)
	read.add_argument("--help", action="store_true", help=argparse.SUPPRESS)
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
		for item in args.domains:
			raw.extend(part.strip() for part in item.split(","))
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


def _explicit_prayer_source(args: argparse.Namespace) -> bool:
	return bool(args.text is not None or args.stdin or args.prayer or args.wikisource)


def resolve_prayer_choice(args: argparse.Namespace) -> PrayerChoice:
	random_requested = bool(args.random) or not _explicit_prayer_source(args)
	if args.seed is not None and not random_requested:
		raise PrayerError("--seed is only valid with random prayer selection")
	if args.wikisource and args.source:
		raise PrayerError("choose either --wikisource or --source, not both")
	if args.text is not None:
		return PrayerChoice(text=args.text, source="--text", random=False)
	if args.stdin:
		return PrayerChoice(text=sys.stdin.read(), source="--stdin", random=False)
	if args.wikisource:
		return PrayerChoice(
			text=fetch_wikisource_text(args.wikisource),
			source=f"--wikisource {args.wikisource}",
			random=False,
			title=args.wikisource,
		)
	prayers = load_prayers(args.source)
	if args.prayer:
		chosen = prayer_by_id(prayers, args.prayer)
		return PrayerChoice(
			text=chosen.text,
			source=f"--prayer {chosen.id}",
			random=False,
			prayer_id=chosen.id,
			title=chosen.title,
		)
	rng = random.Random(args.seed) if args.seed is not None else random.Random()
	chosen: Prayer = rng.choice(prayers)
	return PrayerChoice(
		text=chosen.text,
		source="random",
		random=True,
		prayer_id=chosen.id,
		title=chosen.title,
	)


def resolve_prefix(args: argparse.Namespace) -> str | None:
	if args.no_prefix and args.prefix is not None:
		raise PrayerError("choose either --prefix or --no-prefix, not both")
	if args.no_prefix:
		return None
	if args.prefix is None:
		return DEFAULT_PREFIX
	collapsed = collapse_whitespace(args.prefix)
	return collapsed or None


def resolve_suffix(args: argparse.Namespace) -> str | None:
	if args.no_suffix and args.suffix is not None:
		raise PrayerError("choose either --suffix or --no-suffix, not both")
	if args.no_suffix:
		return None
	if args.suffix is None:
		return DEFAULT_SUFFIX
	collapsed = collapse_whitespace(args.suffix)
	return collapsed or None


def _fit_or_warn(
	text: str,
	*,
	prefix: str | None,
	suffix: str | None,
	ascii_fold_enabled: bool,
	fit: bool,
) -> FitResult:
	measured = ascii_fold(text) if ascii_fold_enabled else text
	prepared_prefix = None
	if prefix is not None:
		prepared_prefix = prepare_text(prefix, ascii_fold_enabled=ascii_fold_enabled, what="prefix")
	prepared_suffix = None
	if suffix is not None:
		prepared_suffix = prepare_text(suffix, ascii_fold_enabled=ascii_fold_enabled, what="suffix")
	try:
		measured.encode("ascii")
		if prepared_prefix is not None:
			prepared_prefix.encode("ascii")
		if prepared_suffix is not None:
			prepared_suffix.encode("ascii")
	except UnicodeEncodeError:
		return FitResult(text=text, shortened=False, byte_length=0)
	if fit:
		short = shorten_prayer_text(measured, prefix=prepared_prefix, suffix=prepared_suffix)
		shortened = not fits_single_txt_string(measured, prepared_prefix)
		fitted = build_prayer_record(short, prefix=prepared_prefix, ascii_fold=False)
		return FitResult(
			text=short,
			shortened=shortened,
			byte_length=len(fitted.encode("ascii")),
		)
	if not fits_single_txt_string(measured, prepared_prefix):
		print(overflow_warning(measured, prefix=prepared_prefix), file=sys.stderr)
	value = build_prayer_record(measured, prefix=prepared_prefix, ascii_fold=ascii_fold_enabled)
	return FitResult(
		text=text,
		shortened=False,
		byte_length=len(value.encode("ascii")),
	)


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


def _wants_stdout(args: argparse.Namespace) -> bool:
	return bool(args.stdout or args.output == "-")


def _output_dir(args: argparse.Namespace) -> str | None:
	return args.outdir


def _print_help(topic: str, *, full: bool) -> int:
	text = FULL_HELP[topic] if full else SHORT_HELP[topic]
	sys.stdout.write(text if text.endswith("\n") else text + "\n")
	return 0


def _generate_summary(
	*,
	choice: PrayerChoice,
	prefix: str | None,
	prefix_already_present: bool,
	suffix: str | None,
	suffix_added: bool,
	suffix_already_present: bool,
	fit_enabled: bool,
	fit_result: FitResult,
	domains: list[str],
	apex: bool,
	written: list[str],
	raw_stdout: bool,
	fmt: str,
) -> str:
	lines = ["Generated prayer TXT record(s)."]
	if choice.random:
		label = choice.prayer_id or "a bundled prayer"
		title = f" ({choice.title})" if choice.title else ""
		lines.append(f"Prayer: {label}{title}, chosen at random.")
	elif choice.prayer_id:
		title = f" ({choice.title})" if choice.title else ""
		lines.append(f"Prayer: {choice.prayer_id}{title}, selected with --prayer.")
	else:
		lines.append(f"Prayer: supplied with {choice.source}.")
	if prefix:
		if prefix_already_present:
			lines.append(f"Prefix: {prefix} (already present in the prayer; not added again).")
		else:
			lines.append(f"Prefix: {prefix}.")
	else:
		lines.append("Prefix: none.")
	if suffix:
		if suffix_already_present:
			lines.append(f"Suffix: {suffix} (already present in the prayer; not added again).")
		elif suffix_added:
			lines.append(f"Suffix: {suffix} (appended).")
		else:
			lines.append(f"Suffix: {suffix}.")
	else:
		lines.append("Suffix: none.")
	if fit_enabled:
		if fit_result.shortened:
			lines.append(
				f"Fit: on; shortened the TXT value to {fit_result.byte_length} / {MAX_TXT_STRING} bytes."
			)
		else:
			lines.append(
				f"Fit: on; TXT value is {fit_result.byte_length} / {MAX_TXT_STRING} bytes "
				"(no shortening needed)."
			)
	else:
		lines.append(
			f"Fit: off; TXT value is {fit_result.byte_length} bytes"
			+ (f" and exceeds {MAX_TXT_STRING} bytes." if fit_result.byte_length > MAX_TXT_STRING else ".")
		)
	owners = [record_name(domain, apex=apex) for domain in domains]
	if apex:
		lines.append("Target: zone apex " + ", ".join(owners) + ".")
	elif len(owners) == 1:
		lines.append(f"Target: {owners[0]}.")
	else:
		lines.append("Targets: " + ", ".join(owners) + ".")
	if raw_stdout:
		lines.append(f"Output: raw {fmt} written to stdout.")
	elif len(written) == 1:
		lines.append(f"Wrote: {written[0]}")
	else:
		lines.append("Wrote:")
		lines.extend(f"  {path}" for path in written)
	return "\n".join(lines) + "\n"


def cmd_generate(args: argparse.Namespace) -> int:
	if args.output and args.outdir:
		raise PrayerError("choose either --output or --outdir, not both")
	if args.stdout and (args.output or args.outdir):
		raise PrayerError("choose either --stdout or a file output option, not both")
	domains = collect_domains(args)
	choice = resolve_prayer_choice(args)
	prefix = resolve_prefix(args)
	suffix = resolve_suffix(args)
	prefix_already_present = bool(prefix and text_starts_with_prefix(choice.text, prefix))
	record_prefix = None if prefix_already_present else prefix
	text, suffix_added, suffix_already_present = apply_suffix(choice.text, suffix)
	fit_result = _fit_or_warn(
		text,
		prefix=record_prefix,
		suffix=suffix,
		ascii_fold_enabled=args.ascii_fold,
		fit=args.fit,
	)
	value = build_prayer_record(
		fit_result.text,
		prefix=record_prefix,
		ascii_fold=args.ascii_fold,
	)
	if fit_result.byte_length == 0:
		fit_result = FitResult(
			text=fit_result.text,
			shortened=fit_result.shortened,
			byte_length=len(value.encode("ascii")),
		)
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
	raw_stdout = _wants_stdout(args)
	written: list[str] = []
	if raw_stdout:
		sys.stdout.write(render(records, args.format, args.cf_comments))
	elif args.output:
		output = render(records, args.format, args.cf_comments)
		write_output_file(args.output, output)
		written.append(str(Path(args.output)))
	else:
		outdir = _output_dir(args) or "."
		paths = write_per_domain(records, args.format, args.cf_comments, outdir)
		written.extend(str(path) for path in paths)
	summary = _generate_summary(
		choice=choice,
		prefix=prefix,
		prefix_already_present=prefix_already_present,
		suffix=suffix,
		suffix_added=suffix_added,
		suffix_already_present=suffix_already_present,
		fit_enabled=args.fit,
		fit_result=fit_result,
		domains=domains,
		apex=args.apex,
		written=written,
		raw_stdout=raw_stdout,
		fmt=args.format,
	)
	print(summary, end="", file=sys.stderr if raw_stdout else sys.stdout)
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
	raw = list(sys.argv[1:] if argv is None else argv)
	if wants_full_help(raw):
		return _print_help(help_topic(raw), full=True)
	if wants_short_help(raw):
		return _print_help(help_topic(raw), full=False)
	parser = build_parser()
	args = parser.parse_args(raw)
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
