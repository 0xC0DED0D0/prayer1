"""Cloudflare DNS record comments."""

from __future__ import annotations

from prayer1.errors import PrayerError

MAX_COMMENT = 100

COMMENTS = {
	"en": {
		"prayer": "[info/prayer1] TXT v=prayer1: unsigned prayer text under _prayer",
		"prayer-apex": "[info/prayer1] TXT v=prayer1: unsigned prayer text at the zone apex",
	},
	"sv": {
		"prayer": "[info/prayer1] TXT v=prayer1: osignerad bönetext under _prayer",
		"prayer-apex": "[info/prayer1] TXT v=prayer1: osignerad bönetext vid zonens apex",
	},
}


def comment_for(role: str, lang: str = "en") -> str:
	if lang not in COMMENTS:
		raise PrayerError(f"unsupported comment language: {lang}")
	if role not in COMMENTS[lang]:
		raise PrayerError(f"unknown comment role: {role}")
	text = COMMENTS[lang][role]
	validate_comment(text)
	return text


def validate_comment(text: str) -> None:
	if "\n" in text or "\r" in text:
		raise PrayerError("Cloudflare comments must be a single line")
	if len(text) > MAX_COMMENT:
		raise PrayerError(f"Cloudflare comment exceeds {MAX_COMMENT} characters")
	if text.endswith("."):
		raise PrayerError("Cloudflare comments must not end with a period")
	if "cf_tags=" in text:
		raise PrayerError("Cloudflare comments must not contain cf_tags=")
	if not text.startswith("[info/prayer1] TXT "):
		raise PrayerError("Cloudflare comments must use the [info/prayer1] TXT pattern")
