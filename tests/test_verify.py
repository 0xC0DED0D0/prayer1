from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from prayer1.dnslookup import LookupResult
from prayer1.keys import fingerprint_hex, public_key_b64
from prayer1.records import build_parked_record, sign_head_record
from prayer1.verify import verify_head


def _fixture():
	key = Ed25519PrivateKey.generate()
	head_value = sign_head_record(
		"example.com",
		["example.net", "example.org"],
		"Sancte Michael; defende nos.",
		key,
	)
	parked = build_parked_record("example.com")
	return key, head_value, parked


def _lookup_map(mapping, dnssec="unchecked"):
	def lookup(domain: str) -> LookupResult:
		values = mapping.get(domain, [])
		status = dnssec if isinstance(dnssec, str) else dnssec.get(domain, "unchecked")
		return LookupResult(
			owner=f"_prayer.{domain}",
			values=values,
			rcode="NOERROR" if values else "NXDOMAIN",
			dnssec=status,
			transport="test",
		)

	return lookup


def test_untrusted_without_pin_or_dnssec():
	key, head_value, parked = _fixture()
	lookup = _lookup_map(
		{
			"example.com": [head_value],
			"example.net": [parked],
			"example.org": [parked],
		}
	)
	report = verify_head("example.com", lookup=lookup)
	assert report.signature_ok is True
	assert report.trust_established is False
	assert report.success is False
	assert "untrusted" in report.render()


def test_pinned_key_success():
	key, head_value, parked = _fixture()
	lookup = _lookup_map(
		{
			"example.com": [head_value],
			"example.net": [parked],
			"example.org": [parked],
		}
	)
	report = verify_head(
		"example.com",
		pubkey=public_key_b64(key.public_key()),
		lookup=lookup,
	)
	assert report.success is True
	assert "pinned-key" in report.trust_sources


def test_fingerprint_pin_success():
	key, head_value, parked = _fixture()
	lookup = _lookup_map(
		{
			"example.com": [head_value],
			"example.net": [parked],
			"example.org": [parked],
		}
	)
	report = verify_head(
		"example.com",
		fingerprint=fingerprint_hex(key.public_key()),
		lookup=lookup,
	)
	assert report.success is True


def test_wrong_pin_fails():
	key, head_value, parked = _fixture()
	other = Ed25519PrivateKey.generate()
	lookup = _lookup_map(
		{
			"example.com": [head_value],
			"example.net": [parked],
			"example.org": [parked],
		}
	)
	report = verify_head(
		"example.com",
		pubkey=public_key_b64(other.public_key()),
		lookup=lookup,
	)
	assert report.success is False
	assert report.pinned == "MISMATCH"


def test_dnssec_secure_can_establish_trust():
	key, head_value, parked = _fixture()
	lookup = _lookup_map(
		{
			"example.com": [head_value],
			"example.net": [parked],
			"example.org": [parked],
		},
		dnssec="secure",
	)
	report = verify_head("example.com", dnssec=True, lookup=lookup)
	assert report.success is True
	assert report.trust_sources == ["dnssec"]


def test_dnssec_insecure_without_pin_is_not_success():
	key, head_value, parked = _fixture()
	lookup = _lookup_map(
		{
			"example.com": [head_value],
			"example.net": [parked],
			"example.org": [parked],
		},
		dnssec="insecure",
	)
	report = verify_head("example.com", dnssec=True, lookup=lookup)
	assert report.success is False
	assert report.trust_established is False


def test_missing_backpointer():
	key, head_value, parked = _fixture()
	lookup = _lookup_map(
		{
			"example.com": [head_value],
			"example.net": [parked],
		}
	)
	report = verify_head(
		"example.com",
		pubkey=public_key_b64(key.public_key()),
		lookup=lookup,
	)
	assert report.success is False
	assert any(item.status == "back-pointer missing" for item in report.domains)


def test_does_not_follow_chains():
	key = Ed25519PrivateKey.generate()
	head_value = sign_head_record("example.com", ["example.net"], "hello", key)
	# Parked domain points at a third domain, not the head. Must fail, not recurse.
	lookup = _lookup_map(
		{
			"example.com": [head_value],
			"example.net": [build_parked_record("example.org")],
			"example.org": [build_parked_record("example.com")],
		}
	)
	report = verify_head(
		"example.com",
		pubkey=public_key_b64(key.public_key()),
		lookup=lookup,
	)
	assert report.success is False
	assert report.domains[0].status == "back-pointer mismatch"
