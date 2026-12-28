import pytest

from prayer1.codec import (
	decode_text,
	encode_text,
	join_txt_strings,
	parse_fields,
	split_signature,
	split_txt_strings,
	try_join_txt_strings,
)
from prayer1.errors import PrayerError


def test_semicolon_roundtrip():
	text = "Sancte Michael; defende nos in praelio."
	encoded = encode_text(text)
	assert ";" not in encoded
	assert "%3B" in encoded
	assert decode_text(encoded) == text
	assert encoded.isascii()


def test_percent_roundtrip():
	text = "100% sure"
	assert decode_text(encode_text(text)) == text


def test_split_and_join_long_value():
	value = "v=prayer1; text=" + ("a" * 400)
	chunks = split_txt_strings(value)
	assert all(len(chunk.encode("ascii")) <= 255 for chunk in chunks)
	assert len(chunks) >= 2
	assert join_txt_strings(chunks) == value


def test_try_join_skips_non_ascii_txt():
	assert try_join_txt_strings([b"v=prayer1; head=example.com"]) == "v=prayer1; head=example.com"
	assert try_join_txt_strings([b"\xff\xfe"]) is None


def test_parse_fields_rejects_prayer10():
	with pytest.raises(PrayerError, match="v=prayer1"):
		parse_fields("v=prayer10; head=example.com")


def test_reject_duplicate_fields():
	with pytest.raises(PrayerError, match="duplicate field"):
		parse_fields("v=prayer1; head=example.com; head=example.net")


def test_split_signature():
	payload, signature = split_signature("v=prayer1; set=guardian; s=abc")
	assert payload == "v=prayer1; set=guardian"
	assert signature == "abc"
