"""Prayer text sanitization, record values, and TXT splitting."""

from __future__ import annotations

import re
import unicodedata
from typing import Iterable

from prayer1.errors import PrayerError

VERSION_TAG = "v=prayer1"
RECORD_PREFIX = VERSION_TAG + " "
MAX_TXT_STRING = 255
MAX_CLOUDFLARE_WIRE = 4096
PRINTABLE_ASCII = re.compile(r"^[\x20-\x7e]*$")
WHITESPACE = re.compile(r"\s+")

# Latin letters that NFKD does not decompose to ASCII.
_FOLD_MAP = str.maketrans(
	{
		"Æ": "AE",
		"æ": "ae",
		"Ǽ": "AE",
		"ǽ": "ae",
		"Œ": "OE",
		"œ": "oe",
		"Ø": "O",
		"ø": "o",
		"Ð": "D",
		"ð": "d",
		"Þ": "TH",
		"þ": "th",
		"ß": "ss",
		"Ł": "L",
		"ł": "l",
		"Đ": "D",
		"đ": "d",
	}
)


def collapse_whitespace(text: str) -> str:
	"""Turn newlines and runs of whitespace into single spaces."""
	return WHITESPACE.sub(" ", text).strip()


def ascii_fold(text: str) -> str:
	"""Transliterate common Latin accents and ligatures to ASCII."""
	mapped = text.translate(_FOLD_MAP)
	decomposed = unicodedata.normalize("NFKD", mapped)
	stripped = "".join(char for char in decomposed if not unicodedata.combining(char))
	# NFKD can expose ligatures such as ǽ -> æ + acute; fold those too.
	return stripped.translate(_FOLD_MAP)


def prepare_text(text: str, *, ascii_fold_enabled: bool, what: str) -> str:
	"""Normalize prayer or prefix text for a DNS TXT value."""
	if text is None:
		raise PrayerError(f"{what} is missing")
	collapsed = collapse_whitespace(text)
	if not collapsed:
		raise PrayerError(f"{what} is empty")
	if ascii_fold_enabled:
		collapsed = collapse_whitespace(ascii_fold(collapsed))
		if not collapsed:
			raise PrayerError(f"{what} is empty after ASCII folding")
	require_record_ascii(collapsed, what)
	return collapsed


def require_record_ascii(value: str, what: str) -> None:
	"""Reject control characters, quotes, backslashes, and non-ASCII."""
	if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
		raise PrayerError(f"{what} must not contain control characters")
	if '"' in value or "\\" in value:
		raise PrayerError(f"{what} must not contain quotes or backslashes")
	if not PRINTABLE_ASCII.match(value):
		raise PrayerError(f"{what} must be printable ASCII; pass --ascii-fold to transliterate accents")


def build_record_value(text: str, prefix: str | None = None) -> str:
	"""Build `v=prayer1 <text>` or `v=prayer1 <prefix> <text>`."""
	if prefix:
		value = f"{RECORD_PREFIX}{prefix} {text}"
	else:
		value = f"{RECORD_PREFIX}{text}"
	require_record_ascii(value, "record value")
	if not value.startswith(RECORD_PREFIX):
		raise PrayerError("record value must start with v=prayer1 ")
	if value.startswith("v=spf1"):
		raise PrayerError("record value must not look like an SPF record")
	return value


def is_prayer_record(value: str) -> bool:
	"""True only for `v=prayer1 ` plus non-empty prayer text after trimming."""
	if not value.startswith(RECORD_PREFIX):
		return False
	return bool(value[len(RECORD_PREFIX) :].strip())


def prayer_text_from_value(value: str) -> str:
	if not is_prayer_record(value):
		raise PrayerError("TXT value is not a v=prayer1 prayer record")
	return value[len(RECORD_PREFIX) :].strip()


def split_txt_strings(value: str) -> list[str]:
	"""Split a record value into DNS character-strings of at most 255 bytes."""
	require_record_ascii(value, "record value")
	data = value.encode("ascii")
	if not data:
		raise PrayerError("record value is empty")
	chunks = [
		data[i : i + MAX_TXT_STRING].decode("ascii") for i in range(0, len(data), MAX_TXT_STRING)
	]
	for chunk in chunks:
		if len(chunk.encode("ascii")) > MAX_TXT_STRING:
			raise PrayerError("TXT character-string exceeds 255 bytes")
	if "".join(chunks) != value:
		raise PrayerError("TXT character-string split changed the record value")
	return chunks


def join_txt_strings(strings: Iterable[bytes | str]) -> str:
	"""Concatenate character-strings from one TXT record with no separator."""
	parts: list[bytes] = []
	for item in strings:
		if isinstance(item, str):
			parts.append(item.encode("latin-1"))
		else:
			parts.append(item)
		if len(parts[-1]) > MAX_TXT_STRING:
			raise PrayerError("TXT character-string exceeds 255 bytes")
	joined = b"".join(parts)
	try:
		return joined.decode("utf-8")
	except UnicodeDecodeError:
		return joined.decode("latin-1")


def try_join_txt_strings(strings: Iterable[bytes | str]) -> str | None:
	"""Join one TXT RR, or return None if the strings cannot be read."""
	try:
		return join_txt_strings(strings)
	except PrayerError:
		return None
