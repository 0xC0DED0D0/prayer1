from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey

from prayer1.codec import ALG_ED25519
from prayer1.dnslookup import LookupResult
from prayer1.keys import (
	fingerprint_hex,
	hybrid_fingerprint_hex,
	pq_public_key_b64,
	public_key_b64,
)
from prayer1.records import build_parked_record, sign_head_record, sign_hybrid_records
from prayer1.verify import verify_head


def _ed_fixture():
	key = Ed25519PrivateKey.generate()
	head_value = sign_head_record(
		"example.com",
		["example.net", "example.org"],
		"Sancte Michael; defende nos.",
		key,
	)
	parked = build_parked_record("example.com")
	return key, head_value, parked


def _hybrid_fixture():
	key = Ed25519PrivateKey.generate()
	pq_key = MLDSA44PrivateKey.generate()
	head_value, pq_value = sign_hybrid_records(
		"example.com",
		["example.net", "example.org"],
		"Sancte Michael; defende nos.",
		key,
		pq_key,
	)
	parked = build_parked_record("example.com")
	return key, pq_key, head_value, pq_value, parked


def _lookup_map(mapping, dnssec="unchecked"):
	def lookup(owner: str) -> LookupResult:
		values = mapping.get(owner, [])
		status = dnssec if isinstance(dnssec, str) else dnssec.get(owner, "unchecked")
		return LookupResult(
			owner=owner,
			values=values,
			rcode="NOERROR" if values else "NXDOMAIN",
			dnssec=status,
			transport="test",
		)

	return lookup


def _secure_parked():
	return {
		"_prayer.example.net": "secure",
		"_prayer.example.org": "secure",
	}


def _hybrid_map(head_value, pq_value, parked, include_pq=True):
	mapping = {
		"_prayer.example.com": [head_value],
		"_prayer.example.net": [parked],
		"_prayer.example.org": [parked],
	}
	if include_pq:
		mapping["_prayer-pqs.example.com"] = [pq_value]
	return mapping


def test_untrusted_without_pin_or_dnssec():
	key, pq_key, head_value, pq_value, parked = _hybrid_fixture()
	lookup = _lookup_map(_hybrid_map(head_value, pq_value, parked))
	report = verify_head("example.com", lookup=lookup)
	assert report.signature_ok is True
	assert report.trust_established is False
	assert report.success is False
	assert "untrusted" in report.render()


def test_pinned_hybrid_keys_success():
	key, pq_key, head_value, pq_value, parked = _hybrid_fixture()
	lookup = _lookup_map(_hybrid_map(head_value, pq_value, parked), dnssec=_secure_parked())
	report = verify_head(
		"example.com",
		pubkey=public_key_b64(key.public_key()),
		pq_pubkey=pq_public_key_b64(pq_key.public_key()),
		lookup=lookup,
	)
	assert report.success is True
	assert report.backpointers_authenticated is True
	assert "pinned-key" in report.trust_sources


def test_hybrid_fingerprint_pin_success():
	key, pq_key, head_value, pq_value, parked = _hybrid_fixture()
	lookup = _lookup_map(_hybrid_map(head_value, pq_value, parked), dnssec=_secure_parked())
	report = verify_head(
		"example.com",
		hybrid_fingerprint=hybrid_fingerprint_hex(key.public_key(), pq_key.public_key()),
		lookup=lookup,
	)
	assert report.success is True


def test_pinned_keys_without_secure_backpointers_are_partial():
	key, pq_key, head_value, pq_value, parked = _hybrid_fixture()
	lookup = _lookup_map(_hybrid_map(head_value, pq_value, parked), dnssec="insecure")
	report = verify_head(
		"example.com",
		pubkey=public_key_b64(key.public_key()),
		pq_pubkey=pq_public_key_b64(pq_key.public_key()),
		lookup=lookup,
	)
	assert report.signature_ok is True
	assert report.success is False
	assert report.partial is True
	assert report.backpointers_authenticated is False
	assert "partial" in report.render()


def test_dnssec_requires_secure_parked_records():
	key, pq_key, head_value, pq_value, parked = _hybrid_fixture()
	status = {
		"_prayer.example.com": "secure",
		"_prayer-pqs.example.com": "secure",
		"_prayer.example.net": "secure",
		"_prayer.example.org": "insecure",
	}
	lookup = _lookup_map(_hybrid_map(head_value, pq_value, parked), dnssec=status)
	report = verify_head(
		"example.com",
		dnssec=True,
		pubkey=public_key_b64(key.public_key()),
		pq_pubkey=pq_public_key_b64(pq_key.public_key()),
		lookup=lookup,
	)
	assert report.success is False
	assert report.partial is False
	assert report.backpointers_authenticated is False


def test_pinning_only_ed25519_is_incomplete_for_hybrid():
	key, pq_key, head_value, pq_value, parked = _hybrid_fixture()
	lookup = _lookup_map(_hybrid_map(head_value, pq_value, parked))
	report = verify_head(
		"example.com",
		pubkey=public_key_b64(key.public_key()),
		lookup=lookup,
	)
	assert report.success is False
	assert "incomplete" in report.pinned


def test_wrong_pin_fails():
	key, pq_key, head_value, pq_value, parked = _hybrid_fixture()
	other = Ed25519PrivateKey.generate()
	lookup = _lookup_map(_hybrid_map(head_value, pq_value, parked))
	report = verify_head(
		"example.com",
		pubkey=public_key_b64(other.public_key()),
		pq_pubkey=pq_public_key_b64(pq_key.public_key()),
		lookup=lookup,
	)
	assert report.success is False
	assert "MISMATCH" in report.pinned


def test_dnssec_secure_can_establish_trust():
	key, pq_key, head_value, pq_value, parked = _hybrid_fixture()
	lookup = _lookup_map(_hybrid_map(head_value, pq_value, parked), dnssec="secure")
	report = verify_head("example.com", dnssec=True, lookup=lookup)
	assert report.success is True
	assert report.trust_sources == ["dnssec"]


def test_dnssec_insecure_without_pin_is_not_success():
	key, pq_key, head_value, pq_value, parked = _hybrid_fixture()
	lookup = _lookup_map(_hybrid_map(head_value, pq_value, parked), dnssec="insecure")
	report = verify_head("example.com", dnssec=True, lookup=lookup)
	assert report.success is False
	assert report.trust_established is False


def test_missing_backpointer():
	key, pq_key, head_value, pq_value, parked = _hybrid_fixture()
	mapping = _hybrid_map(head_value, pq_value, parked)
	del mapping["_prayer.example.org"]
	report = verify_head(
		"example.com",
		pubkey=public_key_b64(key.public_key()),
		pq_pubkey=pq_public_key_b64(pq_key.public_key()),
		lookup=_lookup_map(mapping),
	)
	assert report.success is False
	assert any(item.status == "back-pointer missing" for item in report.domains)


def test_missing_pq_signature_record():
	key, pq_key, head_value, pq_value, parked = _hybrid_fixture()
	lookup = _lookup_map(_hybrid_map(head_value, pq_value, parked, include_pq=False))
	report = verify_head(
		"example.com",
		pubkey=public_key_b64(key.public_key()),
		pq_pubkey=pq_public_key_b64(pq_key.public_key()),
		lookup=lookup,
	)
	assert report.success is False
	assert any("no v=prayer1 TXT record" in note for note in report.notes)


def test_tampered_mldsa_signature_fails():
	key, pq_key, head_value, pq_value, parked = _hybrid_fixture()
	tampered = pq_value[:-4] + ("A" if pq_value[-4] != "A" else "B") + pq_value[-3:]
	lookup = _lookup_map(_hybrid_map(head_value, tampered, parked))
	report = verify_head(
		"example.com",
		pubkey=public_key_b64(key.public_key()),
		pq_pubkey=pq_public_key_b64(pq_key.public_key()),
		lookup=lookup,
	)
	assert report.success is False
	assert report.mldsa_ok is False


def test_tampered_head_payload_fails():
	key, pq_key, head_value, pq_value, parked = _hybrid_fixture()
	tampered = head_value.replace("defende", "defendx")
	lookup = _lookup_map(_hybrid_map(tampered, pq_value, parked))
	report = verify_head(
		"example.com",
		pubkey=public_key_b64(key.public_key()),
		pq_pubkey=pq_public_key_b64(pq_key.public_key()),
		lookup=lookup,
	)
	assert report.success is False
	assert report.ed25519_ok is False


def test_downgrade_ed25519_record_rejected_by_default():
	key, head_value, parked = _ed_fixture()
	lookup = _lookup_map(
		{
			"_prayer.example.com": [head_value],
			"_prayer.example.net": [parked],
			"_prayer.example.org": [parked],
		}
	)
	report = verify_head(
		"example.com",
		pubkey=public_key_b64(key.public_key()),
		lookup=lookup,
	)
	assert report.success is False
	assert any("downgrade rejected" in note for note in report.notes)


def test_ed25519_mode_still_verifies_legacy_records():
	key, head_value, parked = _ed_fixture()
	lookup = _lookup_map(
		{
			"_prayer.example.com": [head_value],
			"_prayer.example.net": [parked],
			"_prayer.example.org": [parked],
		},
		dnssec=_secure_parked(),
	)
	report = verify_head(
		"example.com",
		alg=ALG_ED25519,
		pubkey=public_key_b64(key.public_key()),
		fingerprint=fingerprint_hex(key.public_key()),
		lookup=lookup,
	)
	assert report.success is True


def test_ed25519_mode_refuses_hybrid_record():
	key, pq_key, head_value, pq_value, parked = _hybrid_fixture()
	lookup = _lookup_map(_hybrid_map(head_value, pq_value, parked))
	report = verify_head(
		"example.com",
		alg=ALG_ED25519,
		pubkey=public_key_b64(key.public_key()),
		lookup=lookup,
	)
	assert report.success is False
	assert any("hybrid" in note for note in report.notes)


def test_unrelated_txt_at_same_name_is_ignored():
	key, pq_key, head_value, pq_value, parked = _hybrid_fixture()
	mapping = _hybrid_map(head_value, pq_value, parked)
	mapping["_prayer.example.com"] = ["v=spf1 -all", head_value, "v=prayer10; ignored=yes"]
	lookup = _lookup_map(mapping, dnssec=_secure_parked())
	report = verify_head(
		"example.com",
		pubkey=public_key_b64(key.public_key()),
		pq_pubkey=pq_public_key_b64(pq_key.public_key()),
		lookup=lookup,
	)
	assert report.success is True


def test_does_not_follow_chains():
	key = Ed25519PrivateKey.generate()
	pq_key = MLDSA44PrivateKey.generate()
	head_value, pq_value = sign_hybrid_records("example.com", ["example.net"], "hello", key, pq_key)
	lookup = _lookup_map(
		{
			"_prayer.example.com": [head_value],
			"_prayer-pqs.example.com": [pq_value],
			"_prayer.example.net": [build_parked_record("example.org")],
			"_prayer.example.org": [build_parked_record("example.com")],
		}
	)
	report = verify_head(
		"example.com",
		pubkey=public_key_b64(key.public_key()),
		pq_pubkey=pq_public_key_b64(pq_key.public_key()),
		lookup=lookup,
	)
	assert report.success is False
	assert report.domains[0].status == "back-pointer mismatch"
