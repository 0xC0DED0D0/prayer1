"""Build and interpret prayer1 TXT records."""

from __future__ import annotations

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
	Ed25519PrivateKey,
	Ed25519PublicKey,
)
from cryptography.hazmat.primitives.asymmetric.mldsa import (
	MLDSA44PrivateKey,
	MLDSA44PublicKey,
)

from prayer1.codec import (
	ALG_ED25519,
	ALG_HYBRID,
	DEFAULT_SET,
	MLDSA44_PUBLIC_LEN,
	MLDSA44_SIG_LEN,
	MLDSA_CONTEXT,
	b64decode_exact,
	b64encode,
	decode_text,
	encode_text,
	parse_fields,
	parse_own_list,
	require_printable_ascii,
	split_signature,
)
from prayer1.domains import normalize_domain, pq_sig_name, record_name
from prayer1.errors import PrayerError
from prayer1.keys import pq_public_key_b64, public_key_b64, require_mldsa


def signed_message(head: str, payload: str) -> bytes:
	return f"{normalize_domain(head)}|{payload}".encode("utf-8")


def _check_set_and_own(head: str, own: list[str], set_name: str) -> list[str]:
	if not own:
		raise PrayerError("at least one owned domain is required")
	normalized_own = [normalize_domain(item) for item in own]
	if len(set(normalized_own)) != len(normalized_own):
		raise PrayerError("owned domain list contains duplicates")
	head_n = normalize_domain(head)
	if head_n in normalized_own:
		raise PrayerError("head domain must not appear in the owned list")
	if not set_name or any(ch in set_name for ch in ";= "):
		raise PrayerError("set name is invalid")
	require_printable_ascii(set_name, "set name")
	return normalized_own


def build_head_payload(
	own: list[str],
	public_key: Ed25519PublicKey,
	text: str,
	set_name: str = DEFAULT_SET,
	alg: str = ALG_ED25519,
	pq_public_key: MLDSA44PublicKey | None = None,
) -> str:
	normalized_own = [normalize_domain(item) for item in own]
	if not set_name or any(ch in set_name for ch in ";= "):
		raise PrayerError("set name is invalid")
	require_printable_ascii(set_name, "set name")
	if alg == ALG_HYBRID:
		if pq_public_key is None:
			raise PrayerError("hybrid records require an ML-DSA-44 public key")
		payload = (
			f"v=prayer1; set={set_name}; own={','.join(normalized_own)}; "
			f"alg={ALG_HYBRID}; k={public_key_b64(public_key)}; "
			f"kpq={pq_public_key_b64(pq_public_key)}; text={encode_text(text)}"
		)
	elif alg == ALG_ED25519:
		payload = (
			f"v=prayer1; set={set_name}; own={','.join(normalized_own)}; "
			f"k={public_key_b64(public_key)}; text={encode_text(text)}"
		)
	else:
		raise PrayerError(f"unsupported algorithm: {alg}")
	require_printable_ascii(payload, "payload")
	return payload


def sign_head_record(
	head: str,
	own: list[str],
	text: str,
	private_key: Ed25519PrivateKey,
	set_name: str = DEFAULT_SET,
) -> str:
	normalized_own = _check_set_and_own(head, own, set_name)
	head_n = normalize_domain(head)
	payload = build_head_payload(normalized_own, private_key.public_key(), text, set_name)
	signature = private_key.sign(signed_message(head_n, payload))
	return f"{payload}; s={b64encode(signature)}"


def sign_hybrid_records(
	head: str,
	own: list[str],
	text: str,
	private_key: Ed25519PrivateKey,
	pq_private_key: MLDSA44PrivateKey,
	set_name: str = DEFAULT_SET,
) -> tuple[str, str]:
	require_mldsa()
	normalized_own = _check_set_and_own(head, own, set_name)
	head_n = normalize_domain(head)
	payload = build_head_payload(
		normalized_own,
		private_key.public_key(),
		text,
		set_name,
		alg=ALG_HYBRID,
		pq_public_key=pq_private_key.public_key(),
	)
	message = signed_message(head_n, payload)
	ed_sig = private_key.sign(message)
	pq_sig = pq_private_key.sign(message, MLDSA_CONTEXT)
	head_value = f"{payload}; s={b64encode(ed_sig)}"
	pq_value = f"v=prayer1; alg={ALG_HYBRID}; spq={b64encode(pq_sig)}"
	require_printable_ascii(head_value, "hybrid head record")
	require_printable_ascii(pq_value, "ML-DSA signature record")
	return head_value, pq_value


def build_parked_record(head: str, text: str | None = None) -> str:
	value = f"v=prayer1; head={normalize_domain(head)}"
	if text is not None:
		value += f"; text={encode_text(text)}"
	require_printable_ascii(value, "parked record")
	return value


def is_prayer_record(value: str) -> bool:
	"""True only for the exact v=prayer1 version tag."""
	return value == "v=prayer1" or value.startswith("v=prayer1;")


def select_prayer_record(values: list[str], owner: str) -> str:
	"""Pick the single v=prayer1 record. Do not join across records."""
	matches = [value for value in values if is_prayer_record(value)]
	if not matches:
		raise PrayerError(f"no v=prayer1 TXT record at {owner}")
	if len(matches) > 1:
		raise PrayerError(f"ambiguous multiple v=prayer1 TXT records at {owner}")
	return matches[0]


def record_algorithm(fields: dict[str, str]) -> str:
	alg = fields.get("alg", ALG_ED25519)
	if alg not in (ALG_ED25519, ALG_HYBRID):
		raise PrayerError(f"unsupported algorithm: {alg}")
	return alg


def parse_head_record(value: str, head: str) -> dict[str, object]:
	payload, signature_b64 = split_signature(value)
	fields = parse_fields(payload)
	for required in ("set", "own", "k", "text"):
		if required not in fields:
			raise PrayerError(f"head record is missing {required}=")
	alg = record_algorithm(fields)
	allowed = {"v", "set", "own", "k", "text"}
	if alg == ALG_HYBRID:
		allowed.add("alg")
		allowed.add("kpq")
		if "kpq" not in fields:
			raise PrayerError("hybrid head record is missing kpq=")
	elif "alg" in fields:
		allowed.add("alg")
	unknown = set(fields) - allowed
	if unknown:
		raise PrayerError(f"head payload has unknown fields: {', '.join(sorted(unknown))}")
	if alg == ALG_ED25519 and "kpq" in fields:
		raise PrayerError("Ed25519 head record must not carry kpq=")
	public_raw = b64decode_exact(fields["k"], 32, "public key")
	signature = b64decode_exact(signature_b64, 64, "signature")
	public_key = Ed25519PublicKey.from_public_bytes(public_raw)
	try:
		public_key.verify(signature, signed_message(head, payload))
		ed_ok = True
	except InvalidSignature:
		ed_ok = False
	result: dict[str, object] = {
		"payload": payload,
		"signature": signature_b64,
		"fields": fields,
		"own": parse_own_list(fields["own"]),
		"public_key": public_key,
		"public_key_b64": fields["k"],
		"text": decode_text(fields["text"]),
		"ed25519_ok": ed_ok,
		"signature_ok": ed_ok,
		"set": fields["set"],
		"alg": alg,
	}
	if alg == ALG_HYBRID:
		require_mldsa()
		pq_raw = b64decode_exact(fields["kpq"], MLDSA44_PUBLIC_LEN, "ML-DSA public key")
		result["pq_public_key"] = MLDSA44PublicKey.from_public_bytes(pq_raw)
		result["pq_public_key_b64"] = fields["kpq"]
	return result


def parse_pq_sig_record(value: str) -> dict[str, object]:
	fields = parse_fields(value)
	if fields.get("alg") != ALG_HYBRID:
		raise PrayerError("ML-DSA signature record must set alg=hybrid")
	if "spq" not in fields:
		raise PrayerError("ML-DSA signature record is missing spq=")
	unknown = set(fields) - {"v", "alg", "spq"}
	if unknown:
		raise PrayerError(f"ML-DSA signature record has unknown fields: {', '.join(sorted(unknown))}")
	signature = b64decode_exact(fields["spq"], MLDSA44_SIG_LEN, "ML-DSA signature")
	return {"fields": fields, "signature": signature, "signature_b64": fields["spq"]}


def verify_pq_signature(
	pq_public_key: MLDSA44PublicKey,
	signature: bytes,
	head: str,
	payload: str,
) -> bool:
	try:
		pq_public_key.verify(signature, signed_message(head, payload), MLDSA_CONTEXT)
		return True
	except InvalidSignature:
		return False


def parse_parked_record(value: str) -> dict[str, object]:
	fields = parse_fields(value)
	if "s" in fields or "spq" in fields:
		raise PrayerError("parked record must not carry a signature")
	if "head" not in fields:
		raise PrayerError("parked record is missing head=")
	unknown = set(fields) - {"v", "head", "text"}
	if unknown:
		raise PrayerError(f"parked record has unknown fields: {', '.join(sorted(unknown))}")
	result: dict[str, object] = {
		"fields": fields,
		"head": normalize_domain(fields["head"]),
	}
	if "text" in fields:
		result["text"] = decode_text(fields["text"])
	return result


def owner_for(domain: str) -> str:
	return record_name(domain)


def pq_owner_for(domain: str) -> str:
	return pq_sig_name(domain)
