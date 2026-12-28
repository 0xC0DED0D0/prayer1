"""Read-only DNS lookups. Never updates DNS."""

from __future__ import annotations

import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlparse

import dns.exception
import dns.flags
import dns.message
import dns.query
import dns.rcode
import dns.rdatatype
import dns.resolver

from prayer1.codec import try_join_txt_strings
from prayer1.domains import record_name
from prayer1.errors import PrayerError

DEFAULT_DOH = "https://cloudflare-dns.com/dns-query"
DEFAULT_DOT_HOST = "1.1.1.1"
DEFAULT_DOT_NAME = "cloudflare-dns.com"
TIMEOUT = 5.0

DnssecStatus = str  # secure | insecure | failed | unchecked


@dataclass
class LookupResult:
	owner: str
	values: list[str]
	rcode: str
	dnssec: DnssecStatus
	transport: str
	error: str | None = None


LookupFn = Callable[[str], LookupResult]


def _txt_values(response: dns.message.Message, owner: str) -> list[str]:
	values: list[str] = []
	owner_name = dns.name.from_text(owner)
	for rrset in response.answer:
		if rrset.rdtype != dns.rdatatype.TXT:
			continue
		if rrset.name != owner_name and rrset.name.to_text(omit_final_dot=True).lower() != owner:
			# Follow CNAME only as part of the same answer? Spec says do not follow chains
			# of prayer claims. CNAME at _prayer is unusual; ignore other names.
			continue
		for rdata in rrset:
			joined = try_join_txt_strings(rdata.strings)
			if joined is not None:
				values.append(joined)
	return values


def _dnssec_from_response(response: dns.message.Message, checked: bool) -> DnssecStatus:
	if not checked:
		return "unchecked"
	rcode = response.rcode()
	if rcode == dns.rcode.SERVFAIL:
		return "failed"
	if rcode not in (dns.rcode.NOERROR, dns.rcode.NXDOMAIN):
		return "failed"
	if response.flags & dns.flags.AD:
		return "secure"
	return "insecure"


def _rcode_name(response: dns.message.Message) -> str:
	return dns.rcode.to_text(response.rcode())


def _reject_servfail(response: dns.message.Message, owner: str) -> None:
	if response.rcode() == dns.rcode.SERVFAIL:
		raise PrayerError(f"SERVFAIL looking up TXT {owner}")


def query_doh(owner: str, url: str = DEFAULT_DOH, dnssec: bool = False) -> LookupResult:
	parsed = urlparse(url)
	if parsed.scheme != "https" or not parsed.netloc:
		raise PrayerError("DNSSEC checks require a DNS-over-HTTPS URL (https://...)")
	query = dns.message.make_query(owner, dns.rdatatype.TXT, want_dnssec=dnssec)
	if dnssec:
		query.flags |= dns.flags.AD
	request = urllib.request.Request(
		url,
		data=query.to_wire(),
		method="POST",
		headers={
			"Content-Type": "application/dns-message",
			"Accept": "application/dns-message",
		},
	)
	try:
		with urllib.request.urlopen(
			request,
			timeout=TIMEOUT,
			context=ssl.create_default_context(),
		) as resp:
			wire = resp.read()
	except urllib.error.URLError as exc:
		raise PrayerError(f"DNS-over-HTTPS lookup failed for {owner}: {exc}") from exc
	response = dns.message.from_wire(wire)
	_reject_servfail(response, owner)
	return LookupResult(
		owner=owner,
		values=_txt_values(response, owner) if response.rcode() == dns.rcode.NOERROR else [],
		rcode=_rcode_name(response),
		dnssec=_dnssec_from_response(response, dnssec),
		transport=f"doh:{url}",
	)


def query_dot(
	owner: str,
	address: str = DEFAULT_DOT_HOST,
	tls_name: str = DEFAULT_DOT_NAME,
	dnssec: bool = False,
) -> LookupResult:
	if not tls_name:
		raise PrayerError("DNS-over-TLS requires a TLS server name for certificate checks")
	query = dns.message.make_query(owner, dns.rdatatype.TXT, want_dnssec=dnssec)
	if dnssec:
		query.flags |= dns.flags.AD
	try:
		response = dns.query.tls(
			query,
			address,
			timeout=TIMEOUT,
			server_hostname=tls_name,
			verify=True,
		)
	except (dns.exception.DNSException, OSError, ssl.SSLError) as exc:
		raise PrayerError(f"DNS-over-TLS lookup failed for {owner}: {exc}") from exc
	_reject_servfail(response, owner)
	return LookupResult(
		owner=owner,
		values=_txt_values(response, owner) if response.rcode() == dns.rcode.NOERROR else [],
		rcode=_rcode_name(response),
		dnssec=_dnssec_from_response(response, dnssec),
		transport=f"dot:{tls_name}@{address}",
	)


def query_system(owner: str) -> LookupResult:
	"""Unprotected stub lookup. DNSSEC is not treated as verified."""
	resolver = dns.resolver.Resolver()
	resolver.lifetime = TIMEOUT
	try:
		answer = resolver.resolve(owner, "TXT", raise_on_no_answer=False)
	except dns.resolver.NXDOMAIN:
		return LookupResult(
			owner=owner,
			values=[],
			rcode="NXDOMAIN",
			dnssec="unchecked",
			transport="system",
		)
	except dns.resolver.NoNameservers as exc:
		raise PrayerError(f"SERVFAIL or no nameservers looking up TXT {owner}: {exc}") from exc
	except dns.exception.Timeout as exc:
		raise PrayerError(f"timeout looking up TXT {owner}") from exc
	except dns.resolver.YXDOMAIN as exc:
		raise PrayerError(f"invalid name looking up TXT {owner}: {exc}") from exc
	values: list[str] = []
	if answer.rrset is not None:
		for rdata in answer.rrset:
			joined = try_join_txt_strings(rdata.strings)
			if joined is not None:
				values.append(joined)
	return LookupResult(
		owner=owner,
		values=values,
		rcode="NOERROR",
		dnssec="unchecked",
		transport="system",
	)


def lookup_owner(
	owner: str,
	*,
	dnssec: bool = False,
	doh: str | None = None,
	dot: str | None = None,
	tls_name: str | None = None,
) -> LookupResult:
	if dnssec:
		if doh and dot:
			raise PrayerError("choose either DNS-over-HTTPS or DNS-over-TLS, not both")
		if dot:
			return query_dot(owner, address=dot, tls_name=tls_name or DEFAULT_DOT_NAME, dnssec=True)
		return query_doh(owner, url=doh or DEFAULT_DOH, dnssec=True)
	if doh:
		return query_doh(owner, url=doh, dnssec=False)
	if dot:
		return query_dot(owner, address=dot, tls_name=tls_name or DEFAULT_DOT_NAME, dnssec=False)
	return query_system(owner)


def lookup_record(
	domain: str,
	*,
	dnssec: bool = False,
	doh: str | None = None,
	dot: str | None = None,
	tls_name: str | None = None,
) -> LookupResult:
	return lookup_owner(
		record_name(domain),
		dnssec=dnssec,
		doh=doh,
		dot=dot,
		tls_name=tls_name,
	)
