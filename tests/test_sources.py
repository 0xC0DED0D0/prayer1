import json
from urllib.error import URLError

import pytest

from prayer1.errors import PrayerError
from prayer1.sources import bundled_prayers, load_prayers, load_source, parse_prayer_json

REQUIRED_IDS = {
	"michael",
	"pater",
	"ave",
	"gloria",
	"sub-tuum",
	"anima-christi",
	"salve-regina",
	"veni-creator",
	"angele-dei",
	"requiem",
	"de-profundis",
	"memorare",
	"kyrie",
}

WIKISOURCE_IDS = {
	"actus-caritatis",
	"actus-fidei",
	"actus-spei",
	"actus-contritionis",
	"ave-verum-corpus",
	"oratio-fatimae",
	"oremus-pro-pontifice",
	"signum-crucis",
	"tantum-ergo",
}


def test_bundled_prayers_include_required_ids():
	prayers = bundled_prayers()
	ids = {item.id for item in prayers}
	assert REQUIRED_IDS <= ids
	assert WIKISOURCE_IDS <= ids
	assert len(prayers) >= 30
	michael = next(item for item in prayers if item.id == "michael")
	assert michael.lang == "la"
	assert michael.text.startswith("Sancte Michael Archangele")
	assert michael.text.isascii()
	assert '"' not in michael.text
	assert "\\" not in michael.text
	for item in prayers:
		assert item.text.isascii()
		assert '"' not in item.text
		assert "\\" not in item.text
		assert item.attribution
		if item.source:
			assert item.source.startswith("https://la.wikisource.org/wiki/")


def test_parse_object_schema():
	raw = json.dumps(
		{
			"prayers": [
				{
					"id": "kyrie",
					"title": "Kyrie eleison",
					"lang": "la",
					"text": "Kyrie, eleison.",
				}
			]
		}
	)
	prayers = parse_prayer_json(raw, origin="fixture")
	assert prayers[0].id == "kyrie"


def test_local_source_overrides_bundled(tmp_path):
	path = tmp_path / "custom.json"
	path.write_text(
		json.dumps(
			[
				{
					"id": "michael",
					"title": "Custom Michael",
					"lang": "la",
					"text": "Sancte Michael, ora pro nobis.",
				},
				{
					"id": "custom-one",
					"title": "Custom prayer",
					"lang": "en",
					"text": "Lord, have mercy.",
				},
			]
		),
		encoding="utf-8",
	)
	prayers = {item.id: item for item in load_prayers(str(path))}
	assert prayers["michael"].text == "Sancte Michael, ora pro nobis."
	assert prayers["custom-one"].lang == "en"
	assert "pater" in prayers


def test_reject_http_source():
	with pytest.raises(PrayerError, match="HTTPS"):
		load_source("http://example.com/prayers.json")


class _FakeResponse:
	def __init__(self, payload: bytes, url: str = "https://example.com/prayers.json"):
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


def test_https_source(monkeypatch):
	payload = json.dumps(
		[
			{
				"id": "https-one",
				"title": "HTTPS prayer",
				"lang": "en",
				"text": "Grant us peace.",
			}
		]
	).encode("utf-8")

	def fake_urlopen(request, timeout=None, context=None):
		assert request.full_url == "https://example.com/prayers.json"
		assert timeout == 10.0
		return _FakeResponse(payload)

	monkeypatch.setattr("prayer1.sources.urllib.request.urlopen", fake_urlopen)
	prayers = load_source("https://example.com/prayers.json")
	assert prayers[0].id == "https-one"


def test_https_source_rejects_oversize(monkeypatch):
	def fake_urlopen(request, timeout=None, context=None):
		return _FakeResponse(b"x" * (256 * 1024 + 2))

	monkeypatch.setattr("prayer1.sources.urllib.request.urlopen", fake_urlopen)
	with pytest.raises(PrayerError, match="exceeds"):
		load_source("https://example.com/prayers.json")


def test_https_fetch_error(monkeypatch):
	def fake_urlopen(request, timeout=None, context=None):
		raise URLError("offline")

	monkeypatch.setattr("prayer1.sources.urllib.request.urlopen", fake_urlopen)
	with pytest.raises(PrayerError, match="could not fetch"):
		load_source("https://example.com/prayers.json")
