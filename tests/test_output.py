import json

import dns.name
import dns.zone

from prayer1.codec import join_txt_strings, split_txt_strings
from prayer1.comments import comment_for
from prayer1.output import (
	Record,
	format_bind,
	parse_bind_txt,
	render,
	write_per_domain,
)
from prayer1.records import build_prayer_record


def test_plain_bind_has_no_cloudflare_comment():
	value = build_prayer_record("Kyrie, eleison.")
	record = Record("example.com", value, 3600)
	text = format_bind([record], cf_comments=False)
	assert text.startswith("_prayer.example.com. 3600 IN TXT ")
	assert " ; " not in text
	assert "cf_tags=" not in text


def test_apex_bind_owner_name():
	value = build_prayer_record("Kyrie, eleison.")
	record = Record("example.com", value, 3600, apex=True)
	text = format_bind([record], cf_comments=False)
	assert text.startswith("example.com. 3600 IN TXT ")
	assert "_prayer." not in text


def test_cloudflare_bind_comment_syntax():
	comment = comment_for("prayer", "en")
	value = build_prayer_record("Kyrie, eleison.")
	record = Record("example.com", value, 1, comment=comment)
	text = format_bind([record], cf_comments=True)
	assert " ; [info/prayer1] TXT v=prayer1: unsigned prayer text under _prayer cf_tags=" in text
	assert text.splitlines()[0].endswith("cf_tags=")
	parsed = parse_bind_txt(text)
	assert parsed[0][1] == 1
	assert parsed[0][3] is not None
	assert "cf_tags=" in parsed[0][3]


def test_bind_long_record_parses_with_dnspython():
	value = build_prayer_record("Long prayer text. " * 30)
	assert len(value.encode("ascii")) > 255
	chunks = split_txt_strings(value)
	assert len(chunks) > 1
	record = Record("example.com", value, 3600)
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
	comment = comment_for("prayer", "sv")
	value = build_prayer_record("Kyrie, eleison.")
	record = Record("example.net", value, 1, comment=comment)
	json_text = render([record], "json", True)
	payload = json.loads(json_text)
	assert payload[0]["comment"] == comment
	csv_text = render([record], "csv", True)
	assert csv_text.splitlines()[0].endswith("comment")
	assert comment in csv_text


def test_per_domain_files(tmp_path):
	value = build_prayer_record("Kyrie, eleison.")
	records = [
		Record("example.com", value, 3600),
		Record("example.net", value, 3600),
	]
	written = write_per_domain(records, "bind", False, tmp_path)
	names = sorted(path.name for path in written)
	assert names == ["example.com.prayer1.bind", "example.net.prayer1.bind"]
	head_text = (tmp_path / "example.com.prayer1.bind").read_text(encoding="utf-8")
	assert "_prayer.example.com." in head_text
	assert "example.net" not in head_text


def test_comment_length_and_language():
	for lang in ("en", "sv"):
		for role in ("prayer", "prayer-apex"):
			text = comment_for(role, lang)
			assert len(text) <= 100
			assert "\n" not in text
			assert not text.endswith(".")
			assert text.startswith("[info/prayer1] TXT ")
