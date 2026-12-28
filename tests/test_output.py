import json

import dns.name
import dns.zone
import pytest

from prayer1.codec import join_txt_strings, split_txt_strings
from prayer1.comments import comment_for
from prayer1.errors import PrayerError
from prayer1.output import (
	Record,
	format_bind,
	parse_bind_txt,
	render,
	write_output_file,
	write_per_domain,
)
from prayer1.records import build_parked_record


def _long_head_value() -> str:
	# Force a record longer than 255 bytes so BIND splitting is exercised.
	return (
		"v=prayer1; set=guardian; own=example.net,example.org; "
		"k=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=; text="
		+ ("Long prayer text. " * 20)
		+ "; s="
		+ ("B" * 88)
	)


def test_plain_bind_has_no_cloudflare_comment():
	record = Record("example.com", "head", "v=prayer1; head=example.com", 3600)
	text = format_bind([record], cf_comments=False)
	assert text.startswith("_prayer.example.com. 3600 IN TXT ")
	assert " ; " not in text
	assert "cf_tags=" not in text


def test_cloudflare_bind_comment_syntax():
	comment = comment_for("head", "en")
	record = Record("example.com", "head", "v=prayer1; set=guardian", 1, comment)
	text = format_bind([record], cf_comments=True)
	assert " ; [info/prayer1] TXT v=prayer1 Ed25519: signed link to owned domains cf_tags=" in text
	assert text.splitlines()[0].endswith("cf_tags=")
	parsed = parse_bind_txt(text)
	assert parsed[0][1] == 1
	assert parsed[0][3] is not None
	assert "cf_tags=" in parsed[0][3]


def test_bind_long_record_parses_with_dnspython():
	value = _long_head_value()
	assert len(value.encode("ascii")) > 255
	chunks = split_txt_strings(value)
	assert len(chunks) > 1
	record = Record("example.com", "head", value, 3600)
	text = format_bind([record], cf_comments=False)
	zone = dns.zone.from_text(
		text,
		origin=dns.name.root,
		check_origin=False,
		relativize=False,
	)
	records = list(zone.iterate_rdatas())
	assert len(records) == 1
	rdata = records[0][2]
	assert len(rdata.strings) > 1
	assert all(len(item) <= 255 for item in rdata.strings)
	assert join_txt_strings(rdata.strings) == value
	parsed = parse_bind_txt(text)
	assert parsed[0][2] == value


def test_json_and_csv_comment_fields():
	comment = comment_for("parked", "sv")
	record = Record(
		"example.net",
		"parked",
		build_parked_record("example.com"),
		1,
		comment,
	)
	json_text = render([record], "json", True)
	payload = json.loads(json_text)
	assert payload[0]["comment"] == comment
	csv_text = render([record], "csv", True)
	assert csv_text.splitlines()[0].endswith("comment")
	assert comment in csv_text


def test_per_domain_files(tmp_path):
	records = [
		Record("example.com", "head", "v=prayer1; set=guardian", 3600),
		Record("example.net", "parked", build_parked_record("example.com"), 3600),
	]
	written = write_per_domain(records, "bind", False, tmp_path)
	names = sorted(path.name for path in written)
	assert names == ["example.com.bind", "example.net.bind"]
	head_text = (tmp_path / "example.com.bind").read_text(encoding="utf-8")
	assert "_prayer.example.com." in head_text
	assert "example.net" not in head_text


def test_comment_length_and_language():
	for lang in ("en", "sv"):
		for role in ("head", "head-hybrid", "pq-sig", "parked"):
			text = comment_for(role, lang)
			assert len(text) <= 100
			assert "\n" not in text
			assert not text.endswith(".")


def test_write_output_refuses_private_key(tmp_path):
	key = tmp_path / "prayer.key"
	key.write_text("secret", encoding="utf-8")
	with pytest.raises(PrayerError, match="private key"):
		write_output_file(key, "zone", [key])
	assert key.read_text(encoding="utf-8") == "secret"


def test_hybrid_head_zone_file_keeps_both_records(tmp_path):
	records = [
		Record("example.com", "head", "v=prayer1; alg=hybrid", 3600),
		Record(
			"example.com",
			"pq-sig",
			"v=prayer1; alg=hybrid; spq=abc",
			3600,
			owner_name="_prayer-pqs.example.com",
		),
	]
	written = write_per_domain(records, "bind", False, tmp_path)
	assert [path.name for path in written] == ["example.com.bind"]
	text = (tmp_path / "example.com.bind").read_text(encoding="utf-8")
	assert "_prayer.example.com." in text
	assert "_prayer-pqs.example.com." in text
