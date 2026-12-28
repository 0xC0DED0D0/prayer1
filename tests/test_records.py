import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey

from prayer1.errors import PrayerError
from prayer1.records import (
	build_parked_record,
	is_prayer_record,
	parse_head_record,
	parse_parked_record,
	parse_pq_sig_record,
	select_prayer_record,
	sign_head_record,
	sign_hybrid_records,
	verify_pq_signature,
)


def test_sign_and_parse_head_with_semicolon_text():
	key = Ed25519PrivateKey.generate()
	text = "Sancte Michael Archangele; defende nos in praelio."
	value = sign_head_record("Example.COM.", ["Example.NET", "example.org"], text, key)
	assert value.startswith("v=prayer1; set=guardian;")
	assert "%3B" in value
	parsed = parse_head_record(value, "example.com")
	assert parsed["signature_ok"] is True
	assert parsed["own"] == ["example.net", "example.org"]
	assert parsed["text"] == text


def test_tampered_payload_fails_signature():
	key = Ed25519PrivateKey.generate()
	value = sign_head_record("example.com", ["example.net"], "hello", key)
	tampered = value.replace("hello", "hallo")
	parsed = parse_head_record(tampered, "example.com")
	assert parsed["signature_ok"] is False


def test_parked_record_roundtrip():
	value = build_parked_record("Example.COM.", "note; two")
	parsed = parse_parked_record(value)
	assert parsed["head"] == "example.com"
	assert parsed["text"] == "note; two"


def test_prayer10_is_not_prayer1():
	assert is_prayer_record("v=prayer1; head=example.com") is True
	assert is_prayer_record("v=prayer10; head=example.com") is False
	selected = select_prayer_record(
		["v=prayer10; head=example.net", "v=prayer1; head=example.com"],
		"_prayer.example.org",
	)
	assert selected == "v=prayer1; head=example.com"


def test_unrelated_txt_does_not_hide_prayer_record():
	selected = select_prayer_record(
		["v=spf1 include:example.com ~all", "v=prayer1; head=example.com"],
		"_prayer.example.net",
	)
	assert selected == "v=prayer1; head=example.com"


def test_parse_rejects_invalid_own_domain():
	key = Ed25519PrivateKey.generate()
	value = sign_head_record("example.com", ["example.net"], "hello", key)
	tampered = value.replace("own=example.net", "own=example.com/evil")
	with pytest.raises(PrayerError):
		parse_head_record(tampered, "example.com")


def test_ambiguous_multiple_records():
	with pytest.raises(PrayerError, match="ambiguous"):
		select_prayer_record(
			["v=prayer1; head=example.com", "v=prayer1; head=example.net"],
			"_prayer.example.org",
		)


def test_does_not_join_across_records():
	# Two separate records must stay separate; concatenation is only within one RR.
	values = ["v=prayer1; head=exam", "ple.com"]
	selected = select_prayer_record(values, "_prayer.example.net")
	assert selected == "v=prayer1; head=exam"


def test_hybrid_sign_and_verify_both_algorithms():
	key = Ed25519PrivateKey.generate()
	pq_key = MLDSA44PrivateKey.generate()
	head_value, pq_value = sign_hybrid_records(
		"example.com",
		["example.net"],
		"hello; world",
		key,
		pq_key,
	)
	parsed = parse_head_record(head_value, "example.com")
	assert parsed["alg"] == "hybrid"
	assert parsed["ed25519_ok"] is True
	pq_parsed = parse_pq_sig_record(pq_value)
	assert verify_pq_signature(
		parsed["pq_public_key"],
		pq_parsed["signature"],
		"example.com",
		parsed["payload"],
	)


def test_hybrid_missing_kpq_rejected():
	key = Ed25519PrivateKey.generate()
	pq_key = MLDSA44PrivateKey.generate()
	head_value, _pq_value = sign_hybrid_records("example.com", ["example.net"], "hello", key, pq_key)
	# Drop the ML-DSA public key field to simulate a stripped hybrid record.
	stripped = head_value.replace("; kpq=", "; missing=")
	with pytest.raises(PrayerError):
		parse_head_record(stripped, "example.com")
