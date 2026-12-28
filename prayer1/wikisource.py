"""Fetch and clean Latin Wikisource prayer pages."""

from __future__ import annotations

import html
import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request

from prayer1 import __version__
from prayer1.codec import ascii_fold, collapse_whitespace
from prayer1.errors import PrayerError

WIKISOURCE_API = "https://la.wikisource.org/w/api.php"
WIKISOURCE_PAGE = "https://la.wikisource.org/wiki/"
MAX_WIKISOURCE_BYTES = 512 * 1024
WIKISOURCE_TIMEOUT = 10.0
USER_AGENT = f"prayer1/{__version__} (https://github.com/0xC0DED0D0/prayer1; DNS TXT prayer CLI)"

COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
REF_PAIR = re.compile(r"<ref\b[^>]*>.*?</ref>", re.DOTALL | re.IGNORECASE)
REF_EMPTY = re.compile(r"<ref\b[^>]*/>", re.IGNORECASE)
FILE_OR_CATEGORY = re.compile(
	r"\[\[(?:File|Image|Categoria|Category|Fasciculus):[^\]]*\]\]",
	re.IGNORECASE,
)
INTERWIKI = re.compile(r"\[\[[a-z]{2,3}(?:-[a-z]+)?:[^\]]*\]\]")
WIKI_LINK_LABEL = re.compile(r"\[\[([^|\]]+)\|([^\]]+)\]\]")
WIKI_LINK = re.compile(r"\[\[([^\]]+)\]\]")
EXTERNAL_LABEL = re.compile(r"\[https?://[^\s\]]+\s+([^\]]+)\]")
EXTERNAL_BARE = re.compile(r"\[https?://[^\]]+\]")
HEADING = re.compile(r"^=+\s*(.*?)\s*=+\s*$", re.MULTILINE)
HTML_STANZA_BREAK = re.compile(r"(?:<br\s*/?>\s*){2,}", re.IGNORECASE)
HTML_BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)
HTML_BLOCK_END = re.compile(
	r"</(?:p|div|poem|center|li|h[1-6]|blockquote|tr|table)>",
	re.IGNORECASE,
)
HTML_TAG = re.compile(r"<[^>]+>")
LITURGICAL_MARK = re.compile(r"[℣℟]\.?")
HORIZONTAL_RULE = re.compile(r"(?m)^-{4,}\s*$")
POEM_INDENT = re.compile(r"(?m)^:+")
LIST_MARK = re.compile(r"(?m)^[\*#;]+\s*")
DISAMBIGUATION = re.compile(r"\{\{\s*discretiva\s*\}\}", re.IGNORECASE)
SEE_ALSO = re.compile(
	r"(?is)(?:vide etiam|see also|versiones)\b.*$",
)
EDITORIAL_PAREN = re.compile(
	r"\(\s*modo\s+hexametrico\s*:.*?\)",
	re.IGNORECASE | re.DOTALL,
)
COPYRIGHT_MARK = re.compile(r"©|\(c\)\s*20\d{2}|copyright", re.IGNORECASE)


def page_url(title: str) -> str:
	slug = title.strip().replace(" ", "_")
	return WIKISOURCE_PAGE + urllib.parse.quote(slug, safe=":_()!,.'")


def fetch_wikisource_text(title: str) -> str:
	"""Fetch a Latin Wikisource page and return cleaned printable ASCII."""
	cleaned_title = title.strip()
	if not cleaned_title:
		raise PrayerError("Wikisource page title is empty")
	wikitext = fetch_wikisource_wikitext(cleaned_title)
	cleaned = clean_wikisource_markup(wikitext)
	if not cleaned:
		raise PrayerError(f"Wikisource page {cleaned_title!r} has no usable prayer text")
	return cleaned


def fetch_wikisource_wikitext(title: str) -> str:
	params = {
		"action": "query",
		"prop": "revisions",
		"rvprop": "content",
		"rvslots": "main",
		"titles": title,
		"redirects": "1",
		"format": "json",
		"formatversion": "2",
	}
	url = WIKISOURCE_API + "?" + urllib.parse.urlencode(params)
	payload = _https_get(url)
	try:
		data = json.loads(payload)
	except json.JSONDecodeError as exc:
		raise PrayerError(f"Wikisource API returned invalid JSON for {title!r}") from exc
	if "error" in data:
		info = data["error"].get("info") or data["error"].get("code") or "unknown error"
		raise PrayerError(f"Wikisource API error for {title!r}: {info}")
	pages = data.get("query", {}).get("pages")
	if not isinstance(pages, list) or not pages:
		raise PrayerError(f"Wikisource page not found: {title}")
	page = pages[0]
	if page.get("missing") or page.get("invalid"):
		raise PrayerError(f"Wikisource page not found: {title}")
	revisions = page.get("revisions") or []
	if not revisions:
		raise PrayerError(f"Wikisource page {title!r} has no revisions")
	slots = revisions[0].get("slots") or {}
	main = slots.get("main") or {}
	content = main.get("content")
	if not isinstance(content, str) or not content.strip():
		# formatversion=1 compatibility
		content = revisions[0].get("content") or revisions[0].get("*")
	if not isinstance(content, str) or not content.strip():
		raise PrayerError(f"Wikisource page {title!r} has empty content")
	if DISAMBIGUATION.search(content):
		raise PrayerError(
			f"Wikisource page {title!r} is a disambiguation or edition index; choose a specific prayer page"
		)
	if COPYRIGHT_MARK.search(content):
		raise PrayerError(
			f"Wikisource page {title!r} includes a copyright notice; choose a public-domain edition"
		)
	return content


def clean_wikisource_markup(raw: str) -> str:
	"""Strip wikitext/HTML and normalize to printable ASCII with stanza breaks."""
	text = COMMENT.sub("", raw)
	text = REF_PAIR.sub("", text)
	text = REF_EMPTY.sub("", text)
	text = _strip_templates(text)
	text = FILE_OR_CATEGORY.sub("", text)
	text = INTERWIKI.sub("", text)
	text = WIKI_LINK_LABEL.sub(r"\2", text)
	text = WIKI_LINK.sub(r"\1", text)
	text = EXTERNAL_LABEL.sub(r"\1", text)
	text = EXTERNAL_BARE.sub("", text)
	text = HEADING.sub(r"\1", text)
	text = text.replace("'''", "").replace("''", "")
	text = HTML_STANZA_BREAK.sub("\n\n", text)
	text = HTML_BREAK.sub(" ", text)
	text = HTML_BLOCK_END.sub("\n", text)
	text = HTML_TAG.sub("", text)
	text = html.unescape(text)
	text = LITURGICAL_MARK.sub("", text)
	text = HORIZONTAL_RULE.sub("\n\n", text)
	text = POEM_INDENT.sub("", text)
	text = LIST_MARK.sub("", text)
	text = SEE_ALSO.sub("", text)
	text = EDITORIAL_PAREN.sub("", text)
	text = ascii_fold(text)
	text = _keep_ascii_and_newlines(text)
	text = text.replace('"', "").replace("\\", "")
	text = _normalize_stanzas(text)
	return text.strip()


def _https_get(url: str) -> str:
	parsed = urllib.parse.urlparse(url)
	if parsed.scheme != "https" or parsed.netloc != "la.wikisource.org":
		raise PrayerError("Wikisource requests must use https://la.wikisource.org")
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
			timeout=WIKISOURCE_TIMEOUT,
			context=ssl.create_default_context(),
		) as response:
			final_url = response.geturl()
			final = urllib.parse.urlparse(final_url)
			if final.scheme != "https" or final.netloc != "la.wikisource.org":
				raise PrayerError("Wikisource request redirected away from la.wikisource.org")
			payload = response.read(MAX_WIKISOURCE_BYTES + 1)
	except PrayerError:
		raise
	except urllib.error.URLError as exc:
		raise PrayerError(f"could not fetch Wikisource page: {exc}") from exc
	except TimeoutError as exc:
		raise PrayerError("timed out fetching Wikisource page") from exc
	if len(payload) > MAX_WIKISOURCE_BYTES:
		raise PrayerError(f"Wikisource response exceeds {MAX_WIKISOURCE_BYTES} bytes")
	try:
		return payload.decode("utf-8")
	except UnicodeDecodeError as exc:
		raise PrayerError("Wikisource response is not UTF-8") from exc


def _strip_templates(text: str) -> str:
	"""Remove nested {{templates}} without a third-party parser."""
	result: list[str] = []
	index = 0
	length = len(text)
	while index < length:
		start = text.find("{{", index)
		if start < 0:
			result.append(text[index:])
			break
		result.append(text[index:start])
		depth = 0
		cursor = start
		while cursor < length:
			if text.startswith("{{", cursor):
				depth += 1
				cursor += 2
				continue
			if text.startswith("}}", cursor):
				depth -= 1
				cursor += 2
				if depth == 0:
					break
				continue
			cursor += 1
		if depth != 0:
			# Unbalanced template: drop the remainder rather than keep markup.
			break
		index = cursor
	return "".join(result)


def _keep_ascii_and_newlines(text: str) -> str:
	chars: list[str] = []
	for char in text:
		code = ord(char)
		if char in "\n\t":
			chars.append(char)
		elif 32 <= code <= 126:
			chars.append(char)
		else:
			chars.append(" ")
	return "".join(chars)


def _normalize_stanzas(text: str) -> str:
	text = text.replace("\r\n", "\n").replace("\r", "\n")
	# Single newlines are line wraps; blank lines remain stanza breaks.
	parts = re.split(r"\n\s*\n", text)
	stanzas = [collapse_whitespace(part) for part in parts]
	return "\n\n".join(stanza for stanza in stanzas if stanza)
