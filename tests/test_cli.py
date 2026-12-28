from pathlib import Path

from prayer1.cli import main
from prayer1.output import parse_bind_txt


def test_generate_bind_and_parse(tmp_path, capsys):
	key = tmp_path / "prayer.key"
	code = main(
		[
			"generate",
			"--head",
			"example.com",
			"--own",
			"example.net",
			"--own",
			"example.org",
			"--text",
			"Sancte Michael; defende nos.",
			"--key",
			str(key),
		]
	)
	assert code == 0
	captured = capsys.readouterr()
	assert "BEGIN" not in captured.out
	assert "BEGIN" not in captured.err
	assert key.exists()
	parsed = parse_bind_txt(captured.out)
	assert len(parsed) == 3
	assert parsed[0][0] == "_prayer.example.com"
	assert parsed[0][2].startswith("v=prayer1;")
	assert "%3B" in parsed[0][2]


def test_generate_cf_comments_outdir(tmp_path, capsys):
	key = tmp_path / "prayer.key"
	outdir = tmp_path / "zones"
	code = main(
		[
			"generate",
			"--head",
			"example.com",
			"--own",
			"example.net",
			"--text",
			"hello",
			"--key",
			str(key),
			"--cf-comments",
			"--comment-lang",
			"sv",
			"--outdir",
			str(outdir),
			"--format",
			"bind",
		]
	)
	assert code == 0
	head_file = outdir / "example.com.bind"
	text = head_file.read_text(encoding="utf-8")
	assert "TTL" not in text
	assert " 1 IN TXT " in text
	assert "signerad koppling till egna domäner" in text
	assert text.rstrip().endswith("cf_tags=")
	parsed = parse_bind_txt(text)
	assert parsed[0][1] == 1


def test_pubkey_does_not_print_private_key(tmp_path, capsys):
	key = tmp_path / "prayer.key"
	assert (
		main(
			[
				"generate",
				"--head",
				"example.com",
				"--own",
				"example.net",
				"--text",
				"hello",
				"--key",
				str(key),
				"--output",
				str(tmp_path / "out.bind"),
			]
		)
		== 0
	)
	capsys.readouterr()
	assert main(["pubkey", "--key", str(key)]) == 0
	out = capsys.readouterr().out
	assert "public key:" in out
	assert "fingerprint:" in out
	assert "PRIVATE" not in out
	assert Path(key).read_text(encoding="utf-8") not in out
