"""Cloudflare DNS record comments."""

from __future__ import annotations

from prayer1.errors import PrayerError

MAX_COMMENT = 100

COMMENTS = {
	"en": {
		"head": "[info/prayer1] TXT v=prayer1 Ed25519: signed link to owned domains",
		"head-hybrid": "[info/prayer1] TXT v=prayer1 hybrid: Ed25519 and ML-DSA-44 signed claim",
		"pq-sig": "[info/prayer1] TXT v=prayer1 spq: ML-DSA-44 signature for the head claim",
		"parked": "[info/prayer1] TXT v=prayer1 head: points back to the head domain",
	},
	"sv": {
		"head": "[info/prayer1] TXT v=prayer1 Ed25519: signerad koppling till egna domäner",
		"head-hybrid": "[info/prayer1] TXT v=prayer1 hybrid: Ed25519 och ML-DSA-44 signerad claim",
		"pq-sig": "[info/prayer1] TXT v=prayer1 spq: ML-DSA-44-signatur för huvudclaimen",
		"parked": "[info/prayer1] TXT v=prayer1 head: pekar tillbaka till huvuddomänen",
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
