import json
from urllib.error import URLError

import pytest

from prayer1.errors import PrayerError
from prayer1.wikisource import (
	clean_wikisource_markup,
	fetch_wikisource_text,
	fetch_wikisource_wikitext,
)

ANGELE_WIKITEXT = """{{Titulus
| OperaeTitulus = Angele Dei
}}
<div class=text>
<br />
Ángele Dei,<br />
qui custos es mei,<br />
me, tibi commíssum pietáte supérna,<br />
illúmina, custódi,<br />
rege et gubérna.<br />
Amen.<br />
<br />
{{Precationes christianae}}
</div>
[[it:Angelo di Dio]]
"""


def _api_payload(title: str, content: str, *, missing: bool = False) -> bytes:
	page = (
		{"title": title, "missing": True}
		if missing
		else {
			"pageid": 1,
			"ns": 0,
			"title": title,
			"revisions": [{"slots": {"main": {"content": content}}}],
		}
	)
	return json.dumps({"query": {"pages": [page]}}).encode("utf-8")


class _FakeResponse:
	def __init__(self, payload: bytes, url: str = "https://la.wikisource.org/w/api.php"):
		self._payload = payload
		self._url = url

	def read(self, size: int = -1) -> bytes:
		if size < 0:
			return self._payload
		return self._payload[:size]

	def geturl(self) -> str:
		return self._url

	def __enter__(self):
		return self

	def __exit__(self, *args):
		return False


def test_clean_wikisource_markup_strips_templates_and_folds_latin():
	cleaned = clean_wikisource_markup(ANGELE_WIKITEXT)
	assert "Titulus" not in cleaned
	assert "Precationes" not in cleaned
	assert "Angelo di Dio" not in cleaned
	assert cleaned.startswith("Angele Dei, qui custos es mei")
	assert "commissum pietate superna" in cleaned
	assert cleaned.isascii()
	assert "æ" not in cleaned


def test_clean_strips_liturgical_marks_footnotes_and_ligatures():
	raw = (
		"℣. Anima Christi, sanctifica me.<ref>note</ref><br />"
		"℟. In hora mortis meæ voca me.<br /><br />"
		"Et iube me venire ad te."
	)
	cleaned = clean_wikisource_markup(raw)
	assert "℣" not in cleaned
	assert "℟" not in cleaned
	assert "note" not in cleaned
	assert "meae" in cleaned
	assert "\n\n" in cleaned
	assert cleaned.isascii()


def test_fetch_wikisource_text_uses_stdlib_http(monkeypatch):
	payload = _api_payload("Angele Dei", ANGELE_WIKITEXT)

	def fake_urlopen(request, timeout=None, context=None):
		assert request.full_url.startswith("https://la.wikisource.org/w/api.php?")
		assert "Angele" in request.full_url
		assert timeout == 10.0
		assert "prayer1/" in request.get_header("User-agent")
		return _FakeResponse(payload)

	monkeypatch.setattr("prayer1.wikisource.urllib.request.urlopen", fake_urlopen)
	text = fetch_wikisource_text("Angele Dei")
	assert text.startswith("Angele Dei")
	assert text.isascii()


def test_missing_page(monkeypatch):
	payload = _api_payload("No Such Prayer", "", missing=True)

	def fake_urlopen(request, timeout=None, context=None):
		return _FakeResponse(payload)

	monkeypatch.setattr("prayer1.wikisource.urllib.request.urlopen", fake_urlopen)
	with pytest.raises(PrayerError, match="not found"):
		fetch_wikisource_wikitext("No Such Prayer")


def test_disambiguation_page_is_rejected(monkeypatch):
	payload = _api_payload("Tantum ergo", "{{discretiva}}\n'''VERSIONES'''\n")

	def fake_urlopen(request, timeout=None, context=None):
		return _FakeResponse(payload)

	monkeypatch.setattr("prayer1.wikisource.urllib.request.urlopen", fake_urlopen)
	with pytest.raises(PrayerError, match="disambiguation"):
		fetch_wikisource_wikitext("Tantum ergo")


def test_fetch_error(monkeypatch):
	def fake_urlopen(request, timeout=None, context=None):
		raise URLError("offline")

	monkeypatch.setattr("prayer1.wikisource.urllib.request.urlopen", fake_urlopen)
	with pytest.raises(PrayerError, match="could not fetch"):
		fetch_wikisource_text("Angele Dei")


def test_empty_title():
	with pytest.raises(PrayerError, match="empty"):
		fetch_wikisource_text("  ")
