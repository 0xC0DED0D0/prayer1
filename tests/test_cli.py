from prayer1.cli import main
from prayer1.output import parse_bind_txt


def test_generate_bind_and_parse(tmp_path, capsys):
	key = tmp_path / "prayer.key"
	pq_key = tmp_path / "prayer-mldsa.key"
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
			"--pq-key",
			str(pq_key),
		]
	)
	assert code == 0
	captured = capsys.readouterr()
	assert "BEGIN" not in captured.out
	assert "BEGIN" not in captured.err
	assert key.exists()
	assert pq_key.exists()
	parsed = parse_bind_txt(captured.out)
	owners = [item[0] for item in parsed]
	assert "_prayer.example.com" in owners
	assert "_prayer-pqs.example.com" in owners
	assert "_prayer.example.net" in owners
	head = next(item for item in parsed if item[0] == "_prayer.example.com")
	assert head[2].startswith("v=prayer1;")
	assert "alg=hybrid" in head[2]
	assert "%3B" in head[2]


def test_generate_ed25519_only(tmp_path, capsys):
	key = tmp_path / "prayer.key"
	code = main(
		[
			"generate",
			"--head",
			"example.com",
			"--own",
			"example.net",
			"--text",
			"hello",
			"--alg",
			"ed25519",
			"--key",
			str(key),
		]
	)
	assert code == 0
	parsed = parse_bind_txt(capsys.readouterr().out)
	assert len(parsed) == 2
	assert all(item[0] != "_prayer-pqs.example.com" for item in parsed)


def test_generate_cf_comments_outdir(tmp_path, capsys):
	key = tmp_path / "prayer.key"
	pq_key = tmp_path / "prayer-mldsa.key"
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
			"--pq-key",
			str(pq_key),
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
	assert " 1 IN TXT " in text
	assert "Ed25519 och ML-DSA-44 signerad claim" in text
	assert "ML-DSA-44-signatur för huvudclaimen" in text
	assert "_prayer-pqs.example.com." in text
	assert text.rstrip().endswith("cf_tags=")
	parsed = parse_bind_txt(text)
	assert len(parsed) == 2
	assert parsed[0][1] == 1


def test_pubkey_does_not_print_private_key(tmp_path, capsys):
	key = tmp_path / "prayer.key"
	pq_key = tmp_path / "prayer-mldsa.key"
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
				"--pq-key",
				str(pq_key),
				"--output",
				str(tmp_path / "out.bind"),
			]
		)
		== 0
	)
	capsys.readouterr()
	assert main(["pubkey", "--key", str(key), "--pq-key", str(pq_key)]) == 0
	out = capsys.readouterr().out
	assert "public key:" in out
	assert "fingerprint:" in out
	assert "ml-dsa public key:" in out
	assert "hybrid fingerprint:" in out
	assert "PRIVATE" not in out
	assert key.read_text(encoding="utf-8") not in out
	assert pq_key.read_text(encoding="utf-8") not in out


def test_generate_rejects_invalid_domain(tmp_path, capsys):
	code = main(
		[
			"generate",
			"--head",
			"example.com/evil",
			"--own",
			"example.net",
			"--text",
			"hello",
			"--key",
			str(tmp_path / "prayer.key"),
			"--pq-key",
			str(tmp_path / "prayer-mldsa.key"),
		]
	)
	assert code == 2
	assert "invalid domain" in capsys.readouterr().err


def test_generate_rejects_output_and_outdir(tmp_path, capsys):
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
			str(tmp_path / "prayer.key"),
			"--pq-key",
			str(tmp_path / "prayer-mldsa.key"),
			"--output",
			str(tmp_path / "out.bind"),
			"--outdir",
			str(tmp_path / "zones"),
		]
	)
	assert code == 2
	assert "either --output or --outdir" in capsys.readouterr().err
	assert not (tmp_path / "prayer.key").exists()


def test_generate_refuses_to_overwrite_private_key(tmp_path, capsys):
	key = tmp_path / "prayer.key"
	pq_key = tmp_path / "prayer-mldsa.key"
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
				"--pq-key",
				str(pq_key),
			]
		)
		== 0
	)
	capsys.readouterr()
	original = key.read_text(encoding="utf-8")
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
			"--pq-key",
			str(pq_key),
			"--output",
			str(key),
		]
	)
	assert code == 2
	assert "private key" in capsys.readouterr().err
	assert key.read_text(encoding="utf-8") == original
