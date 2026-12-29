"""Deterministic shortening so a prayer TXT value can fit in 255 bytes."""

from __future__ import annotations

import re

from prayer1.affix import ends_with_suffix, strip_suffix
from prayer1.codec import MAX_TXT_STRING, RECORD_PREFIX, collapse_whitespace
from prayer1.errors import PrayerError

STANZA_BREAK = re.compile(r"\n\s*\n")
SENTENCE_END = frozenset(".!?")
ELLIPSIS = "..."


def prayer_text_budget(
	prefix: str | None = None,
	suffix: str | None = None,
	max_txt_bytes: int = MAX_TXT_STRING,
) -> int:
	"""Bytes left for prayer text inside one TXT character-string."""
	overhead = len(RECORD_PREFIX.encode("ascii"))
	if prefix:
		overhead += len(prefix.encode("ascii")) + 1
	if suffix:
		overhead += len(suffix.encode("ascii")) + 1
	budget = max_txt_bytes - overhead
	if budget < 1:
		raise PrayerError(
			f"prefix leaves no room for prayer text in a {max_txt_bytes}-byte TXT character-string"
		)
	return budget


def record_byte_length(text: str, prefix: str | None = None) -> int:
	"""Byte length of the full `v=prayer1 ...` TXT value."""
	collapsed = collapse_whitespace(text)
	if prefix:
		value = f"{RECORD_PREFIX}{prefix} {collapsed}"
	else:
		value = f"{RECORD_PREFIX}{collapsed}"
	return len(value.encode("ascii"))


def fits_single_txt_string(
	text: str,
	prefix: str | None = None,
	max_txt_bytes: int = MAX_TXT_STRING,
) -> bool:
	return record_byte_length(text, prefix) <= max_txt_bytes


def shorten_prayer_text(
	text: str,
	*,
	prefix: str | None = None,
	suffix: str | None = None,
	max_txt_bytes: int = MAX_TXT_STRING,
) -> str:
	"""Return prayer text that fits in one TXT string of at most max_txt_bytes.

	If the collapsed text already fits, return the collapsed text unchanged.
	Otherwise prefer the first stanza, then a sentence boundary, then a clause
	boundary, then a word boundary plus an ellipsis. When suffix is set, it is
	kept at the end of the shortened text.
	"""
	if text is None:
		raise PrayerError("prayer text is missing")
	collapsed = collapse_whitespace(text)
	if not collapsed:
		raise PrayerError("prayer text is empty")
	if fits_single_txt_string(collapsed, prefix, max_txt_bytes):
		return collapsed
	preserved = collapse_whitespace(suffix) if suffix else ""
	body = collapsed
	stanza_source = text
	if preserved and ends_with_suffix(collapsed, preserved):
		body = strip_suffix(collapsed, preserved)
		if not body:
			raise PrayerError("prayer text is empty after removing the suffix")
		stanza_source = strip_suffix(text, preserved) or body
	budget = prayer_text_budget(prefix, preserved or None, max_txt_bytes)
	short = _shorten_body(stanza_source, body, budget)
	if preserved:
		if ends_with_suffix(short, preserved):
			short = strip_suffix(short, preserved)
		if not short:
			raise PrayerError(f"could not shorten prayer text to {max_txt_bytes} bytes")
		return f"{short} {preserved}"
	return short


def _shorten_body(original: str, working_source: str, budget: int) -> str:
	if _byte_len(working_source) <= budget:
		return working_source
	stanza = _first_stanza(original)
	working = collapse_whitespace(stanza) if stanza is not None else working_source
	if stanza is not None and working and _byte_len(working) <= budget:
		return working
	if not working:
		working = working_source

	sentence = _longest_ending_at(working, budget, SENTENCE_END)
	if sentence:
		return sentence
	clause = _longest_ending_at(working, budget, frozenset(";"))
	if clause:
		return clause
	return _word_boundary_ellipsis(working, budget)


def suggested_excerpt(
	text: str,
	*,
	prefix: str | None = None,
	max_txt_bytes: int = MAX_TXT_STRING,
) -> tuple[str, str, int]:
	"""Return shortened prayer text, full TXT value, and the value's byte length."""
	short = shorten_prayer_text(text, prefix=prefix, max_txt_bytes=max_txt_bytes)
	if prefix:
		value = f"{RECORD_PREFIX}{prefix} {short}"
	else:
		value = f"{RECORD_PREFIX}{short}"
	return short, value, len(value.encode("ascii"))


def overflow_warning(text: str, *, prefix: str | None = None) -> str:
	"""Friendly stderr warning for a TXT value longer than 255 bytes."""
	actual = record_byte_length(text, prefix)
	_short, value, fitted = suggested_excerpt(text, prefix=prefix)
	return (
		f"warning: generated TXT value is {actual} / {MAX_TXT_STRING} bytes\n"
		"Don't overdo it: keep it to one TXT record (<= 255 bytes) rather than bloating DNS\n"
		f"suggested excerpt ({fitted} / {MAX_TXT_STRING} bytes):\n"
		f"{value}\n"
		"hint: --fit is enabled by default; omit --no-fit to emit this shortened excerpt "
		"as one unsplit TXT string"
	)


def _byte_len(text: str) -> int:
	return len(text.encode("utf-8"))


def _first_stanza(text: str) -> str | None:
	normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip()
	if not STANZA_BREAK.search(normalized):
		return None
	first = STANZA_BREAK.split(normalized, maxsplit=1)[0]
	return first.strip() or None


def _longest_ending_at(text: str, budget: int, endings: frozenset[str]) -> str | None:
	best = ""
	for index, char in enumerate(text):
		if char not in endings:
			continue
		candidate = text[: index + 1].rstrip()
		if candidate and _byte_len(candidate) <= budget and len(candidate) > len(best):
			best = candidate
	return best or None


def _word_boundary_ellipsis(text: str, budget: int) -> str:
	if budget <= len(ELLIPSIS):
		clipped = text.encode("utf-8")[:budget].decode("utf-8", errors="ignore")
		if not clipped:
			raise PrayerError("could not shorten prayer text to 255 bytes")
		return clipped
	limit = budget - len(ELLIPSIS)
	window = text.encode("utf-8")[:limit].decode("utf-8", errors="ignore").rstrip()
	if " " in window:
		window = window.rsplit(" ", 1)[0].rstrip()
	if not window:
		window = text.encode("utf-8")[:limit].decode("utf-8", errors="ignore").rstrip()
	if not window:
		raise PrayerError(f"could not shorten prayer text to {budget} bytes")
	result = window + ELLIPSIS
	if _byte_len(result) > budget:
		result = window.encode("utf-8")[:limit].decode("utf-8", errors="ignore").rstrip() + ELLIPSIS
	return result
