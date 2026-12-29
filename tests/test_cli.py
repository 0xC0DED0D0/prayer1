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
			"--stdout",
		]
	)
	assert code == 0
	parsed = parse_bind_txt(capsys.readouterr().out)
	assert parsed[0][0] == "_prayer.example.com"
	assert parsed[0][2] == f"v=prayer1 +JMJ+ {MICHAEL}"
	assert parsed[0][2].startswith("v=prayer1 ")
	assert not parsed[0][2].startswith("v=spf1")


def test_generate_text_and_stdin(monkeypatch, capsys):
	assert (
		main(
			[
				"generate",
				"--domain",
				"example.com",
				"--text",
				"Kyrie,\n eleison.",
				"--no-prefix",
				"--no-suffix",
				"--stdout",
			]
		)
		== 0
	)
	parsed = parse_bind_txt(capsys.readouterr().out)
	assert parsed[0][2] == "v=prayer1 Kyrie, eleison."

	monkeypatch.setattr("sys.stdin", StringIO("Ave Maria,\ngratia plena."))
	assert (
		main(
			[
				"generate",
				"--domain",
				"example.net",
				"--stdin",
				"--no-prefix",
				"--no-suffix",
				"--stdout",
			]
		)
		== 0
	)
	parsed = parse_bind_txt(capsys.readouterr().out)
	assert parsed[0][0] == "_prayer.example.net"
	assert parsed[0][2] == "v=prayer1 Ave Maria, gratia plena."


def test_generate_random_seed_is_reproducible(capsys):
	args = ["generate", "--domain", "example.com", "--random", "--seed", "7", "--stdout"]
	assert main(args) == 0
	first = capsys.readouterr().out
	assert main(args) == 0
	second = capsys.readouterr().out
	assert first == second
	parsed = parse_bind_txt(first)
	texts = {item.text for item in bundled_prayers()}
	body = parsed[0][2][len("v=prayer1 +JMJ+ ") :]
	assert body in texts or body.removesuffix(" Amen.") in texts or f"{body}." in texts


def test_generate_apex(capsys):
	code = main(["generate", "--domain", "example.com", "--prayer", "kyrie", "--apex", "--stdout"])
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
			"--no-prefix",
			"--no-suffix",
			"--stdout",
		]
	)
	assert code == 0
	parsed = parse_bind_txt(capsys.readouterr().out)
	assert parsed[0][2] == "v=prayer1 Kyrie eleison"


def test_generate_rejects_non_ascii_without_fold(capsys):
	code = main(["generate", "--domain", "example.com", "--text", "Kyrie eléison", "--stdout"])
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
			"--no-prefix",
			"--no-suffix",
			"--stdout",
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
			"--no-prefix",
			"--no-suffix",
			"--stdout",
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
	text = (outdir / "example.com.prayer1.bind").read_text(encoding="utf-8")
	assert " 1 IN TXT " in text
	assert "osignerad bönetext under _prayer" in text
	assert text.rstrip().endswith("cf_tags=")
	parsed = parse_bind_txt(text)
	assert parsed[0][1] == 1
	assert (outdir / "example.net.prayer1.bind").exists()
	summary = capsys.readouterr().out
	assert "example.com.prayer1.bind" in summary
	assert "example.net.prayer1.bind" in summary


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
			"--stdout",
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
	code = main(["generate", "--domain", "example.com", "--text", text, "--no-fit", "--stdout"])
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
	code = main(["generate", "--domain", "example.com", "--text", text, "--fit", "--stdout"])
	assert code == 0
	captured = capsys.readouterr()
	assert "shortened" in captured.err
	parsed = parse_bind_txt(captured.out)
	assert len(parsed[0][2].encode("ascii")) <= 255
	assert parsed[0][2].count('"') == 0
	assert parsed[0][2].startswith("v=prayer1 ")
	assert parsed[0][2].endswith("Amen.")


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
			"--stdout",
		]
	)
	assert code == 0
	parsed = parse_bind_txt(capsys.readouterr().out)
	assert parsed[0][2].startswith("v=prayer1 +JMJ+ ")
	assert parsed[0][2].endswith("Amen.")
	assert len(parsed[0][2].encode("ascii")) <= 255


def test_generate_wikisource(monkeypatch, capsys):
	def fake_fetch(title):
		assert title == "Angele Dei"
		return "Angele Dei, qui custos es mei, me, tibi commissum pietate superna."

	monkeypatch.setattr("prayer1.cli.fetch_wikisource_text", fake_fetch)
	code = main(
		[
			"generate",
			"--domain",
			"example.com",
			"--wikisource",
			"Angele Dei",
			"--no-prefix",
			"--no-suffix",
			"--stdout",
		]
	)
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
			"--stdout",
		]
	)
	assert code == 0
	parsed = parse_bind_txt(capsys.readouterr().out)
	assert parsed[0][2].startswith("v=prayer1 +JMJ+ Angele Dei")
	assert len(parsed[0][2].encode("ascii")) <= 255
	assert parsed[0][2].endswith("Amen.")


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


def test_version_is_0_5_0(capsys):
	try:
		main(["--version"])
	except SystemExit as exc:
		assert exc.code == 0
	assert "0.5.0" in capsys.readouterr().out


def test_default_generate_writes_bind_file_and_stdout_summary(tmp_path, monkeypatch, capsys):
	monkeypatch.chdir(tmp_path)
	code = main(["generate", "--domain", "example.com", "--seed", "1"])
	assert code == 0
	captured = capsys.readouterr()
	path = tmp_path / "example.com.prayer1.bind"
	assert path.is_file()
	parsed = parse_bind_txt(path.read_text(encoding="utf-8"))
	assert parsed[0][0] == "_prayer.example.com"
	value = parsed[0][2]
	assert value.startswith("v=prayer1 +JMJ+ ")
	assert value.lower().endswith("amen.") or value.lower().endswith("amen")
	assert value.lower().count("amen") == 1 or value.lower().endswith("amen.")
	assert "Amen. Amen." not in value
	assert len(value.encode("ascii")) <= 255
	assert "chosen at random" in captured.out
	assert "+JMJ+" in captured.out
	assert "Amen." in captured.out
	assert "Fit: on" in captured.out
	assert "_prayer.example.com" in captured.out
	assert "example.com.prayer1.bind" in captured.out
	assert "IN TXT" not in captured.out


def test_default_does_not_duplicate_prefix_or_amen(tmp_path, monkeypatch, capsys):
	monkeypatch.chdir(tmp_path)
	code = main(
		[
			"generate",
			"--domain",
			"example.com",
			"--text",
			"+JMJ+ Kyrie, eleison. Amen",
		]
	)
	assert code == 0
	parsed = parse_bind_txt((tmp_path / "example.com.prayer1.bind").read_text(encoding="utf-8"))
	assert parsed[0][2] == "v=prayer1 +JMJ+ Kyrie, eleison. Amen"
	assert parsed[0][2].count("+JMJ+") == 1
	assert "already present" in capsys.readouterr().out


def test_opt_out_flags(tmp_path, monkeypatch, capsys):
	monkeypatch.chdir(tmp_path)
	code = main(
		[
			"generate",
			"--domain",
			"example.com",
			"--text",
			"Long prayer text. " * 30,
			"--apex",
			"--no-fit",
			"--no-prefix",
			"--no-suffix",
		]
	)
	assert code == 0
	parsed = parse_bind_txt((tmp_path / "example.com.prayer1.bind").read_text(encoding="utf-8"))
	assert parsed[0][0] == "example.com"
	assert parsed[0][2].startswith("v=prayer1 Long prayer")
	assert "+JMJ+" not in parsed[0][2]
	assert not parsed[0][2].endswith("Amen.")
	assert len(parsed[0][2].encode("ascii")) > 255
	out = capsys.readouterr().out
	assert "Fit: off" in out
	assert "Prefix: none" in out
	assert "Suffix: none" in out

	code = main(
		[
			"generate",
			"--domain",
			"example.net",
			"--text",
			"Kyrie, eleison.",
			"--prefix",
			"",
			"--suffix",
			"",
		]
	)
	assert code == 0
	parsed = parse_bind_txt((tmp_path / "example.net.prayer1.bind").read_text(encoding="utf-8"))
	assert parsed[0][2] == "v=prayer1 Kyrie, eleison."


def test_domains_write_one_file_per_domain(tmp_path, monkeypatch, capsys):
	monkeypatch.chdir(tmp_path)
	code = main(
		[
			"generate",
			"--domains",
			"example.com",
			"example.net",
			"--prayer",
			"gloria",
		]
	)
	assert code == 0
	com = tmp_path / "example.com.prayer1.bind"
	net = tmp_path / "example.net.prayer1.bind"
	assert com.is_file()
	assert net.is_file()
	assert "_prayer.example.com." in com.read_text(encoding="utf-8")
	assert "_prayer.example.net." in net.read_text(encoding="utf-8")
	assert "example.net" not in com.read_text(encoding="utf-8")
	out = capsys.readouterr().out
	assert "example.com.prayer1.bind" in out
	assert "example.net.prayer1.bind" in out
	assert "_prayer.example.com" in out
	assert "_prayer.example.net" in out


def test_short_help_and_full_help(capsys):
	assert main(["-h"]) == 0
	short = capsys.readouterr().out
	assert "usage: prayer1" in short
	assert "--help" in short
	assert "Use --help for full option documentation" in short
	assert main(["--help"]) == 0
	full = capsys.readouterr().out
	assert len(full) > len(short)
	assert main(["generate", "-h"]) == 0
	generate_short = capsys.readouterr().out
	assert "usage: prayer1 generate" in generate_short
	assert "--help" in generate_short
	assert main(["generate", "--help"]) == 0
	generate_full = capsys.readouterr().out
	assert len(generate_full) > len(generate_short)
	for flag in (
		"--domain",
		"--domains",
		"--text",
		"--stdin",
		"--prayer",
		"--random",
		"--wikisource",
		"--seed",
		"--prefix",
		"--no-prefix",
		"--suffix",
		"--no-suffix",
		"--source",
		"--apex",
		"--ascii-fold",
		"--fit",
		"--no-fit",
		"--format",
		"--cf-comments",
		"--comment-lang",
		"--ttl",
		"--outdir",
		"--output-dir",
		"--output",
		"-o",
		"--stdout",
		"--version",
		"-h",
		"--help",
		"--json",
	):
		assert flag in full or flag in generate_full
	assert "+JMJ+" in generate_full
	assert "Amen." in generate_full
	assert "_prayer.<domain>" in generate_full
	assert "<domain>.prayer1.bind" in generate_full
	assert "random" in generate_full.lower()
