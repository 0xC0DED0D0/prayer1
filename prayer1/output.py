"""BIND, CSV, and JSON output."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from pathlib import Path

from prayer1.codec import join_txt_strings, split_txt_strings
from prayer1.comments import comment_for
from prayer1.domains import fqdn, normalize_domain, record_name
from prayer1.errors import PrayerError

FORMATS = ("bind", "csv", "json")
DEFAULT_TTL = 3600
CLOUDFLARE_TTL = 1


@dataclass(frozen=True)
class Record:
	domain: str
	role: str
	value: str
	ttl: int
	comment: str | None = None

	@property
	def owner(self) -> str:
		return record_name(self.domain)

	@property
	def strings(self) -> list[str]:
		return split_txt_strings(self.value)


def bind_quote(chunk: str) -> str:
	escaped = chunk.replace("\\", "\\\\").replace('"', '\\"')
	return f'"{escaped}"'


def format_bind(records: list[Record], cf_comments: bool) -> str:
	lines: list[str] = []
	for record in records:
		quoted = " ".join(bind_quote(chunk) for chunk in record.strings)
		line = f"{fqdn(record.owner)} {record.ttl} IN TXT {quoted}"
		if cf_comments:
			if not record.comment:
				raise PrayerError("Cloudflare output requires a comment")
			# Inline comment after ';'. Empty cf_tags= is required for TXT imports
			# that should carry a comment and no tags.
			line += f" ; {record.comment} cf_tags="
		lines.append(line)
	return "\n".join(lines) + ("\n" if lines else "")


def format_csv(records: list[Record], cf_comments: bool) -> str:
	buffer = io.StringIO()
	fieldnames = ["name", "type", "ttl", "content"]
	if cf_comments:
		fieldnames.append("comment")
	writer = csv.DictWriter(buffer, fieldnames=fieldnames, lineterminator="\n")
	writer.writeheader()
	for record in records:
		row = {
			"name": record.owner,
			"type": "TXT",
			"ttl": str(record.ttl),
			"content": record.value,
		}
		if cf_comments:
			row["comment"] = record.comment or ""
		writer.writerow(row)
	return buffer.getvalue()


def format_json(records: list[Record], cf_comments: bool) -> str:
	payload = []
	for record in records:
		item = {
			"name": record.owner,
			"type": "TXT",
			"ttl": record.ttl,
			"content": record.value,
			"strings": record.strings,
		}
		if cf_comments:
			item["comment"] = record.comment
		payload.append(item)
	return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def render(records: list[Record], fmt: str, cf_comments: bool) -> str:
	if fmt == "bind":
		return format_bind(records, cf_comments)
	if fmt == "csv":
		return format_csv(records, cf_comments)
	if fmt == "json":
		return format_json(records, cf_comments)
	raise PrayerError(f"unsupported format: {fmt}")


def file_extension(fmt: str) -> str:
	return {"bind": "bind", "csv": "csv", "json": "json"}[fmt]


def write_per_domain(
	records: list[Record],
	fmt: str,
	cf_comments: bool,
	outdir: str | Path,
) -> list[Path]:
	directory = Path(outdir)
	directory.mkdir(parents=True, exist_ok=True)
	written: list[Path] = []
	for record in records:
		path = directory / f"{normalize_domain(record.domain)}.{file_extension(fmt)}"
		path.write_text(render([record], fmt, cf_comments), encoding="utf-8")
		written.append(path)
	return written


def parse_bind_txt(zone_text: str) -> list[tuple[str, int, str, str | None]]:
	"""Parse BIND TXT records with dnspython, joining strings in each RR."""
	import dns.name
	import dns.zone

	zone = dns.zone.from_text(
		zone_text,
		origin=dns.name.root,
		check_origin=False,
		relativize=False,
	)
	parsed: list[tuple[str, int, str, str | None]] = []
	for name, ttl, rdata in zone.iterate_rdatas():
		if rdata.rdtype.name != "TXT":
			continue
		value = join_txt_strings(rdata.strings)
		parsed.append(
			(
				name.to_text(omit_final_dot=True).lower(),
				ttl,
				value,
				rdata.rdcomment,
			)
		)
	return parsed


def make_records(
	head: str,
	head_value: str,
	parked: list[tuple[str, str]],
	ttl: int,
	cf_comments: bool,
	comment_lang: str,
) -> list[Record]:
	records = [
		Record(
			domain=normalize_domain(head),
			role="head",
			value=head_value,
			ttl=ttl,
			comment=comment_for("head", comment_lang) if cf_comments else None,
		)
	]
	for domain, value in parked:
		records.append(
			Record(
				domain=normalize_domain(domain),
				role="parked",
				value=value,
				ttl=ttl,
				comment=comment_for("parked", comment_lang) if cf_comments else None,
			)
		)
	return records
