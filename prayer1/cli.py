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
from prayer1.budget import (
	PRE_EDNS0_UDP_LIMIT,
	PreEdns0Budget,
	pre_edns0_budget,
	pre_edns0_overflow_error,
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
	Record,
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
	txt_budget: int = MAX_TXT_STRING


@dataclass(frozen=True)
class DomainPlan:
	domain: str
	owner: str
	choice: PrayerChoice
	prefix_already_present: bool
	suffix_added: bool
	suffix_already_present: bool
	fit_result: FitResult
	value: str
	budget: PreEdns0Budget | None
	wire_size: int | None
	wire_margin: int | None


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
	generate.add_argument("--text", help="prayer text supplied on the command line")
	generate.add_argument(
		"--stdin",
		action=argparse.BooleanOptionalAction,
		default=False,
		help="read prayer text from standard input",
	)
	generate.add_argument("--prayer", help="id of a prayer from the bundled library or --source")
	generate.add_argument(
		"--random",
		action=argparse.BooleanOptionalAction,
		default=None,
		help="choose a random prayer from the bundled library or --source",
	)
	generate.add_argument(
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
		action=argparse.BooleanOptionalAction,
		default=False,
		help="publish at the zone apex instead of _prayer.<domain>",
	)
	generate.add_argument(
		"--pre-edns0",
		action=argparse.BooleanOptionalAction,
		default=False,
		help="budget the TXT record against the classic 512-byte DNS UDP limit",
	)
	generate.add_argument(
		"--ascii-fold",
		action=argparse.BooleanOptionalAction,
		default=False,
		help="transliterate accents and ligatures to ASCII",
	)
	generate.add_argument(
		"--fit",
		action=argparse.BooleanOptionalAction,
		default=True,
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
		action=argparse.BooleanOptionalAction,
		default=False,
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
		action=argparse.BooleanOptionalAction,
		default=False,
		help="write raw record output to stdout instead of a file",
	)

	listing = sub.add_parser("list", help="list available prayers", add_help=False)
	listing.add_argument("-h", action="store_true", help=argparse.SUPPRESS)
	listing.add_argument("--help", action="store_true", help=argparse.SUPPRESS)
	listing.add_argument(
		"--source",
		help="additional or override prayers from a local JSON file or HTTPS URL",
	)
	listing.add_argument(
		"--json",
		action=argparse.BooleanOptionalAction,
		default=False,
		help="print the prayer list as JSON",
	)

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
		action=argparse.BooleanOptionalAction,
		default=False,
		help="query the zone apex instead of _prayer.<domain>",
	)
	read.add_argument(
		"--json",
		action=argparse.BooleanOptionalAction,
		default=False,
		help="print the lookup result as JSON",
	)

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


def _active_prayer_sources(args: argparse.Namespace) -> list[str]:
	sources: list[str] = []
	if args.text is not None:
		sources.append("--text")
	if args.stdin:
		sources.append("--stdin")
	if args.prayer:
		sources.append("--prayer")
	if args.random is True:
		sources.append("--random")
	if args.wikisource:
		sources.append("--wikisource")
	return sources


def _random_requested(args: argparse.Namespace) -> bool:
	if args.random is False:
		return False
	if args.random is True:
		return True
	return not _explicit_prayer_source(args)


def _validate_prayer_sources(args: argparse.Namespace) -> None:
	sources = _active_prayer_sources(args)
	if len(sources) > 1:
		raise PrayerError("choose only one of --text, --stdin, --prayer, --random, or --wikisource")
	if args.random is False and not _explicit_prayer_source(args):
		raise PrayerError("--no-random requires --text, --stdin, --prayer, or --wikisource")
	if args.wikisource and args.source:
		raise PrayerError("choose either --wikisource or --source, not both")


def resolve_prayer_choice(args: argparse.Namespace) -> PrayerChoice:
	_validate_prayer_sources(args)
	random_requested = _random_requested(args)
	if args.seed is not None and not random_requested:
		raise PrayerError("--seed is only valid with random prayer selection")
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
	chosen = _choose_random_prayers(prayers, 1, args.seed)[0]
	return _choice_from_prayer(chosen)


def _choice_from_prayer(chosen: Prayer) -> PrayerChoice:
	return PrayerChoice(
		text=chosen.text,
		source="random",
		random=True,
		prayer_id=chosen.id,
		title=chosen.title,
	)


def _choose_random_prayers(prayers: list[Prayer], count: int, seed: int | None) -> list[Prayer]:
	"""Pick prayers for one or more domains.

	A single domain uses Random.choice so existing --seed results stay stable.
	Several domains are sampled without replacement when enough prayers exist,
	otherwise a shuffled library is cycled.
	"""
	if count < 1:
		raise PrayerError("random prayer selection requires at least one domain")
	if not prayers:
		raise PrayerError("prayer library is empty")
	rng = random.Random(seed) if seed is not None else random.Random()
	if count == 1:
		return [rng.choice(prayers)]
	if count <= len(prayers):
		return rng.sample(prayers, count)
	shuffled = list(prayers)
	rng.shuffle(shuffled)
	return [shuffled[index % len(shuffled)] for index in range(count)]


def resolve_prayer_choices(args: argparse.Namespace, domains: list[str]) -> list[PrayerChoice]:
	"""Return one prayer choice per domain.

	An explicit --text, --stdin, --prayer, or --wikisource is reused for every
	domain. Random selection, including the default when no source is given,
	assigns each domain its own prayer.
	"""
	_validate_prayer_sources(args)
	random_requested = _random_requested(args)
	if args.seed is not None and not random_requested:
		raise PrayerError("--seed is only valid with random prayer selection")
	if not random_requested or len(domains) == 1:
		choice = resolve_prayer_choice(args)
		return [choice] * len(domains)
	prayers = load_prayers(args.source)
	chosen = _choose_random_prayers(prayers, len(domains), args.seed)
	return [_choice_from_prayer(item) for item in chosen]


def _option_matches(item: str, flag: str) -> bool:
	return item == flag or item.startswith(flag + "=")


def last_paired_flag(argv: list[str], positive: str, negative: str) -> str | None:
	"""Return the last --foo or --no-foo flag in argv, if any."""
	last: str | None = None
	for item in argv:
		if item == "--":
			break
		if _option_matches(item, positive) or item == negative:
			last = negative if item == negative else positive
	return last


def resolve_prefix(args: argparse.Namespace, argv: list[str] | None = None) -> str | None:
	last = last_paired_flag(argv or [], "--prefix", "--no-prefix")
	if last == "--no-prefix" or (last is None and args.no_prefix and args.prefix is None):
		return None
	if args.prefix is None:
		return DEFAULT_PREFIX
	collapsed = collapse_whitespace(args.prefix)
	return collapsed or None


def resolve_suffix(args: argparse.Namespace, argv: list[str] | None = None) -> str | None:
	last = last_paired_flag(argv or [], "--suffix", "--no-suffix")
	if last == "--no-suffix" or (last is None and args.no_suffix and args.suffix is None):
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
	max_txt_bytes: int = MAX_TXT_STRING,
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
		return FitResult(text=text, shortened=False, byte_length=0, txt_budget=max_txt_bytes)
	if fit:
		short = shorten_prayer_text(
			measured,
			prefix=prepared_prefix,
			suffix=prepared_suffix,
			max_txt_bytes=max_txt_bytes,
		)
		shortened = not fits_single_txt_string(measured, prepared_prefix, max_txt_bytes)
		fitted = build_prayer_record(short, prefix=prepared_prefix, ascii_fold=False)
		return FitResult(
			text=short,
			shortened=shortened,
			byte_length=len(fitted.encode("ascii")),
			txt_budget=max_txt_bytes,
		)
	if not fits_single_txt_string(measured, prepared_prefix):
		print(overflow_warning(measured, prefix=prepared_prefix), file=sys.stderr)
	value = build_prayer_record(measured, prefix=prepared_prefix, ascii_fold=ascii_fold_enabled)
	return FitResult(
		text=text,
		shortened=False,
		byte_length=len(value.encode("ascii")),
		txt_budget=max_txt_bytes,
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


def _prayer_label(choice: PrayerChoice) -> str:
	if choice.prayer_id:
		title = f" ({choice.title})" if choice.title else ""
		return f"{choice.prayer_id}{title}"
	return f"supplied with {choice.source}"


def _fit_summary_line(fit_enabled: bool, fit_result: FitResult) -> str:
	budget = fit_result.txt_budget
	if fit_enabled:
		if fit_result.shortened:
			return f"Fit: on; shortened the TXT value to {fit_result.byte_length} / {budget} bytes."
		return f"Fit: on; TXT value is {fit_result.byte_length} / {budget} bytes (no shortening needed)."
	return f"Fit: off; TXT value is {fit_result.byte_length} bytes" + (
		f" and exceeds {MAX_TXT_STRING} bytes." if fit_result.byte_length > MAX_TXT_STRING else "."
	)


def _pre_edns0_summary_line(plan: DomainPlan) -> str:
	assert plan.budget is not None
	assert plan.wire_size is not None
	assert plan.wire_margin is not None
	headroom = f"; {plan.budget.headroom} B apex headroom reserved" if plan.budget.headroom else ""
	return (
		f"Pre-EDNS0: on; {plan.owner}: TXT {plan.fit_result.byte_length} bytes, "
		f"estimated UDP wire size {plan.wire_size} / {PRE_EDNS0_UDP_LIMIT} bytes, "
		f"{plan.wire_margin} bytes remaining{headroom}."
	)


def _generate_summary(
	*,
	plans: list[DomainPlan],
	prefix: str | None,
	suffix: str | None,
	fit_enabled: bool,
	pre_edns0: bool,
	apex: bool,
	written: list[str],
	raw_stdout: bool,
	fmt: str,
) -> str:
	lines = ["Generated prayer TXT record(s)."]
	per_domain_random = len(plans) > 1 and all(plan.choice.random for plan in plans)
	shared = plans[0]
	if per_domain_random:
		lines.append(
			"Random prayers: each domain received its own prayer, sampled without "
			"replacement when the library is large enough."
		)
	elif shared.choice.random:
		lines.append(f"Prayer: {_prayer_label(shared.choice)}, chosen at random.")
	elif shared.choice.prayer_id:
		lines.append(f"Prayer: {_prayer_label(shared.choice)}, selected with --prayer.")
	else:
		lines.append(f"Prayer: supplied with {shared.choice.source}.")
	if prefix:
		if all(plan.prefix_already_present for plan in plans):
			lines.append(f"Prefix: {prefix} (already present in the prayer; not added again).")
		elif any(plan.prefix_already_present for plan in plans):
			lines.append(f"Prefix: {prefix} (omitted where the prayer already started with it).")
		else:
			lines.append(f"Prefix: {prefix}.")
	else:
		lines.append("Prefix: none.")
	if suffix:
		if all(plan.suffix_already_present for plan in plans):
			lines.append(f"Suffix: {suffix} (already present in the prayer; not added again).")
		elif all(plan.suffix_added for plan in plans):
			lines.append(f"Suffix: {suffix} (appended).")
		elif any(plan.suffix_added or plan.suffix_already_present for plan in plans):
			lines.append(f"Suffix: {suffix} (appended where the prayer did not already end with Amen).")
		else:
			lines.append(f"Suffix: {suffix}.")
	else:
		lines.append("Suffix: none.")
	show_per_domain = per_domain_random or len(plans) > 1
	if not show_per_domain:
		lines.append(_fit_summary_line(fit_enabled, shared.fit_result))
	if pre_edns0:
		lines.append(
			"Pre-EDNS0 budget: 12 B DNS header + Question (wire_len(owner) + 4 B) + "
			"compressed Answer TXT RR (12 B + 1 B per character-string)"
			+ (
				"; --apex also reserves 180 B for typical existing apex TXT records (SPF + a verification TXT)."
				if apex
				else "."
			)
		)
		if not show_per_domain:
			lines.append(_pre_edns0_summary_line(shared))
	owners = [plan.owner for plan in plans]
	if apex:
		lines.append("Target: zone apex " + ", ".join(owners) + ".")
	elif len(owners) == 1:
		lines.append(f"Target: {owners[0]}.")
	else:
		lines.append("Targets: " + ", ".join(owners) + ".")
	if show_per_domain:
		lines.append("Per domain:")
		per_domain_files = len(written) == len(plans)
		for index, plan in enumerate(plans):
			detail = (
				f"  {plan.domain}: {_prayer_label(plan.choice)}; "
				f"{_fit_summary_line(fit_enabled, plan.fit_result)}"
			)
			if pre_edns0:
				detail += " " + _pre_edns0_summary_line(plan)
			if per_domain_files:
				detail += f" Wrote {written[index]}."
			elif raw_stdout:
				detail += f" Output: raw {fmt}."
			elif written:
				detail += f" Wrote {written[0]}."
			lines.append(detail)
	if raw_stdout:
		lines.append(f"Output: raw {fmt} written to stdout.")
	elif len(written) == 1:
		lines.append(f"Wrote: {written[0]}")
	elif written:
		lines.append("Wrote:")
		lines.extend(f"  {path}" for path in written)
	return "\n".join(lines) + "\n"


def _plan_domain(
	*,
	domain: str,
	choice: PrayerChoice,
	prefix: str | None,
	suffix: str | None,
	args: argparse.Namespace,
) -> DomainPlan:
	owner = record_name(domain, apex=args.apex)
	prefix_already_present = bool(prefix and text_starts_with_prefix(choice.text, prefix))
	record_prefix = None if prefix_already_present else prefix
	text, suffix_added, suffix_already_present = apply_suffix(choice.text, suffix)
	budget = pre_edns0_budget(owner, apex=args.apex) if args.pre_edns0 else None
	max_txt_bytes = budget.txt_budget if budget is not None and args.fit else MAX_TXT_STRING
	fit_result = _fit_or_warn(
		text,
		prefix=record_prefix,
		suffix=suffix,
		ascii_fold_enabled=args.ascii_fold,
		fit=args.fit,
		max_txt_bytes=max_txt_bytes,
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
			txt_budget=fit_result.txt_budget,
		)
	wire_size = None
	wire_margin = None
	if budget is not None:
		wire_size = budget.estimated_wire_size(value)
		wire_margin = budget.remaining_margin(value)
		if wire_size > PRE_EDNS0_UDP_LIMIT:
			raise pre_edns0_overflow_error(
				owner=owner,
				value=value,
				budget=budget,
				prayer_id=choice.prayer_id,
			)
		if args.fit and fit_result.byte_length > budget.txt_budget:
			raise PrayerError(
				f"fitted TXT value at {owner} is {fit_result.byte_length} bytes, "
				f"which exceeds the --pre-edns0 budget of {budget.txt_budget} bytes"
			)
	return DomainPlan(
		domain=domain,
		owner=owner,
		choice=choice,
		prefix_already_present=prefix_already_present,
		suffix_added=suffix_added,
		suffix_already_present=suffix_already_present,
		fit_result=fit_result,
		value=value,
		budget=budget,
		wire_size=wire_size,
		wire_margin=wire_margin,
	)


def cmd_generate(args: argparse.Namespace, argv: list[str] | None = None) -> int:
	if args.output and args.outdir:
		raise PrayerError("choose either --output or --outdir, not both")
	if args.stdout and (args.output or args.outdir):
		raise PrayerError("choose either --stdout or a file output option, not both")
	domains = collect_domains(args)
	choices = resolve_prayer_choices(args, domains)
	prefix = resolve_prefix(args, argv)
	suffix = resolve_suffix(args, argv)
	plans = [
		_plan_domain(domain=domain, choice=choice, prefix=prefix, suffix=suffix, args=args)
		for domain, choice in zip(domains, choices, strict=True)
	]
	ttl = resolve_ttl(args)
	if args.apex:
		print(
			"note: writing the prayer TXT at the zone apex; "
			"_prayer.<domain> is recommended to keep the apex clear of extra TXT records",
			file=sys.stderr,
		)
	records: list[Record] = []
	for plan in plans:
		records.extend(
			make_records(
				[plan.domain],
				plan.value,
				ttl,
				apex=args.apex,
				cf_comments=args.cf_comments,
				comment_lang=args.comment_lang,
			)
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
		plans=plans,
		prefix=prefix,
		suffix=suffix,
		fit_enabled=args.fit,
		pre_edns0=args.pre_edns0,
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
			return cmd_generate(args, raw)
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
