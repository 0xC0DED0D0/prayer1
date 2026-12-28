"""Domain-name normalization."""

from __future__ import annotations

import re

import dns.exception
import dns.name

from prayer1.errors import PrayerError

RECORD_PREFIX = "_prayer"
HOST_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
MAX_HOSTNAME = 253


def normalize_domain(value: str) -> str:
	"""Return a lowercase punycode hostname with no trailing dot."""
	if value is None:
		raise PrayerError("domain is missing")
	text = value.strip()
	if not text:
		raise PrayerError("domain is empty")
	if any(ch.isspace() for ch in text):
		raise PrayerError(f"domain contains whitespace: {value!r}")
	if text.endswith("."):
		text = text[:-1]
		if text.endswith("."):
			raise PrayerError(f"domain has more than one trailing dot: {value!r}")
	if not text:
		raise PrayerError("domain is empty")
	if any(ch in text for ch in "/:@\\?#[]"):
		raise PrayerError(f"invalid domain {value!r}")
	try:
		name = dns.name.from_text(text)
	except dns.exception.DNSException as exc:
		raise PrayerError(f"invalid domain {value!r}: {exc}") from exc
	if name == dns.name.root:
		raise PrayerError("domain must not be the DNS root")
	try:
		normalized = name.to_text(omit_final_dot=True).lower()
	except UnicodeError as exc:
		raise PrayerError(f"invalid domain {value!r}: {exc}") from exc
	# dns.name may emit IDNA A-labels; encode remaining Unicode via IDNA.
	if not normalized.isascii():
		try:
			normalized = text.encode("idna").decode("ascii").lower()
		except UnicodeError as exc:
			raise PrayerError(f"invalid domain {value!r}: {exc}") from exc
	_validate_hostname(normalized, value)
	return normalized


def _validate_hostname(normalized: str, original: str) -> None:
	if normalized.startswith("*."):
		raise PrayerError(f"wildcard domains are not allowed: {original!r}")
	if len(normalized) > MAX_HOSTNAME:
		raise PrayerError(f"domain is too long: {original!r}")
	labels = normalized.split(".")
	if len(labels) < 2:
		raise PrayerError(f"domain must have at least two labels: {original!r}")
	for label in labels:
		if not HOST_LABEL.match(label):
			raise PrayerError(f"invalid hostname label in {original!r}")


def record_name(domain: str, *, apex: bool = False) -> str:
	"""Owner name for a prayer1 TXT record."""
	normalized = normalize_domain(domain)
	if apex:
		return normalized
	return f"{RECORD_PREFIX}.{normalized}"


def fqdn(domain: str) -> str:
	"""Absolute DNS name with a trailing dot."""
	return normalize_domain(domain) + "."


def absolute_name(name: str) -> str:
	"""Absolute owner name. Allows the prayer1 underscore prefix."""
	text = name.strip().rstrip(".").lower()
	if not text:
		raise PrayerError("DNS name is empty")
	return text + "."
