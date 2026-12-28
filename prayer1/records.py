"""Build and interpret prayer1 TXT records."""

from __future__ import annotations

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
	Ed25519PrivateKey,
	Ed25519PublicKey,
)

from prayer1.codec import (
	DEFAULT_SET,
	b64decode_exact,
	b64encode,
	decode_text,
	encode_text,
	parse_fields,
	parse_own_list,
	require_printable_ascii,
	split_signature,
)
from prayer1.domains import normalize_domain, record_name
from prayer1.errors import PrayerError
from prayer1.keys import public_key_b64


def signed_message(head: str, payload: str) -> bytes:
	return f"{normalize_domain(head)}|{payload}".encode("utf-8")


def build_head_payload(
	own: list[str],
	public_key: Ed25519PublicKey,
	text: str,
	set_name: str = DEFAULT_SET,
) -> str:
	if not own:
		raise PrayerError("at least one owned domain is required")
	normalized_own = [normalize_domain(item) for item in own]
	if len(set(normalized_own)) != len(normalized_own):
		raise PrayerError("owned domain list contains duplicates")
	if not set_name or any(ch in set_name for ch in ";= "):
		raise PrayerError("set name is invalid")
	require_printable_ascii(set_name, "set name")
	payload = (
		f"v=prayer1; set={set_name}; own={','.join(normalized_own)}; "
		f"k={public_key_b64(public_key)}; text={encode_text(text)}"
	)
	require_printable_ascii(payload, "payload")
	return payload


def sign_head_record(
	head: str,
	own: list[str],
	text: str,
	private_key: Ed25519PrivateKey,
	set_name: str = DEFAULT_SET,
) -> str:
	head_n = normalize_domain(head)
	for domain in own:
		if normalize_domain(domain) == head_n:
			raise PrayerError("head domain must not appear in the owned list")
	payload = build_head_payload(own, private_key.public_key(), text, set_name)
	signature = private_key.sign(signed_message(head_n, payload))
	return f"{payload}; s={b64encode(signature)}"


def build_parked_record(head: str, text: str | None = None) -> str:
	value = f"v=prayer1; head={normalize_domain(head)}"
	if text is not None:
		value += f"; text={encode_text(text)}"
	require_printable_ascii(value, "parked record")
	return value


def select_prayer_record(values: list[str], owner: str) -> str:
	"""Pick the single v=prayer1 record. Do not join across records."""
	matches = [value for value in values if value.startswith("v=prayer1")]
	if not matches:
		raise PrayerError(f"no v=prayer1 TXT record at {owner}")
	if len(matches) > 1:
		raise PrayerError(f"ambiguous multiple v=prayer1 TXT records at {owner}")
	return matches[0]


def parse_head_record(value: str, head: str) -> dict[str, object]:
	payload, signature_b64 = split_signature(value)
	fields = parse_fields(payload)
	for required in ("set", "own", "k", "text"):
		if required not in fields:
			raise PrayerError(f"head record is missing {required}=")
	unknown = set(fields) - {"v", "set", "own", "k", "text"}
	if unknown:
		raise PrayerError(f"head payload has unknown fields: {', '.join(sorted(unknown))}")
	public_raw = b64decode_exact(fields["k"], 32, "public key")
	signature = b64decode_exact(signature_b64, 64, "signature")
	public_key = Ed25519PublicKey.from_public_bytes(public_raw)
	try:
		public_key.verify(signature, signed_message(head, payload))
		signature_ok = True
	except InvalidSignature:
		signature_ok = False
	return {
		"payload": payload,
		"signature": signature_b64,
		"fields": fields,
		"own": parse_own_list(fields["own"]),
		"public_key": public_key,
		"public_key_b64": fields["k"],
		"text": decode_text(fields["text"]),
		"signature_ok": signature_ok,
		"set": fields["set"],
	}


def parse_parked_record(value: str) -> dict[str, object]:
	fields = parse_fields(value)
	if "s" in fields:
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
