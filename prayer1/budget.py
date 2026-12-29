"""Pre-EDNS0 DNS UDP response budget for prayer TXT records."""

from __future__ import annotations

from dataclasses import dataclass

from prayer1.codec import MAX_TXT_STRING, split_txt_strings
from prayer1.errors import PrayerError

PRE_EDNS0_UDP_LIMIT = 512
DNS_HEADER_BYTES = 12
QUESTION_FIXED_BYTES = 4  # QTYPE + QCLASS
COMPRESSED_NAME_POINTER_BYTES = 2
TXT_RR_FIXED_BYTES = 10  # type, class, ttl, rdlength
COMPRESSED_TXT_RR_OVERHEAD = COMPRESSED_NAME_POINTER_BYTES + TXT_RR_FIXED_BYTES
# Typical apex TXT RRset besides the prayer: SPF plus one verification TXT.
APEX_EXISTING_TXT_HEADROOM = 180


def dns_name_wire_length(owner: str) -> int:
	"""Uncompressed DNS wire length of an owner name, including the root label."""
	labels = [label for label in owner.rstrip(".").split(".") if label]
	if not labels:
		raise PrayerError("DNS name is empty")
	return sum(1 + len(label.encode("ascii")) for label in labels) + 1


def txt_rdata_wire_size(value: str) -> int:
	"""TXT RDATA size: one length octet plus payload for each character-string."""
	return sum(1 + len(chunk.encode("ascii")) for chunk in split_txt_strings(value))


def apex_headroom_bytes(*, apex: bool) -> int:
	return APEX_EXISTING_TXT_HEADROOM if apex else 0


@dataclass(frozen=True)
class PreEdns0Budget:
	"""Transparent 512-byte UDP budget for one prayer TXT response."""

	owner: str
	apex: bool
	name_wire_len: int
	headroom: int
	txt_budget: int

	@property
	def question_bytes(self) -> int:
		return self.name_wire_len + QUESTION_FIXED_BYTES

	@property
	def formula(self) -> str:
		headroom = (
			f" + {self.headroom} B apex headroom for typical existing TXT records" if self.headroom else ""
		)
		return (
			f"{DNS_HEADER_BYTES} B header + question ({self.name_wire_len} B owner + "
			f"{QUESTION_FIXED_BYTES} B) + compressed answer TXT RR "
			f"({COMPRESSED_TXT_RR_OVERHEAD} B + 1 B per character-string)"
			f"{headroom}"
		)

	def estimated_wire_size(self, value: str) -> int:
		"""Estimated UDP response size for this prayer TXT, plus apex headroom."""
		return (
			DNS_HEADER_BYTES
			+ self.question_bytes
			+ COMPRESSED_TXT_RR_OVERHEAD
			+ txt_rdata_wire_size(value)
			+ self.headroom
		)

	def remaining_margin(self, value: str) -> int:
		return PRE_EDNS0_UDP_LIMIT - self.estimated_wire_size(value)


def pre_edns0_budget(owner: str, *, apex: bool) -> PreEdns0Budget:
	"""Return the --pre-edns0 TXT budget for one owner name.

	The single-string TXT budget is the bytes left after the DNS header,
	question, compressed answer RR overhead, one character-string length
	prefix, and optional apex headroom. It is never larger than 255 bytes.
	"""
	name_wire_len = dns_name_wire_length(owner)
	headroom = apex_headroom_bytes(apex=apex)
	overhead = (
		DNS_HEADER_BYTES
		+ name_wire_len
		+ QUESTION_FIXED_BYTES
		+ COMPRESSED_TXT_RR_OVERHEAD
		+ 1
		+ headroom
	)
	raw_budget = PRE_EDNS0_UDP_LIMIT - overhead
	if raw_budget < 1:
		raise PrayerError(
			f"--pre-edns0 leaves no room for a TXT value at {owner}: "
			f"owner wire length {name_wire_len} B"
			+ (f" plus {headroom} B apex headroom" if headroom else "")
			+ f" already consumes the {PRE_EDNS0_UDP_LIMIT}-byte UDP limit"
		)
	return PreEdns0Budget(
		owner=owner,
		apex=apex,
		name_wire_len=name_wire_len,
		headroom=headroom,
		txt_budget=min(MAX_TXT_STRING, raw_budget),
	)


def pre_edns0_overflow_error(
	*,
	owner: str,
	value: str,
	budget: PreEdns0Budget,
	prayer_id: str | None = None,
) -> PrayerError:
	"""Build the --no-fit / --pre-edns0 overflow error."""
	txt_bytes = len(value.encode("ascii"))
	wire = budget.estimated_wire_size(value)
	who = f"prayer {prayer_id}" if prayer_id else "generated TXT value"
	headroom = f", including {budget.headroom} B reserved apex headroom" if budget.headroom else ""
	return PrayerError(
		f"{who} at {owner} is {txt_bytes} bytes; estimated --pre-edns0 DNS UDP "
		f"response is {wire} bytes{headroom}, which exceeds the "
		f"{PRE_EDNS0_UDP_LIMIT}-byte RFC 1035 limit. Pass --fit (the default) to "
		f"shorten the prayer to {budget.txt_budget} TXT bytes, or omit --pre-edns0"
	)
