"""Build and interpret unsigned prayer1 TXT records."""

from __future__ import annotations

from prayer1.codec import (
	build_record_value,
	is_prayer_record,
	prayer_text_from_value,
	prepare_text,
)
from prayer1.domains import record_name
from prayer1.errors import PrayerError


def build_prayer_record(
	text: str,
	*,
	prefix: str | None = None,
	ascii_fold: bool = False,
) -> str:
	prepared_text = prepare_text(text, ascii_fold_enabled=ascii_fold, what="prayer text")
	prepared_prefix = None
	if prefix is not None:
		prepared_prefix = prepare_text(prefix, ascii_fold_enabled=ascii_fold, what="prefix")
	return build_record_value(prepared_text, prepared_prefix)


def select_prayer_record(values: list[str], owner: str) -> str:
	"""Pick the single v=prayer1 record. Ignore unrelated TXT values."""
	matches = [value for value in values if is_prayer_record(value)]
	if not matches:
		raise PrayerError(f"no v=prayer1 TXT record at {owner}")
	if len(matches) > 1:
		raise PrayerError(f"ambiguous multiple v=prayer1 TXT records at {owner}")
	return matches[0]


def owner_for(domain: str, *, apex: bool = False) -> str:
	return record_name(domain, apex=apex)


def parse_prayer_value(value: str) -> dict[str, str]:
	return {
		"value": value,
		"text": prayer_text_from_value(value),
	}
