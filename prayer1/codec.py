"""Record text encoding, parsing, and TXT splitting."""

from __future__ import annotations

import base64
import binascii
import re
from typing import Iterable

from prayer1.domains import normalize_domain
from prayer1.errors import PrayerError

VERSION = "v=prayer1"
DEFAULT_SET = "guardian"
ALG_ED25519 = "ed25519"
ALG_HYBRID = "hybrid"
MAX_TXT_STRING = 255
MAX_CLOUDFLARE_WIRE = 4096
MLDSA44_PUBLIC_LEN = 1312
MLDSA44_SIG_LEN = 2420
MLDSA_CONTEXT = b"prayer1"
PRINTABLE_ASCII = re.compile(r"^[\x20-\x7e]*$")
FIELD_SPLIT = "; "


def encode_text(text: str) -> str:
	"""Percent-encode free text so DNS values stay printable ASCII.

	`;` is encoded as `%3B` and `%` as `%25`. Other non-printable or
	non-ASCII characters are UTF-8 percent-encoded. Double quotes and
	backslashes are encoded so BIND quoting stays unambiguous.
	"""
	if text is None:
		raise PrayerError("text is missing")
	out: list[str] = []
	for char in text:
		code = ord(char)
		if char in '%;"\\' or code < 0x20 or code > 0x7E:
			for byte in char.encode("utf-8"):
				out.append(f"%{byte:02X}")
		else:
			out.append(char)
	return "".join(out)


def decode_text(value: str) -> str:
	"""Decode a percent-encoded text field."""
	raw = bytearray()
	i = 0
	while i < len(value):
		char = value[i]
		if char == "%":
			hexpart = value[i + 1 : i + 3]
			if len(hexpart) != 2 or any(c not in "0123456789ABCDEFabcdef" for c in hexpart):
				raise PrayerError("text field has an invalid percent-encoding")
			raw.append(int(hexpart, 16))
			i += 3
			continue
		code = ord(char)
		if code < 0x20 or code > 0x7E:
			raise PrayerError("text field is not printable ASCII")
		raw.append(code)
		i += 1
	try:
		return raw.decode("utf-8")
	except UnicodeDecodeError as exc:
		raise PrayerError("text field is not valid UTF-8 after decoding") from exc


def require_printable_ascii(value: str, what: str) -> None:
	if not PRINTABLE_ASCII.match(value):
		raise PrayerError(f"{what} must be printable ASCII")
	if '"' in value or "\\" in value:
		raise PrayerError(f"{what} must not contain quotes or backslashes")


def split_txt_strings(value: str) -> list[str]:
	"""Split a record value into DNS character-strings of at most 255 bytes."""
	require_printable_ascii(value, "record value")
	data = value.encode("ascii")
	if not data:
		raise PrayerError("record value is empty")
	chunks = [
		data[i : i + MAX_TXT_STRING].decode("ascii") for i in range(0, len(data), MAX_TXT_STRING)
	]
	for chunk in chunks:
		if len(chunk.encode("ascii")) > MAX_TXT_STRING:
			raise PrayerError("TXT character-string exceeds 255 bytes")
	return chunks


def join_txt_strings(strings: Iterable[bytes | str]) -> str:
	"""Concatenate character-strings from one TXT record with no separator."""
	parts: list[bytes] = []
	for item in strings:
		if isinstance(item, str):
			parts.append(item.encode("ascii"))
		else:
			parts.append(item)
		if len(parts[-1]) > MAX_TXT_STRING:
			raise PrayerError("TXT character-string exceeds 255 bytes")
	joined = b"".join(parts)
	try:
		text = joined.decode("ascii")
	except UnicodeDecodeError as exc:
		raise PrayerError("TXT value is not ASCII") from exc
	require_printable_ascii(text, "TXT value")
	return text


def try_join_txt_strings(strings: Iterable[bytes | str]) -> str | None:
	"""Join one TXT RR, or return None if it cannot be a prayer1 value."""
	try:
		return join_txt_strings(strings)
	except (PrayerError, UnicodeEncodeError):
		return None


def parse_fields(value: str) -> dict[str, str]:
	"""Parse `; `-separated key=value fields. Reject duplicates."""
	require_printable_ascii(value, "record value")
	if value.endswith(";") or value.endswith(" "):
		raise PrayerError("record value must not end with a semicolon or space")
	if value != VERSION and not value.startswith(VERSION + ";"):
		raise PrayerError("record does not start with v=prayer1")
	parts = value.split(FIELD_SPLIT)
	fields: dict[str, str] = {}
	for index, part in enumerate(parts):
		if "=" not in part:
			raise PrayerError(f"malformed field: {part!r}")
		key, field_value = part.split("=", 1)
		if not key or key.strip() != key or " " in key:
			raise PrayerError(f"malformed field name: {key!r}")
		if key in fields:
			raise PrayerError(f"duplicate field: {key}")
		if index == 0 and part != VERSION:
			raise PrayerError("v=prayer1 must be the first field")
		fields[key] = field_value
	if fields.get("v") != "prayer1":
		raise PrayerError("record version must be v=prayer1")
	return fields


def split_signature(value: str) -> tuple[str, str]:
	"""Split a head record into unsigned payload and signature."""
	marker = FIELD_SPLIT + "s="
	index = value.rfind(marker)
	if index < 0:
		raise PrayerError("head record is missing a trailing s= signature")
	payload = value[:index]
	signature = value[index + len(marker) :]
	if not payload or not signature:
		raise PrayerError("head record payload or signature is empty")
	if FIELD_SPLIT + "s=" in payload:
		raise PrayerError("head record has more than one signature field")
	return payload, signature


def parse_own_list(value: str) -> list[str]:
	if not value:
		raise PrayerError("own= is empty")
	if " " in value:
		raise PrayerError("own= must not contain spaces")
	domains = [normalize_domain(item) for item in value.split(",")]
	if any(not item for item in value.split(",")):
		raise PrayerError("own= contains an empty domain")
	seen: set[str] = set()
	for domain in domains:
		if domain in seen:
			raise PrayerError(f"duplicate domain in own=: {domain}")
		seen.add(domain)
	return domains


def b64decode_exact(value: str, expected_len: int, what: str) -> bytes:
	try:
		raw = base64.b64decode(value, validate=True)
	except (ValueError, binascii.Error) as exc:
		raise PrayerError(f"{what} is not valid base64") from exc
	if len(raw) != expected_len:
		raise PrayerError(f"{what} has the wrong length")
	# Re-encode to reject non-canonical encodings with extra bits.
	if base64.b64encode(raw).decode("ascii") != value:
		raise PrayerError(f"{what} is not canonical base64")
	return raw


def b64encode(raw: bytes) -> str:
	return base64.b64encode(raw).decode("ascii")
