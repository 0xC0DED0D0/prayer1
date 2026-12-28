"""Domain-name normalization."""

from __future__ import annotations

import dns.exception
import dns.name

from prayer1.errors import PrayerError

RECORD_PREFIX = "_prayer"
PQ_SIG_PREFIX = "_prayer-pqs"


def normalize_domain(value: str) -> str:
	"""Return a lowercase punycode domain with no trailing dot."""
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
	try:
		name = dns.name.from_text(text)
	except dns.exception.DNSException as exc:
		raise PrayerError(f"invalid domain {value!r}: {exc}") from exc
	if name == dns.name.root:
		raise PrayerError("domain must not be the DNS root")
	normalized = name.to_text(omit_final_dot=True).lower()
	if normalized.startswith("*."):
		raise PrayerError(f"wildcard domains are not allowed: {value!r}")
	return normalized


def record_name(domain: str) -> str:
	"""Owner name for a prayer1 TXT record."""
	return f"{RECORD_PREFIX}.{normalize_domain(domain)}"


def pq_sig_name(domain: str) -> str:
	"""Owner name for the ML-DSA-44 signature TXT record."""
	return f"{PQ_SIG_PREFIX}.{normalize_domain(domain)}"


def fqdn(domain: str) -> str:
	"""Absolute DNS name with a trailing dot."""
	return normalize_domain(domain) + "."
