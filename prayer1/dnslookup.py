"""Read-only DNS lookups. Never updates DNS."""

from __future__ import annotations

from dataclasses import dataclass

import dns.exception
import dns.flags
import dns.resolver

from prayer1.codec import try_join_txt_strings
from prayer1.errors import PrayerError

TIMEOUT = 5.0


@dataclass(frozen=True)
class TxtAnswer:
	value: str
	chunks: int


@dataclass
class LookupResult:
	owner: str
	records: list[TxtAnswer]
	rcode: str
	dnssec_ad: bool
	error: str | None = None


def query_txt(owner: str) -> LookupResult:
	"""Look up TXT records at owner. Read-only; never updates DNS."""
	resolver = dns.resolver.Resolver()
	resolver.lifetime = TIMEOUT
	resolver.use_edns(edns=0, ednsflags=dns.flags.DO, payload=1232)
	try:
		answer = resolver.resolve(owner, "TXT", raise_on_no_answer=False)
	except dns.resolver.NXDOMAIN:
		return LookupResult(owner=owner, records=[], rcode="NXDOMAIN", dnssec_ad=False)
	except dns.resolver.NoAnswer:
		return LookupResult(owner=owner, records=[], rcode="NOERROR", dnssec_ad=False)
	except dns.resolver.NoNameservers as exc:
		raise PrayerError(f"SERVFAIL or no nameservers looking up TXT {owner}: {exc}") from exc
	except dns.exception.Timeout as exc:
		raise PrayerError(f"timeout looking up TXT {owner}") from exc
	except dns.resolver.YXDOMAIN as exc:
		raise PrayerError(f"invalid name looking up TXT {owner}: {exc}") from exc
	except dns.resolver.LifetimeTimeout as exc:
		raise PrayerError(f"timeout looking up TXT {owner}") from exc

	records: list[TxtAnswer] = []
	if answer.rrset is not None:
		for rdata in answer.rrset:
			joined = try_join_txt_strings(rdata.strings)
			if joined is None:
				continue
			records.append(TxtAnswer(value=joined, chunks=len(rdata.strings)))
	dnssec_ad = bool(answer.response.flags & dns.flags.AD)
	return LookupResult(
		owner=owner,
		records=records,
		rcode="NOERROR",
		dnssec_ad=dnssec_ad,
	)
