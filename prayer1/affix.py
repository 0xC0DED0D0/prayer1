"""Default prefix and suffix handling for prayer text."""

from __future__ import annotations

import re

from prayer1.codec import collapse_whitespace

DEFAULT_PREFIX = "+JMJ+"
DEFAULT_SUFFIX = "Amen."
AMEN_END = re.compile(r"(?i)(?:^|\s)amen\.?$")


def amen_like(suffix: str) -> bool:
	"""True when the suffix is Amen or Amen., ignoring case."""
	return collapse_whitespace(suffix).lower() in {"amen", "amen."}


def ends_with_suffix(text: str, suffix: str) -> bool:
	"""True when text already ends with the suffix.

	Amen suffixes match a trailing Amen or Amen. regardless of case, so
	prayers that already close with Amen are not given a second Amen.
	"""
	collapsed = collapse_whitespace(text)
	wanted = collapse_whitespace(suffix)
	if not collapsed or not wanted:
		return False
	if amen_like(wanted):
		return bool(AMEN_END.search(collapsed))
	return collapsed == wanted or collapsed.endswith(" " + wanted) or collapsed.endswith(wanted)


def strip_suffix(text: str, suffix: str) -> str:
	"""Remove a trailing suffix so shortening can put it back afterwards."""
	collapsed = collapse_whitespace(text)
	wanted = collapse_whitespace(suffix)
	if not wanted or not ends_with_suffix(collapsed, wanted):
		return collapsed
	if amen_like(wanted):
		return AMEN_END.sub("", collapsed).strip()
	if collapsed == wanted:
		return ""
	if collapsed.endswith(" " + wanted):
		return collapsed[: -(len(wanted) + 1)].rstrip()
	return collapsed[: -len(wanted)].rstrip()


def apply_suffix(text: str, suffix: str | None) -> tuple[str, bool, bool]:
	"""Append suffix unless the prayer already ends with it.

	Returns (text, added, already_present).
	"""
	collapsed = collapse_whitespace(text)
	if not suffix:
		return collapsed, False, False
	wanted = collapse_whitespace(suffix)
	if not wanted:
		return collapsed, False, False
	if ends_with_suffix(collapsed, wanted):
		return collapsed, False, True
	return f"{collapsed} {wanted}", True, False


def text_starts_with_prefix(text: str, prefix: str) -> bool:
	"""True when prayer text already begins with the prefix."""
	collapsed = collapse_whitespace(text)
	wanted = collapse_whitespace(prefix)
	if not collapsed or not wanted:
		return False
	return collapsed == wanted or collapsed.startswith(wanted + " ")
