"""Verify published prayer1 records and report what was actually trusted."""

from __future__ import annotations

from dataclasses import dataclass, field

from prayer1.codec import ALG_ED25519, ALG_HYBRID
from prayer1.dnslookup import LookupFn, LookupResult, lookup_owner
from prayer1.domains import normalize_domain, pq_sig_name, record_name
from prayer1.errors import PrayerError
from prayer1.keys import (
	fingerprint_hex,
	hybrid_fingerprint_hex,
	parse_fingerprint,
	parse_pq_public_key,
	parse_public_key,
	pq_fingerprint_hex,
	pq_public_key_b64,
	public_key_b64,
)
from prayer1.records import (
	parse_head_record,
	parse_parked_record,
	parse_pq_sig_record,
	select_prayer_record,
	verify_pq_signature,
)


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
	alg: str = ALG_HYBRID
	ed25519_ok: bool = False
	mldsa_ok: bool | None = None
	domains: list[DomainReport] = field(default_factory=list)
	notes: list[str] = field(default_factory=list)
	success: bool = False
	partial: bool = False
	backpointers_authenticated: bool = False

	def render(self) -> str:
		lines = [
			f"head: {self.head}",
			f"record: {record_name(self.head)}",
			f"algorithm: {self.alg}",
			f"ed25519 signature: {'valid' if self.ed25519_ok else 'INVALID'}",
		]
		if self.mldsa_ok is None:
			lines.append("ml-dsa-44 signature: not applicable")
		else:
			lines.append(f"ml-dsa-44 signature: {'valid' if self.mldsa_ok else 'INVALID'}")
		lines.extend(
			[
				f"signature: {'valid' if self.signature_ok else 'INVALID'}",
				(
					"internal key consistency: "
					+ ("yes (published keys only; not a trust source)" if self.internal_key_consistent else "no")
				),
				f"pinned key: {self.pinned}",
				f"dnssec (head): {self.dnssec_head}",
				(
					"back-pointers: "
					+ ("DNSSEC-authenticated" if self.backpointers_authenticated else "not DNSSEC-authenticated")
				),
				"trust sources: " + (", ".join(self.trust_sources) if self.trust_sources else "none"),
				"owned domains:",
			]
		)
		for item in self.domains:
			lines.append(
				f"  {item.domain}: {item.status}; {item.detail}; rcode={item.rcode}; dnssec={item.dnssec}"
			)
		for note in self.notes:
			lines.append(f"note: {note}")
		if self.success:
			lines.append("result: success")
		elif self.partial:
			lines.append(
				"result: partial (head claim authenticated, but back-pointers were not DNSSEC-authenticated)"
			)
		elif self.signature_ok and not self.trust_established:
			lines.append(
				"result: untrusted (signature is internally consistent, "
				"but neither a pinned key nor a secure DNSSEC result was established)"
			)
		else:
			lines.append("result: failure")
		return "\n".join(lines) + "\n"


def _fail_report(head: str, dnssec: str, note: str, alg: str) -> VerifyReport:
	return VerifyReport(
		head=head,
		signature_ok=False,
		internal_key_consistent=False,
		pinned="not checked",
		dnssec_head=dnssec,
		trust_established=False,
		trust_sources=[],
		alg=alg,
		notes=[note],
		success=False,
	)


def verify_head(
	head: str,
	*,
	pubkey: str | None = None,
	fingerprint: str | None = None,
	pq_pubkey: str | None = None,
	pq_fingerprint: str | None = None,
	hybrid_fingerprint: str | None = None,
	alg: str = ALG_HYBRID,
	dnssec: bool = False,
	doh: str | None = None,
	dot: str | None = None,
	tls_name: str | None = None,
	lookup: LookupFn | None = None,
) -> VerifyReport:
	head_n = normalize_domain(head)
	if alg not in (ALG_HYBRID, ALG_ED25519):
		raise PrayerError(f"unsupported algorithm: {alg}")
	pin_requested = any([pubkey, fingerprint, pq_pubkey, pq_fingerprint, hybrid_fingerprint])
	# Pinned keys authenticate the head claim, not unsigned back-pointers.
	# When pins are given, check parked records with DNSSEC automatically.
	parked_dnssec = dnssec or pin_requested
	if lookup is None:

		def lookup(owner: str) -> LookupResult:
			return lookup_owner(
				owner,
				dnssec=dnssec,
				doh=doh,
				dot=dot,
				tls_name=tls_name,
			)

		def parked_lookup(owner: str) -> LookupResult:
			return lookup_owner(
				owner,
				dnssec=parked_dnssec,
				doh=doh,
				dot=dot,
				tls_name=tls_name,
			)
	else:
		parked_lookup = lookup

	head_owner = record_name(head_n)
	head_lookup = lookup(head_owner)
	if head_lookup.dnssec == "failed" or head_lookup.rcode == "SERVFAIL":
		raise PrayerError(f"DNSSEC or resolver failure looking up {head_owner}")

	try:
		head_value = select_prayer_record(head_lookup.values, head_owner)
		parsed = parse_head_record(head_value, head_n)
	except PrayerError as exc:
		return _fail_report(head_n, head_lookup.dnssec, str(exc), alg)

	record_alg = str(parsed["alg"])
	if alg == ALG_HYBRID and record_alg != ALG_HYBRID:
		return _fail_report(
			head_n,
			head_lookup.dnssec,
			"downgrade rejected: hybrid verification expected, but the head record is Ed25519-only",
			record_alg,
		)
	if alg == ALG_ED25519 and record_alg == ALG_HYBRID:
		return _fail_report(
			head_n,
			head_lookup.dnssec,
			"head record is hybrid; verify with --alg hybrid so both signatures are required",
			record_alg,
		)

	ed_ok = bool(parsed["ed25519_ok"])
	pq_ok: bool | None = None
	pq_lookup_status = head_lookup.dnssec
	if record_alg == ALG_HYBRID:
		pq_owner = pq_sig_name(head_n)
		pq_lookup = lookup(pq_owner)
		pq_lookup_status = pq_lookup.dnssec
		if pq_lookup.dnssec == "failed" or pq_lookup.rcode == "SERVFAIL":
			raise PrayerError(f"DNSSEC or resolver failure looking up {pq_owner}")
		try:
			pq_value = select_prayer_record(pq_lookup.values, pq_owner)
			pq_parsed = parse_pq_sig_record(pq_value)
			pq_ok = verify_pq_signature(
				parsed["pq_public_key"],  # type: ignore[arg-type]
				pq_parsed["signature"],  # type: ignore[arg-type]
				head_n,
				str(parsed["payload"]),
			)
		except PrayerError as exc:
			return _fail_report(head_n, head_lookup.dnssec, str(exc), record_alg)

	signature_ok = ed_ok and (pq_ok is True if record_alg == ALG_HYBRID else True)
	record_key_b64 = str(parsed["public_key_b64"])
	record_fp = fingerprint_hex(record_key_b64)
	pq_key_b64 = str(parsed["pq_public_key_b64"]) if record_alg == ALG_HYBRID else None
	pq_fp = pq_fingerprint_hex(pq_key_b64) if pq_key_b64 else None
	hybrid_fp = hybrid_fingerprint_hex(record_key_b64, pq_key_b64) if pq_key_b64 is not None else None

	pinned_status = "not provided"
	pin_ok = False
	if record_alg == ALG_HYBRID:
		if pin_requested:
			ed_match = True
			pq_match = True
			parts: list[str] = []
			if pubkey:
				ed_match = public_key_b64(parse_public_key(pubkey)) == record_key_b64
				parts.append("Ed25519 match" if ed_match else "Ed25519 MISMATCH")
			if fingerprint:
				fp_match = parse_fingerprint(fingerprint) == record_fp
				ed_match = ed_match and fp_match
				parts.append("Ed25519 fingerprint match" if fp_match else "Ed25519 fingerprint MISMATCH")
			if pq_pubkey:
				pq_match = pq_public_key_b64(parse_pq_public_key(pq_pubkey)) == pq_key_b64
				parts.append("ML-DSA match" if pq_match else "ML-DSA MISMATCH")
			if pq_fingerprint:
				pq_fp_match = parse_fingerprint(pq_fingerprint) == pq_fp
				pq_match = pq_match and pq_fp_match
				parts.append("ML-DSA fingerprint match" if pq_fp_match else "ML-DSA fingerprint MISMATCH")
			if hybrid_fingerprint:
				hybrid_match = parse_fingerprint(hybrid_fingerprint) == hybrid_fp
				parts.append("hybrid fingerprint match" if hybrid_match else "hybrid fingerprint MISMATCH")
				ed_match = ed_match and hybrid_match
				pq_match = pq_match and hybrid_match
			covers_ed = bool(pubkey or fingerprint or hybrid_fingerprint)
			covers_pq = bool(pq_pubkey or pq_fingerprint or hybrid_fingerprint)
			if not covers_ed or not covers_pq:
				pinned_status = "incomplete (hybrid pinning must cover both public keys)"
				pin_ok = False
			elif ed_match and pq_match:
				pinned_status = "; ".join(parts) if parts else "match"
				pin_ok = True
			else:
				pinned_status = "; ".join(parts) if parts else "MISMATCH"
				pin_ok = False
	else:
		if pq_pubkey or pq_fingerprint or hybrid_fingerprint:
			pinned_status = "ML-DSA pin provided for an Ed25519-only record"
			pin_ok = False
		elif pubkey:
			if public_key_b64(parse_public_key(pubkey)) == record_key_b64:
				pinned_status = "match"
				pin_ok = True
			else:
				pinned_status = "MISMATCH"
		if fingerprint and pinned_status != "MISMATCH":
			if parse_fingerprint(fingerprint) == record_fp:
				pinned_status = (
					"fingerprint match" if pinned_status == "not provided" else "match (key and fingerprint)"
				)
				pin_ok = True
			else:
				pinned_status = "fingerprint MISMATCH"
				pin_ok = False

	trust_sources: list[str] = []
	if pin_ok and signature_ok:
		trust_sources.append("pinned-key")
	head_secure = head_lookup.dnssec == "secure"
	pq_secure = pq_lookup_status == "secure" if record_alg == ALG_HYBRID else True
	if dnssec and head_secure and pq_secure and signature_ok:
		trust_sources.append("dnssec")
	trust_established = bool(trust_sources)

	notes = [
		"The public keys inside the published records only prove internal consistency.",
		"A network attacker can forge unsigned DNS answers unless DNSSEC is validated "
		"on a protected path to a trusted resolver.",
		"Parked back-pointers are claims of agreement; they are not covered by the head signature.",
		"prayer1 does not follow head= chains beyond the verified own= list.",
		"Hybrid prayer1 signatures are post-quantum, but DNSSEC on most zones "
		"still uses classical algorithms.",
	]
	if dnssec and head_lookup.dnssec == "insecure":
		notes.append("Head zone DNSSEC status is insecure (unsigned or not validated).")
	if dnssec and record_alg == ALG_HYBRID and pq_lookup_status == "insecure":
		notes.append("ML-DSA signature record DNSSEC status is insecure.")
	if not dnssec:
		notes.append(
			"DNSSEC was not checked for the head claim. "
			"Pass --dnssec to query a validating resolver over DoH or DoT."
		)
	if pin_requested and not dnssec:
		notes.append(
			"Pinned keys authenticate the head claim only. "
			"Parked back-pointers are checked with DNSSEC automatically."
		)
	if alg == ALG_HYBRID:
		notes.append(
			"Hybrid verification requires both Ed25519 and ML-DSA-44 signatures. "
			"Ed25519-only records are rejected as a downgrade."
		)

	domain_reports: list[DomainReport] = []
	backpointers_ok = True
	own = list(parsed["own"])
	for domain in own:
		item_lookup = parked_lookup(record_name(domain))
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
			if item_lookup.dnssec == "secure":
				auth = "dnssec-secure"
			elif parked_dnssec and item_lookup.dnssec == "insecure":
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

	involved_secure = head_lookup.dnssec == "secure" and (
		pq_lookup_status == "secure" if record_alg == ALG_HYBRID else True
	)
	backpointers_authenticated = backpointers_ok and all(
		item.status == "back-pointer OK" and item.dnssec == "secure" for item in domain_reports
	)
	if dnssec and not involved_secure:
		trust_established = False
		notes.append("DNSSEC was requested, but not every head record was secure.")
	if dnssec and not backpointers_authenticated:
		notes.append("DNSSEC was requested, but not every parked back-pointer was secure.")
	if pin_ok and not backpointers_authenticated:
		notes.append(
			"Pinned keys authenticate the head claim, but the parked back-pointers "
			"were not DNSSEC-authenticated."
		)

	success = (
		signature_ok
		and trust_established
		and backpointers_ok
		and backpointers_authenticated
		and (involved_secure if dnssec else True)
	)
	if pin_requested and not pin_ok:
		success = False
	partial = (
		not success
		and not dnssec
		and signature_ok
		and pin_ok
		and backpointers_ok
		and not backpointers_authenticated
	)

	return VerifyReport(
		head=head_n,
		signature_ok=signature_ok,
		internal_key_consistent=signature_ok,
		pinned=pinned_status,
		dnssec_head=head_lookup.dnssec,
		trust_established=trust_established,
		trust_sources=trust_sources,
		alg=record_alg,
		ed25519_ok=ed_ok,
		mldsa_ok=pq_ok,
		domains=domain_reports,
		notes=notes,
		success=success,
		partial=partial,
		backpointers_authenticated=backpointers_authenticated,
	)
