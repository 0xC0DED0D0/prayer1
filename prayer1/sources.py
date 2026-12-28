"""Bundled and custom prayer libraries."""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from prayer1 import __version__
from prayer1.codec import collapse_whitespace, require_record_ascii
from prayer1.errors import PrayerError

MAX_SOURCE_BYTES = 256 * 1024
SOURCE_TIMEOUT = 10.0
USER_AGENT = f"prayer1/{__version__} (https://github.com/0xC0DED0D0/prayer1; DNS TXT prayer CLI)"
ID_PATTERN_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789-")


@dataclass(frozen=True)
class Prayer:
	id: str
	title: str
	lang: str
	text: str
	source: str | None = None
	attribution: str | None = None

	@property
	def byte_length(self) -> int:
		return len(self.text.encode("utf-8"))

	def as_dict(self) -> dict[str, str | int]:
		payload: dict[str, str | int] = {
			"id": self.id,
			"title": self.title,
			"lang": self.lang,
			"text": self.text,
			"bytes": self.byte_length,
		}
		if self.source:
			payload["source"] = self.source
		if self.attribution:
			payload["attribution"] = self.attribution
		return payload


def bundled_prayers() -> list[Prayer]:
	raw = files("prayer1").joinpath("data/prayers.json").read_text(encoding="utf-8")
	return parse_prayer_json(raw, origin="bundled prayers.json")


def load_prayers(source: str | None = None) -> list[Prayer]:
	"""Load bundled prayers, then overlay an optional custom source by id."""
	prayers = {item.id: item for item in bundled_prayers()}
	if source:
		for item in load_source(source):
			prayers[item.id] = item
	return sorted(prayers.values(), key=lambda item: item.id)


def load_source(source: str) -> list[Prayer]:
	text = source.strip()
	if not text:
		raise PrayerError("prayer source is empty")
	parsed = urlparse(text)
	if parsed.scheme:
		if parsed.scheme != "https":
			raise PrayerError("prayer sources must be a local JSON file or an HTTPS URL")
		return parse_prayer_json(fetch_https(text), origin=text)
	path = Path(text)
	if not path.is_file():
		raise PrayerError(f"prayer source not found: {text}")
	try:
		raw = path.read_text(encoding="utf-8")
	except OSError as exc:
		raise PrayerError(f"could not read prayer source {text}: {exc}") from exc
	return parse_prayer_json(raw, origin=text)


def fetch_https(url: str) -> str:
	parsed = urlparse(url)
	if parsed.scheme != "https" or not parsed.netloc:
		raise PrayerError("prayer sources must be a local JSON file or an HTTPS URL")
	request = urllib.request.Request(
		url,
		headers={
			"Accept": "application/json",
			"User-Agent": USER_AGENT,
		},
		method="GET",
	)
	try:
		with urllib.request.urlopen(
			request,
			timeout=SOURCE_TIMEOUT,
			context=ssl.create_default_context(),
		) as response:
			final_url = response.geturl()
			if urlparse(final_url).scheme != "https":
				raise PrayerError("HTTPS prayer source redirected to a non-HTTPS URL")
			payload = response.read(MAX_SOURCE_BYTES + 1)
	except PrayerError:
		raise
	except urllib.error.URLError as exc:
		raise PrayerError(f"could not fetch prayer source {url}: {exc}") from exc
	except TimeoutError as exc:
		raise PrayerError(f"timed out fetching prayer source {url}") from exc
	if len(payload) > MAX_SOURCE_BYTES:
		raise PrayerError(f"prayer source exceeds {MAX_SOURCE_BYTES} bytes: {url}")
	try:
		return payload.decode("utf-8")
	except UnicodeDecodeError as exc:
		raise PrayerError(f"prayer source is not UTF-8 JSON: {url}") from exc


def parse_prayer_json(raw: str, *, origin: str) -> list[Prayer]:
	try:
		payload = json.loads(raw)
	except json.JSONDecodeError as exc:
		raise PrayerError(f"prayer source is not valid JSON ({origin}): {exc}") from exc
	entries = _entries_from_payload(payload, origin)
	prayers: list[Prayer] = []
	seen: set[str] = set()
	for index, entry in enumerate(entries):
		prayer = _parse_entry(entry, origin=origin, index=index)
		if prayer.id in seen:
			raise PrayerError(f"duplicate prayer id {prayer.id!r} in {origin}")
		seen.add(prayer.id)
		prayers.append(prayer)
	if not prayers:
		raise PrayerError(f"prayer source contains no prayers: {origin}")
	return prayers


def _entries_from_payload(payload: Any, origin: str) -> list[Any]:
	if isinstance(payload, list):
		return payload
	if isinstance(payload, dict) and isinstance(payload.get("prayers"), list):
		return payload["prayers"]
	raise PrayerError(
		f"prayer source must be a JSON array or an object with a prayers array ({origin})"
	)


def _parse_entry(entry: Any, *, origin: str, index: int) -> Prayer:
	if not isinstance(entry, dict):
		raise PrayerError(f"prayer entry {index} in {origin} must be an object")
	missing = [field for field in ("id", "title", "lang", "text") if field not in entry]
	if missing:
		raise PrayerError(f"prayer entry {index} in {origin} is missing {', '.join(missing)}")
	prayer_id = _require_string(entry["id"], "id", origin, index).strip().lower()
	title = collapse_whitespace(_require_string(entry["title"], "title", origin, index))
	lang = _require_string(entry["lang"], "lang", origin, index).strip().lower()
	text = collapse_whitespace(_require_string(entry["text"], "text", origin, index))
	source = _optional_string(entry.get("source"), "source", origin, index)
	attribution = _optional_string(entry.get("attribution"), "attribution", origin, index)
	if not prayer_id or any(char not in ID_PATTERN_CHARS for char in prayer_id):
		raise PrayerError(f"prayer id {prayer_id!r} in {origin} is invalid")
	if prayer_id.startswith("-") or prayer_id.endswith("-") or "--" in prayer_id:
		raise PrayerError(f"prayer id {prayer_id!r} in {origin} is invalid")
	if not title:
		raise PrayerError(f"prayer {prayer_id!r} in {origin} has an empty title")
	if not lang or any(char not in "abcdefghijklmnopqrstuvwxyz-" for char in lang):
		raise PrayerError(f"prayer {prayer_id!r} in {origin} has an invalid lang")
	if not text:
		raise PrayerError(f"prayer {prayer_id!r} in {origin} has empty text")
	require_record_ascii(text, f"prayer {prayer_id!r} text")
	require_record_ascii(title, f"prayer {prayer_id!r} title")
	if source:
		require_record_ascii(source, f"prayer {prayer_id!r} source")
	if attribution:
		require_record_ascii(attribution, f"prayer {prayer_id!r} attribution")
	return Prayer(
		id=prayer_id,
		title=title,
		lang=lang,
		text=text,
		source=source,
		attribution=attribution,
	)


def _require_string(value: Any, field: str, origin: str, index: int) -> str:
	if not isinstance(value, str):
		raise PrayerError(f"prayer entry {index} in {origin} has a non-string {field}")
	return value


def _optional_string(value: Any, field: str, origin: str, index: int) -> str | None:
	if value is None:
		return None
	text = collapse_whitespace(_require_string(value, field, origin, index))
	return text or None


def prayer_by_id(prayers: list[Prayer], prayer_id: str) -> Prayer:
	wanted = prayer_id.strip().lower()
	for item in prayers:
		if item.id == wanted:
			return item
	raise PrayerError(f"unknown prayer id: {prayer_id}")
