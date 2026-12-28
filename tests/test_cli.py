import json
from io import StringIO

from prayer1.cli import main
from prayer1.dnslookup import LookupResult, TxtAnswer
from prayer1.output import parse_bind_txt
from prayer1.sources import bundled_prayers

MICHAEL = (
	"Sancte Michael Archangele, defende nos in praelio; "
	"contra nequitiam et insidias diaboli esto praesidium. Amen."
)


def test_generate_prayer_bind(capsys):
	code = main(
		[
			"generate",
			"--domain",
			"example.com",
			"--prayer",
			"michael",
			"--prefix",
			"+JMJ+",
		]
	)
	assert code == 0
	parsed = parse_bind_txt(capsys.readouterr().out)
	assert parsed[0][0] == "_prayer.example.com"
	assert parsed[0][2] == f"v=prayer1 +JMJ+ {MICHAEL}"
	assert parsed[0][2].startswith("v=prayer1 ")
	assert not parsed[0][2].startswith("v=spf1")


def test_generate_text_and_stdin(monkeypatch, capsys):
	assert main(["generate", "--domain", "example.com", "--text", "Kyrie,\n eleison."]) == 0
	parsed = parse_bind_txt(capsys.readouterr().out)
	assert parsed[0][2] == "v=prayer1 Kyrie, eleison."

	monkeypatch.setattr("sys.stdin", StringIO("Ave Maria,\ngratia plena."))
	assert main(["generate", "--domain", "example.net", "--stdin"]) == 0
	parsed = parse_bind_txt(capsys.readouterr().out)
	assert parsed[0][0] == "_prayer.example.net"
	assert parsed[0][2] == "v=prayer1 Ave Maria, gratia plena."


def test_generate_random_seed_is_reproducible(capsys):
	args = ["generate", "--domain", "example.com", "--random", "--seed", "7"]
	assert main(args) == 0
	first = capsys.readouterr().out
	assert main(args) == 0
	second = capsys.readouterr().out
	assert first == second
	parsed = parse_bind_txt(first)
	texts = {item.text for item in bundled_prayers()}
	assert parsed[0][2][len("v=prayer1 ") :] in texts


def test_generate_apex(capsys):
	code = main(["generate", "--domain", "example.com", "--prayer", "kyrie", "--apex"])
	assert code == 0
	captured = capsys.readouterr()
	assert "zone apex" in captured.err
	parsed = parse_bind_txt(captured.out)
	assert parsed[0][0] == "example.com"
	assert parsed[0][2].startswith("v=prayer1 ")


def test_generate_ascii_fold(capsys):
	code = main(
		[
			"generate",
			"--domain",
			"example.com",
			"--text",
			"Kyrie eléison",
			"--ascii-fold",
		]
	)
	assert code == 0
	parsed = parse_bind_txt(capsys.readouterr().out)
	assert parsed[0][2] == "v=prayer1 Kyrie eleison"


def test_generate_rejects_non_ascii_without_fold(capsys):
	code = main(["generate", "--domain", "example.com", "--text", "Kyrie eléison"])
	assert code == 2
	assert "printable ASCII" in capsys.readouterr().err


def test_generate_custom_source(tmp_path, capsys):
	path = tmp_path / "custom.json"
	path.write_text(
		json.dumps(
			[
				{
					"id": "peace",
					"title": "Peace",
					"lang": "en",
					"text": "Grant us peace.",
				}
			]
		),
		encoding="utf-8",
	)
	code = main(
		[
			"generate",
			"--domain",
			"example.com",
			"--prayer",
			"peace",
			"--source",
			str(path),
		]
	)
	assert code == 0
	parsed = parse_bind_txt(capsys.readouterr().out)
	assert parsed[0][2] == "v=prayer1 Grant us peace."


def test_generate_https_source(monkeypatch, capsys):
	payload = json.dumps(
		[
			{
				"id": "https-peace",
				"title": "Peace",
				"lang": "en",
				"text": "Grant us peace.",
			}
		]
	).encode("utf-8")

	class FakeResponse:
		def read(self, size=-1):
			return payload if size < 0 else payload[:size]

		def geturl(self):
			return "https://example.com/prayers.json"

		def __enter__(self):
			return self

		def __exit__(self, *args):
			return False

	monkeypatch.setattr(
		"prayer1.sources.urllib.request.urlopen",
		lambda *args, **kwargs: FakeResponse(),
	)
	code = main(
		[
			"generate",
			"--domain",
			"example.com",
			"--prayer",
			"https-peace",
			"--source",
			"https://example.com/prayers.json",
		]
	)
	assert code == 0
	parsed = parse_bind_txt(capsys.readouterr().out)
	assert parsed[0][2] == "v=prayer1 Grant us peace."


def test_generate_cf_comments_ttl_and_outdir(tmp_path, capsys):
	outdir = tmp_path / "zones"
	code = main(
		[
			"generate",
			"--domains",
			"example.com,example.net",
			"--prayer",
			"gloria",
			"--cf-comments",
			"--comment-lang",
			"sv",
			"--outdir",
			str(outdir),
		]
	)
	assert code == 0
	text = (outdir / "example.com.bind").read_text(encoding="utf-8")
	assert " 1 IN TXT " in text
	assert "osignerad bönetext under _prayer" in text
	assert text.rstrip().endswith("cf_tags=")
	parsed = parse_bind_txt(text)
	assert parsed[0][1] == 1
	assert (outdir / "example.net.bind").exists()


def test_generate_cf_comments_english_and_explicit_ttl(capsys):
	code = main(
		[
			"generate",
			"--domain",
			"example.com",
			"--prayer",
			"ave",
			"--cf-comments",
			"--comment-lang",
			"en",
			"--ttl",
			"300",
			"--format",
			"json",
		]
	)
	assert code == 0
	payload = json.loads(capsys.readouterr().out)
	assert payload[0]["ttl"] == 300
	assert payload[0]["comment"].startswith("[info/prayer1] TXT ")
	assert len(payload[0]["comment"]) <= 100
	assert not payload[0]["comment"].endswith(".")


def test_generate_rejects_invalid_domain(capsys):
	code = main(["generate", "--domain", "example.com/evil", "--text", "Kyrie, eleison."])
	assert code == 2
	assert "invalid domain" in capsys.readouterr().err


def test_generate_rejects_output_and_outdir(tmp_path, capsys):
	code = main(
		[
			"generate",
			"--domain",
			"example.com",
			"--text",
			"Kyrie, eleison.",
			"--output",
			str(tmp_path / "out.bind"),
			"--outdir",
			str(tmp_path / "zones"),
		]
	)
	assert code == 2
	assert "either --output or --outdir" in capsys.readouterr().err


def test_list_bundled_and_json(capsys):
	assert main(["list"]) == 0
	out = capsys.readouterr().out
	assert "michael" in out
	assert "Sancte Michael Archangele" in out
	assert main(["list", "--json"]) == 0
	payload = json.loads(capsys.readouterr().out)
	ids = {item["id"] for item in payload}
	assert "michael" in ids
	assert all({"id", "lang", "title", "bytes"} <= set(item) for item in payload)


def test_read_ignores_unrelated_txt(monkeypatch, capsys):
	value = f"v=prayer1 +JMJ+ {MICHAEL}"

	def fake_query(owner):
		assert owner == "_prayer.example.com"
		return LookupResult(
			owner=owner,
			records=[
				TxtAnswer("v=spf1 include:example.net ~all", 1),
				TxtAnswer("v=prayer10 not a prayer1 record", 1),
				TxtAnswer(value, 2),
			],
			rcode="NOERROR",
			dnssec_ad=True,
		)

	monkeypatch.setattr("prayer1.cli.query_txt", fake_query)
	assert main(["read", "example.com"]) == 0
	out = capsys.readouterr().out
	assert f"text: +JMJ+ {MICHAEL}" in out
	assert "chunks: 2" in out
	assert "dnssec_ad: yes" in out
	assert "v=spf1" not in out
	assert "v=prayer10" not in out


def test_lookup_alias_json_apex(monkeypatch, capsys):
	value = "v=prayer1 Kyrie, eleison."

	def fake_query(owner):
		assert owner == "example.com"
		return LookupResult(
			owner=owner,
			records=[TxtAnswer(value, 1)],
			rcode="NOERROR",
			dnssec_ad=False,
		)

	monkeypatch.setattr("prayer1.cli.query_txt", fake_query)
	assert main(["lookup", "example.com", "--apex", "--json"]) == 0
	payload = json.loads(capsys.readouterr().out)
	assert payload["owner"] == "example.com"
	assert payload["text"] == "Kyrie, eleison."
	assert payload["chunks"] == 1
	assert payload["dnssec_ad"] is False


def test_read_missing_record(monkeypatch, capsys):
	def fake_query(owner):
		return LookupResult(
			owner=owner,
			records=[TxtAnswer("v=prayer10 leftover", 1)],
			rcode="NOERROR",
			dnssec_ad=False,
		)

	monkeypatch.setattr("prayer1.cli.query_txt", fake_query)
	assert main(["read", "example.com"]) == 1
	assert "no v=prayer1 TXT record" in capsys.readouterr().err


def test_read_ignores_empty_prayer_text(monkeypatch, capsys):
	def fake_query(owner):
		return LookupResult(
			owner=owner,
			records=[
				TxtAnswer("v=prayer1 ", 1),
				TxtAnswer("v=prayer1    ", 1),
			],
			rcode="NOERROR",
			dnssec_ad=False,
		)

	monkeypatch.setattr("prayer1.cli.query_txt", fake_query)
	assert main(["read", "example.com"]) == 1
	assert "no v=prayer1 TXT record" in capsys.readouterr().err


def test_generate_warns_when_txt_exceeds_255_bytes(capsys):
	text = "Long prayer text. " * 30
	code = main(["generate", "--domain", "example.com", "--text", text])
	assert code == 0
	captured = capsys.readouterr()
	assert "/ 255 bytes" in captured.err
	assert (
		"Don't overdo it: keep it to one TXT record (<= 255 bytes) rather than bloating DNS"
		in captured.err
	)
	assert "suggested excerpt" in captured.err
	assert "--fit" in captured.err
	parsed = parse_bind_txt(captured.out)
	assert len(parsed[0][2].encode("ascii")) > 255
	assert parsed[0][2].startswith("v=prayer1 ")


def test_generate_fit_emits_single_unsplit_string(capsys):
	text = "Long prayer text. " * 30
	code = main(["generate", "--domain", "example.com", "--text", text, "--fit"])
	assert code == 0
	captured = capsys.readouterr()
	assert "--fit shortened" in captured.err
	parsed = parse_bind_txt(captured.out)
	assert len(parsed[0][2].encode("ascii")) <= 255
	assert parsed[0][2].count('"') == 0
	assert parsed[0][2].startswith("v=prayer1 ")
	assert parsed[0][2].endswith(".")


def test_generate_fit_counts_prefix_in_255_byte_limit(capsys):
	text = "Ave Maria, gratia plena. " * 10
	code = main(
		[
			"generate",
			"--domain",
			"example.com",
			"--text",
			text,
			"--prefix",
			"+JMJ+",
			"--fit",
		]
	)
	assert code == 0
	parsed = parse_bind_txt(capsys.readouterr().out)
	assert parsed[0][2].startswith("v=prayer1 +JMJ+ ")
	assert len(parsed[0][2].encode("ascii")) <= 255


def test_generate_wikisource(monkeypatch, capsys):
	def fake_fetch(title):
		assert title == "Angele Dei"
		return "Angele Dei, qui custos es mei, me, tibi commissum pietate superna."

	monkeypatch.setattr("prayer1.cli.fetch_wikisource_text", fake_fetch)
	code = main(["generate", "--domain", "example.com", "--wikisource", "Angele Dei"])
	assert code == 0
	parsed = parse_bind_txt(capsys.readouterr().out)
	assert parsed[0][2] == (
		"v=prayer1 Angele Dei, qui custos es mei, me, tibi commissum pietate superna."
	)


def test_generate_wikisource_http_is_mocked(monkeypatch, capsys):
	from tests.test_wikisource import ANGELE_WIKITEXT, _api_payload, _FakeResponse

	payload = _api_payload("Angele Dei", ANGELE_WIKITEXT)

	def fake_urlopen(request, timeout=None, context=None):
		assert "la.wikisource.org" in request.full_url
		return _FakeResponse(payload)

	monkeypatch.setattr("prayer1.wikisource.urllib.request.urlopen", fake_urlopen)
	code = main(
		[
			"generate",
			"--domain",
			"example.com",
			"--wikisource",
			"Angele Dei",
			"--fit",
		]
	)
	assert code == 0
	parsed = parse_bind_txt(capsys.readouterr().out)
	assert parsed[0][2].startswith("v=prayer1 Angele Dei")
	assert len(parsed[0][2].encode("ascii")) <= 255


def test_generate_wikisource_rejects_source_combination(capsys):
	code = main(
		[
			"generate",
			"--domain",
			"example.com",
			"--wikisource",
			"Angele Dei",
			"--source",
			"prayers.json",
		]
	)
	assert code == 2
	assert "either --wikisource or --source" in capsys.readouterr().err


def test_version_is_0_4_0(capsys):
	try:
		main(["--version"])
	except SystemExit as exc:
		assert exc.code == 0
	assert "0.4.0" in capsys.readouterr().out
