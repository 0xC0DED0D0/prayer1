import json
from io import StringIO

from prayer1.budget import PRE_EDNS0_UDP_LIMIT, pre_edns0_budget
from prayer1.cli import _choose_random_prayers, main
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


def test_version_is_0_6_1(capsys):
	try:
		main(["--version"])
	except SystemExit as exc:
		assert exc.code == 0
	assert "0.6.1" in capsys.readouterr().out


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
		"--no-apex",
		"--pre-edns0",
		"--no-pre-edns0",
		"--ascii-fold",
		"--no-ascii-fold",
		"--fit",
		"--no-fit",
		"--format",
		"--cf-comments",
		"--no-cf-comments",
		"--comment-lang",
		"--ttl",
		"--outdir",
		"--output-dir",
		"--output",
		"-o",
		"--stdout",
		"--no-stdout",
		"--no-stdin",
		"--no-random",
		"--no-json",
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
	assert "512" in generate_full
	assert "wire_len(owner)" in generate_full
	assert "180 B" in generate_full
	assert "each domain receives its own prayer" in generate_full
	assert "--pre-edns0" in generate_short
	assert "--apex" in generate_short
	assert "--prayer" in generate_short
	assert "--no-fit" in generate_short
	assert "--no-prefix" in generate_short
	assert "--no-suffix" in generate_short
	assert "--stdout" in generate_short
	assert "wire_len(owner)" not in generate_short
	assert "(default)" in generate_full
	assert "Later flags override earlier ones" in generate_full
	assert "--no-apex" in generate_full
	assert "--fit (default)" in generate_full
	assert "--no-apex (default)" in generate_full
	assert "--no-pre-edns0 (default)" in generate_full
	assert "--no-stdout (default)" in generate_full
	assert len(generate_short) < len(generate_full)


def _bind_value(path):
	return parse_bind_txt(path.read_text(encoding="utf-8"))[0][2]


def test_pre_edns0_fit_prayer_owner_reports_budget(tmp_path, monkeypatch, capsys):
	monkeypatch.chdir(tmp_path)
	code = main(
		[
			"generate",
			"--domain",
			"example.com",
			"--prayer",
			"adoro-te-devote",
			"--pre-edns0",
		]
	)
	assert code == 0
	value = _bind_value(tmp_path / "example.com.prayer1.bind")
	budget = pre_edns0_budget("_prayer.example.com", apex=False)
	assert value.startswith("v=prayer1 +JMJ+ ")
	assert value.endswith("Amen.")
	assert len(value.encode("ascii")) <= budget.txt_budget
	assert len(value.encode("ascii")) <= 255
	wire = budget.estimated_wire_size(value)
	assert wire <= PRE_EDNS0_UDP_LIMIT
	out = capsys.readouterr().out
	assert "Pre-EDNS0" in out
	assert f"{len(value.encode('ascii'))}" in out
	assert f"{wire} / 512" in out
	assert "bytes remaining" in out
	assert "wire_len(owner)" in out


def test_pre_edns0_fit_apex_reserves_headroom(tmp_path, monkeypatch, capsys):
	monkeypatch.chdir(tmp_path)
	code = main(
		[
			"generate",
			"--domain",
			"example.com",
			"--prayer",
			"adoro-te-devote",
			"--apex",
			"--pre-edns0",
		]
	)
	assert code == 0
	parsed = parse_bind_txt((tmp_path / "example.com.prayer1.bind").read_text(encoding="utf-8"))
	assert parsed[0][0] == "example.com"
	value = parsed[0][2]
	budget = pre_edns0_budget("example.com", apex=True)
	assert budget.headroom == 180
	assert len(value.encode("ascii")) <= budget.txt_budget
	wire = budget.estimated_wire_size(value)
	assert wire <= PRE_EDNS0_UDP_LIMIT
	out = capsys.readouterr().out
	assert "180 B" in out
	assert f"{wire} / 512" in out
	assert "apex headroom reserved" in out


def test_pre_edns0_no_fit_fails_when_over_budget(capsys):
	text = "Long prayer text. " * 40
	code = main(
		[
			"generate",
			"--domain",
			"example.com",
			"--text",
			text,
			"--pre-edns0",
			"--no-fit",
			"--stdout",
		]
	)
	assert code == 2
	err = capsys.readouterr().err
	assert "--pre-edns0" in err
	assert "512" in err
	assert "bytes" in err


def test_pre_edns0_random_fit_and_no_fit_validation(tmp_path, monkeypatch, capsys):
	monkeypatch.chdir(tmp_path)
	code = main(
		[
			"generate",
			"--domain",
			"example.com",
			"--random",
			"--seed",
			"3",
			"--pre-edns0",
		]
	)
	assert code == 0
	value = _bind_value(tmp_path / "example.com.prayer1.bind")
	assert len(value.encode("ascii")) <= 255
	assert "Pre-EDNS0: on" in capsys.readouterr().out

	code = main(
		[
			"generate",
			"--domain",
			"example.net",
			"--prayer",
			"adoro-te-devote",
			"--pre-edns0",
			"--no-fit",
		]
	)
	assert code == 2
	err = capsys.readouterr().err
	assert "adoro-te-devote" in err
	assert "--pre-edns0" in err
	assert "512" in err


def test_domains_random_gives_each_domain_its_own_prayer(tmp_path, monkeypatch, capsys):
	monkeypatch.chdir(tmp_path)
	code = main(
		[
			"generate",
			"--domains",
			"example.com",
			"example.net",
			"--random",
			"--seed",
			"11",
		]
	)
	assert code == 0
	com = _bind_value(tmp_path / "example.com.prayer1.bind")
	net = _bind_value(tmp_path / "example.net.prayer1.bind")
	assert com != net
	out = capsys.readouterr().out
	assert "each domain received its own prayer" in out
	assert "example.com:" in out
	assert "example.net:" in out
	assert "example.com.prayer1.bind" in out
	assert "example.net.prayer1.bind" in out
	assert "Fit: on" in out


def test_domains_default_random_gives_each_domain_its_own_prayer(tmp_path, monkeypatch, capsys):
	monkeypatch.chdir(tmp_path)
	code = main(["generate", "--domains", "example.com", "example.net", "--seed", "11"])
	assert code == 0
	com = _bind_value(tmp_path / "example.com.prayer1.bind")
	net = _bind_value(tmp_path / "example.net.prayer1.bind")
	assert com != net
	out = capsys.readouterr().out
	assert "example.com:" in out
	assert "example.net:" in out


def test_domains_random_seed_is_deterministic(tmp_path, monkeypatch, capsys):
	monkeypatch.chdir(tmp_path)
	args = [
		"generate",
		"--domains",
		"example.com",
		"example.net",
		"--random",
		"--seed",
		"11",
	]
	assert main(args) == 0
	first_com = _bind_value(tmp_path / "example.com.prayer1.bind")
	first_net = _bind_value(tmp_path / "example.net.prayer1.bind")
	first_out = capsys.readouterr().out
	assert main(args) == 0
	assert _bind_value(tmp_path / "example.com.prayer1.bind") == first_com
	assert _bind_value(tmp_path / "example.net.prayer1.bind") == first_net
	assert capsys.readouterr().out == first_out


def test_domains_explicit_prayer_is_reused(tmp_path, monkeypatch, capsys):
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
	com = _bind_value(tmp_path / "example.com.prayer1.bind")
	net = _bind_value(tmp_path / "example.net.prayer1.bind")
	assert com == net
	out = capsys.readouterr().out
	assert "selected with --prayer" in out
	assert "example.com.prayer1.bind" in out
	assert "example.net.prayer1.bind" in out


def test_random_selection_cycles_when_more_domains_than_prayers():
	prayers = bundled_prayers()[:2]
	chosen = _choose_random_prayers(prayers, 3, 5)
	assert len(chosen) == 3
	assert {item.id for item in chosen} == {prayers[0].id, prayers[1].id}
	assert chosen[0].id == chosen[2].id or chosen[1].id == chosen[2].id
	assert _choose_random_prayers(prayers, 3, 5) == chosen


def test_domains_random_cycles_when_more_domains_than_prayers(tmp_path, monkeypatch, capsys):
	domains = [f"d{index}.example.com" for index in range(len(bundled_prayers()) + 1)]
	monkeypatch.chdir(tmp_path)
	args = ["generate", "--domains", *domains, "--random", "--seed", "5"]
	assert main(args) == 0
	values = [_bind_value(tmp_path / f"{domain}.prayer1.bind") for domain in domains]
	assert len(values) == len(domains)
	assert len(set(values)) <= len(bundled_prayers())
	out = capsys.readouterr().out
	assert f"{domains[-1]}:" in out
	assert f"{domains[-1]}.prayer1.bind" in out


def test_last_flag_wins_fit(tmp_path, monkeypatch, capsys):
	monkeypatch.chdir(tmp_path)
	text = "Long prayer text. " * 30
	assert (
		main(
			[
				"generate",
				"--domain",
				"example.com",
				"--text",
				text,
				"--no-fit",
				"--fit",
			]
		)
		== 0
	)
	value = _bind_value(tmp_path / "example.com.prayer1.bind")
	assert len(value.encode("ascii")) <= 255
	assert "Fit: on" in capsys.readouterr().out


def test_last_flag_wins_apex_and_pre_edns0(tmp_path, monkeypatch, capsys):
	monkeypatch.chdir(tmp_path)
	assert (
		main(
			[
				"generate",
				"--domain",
				"example.com",
				"--prayer",
				"kyrie",
				"--apex",
				"--no-apex",
				"--pre-edns0",
				"--no-pre-edns0",
			]
		)
		== 0
	)
	parsed = parse_bind_txt((tmp_path / "example.com.prayer1.bind").read_text(encoding="utf-8"))
	assert parsed[0][0] == "_prayer.example.com"
	out = capsys.readouterr().out
	assert "Pre-EDNS0" not in out
	assert "_prayer.example.com" in out


def test_last_flag_wins_prefix_and_suffix(tmp_path, monkeypatch):
	monkeypatch.chdir(tmp_path)
	assert (
		main(
			[
				"generate",
				"--domain",
				"example.com",
				"--text",
				"Kyrie, eleison.",
				"--no-prefix",
				"--prefix",
				"INRI",
				"--no-suffix",
				"--suffix",
				"Fiat.",
			]
		)
		== 0
	)
	assert _bind_value(tmp_path / "example.com.prayer1.bind") == "v=prayer1 INRI Kyrie, eleison. Fiat."

	assert (
		main(
			[
				"generate",
				"--domain",
				"example.net",
				"--text",
				"Kyrie, eleison.",
				"--prefix",
				"INRI",
				"--no-prefix",
				"--suffix",
				"Fiat.",
				"--no-suffix",
			]
		)
		== 0
	)
	assert _bind_value(tmp_path / "example.net.prayer1.bind") == "v=prayer1 Kyrie, eleison."


def test_last_flag_wins_stdout(tmp_path, monkeypatch, capsys):
	monkeypatch.chdir(tmp_path)
	assert (
		main(
			[
				"generate",
				"--domain",
				"example.com",
				"--prayer",
				"kyrie",
				"--stdout",
				"--no-stdout",
			]
		)
		== 0
	)
	captured = capsys.readouterr()
	assert (tmp_path / "example.com.prayer1.bind").is_file()
	assert "IN TXT" not in captured.out
	assert "Wrote:" in captured.out


def test_no_random_requires_explicit_source(capsys):
	assert main(["generate", "--domain", "example.com", "--no-random"]) == 2
	assert "--no-random requires" in capsys.readouterr().err


def test_read_no_apex_overrides_apex(monkeypatch, capsys):
	def fake_query(owner):
		assert owner == "_prayer.example.com"
		return LookupResult(
			owner=owner,
			records=[TxtAnswer("v=prayer1 Kyrie, eleison.", 1)],
			rcode="NOERROR",
			dnssec_ad=False,
		)

	monkeypatch.setattr("prayer1.cli.query_txt", fake_query)
	assert main(["read", "example.com", "--apex", "--no-apex"]) == 0
	assert "owner: _prayer.example.com" in capsys.readouterr().out
