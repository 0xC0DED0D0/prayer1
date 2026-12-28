"""Verify published prayer1 records and report what was actually trusted."""

from __future__ import annotations

from dataclasses import dataclass, field

from prayer1.dnslookup import LookupFn, LookupResult, lookup_record
from prayer1.domains import normalize_domain, record_name
from prayer1.errors import PrayerError
from prayer1.keys import fingerprint_hex, parse_fingerprint, parse_public_key, public_key_b64
from prayer1.records import parse_head_record, parse_parked_record, select_prayer_record


@dataclass
class DomainReport:
	domain: str
	role: str
	status: str
	detail: str
	dnssec: str
	rcode: str


@dataclass
class VerifyReport:
	head: str
	signature_ok: bool
	internal_key_consistent: bool
	pinned: str
	dnssec_head: str
	trust_established: bool
	trust_sources: list[str]
	domains: list[DomainReport] = field(default_factory=list)
	notes: list[str] = field(default_factory=list)
	success: bool = False

	def render(self) -> str:
		lines = [
			f"head: {self.head}",
			f"record: {record_name(self.head)}",
			f"signature: {'valid' if self.signature_ok else 'INVALID'}",
			(
				"internal key consistency: "
				+ ("yes (k= in the same record; not a trust source)" if self.internal_key_consistent else "no")
			),
			f"pinned key: {self.pinned}",
			f"dnssec (head): {self.dnssec_head}",
			"trust sources: " + (", ".join(self.trust_sources) if self.trust_sources else "none"),
			"owned domains:",
		]
		for item in self.domains:
			lines.append(
				f"  {item.domain}: {item.status}; {item.detail}; rcode={item.rcode}; dnssec={item.dnssec}"
			)
		for note in self.notes:
			lines.append(f"note: {note}")
		if self.success:
			lines.append("result: success")
		elif self.signature_ok and not self.trust_established:
			lines.append(
				"result: untrusted (signature is internally consistent, "
				"but neither a pinned key nor a secure DNSSEC result was established)"
			)
		else:
			lines.append("result: failure")
		return "\n".join(lines) + "\n"


def _lookup_values(lookup: LookupFn, domain: str) -> LookupResult:
	return lookup(domain)


def verify_head(
	head: str,
	*,
	pubkey: str | None = None,
	fingerprint: str | None = None,
	dnssec: bool = False,
	doh: str | None = None,
	dot: str | None = None,
	tls_name: str | None = None,
	lookup: LookupFn | None = None,
) -> VerifyReport:
	head_n = normalize_domain(head)
	if lookup is None:

		def lookup(domain: str) -> LookupResult:
			return lookup_record(
				domain,
				dnssec=dnssec,
				doh=doh,
				dot=dot,
				tls_name=tls_name,
			)

	head_lookup = _lookup_values(lookup, head_n)
	if head_lookup.dnssec == "failed" or head_lookup.rcode == "SERVFAIL":
		raise PrayerError(f"DNSSEC or resolver failure looking up {record_name(head_n)}")

	try:
		head_value = select_prayer_record(head_lookup.values, record_name(head_n))
		parsed = parse_head_record(head_value, head_n)
	except PrayerError as exc:
		report = VerifyReport(
			head=head_n,
			signature_ok=False,
			internal_key_consistent=False,
			pinned="not checked",
			dnssec_head=head_lookup.dnssec,
			trust_established=False,
			trust_sources=[],
			notes=[str(exc)],
			success=False,
		)
		return report

	signature_ok = bool(parsed["signature_ok"])
	record_key_b64 = str(parsed["public_key_b64"])
	record_fp = fingerprint_hex(record_key_b64)

	pinned_status = "not provided"
	pin_ok = False
	if pubkey:
		pinned_key = parse_public_key(pubkey)
		pinned_b64 = public_key_b64(pinned_key)
		if pinned_b64 == record_key_b64:
			pinned_status = "match"
			pin_ok = True
		else:
			pinned_status = "MISMATCH"
	if fingerprint:
		expected = parse_fingerprint(fingerprint)
		if expected == record_fp:
			if pinned_status == "not provided":
				pinned_status = "fingerprint match"
			elif pinned_status == "match":
				pinned_status = "match (key and fingerprint)"
			pin_ok = pin_ok or pinned_status.startswith("fingerprint")
			if pinned_status == "match":
				pin_ok = True
			if expected == record_fp and pubkey:
				# already compared key; fingerprint must also match that key
				if fingerprint_hex(parse_public_key(pubkey)) != expected:
					pinned_status = "MISMATCH"
					pin_ok = False
		else:
			pinned_status = "fingerprint MISMATCH"
			pin_ok = False

	trust_sources: list[str] = []
	if pin_ok and signature_ok:
		trust_sources.append("pinned-key")
	if dnssec and head_lookup.dnssec == "secure" and signature_ok:
		trust_sources.append("dnssec")
	trust_established = bool(trust_sources)

	notes = [
		"The public key inside the head record only proves internal consistency.",
		"A network attacker can forge unsigned DNS answers unless DNSSEC is validated "
		"on a protected path to a trusted resolver.",
		"Parked back-pointers are claims of agreement; they are not covered by the head signature.",
		"prayer1 does not follow head= chains beyond the verified own= list.",
	]
	if dnssec and head_lookup.dnssec == "insecure":
		notes.append("Head zone DNSSEC status is insecure (unsigned or not validated).")
	if not dnssec:
		notes.append(
			"DNSSEC was not checked. Pass --dnssec to query a validating resolver over DoH or DoT."
		)

	domain_reports: list[DomainReport] = []
	backpointers_ok = True
	own = list(parsed["own"])
	for domain in own:
		item_lookup = _lookup_values(lookup, domain)
		if item_lookup.dnssec == "failed" or item_lookup.rcode == "SERVFAIL":
			raise PrayerError(f"DNSSEC or resolver failure looking up {record_name(domain)}")
		try:
			value = select_prayer_record(item_lookup.values, record_name(domain))
			parked = parse_parked_record(value)
			if parked["head"] != head_n:
				backpointers_ok = False
				domain_reports.append(
					DomainReport(
						domain=domain,
						role="parked",
						status="back-pointer mismatch",
						detail=f"head={parked['head']}",
						dnssec=item_lookup.dnssec,
						rcode=item_lookup.rcode,
					)
				)
				continue
			auth = "observed"
			if dnssec and item_lookup.dnssec == "secure":
				auth = "dnssec-secure"
			elif dnssec and item_lookup.dnssec == "insecure":
				auth = "observed without DNSSEC"
			domain_reports.append(
				DomainReport(
					domain=domain,
					role="parked",
					status="back-pointer OK",
					detail=auth,
					dnssec=item_lookup.dnssec,
					rcode=item_lookup.rcode,
				)
			)
		except PrayerError as exc:
			backpointers_ok = False
			domain_reports.append(
				DomainReport(
					domain=domain,
					role="parked",
					status="back-pointer missing",
					detail=str(exc),
					dnssec=item_lookup.dnssec,
					rcode=item_lookup.rcode,
				)
			)

	# If DNSSEC is the only trust source, parked answers must also be secure.
	if trust_sources == ["dnssec"]:
		insecure_parked = [item.domain for item in domain_reports if item.dnssec != "secure"]
		if insecure_parked:
			trust_established = False
			notes.append(
				"DNSSEC is the only trust source, but these parked lookups were not secure: "
				+ ", ".join(insecure_parked)
			)

	pin_required = bool(pubkey or fingerprint)
	success = signature_ok and trust_established and backpointers_ok
	if pin_required and not pin_ok:
		success = False

	return VerifyReport(
		head=head_n,
		signature_ok=signature_ok,
		internal_key_consistent=signature_ok,
		pinned=pinned_status,
		dnssec_head=head_lookup.dnssec,
		trust_established=trust_established,
		trust_sources=trust_sources,
		domains=domain_reports,
		notes=notes,
		success=success,
	)
